"""Blender never calls draw() in background mode. Calling it with a recording layout
at least proves the method runs against real context and references real properties."""

import bpy


def drawn(recording_layout, kind: str) -> list:
    return [call for call in recording_layout.calls if call[0] == kind]


def test_sidebar_panel_draws_without_a_model(addon, recording_layout) -> None:
    fake_panel = type("FakePanel", (), {"layout": recording_layout})()
    addon.ui.GRAPPLER_ANIMATIONS_PT_sidebar.draw(fake_panel, bpy.context)

    operators = {call[1][0] for call in drawn(recording_layout, "operator")}
    assert operators == {
        "grappler_animations.set_up_scene",
        "grappler_animations.add_view_helpers",
        "grappler_animations.check",
        "grappler_animations.read_clips",
        "grappler_animations.bring_in_clip",
        "grappler_animations.export_clips",
    }
    props = {call[1][1] for call in drawn(recording_layout, "prop")}
    assert {"model", "source", "bones", "method", "clip_name", "export_folder", "export_file"} <= props
    searched = {call[1][1] for call in drawn(recording_layout, "prop_search")}
    assert searched == {"armature", "clip", "base"}


def test_sidebar_panel_lists_actions_and_messages(
    addon, recording_layout, make_armature, make_bone_action
) -> None:
    settings = addon.properties.get_settings(bpy.context)
    rig = make_armature()
    make_bone_action(rig, "jab")
    settings.armature = rig.name
    addon.properties.set_messages(settings, [("WARNING", "a stray mesh")])

    fake_panel = type("FakePanel", (), {"layout": recording_layout})()
    addon.ui.GRAPPLER_ANIMATIONS_PT_sidebar.draw(fake_panel, bpy.context)

    export_rows = [
        call for call in drawn(recording_layout, "prop") if call[1][1] == addon.properties.ACTION_EXPORT_ATTR
    ]
    assert [call[2]["text"] for call in export_rows] == ["jab"]
    labels = [call[2].get("text") for call in drawn(recording_layout, "label")]
    assert "a stray mesh" in labels


def test_panel_metadata(addon) -> None:
    panel_cls = addon.ui.GRAPPLER_ANIMATIONS_PT_sidebar
    assert panel_cls.bl_space_type == "VIEW_3D"
    assert panel_cls.bl_region_type == "UI"
    assert panel_cls.bl_idname == panel_cls.__name__


def test_preferences_draw(addon, recording_layout) -> None:
    fake = type("FakePrefs", (), {"layout": recording_layout})()
    addon.preferences.GRAPPLER_ANIMATIONS_Preferences.draw(fake, bpy.context)
    props = {call[1][1] for call in drawn(recording_layout, "prop")}
    assert props == {"project_folder", "godot_binary"}
