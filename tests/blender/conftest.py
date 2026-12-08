"""Fixtures for tests that run inside headless Blender (launched by tools/check.py).

tools/blender_bootstrap.py has already enabled the add-on and exported its module
name in ADDON_MODULE (``bl_ext.dev.<id>``). Never hard-code that path in tests.
"""

import os
import sys
from types import ModuleType

import bpy
import pytest

ADDON_MODULE = os.environ.get("ADDON_MODULE")
if ADDON_MODULE is None:
    pytest.skip("tests/blender must run through tools/check.py (ADDON_MODULE unset)", allow_module_level=True)


@pytest.fixture
def addon() -> ModuleType:
    """The live add-on package, e.g. ``addon.operators.GRAPPLER_ANIMATIONS_OT_check``."""
    return sys.modules[ADDON_MODULE]


@pytest.fixture(autouse=True)
def clean_scene(addon: ModuleType) -> None:
    """Reset data and add-on settings between tests WITHOUT reloading a file.

    A file reload (read_homefile / read_factory_settings) re-syncs add-ons from
    preferences and can drop a session-enabled add-on; deleting data keeps the
    registration state untouched and is much faster. The scene itself survives,
    so the add-on's PropertyGroup is reset to defaults explicitly.
    """
    _wipe_data()
    _reset_settings(addon)
    yield
    _wipe_data()


def _reset_settings(addon: ModuleType) -> None:
    settings = addon.properties.get_settings(bpy.context)
    for prop in settings.bl_rna.properties:
        if prop.identifier == "rna_type":
            continue
        if prop.type == "COLLECTION":
            getattr(settings, prop.identifier).clear()
        else:
            settings.property_unset(prop.identifier)


def _wipe_data() -> None:
    for scene in list(bpy.data.scenes):
        if scene != bpy.context.scene:
            bpy.data.scenes.remove(scene)
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for collection in list(bpy.data.collections):
        bpy.data.collections.remove(collection)
    for action in list(bpy.data.actions):
        bpy.data.actions.remove(action)
    for collection in (
        bpy.data.meshes,
        bpy.data.armatures,
        bpy.data.materials,
        bpy.data.curves,
        bpy.data.lights,
        bpy.data.cameras,
        bpy.data.images,
        bpy.data.textures,
    ):
        for block in list(collection):
            if block.users == 0:
                collection.remove(block)
    scene = bpy.context.scene
    scene.camera = None
    scene.render.fps, scene.render.fps_base = 24, 1.0
    scene.frame_start, scene.frame_end = 1, 250
    # Removing objects leaves stale entries in view_layer.objects until the layer is re-synced.
    bpy.context.view_layer.update()


class RecordingLayout:
    """Stand-in for bpy.types.UILayout: records every call so draw() code can be exercised headless."""

    def __init__(self, calls: list | None = None) -> None:
        self.calls = calls if calls is not None else []

    def __getattr__(self, name: str):
        def method(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            return RecordingLayout(self.calls)

        return method


@pytest.fixture
def recording_layout() -> RecordingLayout:
    return RecordingLayout()


@pytest.fixture
def make_armature():
    """An armature object with a chain of bones (names given), linked to the scene, at rest."""

    def _make(name: str = "Rig", bones: tuple[str, ...] = ("root", "upperarm_l")) -> bpy.types.Object:
        data = bpy.data.armatures.new(name)
        ob = bpy.data.objects.new(name, data)
        bpy.context.scene.collection.objects.link(ob)
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.mode_set(mode="EDIT")
        parent = None
        for index, bone_name in enumerate(bones):
            bone = data.edit_bones.new(bone_name)
            bone.head = (0.0, 0.0, float(index))
            bone.tail = (0.0, 0.0, float(index) + 1.0)
            bone.parent = parent
            parent = bone
        bpy.ops.object.mode_set(mode="OBJECT")
        return ob

    return _make


@pytest.fixture
def make_bone_action():
    """An action that turns one pose bone of an armature over frames 0..10, assigned to it."""

    def _make(armature: bpy.types.Object, name: str, bone: str = "upperarm_l") -> bpy.types.Action:
        pose_bone = armature.pose.bones[bone]
        pose_bone.rotation_mode = "QUATERNION"
        armature.animation_data_create()
        action = bpy.data.actions.new(name)
        armature.animation_data.action = action
        for frame, w in ((0, 1.0), (10, 0.7071)):
            pose_bone.rotation_quaternion = (w, (1.0 - w * w) ** 0.5, 0.0, 0.0)
            pose_bone.keyframe_insert("rotation_quaternion", frame=frame)
        return action

    return _make
