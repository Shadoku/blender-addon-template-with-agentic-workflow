# SPDX-License-Identifier: GPL-3.0-or-later
"""The sidebar panel. ``draw`` only reads state and emits layout calls.

Blender never calls ``draw`` in background mode, so keep these methods thin and
free of logic; tests/blender/test_ui.py calls them with a recording layout to
at least prove they run without raising.
"""

import bpy
from bpy.types import Panel

from . import operators
from .properties import ACTION_EXPORT_ATTR, get_settings

MESSAGE_ICONS = {"ERROR": "ERROR", "WARNING": "INFO", "INFO": "CHECKMARK"}


class GRAPPLER_ANIMATIONS_PT_sidebar(Panel):
    bl_idname = "GRAPPLER_ANIMATIONS_PT_sidebar"
    bl_label = "Grappler Animations"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Grappler"

    def draw(self, context: bpy.types.Context) -> None:
        settings = get_settings(context)
        layout = self.layout

        box = layout.box()
        box.label(text="Scene", icon="SCENE_DATA")
        box.prop(settings, "model")
        box.operator(operators.GRAPPLER_ANIMATIONS_OT_set_up_scene.bl_idname, icon="OUTLINER_OB_CAMERA")
        box.operator(operators.GRAPPLER_ANIMATIONS_OT_add_view_helpers.bl_idname, icon="MESH_PLANE")
        box.prop_search(settings, "armature", bpy.data, "objects")

        box = layout.box()
        box.label(text="Bring in a clip", icon="IMPORT")
        row = box.row(align=True)
        row.prop(settings, "source")
        row.operator(operators.GRAPPLER_ANIMATIONS_OT_read_clips.bl_idname, text="", icon="FILE_REFRESH")
        box.prop_search(settings, "clip", settings, "source_clips")
        box.prop(settings, "bones")
        box.prop_search(settings, "base", settings, "base_clips")
        box.prop(settings, "method")
        box.prop(settings, "clip_name")
        box.operator(operators.GRAPPLER_ANIMATIONS_OT_bring_in_clip.bl_idname, icon="ACTION")

        box = layout.box()
        box.label(text="Export", icon="EXPORT")
        armature = bpy.data.objects.get(settings.armature)
        if armature is not None and armature.type == "ARMATURE":
            column = box.column(align=True)
            for action in operators.armature_actions(armature):
                column.prop(action, ACTION_EXPORT_ATTR, text=action.name)
        else:
            box.label(text="Set up the scene to list its actions")
        box.prop(settings, "export_folder")
        box.prop(settings, "export_file")
        box.operator(operators.GRAPPLER_ANIMATIONS_OT_export_clips.bl_idname, icon="EXPORT")

        box = layout.box()
        box.label(text="The game's check", icon="VIEWZOOM")
        box.operator(operators.GRAPPLER_ANIMATIONS_OT_check.bl_idname, icon="CHECKMARK")
        column = box.column(align=True)
        for message in settings.messages:
            column.label(text=message.text, icon=MESSAGE_ICONS[message.level])


CLASSES: tuple[type, ...] = (GRAPPLER_ANIMATIONS_PT_sidebar,)
