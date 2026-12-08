# SPDX-License-Identifier: GPL-3.0-or-later
"""The panel's settings, as a PropertyGroup on the scene, and the export choice on actions.

Define properties with annotations (``name: Type()``), never ``=``. Read values as
attributes; dict access to bpy.props values stopped working in Blender 5.0. Each
operator takes the same values as its own properties, which win when set, so the
operators run from a script without touching these.
"""

import bpy
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, PointerProperty, StringProperty
from bpy.types import PropertyGroup

from .core import godot_tools

# Attribute names on bpy.types.Scene and bpy.types.Action. Prefixed with the add-on id so they are unique.
SCENE_ATTR = "grappler_animations"
ACTION_EXPORT_ATTR = "grappler_animations_export"

BONE_SET_ITEMS = tuple(
    (name, name, f"The bone set {name}: its root bones and their children") for name in godot_tools.BONE_SETS
)
METHOD_ITEMS = (
    ("angles", "Angles", "Copy each bone's turn from the source"),
    (
        "reach",
        "Reach",
        "Keep the hand's or foot's place, scaled to the model's limb (the game may not build it yet)",
    ),
)
assert tuple(item[0] for item in METHOD_ITEMS) == godot_tools.METHODS
LEVEL_ITEMS = (
    ("ERROR", "Problem", "The game would draw no arms"),
    ("WARNING", "Warning", "The game's loader warns"),
    ("INFO", "Note", "For information"),
)


class GRAPPLER_ANIMATIONS_Name(PropertyGroup):
    """One name in a list the game's tools gave (a clip)."""

    name: StringProperty(name="Name")


class GRAPPLER_ANIMATIONS_Message(PropertyGroup):
    """One line of what the game's check reported."""

    level: EnumProperty(name="Level", items=LEVEL_ITEMS, default="WARNING")
    text: StringProperty(name="Text")


class GRAPPLER_ANIMATIONS_Settings(PropertyGroup):
    model: StringProperty(
        name="Model",
        description="The player's model (empty: the project's game/base/models/player/player.glb)",
        subtype="FILE_PATH",
    )
    armature: StringProperty(
        name="Armature",
        description="The model's armature, which brought-in clips go onto and exports are written from",
    )
    source: StringProperty(
        name="Source",
        description="A file of clips the game reads (.glb, .fbx or .clips), in any rig the game knows",
        subtype="FILE_PATH",
    )
    source_clips: CollectionProperty(type=GRAPPLER_ANIMATIONS_Name)
    clip: StringProperty(name="Clip", description="The source's clip to bring in")
    bones: EnumProperty(
        name="Bones",
        description="The bone sets that take the source's motion; every other bone holds the base clip",
        items=BONE_SET_ITEMS,
        options={"ENUM_FLAG"},
        default={"arms"},
    )
    base_clips: CollectionProperty(type=GRAPPLER_ANIMATIONS_Name)
    base: StringProperty(
        name="Base",
        description="A clip of the game's whose first key holds the bones outside the sets (empty: the reference pose)",
    )
    method: EnumProperty(name="Method", items=METHOD_ITEMS, default="angles")
    clip_name: StringProperty(name="New name", description="The clip's name (empty: the source clip's)")
    export_folder: StringProperty(
        name="Folder",
        description="Where exports go (empty: the project's game/base/models/player/animations)",
        subtype="DIR_PATH",
    )
    export_file: StringProperty(name="File name", description="The export's file name; .glb is added")
    messages: CollectionProperty(type=GRAPPLER_ANIMATIONS_Message)


CLASSES: tuple[type, ...] = (
    GRAPPLER_ANIMATIONS_Name,
    GRAPPLER_ANIMATIONS_Message,
    GRAPPLER_ANIMATIONS_Settings,
)


def get_settings(context: bpy.types.Context) -> GRAPPLER_ANIMATIONS_Settings:
    return getattr(context.scene, SCENE_ATTR)


def set_names(collection, names: list[str]) -> None:
    collection.clear()
    for name in names:
        collection.add().name = name


def set_messages(settings: GRAPPLER_ANIMATIONS_Settings, messages: list[tuple[str, str]]) -> None:
    settings.messages.clear()
    for level, text in messages:
        item = settings.messages.add()
        item.level = level
        item.text = text


def register_properties() -> None:
    setattr(bpy.types.Scene, SCENE_ATTR, PointerProperty(type=GRAPPLER_ANIMATIONS_Settings))
    setattr(
        bpy.types.Action,
        ACTION_EXPORT_ATTR,
        BoolProperty(name="Export", description="Write this action in the next export", default=False),
    )


def unregister_properties() -> None:
    for owner, attr in ((bpy.types.Action, ACTION_EXPORT_ATTR), (bpy.types.Scene, SCENE_ATTR)):
        if hasattr(owner, attr):
            delattr(owner, attr)
