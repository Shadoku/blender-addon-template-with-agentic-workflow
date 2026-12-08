"""The Blender side of the operators, with no game: settings, actions, the export, the camera.
The game's tools themselves are exercised in test_game_round_trip.py."""

import math
import os

import bpy
import pytest
from glb_reader import glb_json, rotation_keys

# check_animations' view for the shipped model (a camera_plane quad), 2026-12-08.
SHIPPED_VIEW = {
    "arms_fov": 65.0,
    "arms_from_model": {
        "origin": [0.0, -1.41670703887939, -0.126276761293411],
        "x": [-1.0, 0.0, 0.0],
        "y": [0.0, 1.0, 0.0],
        "z": [0.0, 0.0, -1.0],
    },
    "eye": [0.0, 1.41670703887939, -0.126276761293411],
}


# --------------------------------------------------------------------------- tool paths
def test_tool_paths_want_a_project(addon) -> None:
    with pytest.raises(addon.core.godot_tools.ToolError, match="project folder"):
        addon.operators.tool_paths(bpy.context, "", "")


def test_tool_paths_take_the_preferences(addon, tmp_path) -> None:
    (tmp_path / "project.godot").write_text("")
    godot = tmp_path / "godot"
    godot.write_text("")
    godot.chmod(0o755)
    prefs = addon.preferences.get_prefs(bpy.context)
    prefs.project_folder, prefs.godot_binary = str(tmp_path), str(godot)
    try:
        assert addon.operators.tool_paths(bpy.context, "", "") == (str(tmp_path), str(godot))
    finally:
        prefs.property_unset("project_folder")
        prefs.property_unset("godot_binary")


# --------------------------------------------------------------------------- actions
def test_armature_actions_are_those_that_move_its_bones(addon, make_armature, make_bone_action) -> None:
    rig = make_armature()
    jab = make_bone_action(rig, "jab")
    cross = make_bone_action(rig, "cross")
    other = make_armature("Other", bones=("tail",))
    make_bone_action(other, "wag", bone="tail")
    bpy.data.actions.new("empty")
    names = [a.name for a in addon.operators.armature_actions(rig)]
    assert names == sorted([jab.name, cross.name], key=str.lower)


def test_chosen_actions_named_then_marked_then_active(addon, make_armature, make_bone_action) -> None:
    rig = make_armature()
    jab = make_bone_action(rig, "jab")
    cross = make_bone_action(rig, "cross")  # the active one now
    attr = addon.properties.ACTION_EXPORT_ATTR
    chosen = addon.operators.chosen_actions
    assert chosen(rig, "") == [cross]
    setattr(jab, attr, True)
    assert chosen(rig, "") == [jab]
    assert chosen(rig, "cross, jab") == [cross, jab]
    with pytest.raises(addon.core.godot_tools.ToolError, match="hook"):
        chosen(rig, "jab,hook")


def test_chosen_actions_want_one(addon, make_armature) -> None:
    rig = make_armature()
    with pytest.raises(addon.core.godot_tools.ToolError, match="action"):
        addon.operators.chosen_actions(rig, "")


# --------------------------------------------------------------------------- the export
def test_export_writes_only_the_chosen_actions_at_30_keys_a_second(
    addon, make_armature, make_bone_action, tmp_path
) -> None:
    rig = make_armature()
    jab = make_bone_action(rig, "jab")
    make_bone_action(rig, "cross")
    out = tmp_path / "jabs.glb"
    scenes_before = set(bpy.data.scenes)
    objects_before = set(bpy.data.objects)

    addon.operators.export_actions(bpy.context, rig, [jab], str(out))

    document = glb_json(out)
    assert [a["name"] for a in document["animations"]] == ["jab"]
    assert "meshes" not in document, "no mesh is exported"
    assert len(document["skins"]) == 1, "the armature's skin is kept with no mesh"
    sampler = document["animations"][0]["samplers"][0]
    times = document["accessors"][sampler["input"]]
    assert times["count"] == 11 and times["max"][0] == pytest.approx(10 / 30), "30 keys a second, sampled"
    assert "upperarm_l" in rotation_keys(out)["jab"]
    assert set(bpy.data.scenes) == scenes_before, "the export's scene is removed"
    assert set(bpy.data.objects) == objects_before, "the export's object is removed"
    assert rig.animation_data.action.name == "cross", "the armature's own action is left alone"


def test_export_operator_writes_into_the_folder(addon, make_armature, make_bone_action, tmp_path) -> None:
    # The operator verifies the export with the game's tools, which this test does not have:
    # export_actions is the part that runs without them.
    rig = make_armature()
    make_bone_action(rig, "jab")
    path = addon.core.godot_tools.export_path(str(tmp_path), "one")
    addon.operators.export_actions(bpy.context, rig, addon.operators.chosen_actions(rig, ""), path)
    assert os.path.isfile(tmp_path / "one.glb")


# --------------------------------------------------------------------------- the camera
def test_place_camera_at_the_games_eye(addon, make_armature) -> None:
    rig = make_armature()
    rig.location = (2.0, 0.0, 0.0)
    bpy.context.view_layer.update()
    camera = addon.operators.place_camera(bpy.context.scene, rig, SHIPPED_VIEW)

    assert bpy.context.scene.camera == camera
    assert camera.parent == rig
    bpy.context.view_layer.update()
    eye = camera.matrix_world.translation
    assert tuple(eye) == pytest.approx((2.0, 0.126276761293411, 1.41670703887939), abs=1e-6)
    looking = -camera.matrix_world.to_3x3().col[2]
    assert tuple(looking) == pytest.approx((0.0, -1.0, 0.0), abs=1e-6)
    assert camera.data.sensor_fit == "VERTICAL"
    assert camera.data.angle_y == pytest.approx(math.radians(65.0))


def test_place_camera_twice_moves_the_one_camera(addon, make_armature) -> None:
    rig = make_armature()
    first = addon.operators.place_camera(bpy.context.scene, rig, SHIPPED_VIEW)
    second = addon.operators.place_camera(bpy.context.scene, rig, SHIPPED_VIEW)
    assert first == second
    assert len([o for o in bpy.data.objects if o.type == "CAMERA"]) == 1


# --------------------------------------------------------------------------- the import's leftovers
def test_remove_objects_takes_their_data(addon, make_armature) -> None:
    rig = make_armature("Leftover")
    mesh = bpy.data.meshes.new("Icosphere")
    shape = bpy.data.objects.new("Icosphere", mesh)
    bpy.context.scene.collection.objects.link(shape)
    addon.operators.remove_objects([rig, shape])
    assert "Leftover" not in bpy.data.objects and "Leftover" not in bpy.data.armatures
    assert "Icosphere" not in bpy.data.objects and "Icosphere" not in bpy.data.meshes
