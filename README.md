# Grappler Animations

A Blender 5.3 extension that prepares the player's animation clips for the
Grappler game, a Godot project kept in its own repository. It is the Blender part
of the game's animation workflow (the game's `docs/animation-workflow-plan.md`):
Blender is only for looking and tweaking, and the game's own code does every
conversion. The extension runs the game's tools, `tools/check_animations.gd` and
`tools/make_clip.gd`, as Godot subprocesses and reads their JSON; it never
converts a key itself.

## Install

1. Build the zip: `python3 tools/check.py --only package --keep-dist` (writes
   `dist/grappler_animations-<version>.zip`), or take it from a release.
2. In Blender 5.3: Edit > Preferences > Get Extensions > the menu at the top
   right > Install from Disk, and pick the zip.
3. In the extension's preferences set **Game project** (the game's checkout, the
   folder holding `project.godot`) and **Godot** (the Godot binary the game uses;
   empty means `$GODOT`, then `godot` on PATH).

## Use

The panel is in the 3D view's sidebar (N), tab **Grappler**.

1. **Set Up Scene** imports the player's model (the project's
   `game/base/models/player/player.glb` unless **Model** names another), sets the
   scene to 30 frames a second, and places a camera, "Grappler Eye", where the
   game's eye is, looking as the game does, at the arms' vertical field of view.
   The numbers come from the game's check, by the model's `camera_plane` quad or,
   without one, the game's eye rule.
   **Add Quad and Hand Bounds**, under it, adds the three meshes the game reads from
   a player model by name (the game's `docs/player-model.md`, "The quad" and "The
   bounds"): `camera_plane`, the screen's rectangle with its front toward the eye,
   and `hand_bounds_l` and `hand_bounds_r`, closed meshes drawn as wire marking
   where each hand on a rope may go. They are the placeholder model's shapes, and
   stand before the Grappler Eye camera as the placeholder's stand before its eye,
   so a model exported with them puts the game's eye where the camera is (move the
   camera first to frame the view elsewhere). Without the camera they stand where
   they are in the placeholder. Each is an unparented object with its vertices in
   place, in the armature's collection; a name already in the file is skipped, so
   on the placeholder itself, whose own helpers come in with Set Up Scene, delete
   those first.
2. **Bring in a clip**: pick a **Source** file (any `.glb`, `.fbx` or `.clips` the
   game reads, in any rig it knows) and press the refresh button to list its
   clips; choose the **Clip**, the **Bones** that take its motion (arms, arm_l,
   arm_r, hands, legs, leg_l, leg_r, feet), the **Base** clip whose first key holds
   every other bone (empty: the reference pose), the **Method** and, if wanted, a
   **New name**. **Bring In Clip** makes the clip with the game's clip tool and
   gives the model's armature the action, with the scene's frame range set to it.
   A clip brought in again keeps the older action under another name.
3. Tweak the action in Blender.
4. **Export**: tick the actions to write (none ticked: the active one), give a
   **File name**, and press **Export Clips**. The GLB goes to the project's
   `game/base/models/player/animations/` unless **Folder** names another. The
   game's Check runs on it at once wherever it was saved (saved elsewhere, it is
   layered after the animations folder's files, as if it were a later file there),
   and the panel lists the Check's problems and warnings, refuses an export the
   game reads wrong (a warning about the file, another rig, a clip missing), and
   warns about each exported clip a later file replaces and, for an export saved
   elsewhere, each of the game's clips it would replace and the file it is from.
5. **Check** loads the model and its animations folder as the game does and lists
   its problems and warnings.

Every button is an operator (`bpy.ops.grappler_animations.set_up_scene`,
`add_view_helpers`, `read_clips`, `bring_in_clip`, `export_clips`, `check`), and each
that runs the game's tools takes the project folder and Godot binary as properties
(`project`, `godot`), so it runs from a script.

Only CC0 clips or the project's own may be committed to the game; a clip tweaked
from another source is still that source's data (the game's
`docs/animation-files.md`). The extension refuses nothing on that account.

## Develop

`python3 tools/check.py` lints the code, runs the unit tests, runs the Blender
tests inside a headless Blender 5.3 with the extension loaded as a real
extension, then builds the zip and installs it into a throw-away profile. It ends
with `CHECK: PASS` or `CHECK: FAIL`. The tests that run the game's tools need the
game's checkout and Godot, and skip without them:

```bash
bash tools/install_blender.sh      # downloads Blender 5.3.0 into ~/.cache/blender
python3 tools/check.py             # the game's round trip skipped
GRAPPLER_PROJECT=~/grappler GODOT=~/.cache/godot/4.7.2-stable/godot python3 tools/check.py
```

`CLAUDE.md` has the development loop; `docs/testing.md` what headless Blender can
and cannot verify; `docs/pitfalls.md` the common ways add-on code goes wrong.

## Credits and license

Built from the Blender add-on template with an agentic workflow, which started
from Aaron Powell's (lunadigital) Blender add-on boilerplate. Licensed under
GPL-3.0-or-later, as required for add-ons that import `bpy` and are distributed;
see `LICENSE`.
