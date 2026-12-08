# SPDX-License-Identifier: GPL-3.0-or-later
"""Add-on preferences: where the game is and which Godot runs its tools.

``bl_idname`` must be ``__package__``: the module name is ``bl_ext.<repo>.<id>``
and the repository part differs per installation, so a hard-coded string
raises ``KeyError`` for users. Every operator also takes both as properties
(``project``, ``godot``), which win over these, so scripts and tests need none.
"""

import bpy
from bpy.props import StringProperty
from bpy.types import AddonPreferences


class GRAPPLER_ANIMATIONS_Preferences(AddonPreferences):
    bl_idname = __package__

    project_folder: StringProperty(
        name="Game project",
        description="The game's Godot project folder, the one holding project.godot",
        subtype="DIR_PATH",
    )
    godot_binary: StringProperty(
        name="Godot",
        description="The Godot binary that runs the game's tools (empty: $GODOT, then godot on PATH)",
        subtype="FILE_PATH",
    )

    def draw(self, context: bpy.types.Context) -> None:
        self.layout.prop(self, "project_folder")
        self.layout.prop(self, "godot_binary")


CLASSES: tuple[type, ...] = (GRAPPLER_ANIMATIONS_Preferences,)


def get_prefs(context: bpy.types.Context) -> GRAPPLER_ANIMATIONS_Preferences:
    return context.preferences.addons[__package__].preferences
