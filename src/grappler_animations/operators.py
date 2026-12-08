# SPDX-License-Identifier: GPL-3.0-or-later
"""Operators: read context, run the game's tools through core, write results.

The game's code does every conversion: these operators never read or write a key
themselves. They run tools/check_animations.gd and tools/make_clip.gd (command
lines and reports in core/godot_tools.py), import and export GLB files with
Blender's own glTF add-on, and place a camera from the game's numbers
(core/view.py).

Every operator takes the game's project folder and Godot binary as properties
(``project``, ``godot``), which win over the add-on preferences, and its other
inputs as properties that win over the panel's settings when set, so each runs
from a script. Store names, never Blender objects, between calls.
"""

import os
import re
import shutil
import tempfile

import bpy
from bpy.props import EnumProperty, StringProperty
from bpy.types import Operator
from bpy_extras import anim_utils
from mathutils import Matrix

from .core import godot_tools, view, view_helpers
from .core.godot_tools import ToolError
from .preferences import get_prefs
from .properties import (
    ACTION_EXPORT_ATTR,
    BONE_SET_ITEMS,
    METHOD_ITEMS,
    get_settings,
    set_messages,
    set_names,
)

# The game samples clips at 30 keys a second (PlayerAnimations.GLB_KEYS_PER_SECOND), and Blender's
# glTF importer turns a clip's times into frames at the scene's rate.
FRAMES_PER_SECOND = 30
CAMERA_NAME = "Grappler Eye"
# The export's settings, fixed: the armature and its skin with no mesh, each action a clip under its
# own name, sampled at every frame (30 keys a second at the scene's rate). The stage 1 trial's settings,
# with export_anim_single_armature off so that only the actions placed on the export's own armature
# (one NLA track each) are written, not every armature action in the file.
EXPORT_SETTINGS = {
    "export_format": "GLB",
    "use_active_scene": True,
    "use_selection": False,
    "export_animations": True,
    "export_animation_mode": "ACTIONS",
    "export_anim_single_armature": False,
    "export_skins": True,
    "export_force_sampling": True,
    "export_frame_step": 1,
    "export_frame_range": False,
    "export_optimize_animation_size": False,
    "export_anim_slide_to_zero": True,
    "export_materials": "NONE",
    "export_cameras": False,
    "export_lights": False,
    "export_extras": False,
    "export_yup": True,
}
BONE_PATH = re.compile(r'^pose\.bones\["((?:[^"\\]|\\.)*)"\]')


def _project_property():
    return StringProperty(
        name="Project",
        description="The game's project folder (empty: the add-on preference)",
        subtype="DIR_PATH",
        options={"SKIP_SAVE"},
    )


def _godot_property():
    return StringProperty(
        name="Godot",
        description="The Godot binary (empty: the add-on preference, $GODOT, then godot on PATH)",
        subtype="FILE_PATH",
        options={"SKIP_SAVE"},
    )


# --------------------------------------------------------------------------- shared steps
def tool_paths(context: bpy.types.Context, project: str, godot: str) -> tuple[str, str]:
    """The game's project folder and Godot binary: the operator's, else the preferences'."""
    prefs = get_prefs(context)
    return (
        godot_tools.resolve_project(project, prefs.project_folder),
        godot_tools.resolve_godot(godot, prefs.godot_binary, os.environ, shutil.which),
    )


def option(operator: Operator, settings, name: str, setting: str = ""):
    """The operator's value when it was given one, else the panel's setting of that name."""
    if operator.properties.is_property_set(name):
        return getattr(operator, name)
    return getattr(settings, setting or name)


def file_path(path: str) -> str:
    """A path from a property: Blender's // prefix made absolute, ~ expanded."""
    return os.path.normpath(os.path.expanduser(bpy.path.abspath(path))) if path else ""


def model_armature(context: bpy.types.Context, name: str) -> bpy.types.Object:
    """The model's armature: the one named, else the panel's, else the active object."""
    name = name or get_settings(context).armature
    armature = bpy.data.objects.get(name) if name else context.view_layer.objects.active
    if armature is None or armature.type != "ARMATURE":
        raise ToolError("set up the scene first, or choose the model's armature")
    return armature


def set_frame_rate(scene: bpy.types.Scene) -> None:
    scene.render.fps = FRAMES_PER_SECOND
    scene.render.fps_base = 1.0


def store_check(settings, report: dict) -> None:
    set_messages(settings, godot_tools.check_messages(report))
    set_names(settings.base_clips, godot_tools.base_clip_names(report))


def import_glb(filepath: str) -> tuple[list, list, list]:
    """Import a GLB with Blender's glTF importer: the objects, actions and collections it made."""
    objects, actions, collections = set(bpy.data.objects), set(bpy.data.actions), set(bpy.data.collections)
    if bpy.ops.import_scene.gltf(filepath=filepath) != {"FINISHED"}:
        raise ToolError(f"Blender could not import {filepath}")
    return (
        [o for o in bpy.data.objects if o not in objects],
        [a for a in bpy.data.actions if a not in actions],
        [c for c in bpy.data.collections if c not in collections],
    )


def remove_objects(objects: list) -> None:
    """Remove objects, and their armature or mesh when nothing else uses it."""
    for ob in objects:
        data = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        if isinstance(data, bpy.types.Armature) and data.users == 0:
            bpy.data.armatures.remove(data)
        elif isinstance(data, bpy.types.Mesh) and data.users == 0:
            bpy.data.meshes.remove(data)


def armature_actions(armature: bpy.types.Object) -> list:
    """The actions that move this armature's bones, by name."""
    bones = {bone.name for bone in armature.data.bones}
    found = []
    for action in bpy.data.actions:
        for slot in action.slots:
            if slot.target_id_type != "OBJECT":
                continue
            channelbag = anim_utils.action_get_channelbag_for_slot(action, slot)
            if channelbag and any(_bone_of(fcurve.data_path) in bones for fcurve in channelbag.fcurves):
                found.append(action)
                break
    return sorted(found, key=lambda action: action.name.lower())


def _bone_of(data_path: str) -> str:
    match = BONE_PATH.match(data_path)
    return match.group(1).replace('\\"', '"') if match else ""


def chosen_actions(armature: bpy.types.Object, names: str) -> list:
    """The actions to export: those named (comma-separated), else those marked for export
    in the panel, else the armature's active action."""
    wanted = [name.strip() for name in names.split(",") if name.strip()]
    if wanted:
        missing = [name for name in wanted if name not in bpy.data.actions]
        if missing:
            raise ToolError(f"no action {', '.join(missing)}")
        return [bpy.data.actions[name] for name in wanted]
    marked = [action for action in armature_actions(armature) if getattr(action, ACTION_EXPORT_ATTR)]
    if marked:
        return marked
    active = armature.animation_data.action if armature.animation_data else None
    if active is not None:
        return [active]
    raise ToolError("choose an action to export: mark one in the panel, or give the armature one")


def export_actions(context: bpy.types.Context, armature: bpy.types.Object, actions: list, path: str) -> None:
    """Write the actions to a GLB with the settings fixed in EXPORT_SETTINGS.

    The export runs on a scene of its own holding a second object on the same armature
    data, each action on an NLA track of that object, so nothing else in the file
    (the model's mesh, other actions, the armature's own animation) is written or changed.
    """
    scene = bpy.data.scenes.new("Grappler export")
    set_frame_rate(scene)
    rig = bpy.data.objects.new(f"{armature.name} export", armature.data)
    try:
        scene.collection.objects.link(rig)
        rig.matrix_world = armature.matrix_world.copy()
        animation = rig.animation_data_create()
        for action in actions:
            track = animation.nla_tracks.new()
            track.name = action.name
            strip = track.strips.new(action.name, int(action.frame_range[0]), action)
            if strip.action_slot is None and len(action.slots) > 0:
                strip.action_slot = action.slots[0]
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with context.temp_override(scene=scene, view_layer=scene.view_layers[0]):
            result = bpy.ops.export_scene.gltf(filepath=path, **EXPORT_SETTINGS)
        if result != {"FINISHED"}:
            raise ToolError(f"Blender could not export {path}")
    finally:
        bpy.data.objects.remove(rig, do_unlink=True)
        bpy.data.scenes.remove(scene)


def place_camera(scene: bpy.types.Scene, armature: bpy.types.Object, view_report: dict) -> bpy.types.Object:
    """The game's eye as the scene's camera, a child of the model's armature: placed and
    turned by check_animations' view, its vertical field of view the arms'."""
    placement = view.camera_from_view(view_report)
    camera = bpy.data.objects.get(CAMERA_NAME)
    if camera is None or camera.type != "CAMERA":
        camera = bpy.data.objects.new(CAMERA_NAME, bpy.data.cameras.new(CAMERA_NAME))
    if scene not in camera.users_scene:
        scene.collection.objects.link(camera)
    camera.parent = armature
    camera.matrix_parent_inverse = Matrix.Identity(4)
    camera.matrix_basis = Matrix(placement.matrix)
    camera.data.sensor_fit = "VERTICAL"
    camera.data.angle_y = placement.vertical_fov
    camera.data.clip_start = 0.01
    scene.camera = camera
    return camera


def add_view_helpers(context: bpy.types.Context) -> tuple[list[str], list[str], bool]:
    """Add the game's quad and hand bounds (core/view_helpers.py) as mesh objects: the names
    added, the names skipped because an object of that exact name exists, and whether they
    were placed by the Grappler Eye camera.

    With the camera they stand before it as the placeholder's stand before its eye, so the
    game, working the eye out from the exported quad, finds it where the camera is; without
    it they stand as in the placeholder's model space, in Blender's axes. Each object has an
    identity transform and no parent (its vertices in world space), so it stays where it is
    put however the camera moves after, and goes in the model's armature's collection, else
    the scene's.
    """
    camera = bpy.data.objects.get(CAMERA_NAME)
    by_camera = camera is not None and camera.type == "CAMERA"
    if by_camera:
        rows = [list(row) for row in camera.matrix_world]
        shapes = {
            name: view_helpers.transformed(shape, rows) for name, shape in view_helpers.helpers().items()
        }
    else:
        eye, right, up, back = (view.to_blender(v) for v in view_helpers.placeholder_frame())
        shapes = {
            name: view_helpers.in_frame(shape, eye, right, up, back)
            for name, shape in view_helpers.helpers().items()
        }
    armature = bpy.data.objects.get(get_settings(context).armature)
    if armature is not None and armature.type == "ARMATURE" and armature.users_collection:
        collection = armature.users_collection[0]
    else:
        collection = context.scene.collection
    added, skipped = [], []
    for name, shape in shapes.items():
        if name in bpy.data.objects:
            skipped.append(name)
            continue
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([tuple(v) for v in shape.vertices], [], [tuple(t) for t in shape.triangles])
        mesh.update()
        ob = bpy.data.objects.new(name, mesh)
        if name != view_helpers.QUAD_NAME:
            ob.display_type = "WIRE"  # the bounds are regions to look through, not surfaces
        collection.objects.link(ob)
        added.append(name)
    return added, skipped, by_camera


# --------------------------------------------------------------------------- operators
class GRAPPLER_ANIMATIONS_OT_set_up_scene(Operator):
    bl_idname = "grappler_animations.set_up_scene"
    bl_label = "Set Up Scene"
    bl_description = (
        "Import the player's model and place a camera where the game's eye is, at the arms' field of view"
    )
    bl_options = {"REGISTER", "UNDO"}

    project: _project_property()
    godot: _godot_property()
    model: StringProperty(
        name="Model", description="The model (empty: the panel's, else the shipped one)", subtype="FILE_PATH"
    )

    def execute(self, context: bpy.types.Context) -> set[str]:
        settings = get_settings(context)
        scene = context.scene
        try:
            project, godot = tool_paths(context, self.project, self.godot)
            model = file_path(option(self, settings, "model"))
            report = godot_tools.run_tool(godot_tools.check_command(godot, project, model), project)
            store_check(settings, report)
            set_frame_rate(scene)
            objects, _actions, _collections = import_glb(model or godot_tools.default_model(project))
            armatures = [ob for ob in objects if ob.type == "ARMATURE"]
            if len(armatures) != 1:
                raise ToolError(f"the model holds {len(armatures)} armatures, not one")
            armature = armatures[0]
            settings.armature = armature.name
            context.view_layer.objects.active = armature
            if not report.get("ok"):
                self.report(
                    {"WARNING"}, "The model has problems, so the game draws no arms: no camera placed"
                )
                return {"FINISHED"}
            place_camera(scene, armature, report["view"])
        except ToolError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report(
            {"INFO"}, f"Set up {armature.name}: {len(settings.messages)} messages from the game's check"
        )
        return {"FINISHED"}


class GRAPPLER_ANIMATIONS_OT_add_view_helpers(Operator):
    bl_idname = "grappler_animations.add_view_helpers"
    bl_label = "Add Quad and Hand Bounds"
    bl_description = (
        "Add the camera_plane quad and the hand_bounds_l and hand_bounds_r meshes the game reads, "
        "standing before the Grappler Eye camera as the placeholder model's stand before its eye"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context: bpy.types.Context) -> set[str]:
        added, skipped, by_camera = add_view_helpers(context)
        parts = [f"Added {', '.join(added)}" if added else "Added nothing"]
        if skipped:
            parts.append(f"skipped {', '.join(skipped)} (already in the file)")
        if added and not by_camera:
            parts.append(f"no {CAMERA_NAME} camera, so placed as in the placeholder model")
        self.report({"INFO"}, "; ".join(parts))
        return {"FINISHED"}


class GRAPPLER_ANIMATIONS_OT_read_clips(Operator):
    bl_idname = "grappler_animations.read_clips"
    bl_label = "Read Clips"
    bl_description = "List the source file's clips, read as the game reads them"
    bl_options = {"REGISTER", "UNDO"}

    project: _project_property()
    godot: _godot_property()
    source: StringProperty(name="Source", description="The file of clips", subtype="FILE_PATH")

    def execute(self, context: bpy.types.Context) -> set[str]:
        settings = get_settings(context)
        try:
            project, godot = tool_paths(context, self.project, self.godot)
            source = file_path(option(self, settings, "source"))
            if not source:
                raise ToolError("choose a source file")
            report = godot_tools.run_tool(godot_tools.list_command(godot, project, source), project)
        except ToolError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        names = godot_tools.source_clip_names(report)
        settings.source = source
        set_names(settings.source_clips, names)
        if settings.clip not in names:
            settings.clip = names[0] if names else ""
        self.report({"INFO"}, f"{len(names)} clips in {os.path.basename(source)}, rig {report.get('rig')}")
        return {"FINISHED"}


class GRAPPLER_ANIMATIONS_OT_bring_in_clip(Operator):
    bl_idname = "grappler_animations.bring_in_clip"
    bl_label = "Bring In Clip"
    bl_description = (
        "Make the clip for the model with the game's clip tool and give the model's armature the action"
    )
    bl_options = {"REGISTER", "UNDO"}

    project: _project_property()
    godot: _godot_property()
    source: StringProperty(name="Source", subtype="FILE_PATH")
    clip: StringProperty(name="Clip")
    bones: EnumProperty(name="Bones", items=BONE_SET_ITEMS, options={"ENUM_FLAG"}, default={"arms"})
    base: StringProperty(name="Base")
    method: EnumProperty(name="Method", items=METHOD_ITEMS, default="angles")
    clip_name: StringProperty(name="New name", description="The clip's name (empty: the source clip's)")
    model: StringProperty(name="Model", subtype="FILE_PATH")
    armature: StringProperty(name="Armature", description="The model's armature (empty: the panel's)")

    def execute(self, context: bpy.types.Context) -> set[str]:
        settings = get_settings(context)
        scene = context.scene
        try:
            project, godot = tool_paths(context, self.project, self.godot)
            armature = model_armature(context, self.armature)
            mode = armature.mode  # an animator works in pose mode; the import leaves object mode
            clip = option(self, settings, "clip")
            name = option(self, settings, "clip_name") or clip
            with tempfile.TemporaryDirectory(prefix="grappler_clip_") as folder:
                out = os.path.join(folder, "clip.glb")
                command = godot_tools.make_clip_command(
                    godot,
                    project,
                    source=file_path(option(self, settings, "source")),
                    clip=clip,
                    bones=option(self, settings, "bones"),
                    out=out,
                    base=option(self, settings, "base"),
                    model=file_path(option(self, settings, "model")),
                    method=option(self, settings, "method"),
                    name=name,
                )
                report = godot_tools.run_tool(command, project)
                set_frame_rate(scene)
                objects, actions, collections = import_glb(out)
            remove_objects(objects)
            for collection in collections:
                if not collection.objects and not collection.children:
                    bpy.data.collections.remove(collection)
            if len(actions) != 1:
                raise ToolError(f"the clip tool's file held {len(actions)} actions, not one")
            action = actions[0]
            action.rename(name, mode="ALWAYS")  # an older action of the name keeps its keys under another
            action.use_fake_user = True
            animation = armature.animation_data_create()
            animation.action = action
            if animation.action_slot is None and len(action.slots) > 0:
                animation.action_slot = action.slots[0]
            scene.frame_start = round(action.frame_range[0])
            scene.frame_end = round(action.frame_range[1])
            context.view_layer.objects.active = armature
            if armature.mode != mode:
                bpy.ops.object.mode_set(mode=mode)
        except ToolError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        set_messages(settings, [("WARNING", str(w)) for w in report.get("warnings", [])])
        self.report(
            {"INFO"},
            f"Brought in {action.name}: {len(report.get('moved', []))} bones moved, "
            f"{report.get('rig')} rig, {report.get('length', 0.0):.3f} s",
        )
        return {"FINISHED"}


class GRAPPLER_ANIMATIONS_OT_export_clips(Operator):
    bl_idname = "grappler_animations.export_clips"
    bl_label = "Export Clips"
    bl_description = (
        "Write the chosen actions as clips to one GLB, then run the game's Check on it where it was saved"
    )
    bl_options = {"REGISTER", "UNDO"}

    project: _project_property()
    godot: _godot_property()
    armature: StringProperty(name="Armature", description="The model's armature (empty: the panel's)")
    actions: StringProperty(
        name="Actions",
        description="Action names, comma-separated (empty: those marked in the panel, else the active one)",
    )
    folder: StringProperty(name="Folder", subtype="DIR_PATH")
    file_name: StringProperty(name="File name")

    def execute(self, context: bpy.types.Context) -> set[str]:
        settings = get_settings(context)
        try:
            project, godot = tool_paths(context, self.project, self.godot)
            armature = model_armature(context, self.armature)
            actions = chosen_actions(armature, self.actions)
            folder = file_path(option(self, settings, "folder", "export_folder"))
            folder = folder or godot_tools.animations_folder(project)
            path = godot_tools.export_path(folder, option(self, settings, "file_name", "export_file"))
            names = [action.name for action in actions]
            export_actions(context, armature, actions, path)
            # The game's Check on the export where it was saved: a file of the animations folder
            # is already among its files; one saved elsewhere is layered after them with --file.
            in_folder = godot_tools.same_folder(folder, godot_tools.animations_folder(project))
            extra = [] if in_folder else [path]
            report = godot_tools.run_tool(godot_tools.check_command(godot, project, files=extra), project)
            problems = godot_tools.export_problems(report, path, names)
            if problems:
                raise ToolError(f"wrote {path}, but the game reads it wrong: {'; '.join(problems)}")
            if in_folder:
                store_check(settings, report)
            messages = godot_tools.check_messages(report)
            messages.append(
                ("INFO", f"{os.path.basename(path)} reads back as the game's rig: {', '.join(names)}")
            )
            for clip, other in godot_tools.clips_shadowed(report, path, names).items():
                messages.append(
                    ("WARNING", f"the game plays {clip} from {other or 'no file'}, not this export")
                )
            if not in_folder:
                for clip, other in godot_tools.clips_replaced(report, path, names).items():
                    messages.append(
                        ("WARNING", f"in the game this export's {clip} would replace the one from {other}")
                    )
            set_messages(settings, messages)
        except ToolError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"Exported {len(names)} clips to {path}")
        return {"FINISHED"}


class GRAPPLER_ANIMATIONS_OT_check(Operator):
    bl_idname = "grappler_animations.check"
    bl_label = "Check"
    bl_description = (
        "Load the model and its animations folder as the game does and list its problems and warnings"
    )
    bl_options = {"REGISTER", "UNDO"}

    project: _project_property()
    godot: _godot_property()
    model: StringProperty(name="Model", subtype="FILE_PATH")

    def execute(self, context: bpy.types.Context) -> set[str]:
        settings = get_settings(context)
        try:
            project, godot = tool_paths(context, self.project, self.godot)
            model = file_path(option(self, settings, "model"))
            report = godot_tools.run_tool(godot_tools.check_command(godot, project, model), project)
        except ToolError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        store_check(settings, report)
        problems = len(report.get("problems", []))
        warnings = len(report.get("warnings", []))
        level = "WARNING" if problems else "INFO"
        self.report({level}, f"Check: {problems} problems, {warnings} warnings, rig {report.get('rig')}")
        return {"FINISHED"}


CLASSES: tuple[type, ...] = (
    GRAPPLER_ANIMATIONS_OT_set_up_scene,
    GRAPPLER_ANIMATIONS_OT_add_view_helpers,
    GRAPPLER_ANIMATIONS_OT_read_clips,
    GRAPPLER_ANIMATIONS_OT_bring_in_clip,
    GRAPPLER_ANIMATIONS_OT_export_clips,
    GRAPPLER_ANIMATIONS_OT_check,
)
