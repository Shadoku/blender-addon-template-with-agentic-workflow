import bpy
import pytest


def test_defaults(addon) -> None:
    settings = addon.properties.get_settings(bpy.context)
    assert settings.bones == {"arms"}
    assert settings.method == "angles"
    assert settings.base == ""
    assert settings.clip == ""
    assert settings.export_folder == ""
    assert len(settings.source_clips) == 0 and len(settings.base_clips) == 0
    assert len(settings.messages) == 0


def test_bone_sets_are_the_cores(addon) -> None:
    settings = addon.properties.get_settings(bpy.context)
    offered = [item.identifier for item in settings.bl_rna.properties["bones"].enum_items]
    assert tuple(offered) == addon.core.godot_tools.BONE_SETS
    settings.bones = {"arms", "legs", "feet"}
    assert settings.bones == {"arms", "legs", "feet"}


def test_methods_are_the_cores(addon) -> None:
    settings = addon.properties.get_settings(bpy.context)
    offered = [item.identifier for item in settings.bl_rna.properties["method"].enum_items]
    assert tuple(offered) == addon.core.godot_tools.METHODS
    with pytest.raises(TypeError):
        settings.method = "copy"


def test_actions_carry_an_export_choice(addon) -> None:
    action = bpy.data.actions.new("jab")
    assert getattr(action, addon.properties.ACTION_EXPORT_ATTR) is False
    setattr(action, addon.properties.ACTION_EXPORT_ATTR, True)
    assert getattr(action, addon.properties.ACTION_EXPORT_ATTR) is True


def test_messages_are_kept(addon) -> None:
    settings = addon.properties.get_settings(bpy.context)
    addon.properties.set_messages(settings, [("ERROR", "no arms"), ("WARNING", "a stray mesh")])
    assert [(m.level, m.text) for m in settings.messages] == [
        ("ERROR", "no arms"),
        ("WARNING", "a stray mesh"),
    ]
    addon.properties.set_messages(settings, [])
    assert len(settings.messages) == 0
