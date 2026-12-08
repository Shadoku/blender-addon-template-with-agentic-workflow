"""The operators against the game's own checkout and tools: set up the scene from the shipped
model, bring in a clip, export it, and the game's loader reads the export back with no
warning and the same keys.

These need the game's checkout and a Godot binary, named by GRAPPLER_PROJECT and GODOT; without
them every test here is skipped, so the repository's check and CI pass without the game. Nothing
is written into the game's checkout: the clips and the export go to temporary folders, and the
model and the source are read from the checkout (no model or animation file is committed here).
"""

import math
import os
from pathlib import Path

import bpy
import pytest
from glb_reader import quaternion_angle, rotation_keys

PROJECT = os.path.expanduser(os.environ.get("GRAPPLER_PROJECT", ""))
GODOT = os.path.expanduser(os.environ.get("GODOT", ""))
SOURCE = os.path.join(PROJECT, "game", "base", "models", "player", "animations", "base.glb")
CLIP = "Punch_Jab"
BASE = "swing_idle"
# The trial found the game reads a Blender export back within 0.0001 degrees.
MOST_DEGREES = 0.001

pytestmark = pytest.mark.skipif(
    not (
        PROJECT and GODOT and os.path.isfile(os.path.join(PROJECT, "project.godot")) and os.path.isfile(GODOT)
    ),
    reason="needs the game's checkout and Godot: set GRAPPLER_PROJECT and GODOT",
)


@pytest.fixture
def tools(addon):
    return addon.core.godot_tools


def run(tools, command: list[str]) -> dict:
    return tools.run_tool(command, PROJECT)


def set_up(addon) -> bpy.types.Object:
    assert bpy.ops.grappler_animations.set_up_scene(project=PROJECT, godot=GODOT) == {"FINISHED"}
    settings = addon.properties.get_settings(bpy.context)
    return bpy.data.objects[settings.armature]


def bring_in(addon) -> bpy.types.Action:
    result = bpy.ops.grappler_animations.bring_in_clip(
        project=PROJECT, godot=GODOT, source=SOURCE, clip=CLIP, bones={"arms"}, base=BASE, method="angles"
    )
    assert result == {"FINISHED"}
    return bpy.data.actions[CLIP]


def test_set_up_scene_places_the_camera_at_the_games_eye(addon, tools) -> None:
    rig = set_up(addon)
    scene = bpy.context.scene
    report = run(tools, tools.check_command(GODOT, PROJECT))

    assert rig.type == "ARMATURE"
    assert scene.render.fps == 30 and scene.render.fps_base == 1.0
    camera = scene.camera
    assert camera is not None and camera.type == "CAMERA"
    bpy.context.view_layer.update()
    # Independently of the placement the camera was made from: the eye as the report gives it,
    # looking at the quad's front (against toward_eye), its up the quad's, turned to Z up.
    to_blender = addon.core.view.to_blender
    view = report["view"]
    assert tuple(camera.matrix_world.translation) == pytest.approx(to_blender(view["eye"]), abs=1e-5)
    if view["quad"] is not None:
        looking = -camera.matrix_world.to_3x3().col[2]
        up = camera.matrix_world.to_3x3().col[1]
        assert tuple(looking) == pytest.approx(to_blender([-v for v in view["quad"]["toward_eye"]]), abs=1e-5)
        assert tuple(up) == pytest.approx(to_blender(view["quad"]["up"]), abs=1e-5)
    assert camera.data.sensor_fit == "VERTICAL"
    assert camera.data.angle_y == pytest.approx(math.radians(view["arms_fov"]))

    settings = addon.properties.get_settings(bpy.context)
    assert BASE in [item.name for item in settings.base_clips]
    assert [(m.level, m.text) for m in settings.messages] == tools.check_messages(report)


def test_check_lists_the_games_warnings(addon, tools) -> None:
    assert bpy.ops.grappler_animations.check(project=PROJECT, godot=GODOT) == {"FINISHED"}
    settings = addon.properties.get_settings(bpy.context)
    report = run(tools, tools.check_command(GODOT, PROJECT))
    assert [(m.level, m.text) for m in settings.messages] == tools.check_messages(report)
    assert [item.name for item in settings.base_clips] == tools.base_clip_names(report)


def test_read_clips_lists_the_source(addon) -> None:
    assert bpy.ops.grappler_animations.read_clips(project=PROJECT, godot=GODOT, source=SOURCE) == {"FINISHED"}
    settings = addon.properties.get_settings(bpy.context)
    names = [item.name for item in settings.source_clips]
    assert CLIP in names and BASE in names
    assert settings.clip in names


def test_bring_in_gives_the_model_the_clip_and_removes_the_rest(addon) -> None:
    rig = set_up(addon)
    bpy.ops.object.mode_set(mode="POSE")  # where an animator works; the import needs object mode
    objects_before = set(bpy.data.objects)
    armatures_before = set(bpy.data.armatures)
    meshes_before = set(bpy.data.meshes)

    action = bring_in(addon)

    assert rig.animation_data.action == action
    assert rig.animation_data.action_slot is not None
    assert action.use_fake_user, "a brought-in clip survives another clip replacing it"
    assert set(bpy.data.objects) == objects_before, "the import's armature and helper mesh are removed"
    assert set(bpy.data.armatures) == armatures_before
    assert set(bpy.data.meshes) == meshes_before
    assert len(rig.animation_data.nla_tracks) == 0
    scene = bpy.context.scene
    assert (scene.frame_start, scene.frame_end) == (
        round(action.frame_range[0]),
        round(action.frame_range[1]),
    )
    assert action.frame_range[1] == pytest.approx(25.0), "0.833 s at 30 frames a second"
    assert bpy.context.view_layer.objects.active == rig
    assert rig.mode == "POSE" and bpy.context.mode == "POSE", "the armature is left in the mode it was in"
    bpy.ops.object.mode_set(mode="OBJECT")


def test_bring_in_twice_keeps_the_first_under_another_name(addon) -> None:
    set_up(addon)
    first = bring_in(addon)
    second = bring_in(addon)
    assert second.name == CLIP
    assert first.name != CLIP and first.name.startswith(CLIP)


def test_export_reads_back_in_the_game_with_the_same_keys(addon, tools, tmp_path: Path) -> None:
    rig = set_up(addon)
    action = bring_in(addon)
    before = run(tools, tools.check_command(GODOT, PROJECT))
    exported = tmp_path / "export" / "round_trip.glb"
    exported.parent.mkdir()
    bpy.ops.object.mode_set(mode="POSE")  # an animator exports from pose mode

    result = bpy.ops.grappler_animations.export_clips(
        project=PROJECT, godot=GODOT, actions=action.name, folder=str(exported.parent), file_name="round_trip"
    )
    assert result == {"FINISHED"}
    assert exported.is_file()
    assert rig.animation_data.action == action
    assert rig.mode == "POSE"
    bpy.ops.object.mode_set(mode="OBJECT")

    # The operator ran the game's Check with the export, saved outside the animations folder,
    # layered after the folder's files (--file): the game reads it as its own rig, with no
    # warning about it and none new, and would play the clip from it, replacing the shipped one.
    report = run(tools, tools.check_command(GODOT, PROJECT, files=[str(exported)]))
    assert report["files"][-1] == {"file": str(exported), "rig": "game", "clips": [CLIP], "warning": ""}
    assert report["clips"][CLIP] == str(exported)
    assert report["problems"] == before["problems"] and report["warnings"] == before["warnings"]
    assert tools.export_problems(report, str(exported), [CLIP]) == []
    shipped = before["clips"][CLIP]
    assert tools.clips_replaced(report, str(exported), [CLIP]) == {CLIP: shipped}
    settings = addon.properties.get_settings(bpy.context)
    messages = [(m.level, m.text) for m in settings.messages]
    assert messages[: len(tools.check_messages(report))] == tools.check_messages(report)
    added = [m for m in messages[len(tools.check_messages(report)) :] if m[0] != "INFO"]
    assert added == [("WARNING", f"in the game this export's {CLIP} would replace the one from {shipped}")]
    assert [item.name for item in settings.base_clips] == tools.base_clip_names(before), (
        "a clip saved outside the folder is not one the game plays"
    )
    listing = run(tools, tools.list_command(GODOT, PROJECT, str(exported)))
    assert [c["name"] for c in listing["clips"]] == [CLIP]

    # The clip as brought in: the same make_clip run the operator made.
    brought = tmp_path / "brought_in.glb"
    run(
        tools,
        tools.make_clip_command(
            GODOT,
            PROJECT,
            source=SOURCE,
            clip=CLIP,
            bones=["arms"],
            base=BASE,
            method="angles",
            out=str(brought),
        ),
    )
    brought_listing = run(tools, tools.list_command(GODOT, PROJECT, str(brought)))
    assert listing["clips"][0]["length"] == pytest.approx(brought_listing["clips"][0]["length"], abs=1e-3)

    # 1. The files' own keys: every rotation the clip tool wrote, key by key, in the export.
    original = rotation_keys(brought)[CLIP]
    export = rotation_keys(exported)[CLIP]
    assert original, "the clip tool wrote rotation channels"
    for bone, keys in original.items():
        assert bone in export, f"{bone} lost"
        assert len(export[bone]) == len(keys), bone
        worst = max(quaternion_angle(a, b) for a, b in zip(keys, export[bone], strict=True))
        assert worst < MOST_DEGREES, f"{bone} differs by {worst} degrees"

    # 2. As the game reads them: both files through the game's loader, every bone's canonical
    # keys written out again (a root bone stands for the whole skeleton; no base).
    read_original = tmp_path / "read_original.glb"
    read_export = tmp_path / "read_export.glb"
    for source, out in ((brought, read_original), (exported, read_export)):
        run(
            tools,
            tools.make_clip_command(
                GODOT, PROJECT, source=str(source), clip=CLIP, bones=["root"], out=str(out)
            ),
        )
    game_original = rotation_keys(read_original)[CLIP]
    game_export = rotation_keys(read_export)[CLIP]
    # The game drops a track within 1e-5 rad of the rest at every key, so the channels Blender
    # writes for every bone, a hair off the rest by float rounding, give no track: the export
    # read back carries exactly the brought-in clip's tracks.
    assert sorted(set(game_export) - set(game_original)) == [], "tracks the brought-in clip lacks"
    for bone, keys in game_original.items():
        assert bone in game_export, f"{bone} lost as the game reads it"
        assert len(game_export[bone]) == len(keys), bone
        worst = max(quaternion_angle(a, b) for a, b in zip(keys, game_export[bone], strict=True))
        assert worst < MOST_DEGREES, f"{bone} differs by {worst} degrees as the game reads it"


def test_added_helpers_export_to_a_quad_the_game_reads_where_the_camera_is(
    addon, tools, tmp_path: Path
) -> None:
    set_up(addon)
    # The placeholder's own helpers come in with the model (camera_plane, hand_bounds_l and, since
    # the game named it, hand_bounds_r; before that a stray hand_bounds_l.001): remove them so
    # that the operator adds its own.
    imported = sorted(
        ob.name for ob in bpy.data.objects if ob.name.startswith(("camera_plane", "hand_bounds_"))
    )
    assert {"camera_plane", "hand_bounds_l"} <= set(imported)
    addon.operators.remove_objects([bpy.data.objects[name] for name in imported])
    bpy.context.view_layer.update()
    shipped = run(tools, tools.check_command(GODOT, PROJECT))["view"]

    assert bpy.ops.grappler_animations.add_view_helpers() == {"FINISHED"}
    assert {"camera_plane", "hand_bounds_l", "hand_bounds_r"} <= set(bpy.data.objects.keys())

    # The whole model with the helpers, as an artist would export it (the extension exports clips only).
    model = tmp_path / "with_helpers.glb"
    result = bpy.ops.export_scene.gltf(
        filepath=str(model),
        export_format="GLB",
        use_selection=False,
        export_animations=False,
        export_skins=True,
        export_cameras=False,
        export_lights=False,
        export_yup=True,
    )
    assert result == {"FINISHED"}

    report = run(tools, tools.check_command(GODOT, PROJECT, str(model)))
    assert report["problems"] == []
    helper_words = ("quad", "camera_plane", "hand_bounds", "bounds")
    assert [w for w in report["warnings"] if any(word in w for word in helper_words)] == []
    quad = report["view"]["quad"]
    assert quad is not None, "the game reads the exported camera_plane as a quad"
    for key in ("middle", "toward_eye", "up", "right"):
        assert quad[key] == pytest.approx(shipped["quad"][key], abs=1e-3), key
    assert quad["height"] == pytest.approx(shipped["quad"]["height"], abs=1e-3)
    assert quad["width"] == pytest.approx(shipped["quad"]["width"], abs=1e-3)
    assert report["view"]["eye"] == pytest.approx(shipped["eye"], abs=1e-3)
    # And where the Grappler Eye camera is, turned back to the model's axes.
    camera = bpy.data.objects[addon.operators.CAMERA_NAME]
    x, y, z = camera.matrix_world.translation
    assert report["view"]["eye"] == pytest.approx([x, z, -y], abs=1e-3)
