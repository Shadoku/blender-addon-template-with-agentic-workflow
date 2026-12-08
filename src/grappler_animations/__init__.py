# SPDX-License-Identifier: GPL-3.0-or-later
"""Grappler Animations: prepares the player's animation clips for the Grappler game.

The game's code does every conversion; this add-on runs the game's tools
(tools/check_animations.gd and tools/make_clip.gd) as Godot subprocesses and
reads their JSON. Building their command lines, reading their reports and turning
the game's view into a camera live in ``core/`` (no bpy, unit-tested); the
Blender-facing code is the thin ``operators``, ``properties``, ``ui`` and
``preferences`` modules.

Registration order matters: PropertyGroups before the PointerProperty that uses
them, operators before the panels that reference them. ``unregister`` runs the
exact reverse so a disable -> enable round trip leaves nothing behind
(tests/blender/test_register.py checks that).
"""

import bpy

from . import lifecycle, operators, preferences, properties, ui

# Every Blender class the add-on registers, in dependency order.
CLASSES: tuple[type, ...] = (
    *preferences.CLASSES,
    *properties.CLASSES,
    *operators.CLASSES,
    *ui.CLASSES,
)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    properties.register_properties()


def unregister() -> None:
    lifecycle.cleanup()
    properties.unregister_properties()
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
