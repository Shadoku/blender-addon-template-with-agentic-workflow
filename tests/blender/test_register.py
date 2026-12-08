"""The add-on must enable, disable and re-enable within one session leaving nothing behind."""

import os

import addon_utils
import bpy

ADDON_MODULE = os.environ["ADDON_MODULE"]


def test_every_declared_class_is_registered(addon) -> None:
    for cls in addon.CLASSES:
        assert cls.is_registered, cls.__name__


def test_disable_then_enable_round_trip(addon) -> None:
    classes = list(addon.CLASSES)
    scene_attr = addon.properties.SCENE_ATTR
    action_attr = addon.properties.ACTION_EXPORT_ATTR

    assert addon_utils.disable(ADDON_MODULE, default_set=True) is None
    try:
        for cls in classes:
            assert not hasattr(bpy.types, cls.__name__), f"{cls.__name__} still registered after disable"
        assert not hasattr(bpy.types.Scene, scene_attr), "Scene property not deleted in unregister()"
        assert not hasattr(bpy.types.Action, action_attr), "Action property not deleted in unregister()"
    finally:
        assert addon_utils.enable(ADDON_MODULE, default_set=True) is not None, "re-enable failed"

    assert hasattr(bpy.types.Scene, scene_attr)
    assert hasattr(bpy.types.Action, action_attr)
    for name in ("set_up_scene", "add_view_helpers", "read_clips", "bring_in_clip", "export_clips", "check"):
        assert getattr(bpy.ops.grappler_animations, name).idname_py() == f"grappler_animations.{name}"


def test_preferences_resolve_through_package(addon) -> None:
    prefs = addon.preferences.get_prefs(bpy.context)
    # bl_idname is a class attribute; reading it from the RNA instance returns garbage.
    assert type(prefs).bl_idname == ADDON_MODULE
    assert prefs.project_folder == ""
    assert prefs.godot_binary == ""


def test_every_operator_is_undoable(addon) -> None:
    for cls in addon.operators.CLASSES:
        assert "UNDO" in cls.bl_options, cls.__name__
