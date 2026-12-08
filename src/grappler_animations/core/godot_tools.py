# SPDX-License-Identifier: GPL-3.0-or-later
"""The game's two tools, run as Godot subprocesses, and what they print.

The game's code does every conversion (the plan's rule: Blender is only for
looking and tweaking), so the add-on never reads or writes a key itself. It builds
the command lines here, runs them, and reads the one JSON object each tool prints
as the last line of its output (the engine prints a banner first):

    <godot> --headless --path <project> -s tools/check_animations.gd -- [--model <path>]
        [--file <path>]... --json
    <godot> --headless --path <project> -s tools/make_clip.gd -- --source <file> --list --json
    <godot> --headless --path <project> -s tools/make_clip.gd -- --source <file> --clip <name>
        --bones <set>[,<set>] [--base <clip>] [--model <path>] [--method angles|reach]
        [--name <clip>] --out <file.glb> --json

A tool's error is ``{"ok": false, "error": ...}`` with exit code 1; check_animations
also exits 1 with a whole report when the model has problems.
"""

import json
import os
import subprocess
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

CHECK_SCRIPT = "tools/check_animations.gd"
CLIP_SCRIPT = "tools/make_clip.gd"
# PlayerAnimations.BONE_SETS' names, in the plan's order. The game owns what each holds.
BONE_SETS: tuple[str, ...] = ("arms", "arm_l", "arm_r", "hands", "legs", "leg_l", "leg_r", "feet")
METHODS: tuple[str, ...] = ("angles", "reach")
# A run takes one to two seconds here; a cold import of the project can take longer.
DEFAULT_TIMEOUT = 180.0
MODEL_PATH = ("game", "base", "models", "player", "player.glb")
ANIMATIONS_PATH = ("game", "base", "models", "player", "animations")
GAME_RIG = "game"


class ToolError(Exception):
    """A tool could not be run, or it refused: the message is for the user."""


# --------------------------------------------------------------------------- commands
def check_command(godot: str, project: str, model: str = "", files: Iterable[str] = ()) -> list[str]:
    """check_animations on the model and the game's animations folder, each of ``files``
    layered after the folder's in order, as if it were a later file there."""
    command = _script(godot, project, CHECK_SCRIPT)
    if model:
        command += ["--model", model]
    for path in files:
        command += ["--file", path]
    return [*command, "--json"]


def list_command(godot: str, project: str, source: str) -> list[str]:
    return [*_script(godot, project, CLIP_SCRIPT), "--source", source, "--list", "--json"]


def make_clip_command(
    godot: str,
    project: str,
    *,
    source: str,
    clip: str,
    bones: Iterable[str],
    out: str,
    base: str = "",
    model: str = "",
    method: str = "",
    name: str = "",
) -> list[str]:
    if not clip:
        raise ToolError("choose a clip from the source file")
    if not out.lower().endswith(".glb"):
        raise ToolError(f"the clip tool writes a .glb file, not {out}")
    command = [*_script(godot, project, CLIP_SCRIPT), "--source", source, "--clip", clip]
    command += ["--bones", bones_argument(bones)]
    for option, value in (("--base", base), ("--model", model), ("--method", method), ("--name", name)):
        if value:
            command += [option, value]
    return [*command, "--out", out, "--json"]


def bones_argument(sets: Iterable[str]) -> str:
    """The chosen bone sets as the tool takes them, in the table's order; any other name
    (a bone's game name, which the tool takes as a set of one) after them, sorted."""
    chosen = set(sets)
    if not chosen:
        raise ToolError("choose at least one bone set")
    others = sorted(chosen - set(BONE_SETS))
    return ",".join([name for name in BONE_SETS if name in chosen] + others)


def _script(godot: str, project: str, script: str) -> list[str]:
    return [godot, "--headless", "--path", project, "-s", script, "--"]


# --------------------------------------------------------------------------- running
def run_tool(
    command: list[str],
    project: str,
    timeout: float = DEFAULT_TIMEOUT,
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> dict:
    """Run a tool and return its report. Godot waits on a terminal's stdin when run by
    hand, so stdin is always closed, and every run has a timeout."""
    try:
        done = run(
            command,
            cwd=project,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as error:
        raise ToolError(f"{_script_name(command)} did not finish in {timeout:g} s") from error
    except OSError as error:
        raise ToolError(f"cannot run Godot at {command[0]}: {error.strerror or error}") from error
    return parse_report(done.stdout or "", done.stderr or "", done.returncode)


def parse_report(stdout: str, stderr: str = "", returncode: int = 0) -> dict:
    """The JSON object on the last non-empty line of stdout. A report with ``error``
    raises it; a report that is not ok without one (a model with problems) is returned."""
    lines = [line for line in stdout.splitlines() if line.strip()]
    report = None
    if lines:
        try:
            report = json.loads(lines[-1])
        except json.JSONDecodeError:
            report = None
    if not isinstance(report, dict):
        detail = _last_lines(stderr) or _last_lines(stdout) or f"exit code {returncode}"
        raise ToolError(f"the tool printed no JSON report: {detail}")
    if report.get("ok") is False and "error" in report:
        raise ToolError(str(report["error"]))
    return report


def _script_name(command: list[str]) -> str:
    return command[command.index("-s") + 1] if "-s" in command[:-1] else command[0]


def _last_lines(text: str, count: int = 5) -> str:
    return " | ".join(line.strip() for line in text.strip().splitlines()[-count:] if line.strip())


# --------------------------------------------------------------------------- paths
def resolve_project(override: str, preference: str) -> str:
    """The game's project folder: the operator's, else the add-on preference's."""
    folder = (override or preference).strip()
    if not folder:
        raise ToolError("set the game's project folder in the add-on's preferences")
    folder = os.path.expanduser(folder)
    if not os.path.isfile(os.path.join(folder, "project.godot")):
        raise ToolError(f"{folder} is not a Godot project (it has no project.godot)")
    return os.path.normpath(folder)


def resolve_godot(
    override: str,
    preference: str,
    environ: Mapping[str, str],
    which: Callable[[str], str | None],
) -> str:
    """The Godot binary: the operator's, the preference's, $GODOT, then ``godot`` on PATH."""
    for candidate in (override, preference, environ.get("GODOT", "")):
        candidate = os.path.expanduser(candidate.strip())
        if candidate:
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
            raise ToolError(f"no Godot binary at {candidate}")
    found = which("godot")
    if found:
        return found
    raise ToolError("set the Godot binary in the add-on's preferences")


def default_model(project: str) -> str:
    return os.path.join(project, *MODEL_PATH)


def animations_folder(project: str) -> str:
    return os.path.join(project, *ANIMATIONS_PATH)


def export_path(folder: str, file_name: str) -> str:
    """Where an export goes: a plain file name in the folder, .glb added when missing."""
    name = file_name.strip()
    if not name or name in (".", "..") or "/" in name or "\\" in name:
        raise ToolError("give the export a file name (a name only, no folder)")
    stem, extension = os.path.splitext(name)
    if extension.lower() not in ("", ".glb"):
        raise ToolError(f"the export is a .glb file, not {extension}")
    if not extension:
        name += ".glb"
    if not stem:
        raise ToolError("give the export a file name (a name only, no folder)")
    return os.path.join(folder, name)


def same_folder(a: str, b: str) -> bool:
    return Path(a).resolve() == Path(b).resolve()


# --------------------------------------------------------------------------- reports
def check_messages(report: dict) -> list[tuple[str, str]]:
    """check_animations' problems (no arms would be drawn) and warnings, as (level, text)."""
    return [("ERROR", str(p)) for p in report.get("problems", [])] + [
        ("WARNING", str(w)) for w in report.get("warnings", [])
    ]


def base_clip_names(report: dict) -> list[str]:
    """The clips the game plays (the model's own and the animations folder's, layered)."""
    return sorted(report.get("clips", {}), key=str.lower)


def source_clip_names(report: dict) -> list[str]:
    """The clips make_clip's ``--list`` found in a source file, in its order."""
    return [str(clip["name"]) for clip in report.get("clips", [])]


def export_file(report: dict, export: str) -> str:
    """How check_animations names the export among its ``files``: the path itself when the
    export was handed to it with ``--file``, else the file whose path (a game path, as the
    animations folder's files are named) ends the export's; empty when it lists neither."""
    exact = os.path.normpath(export)
    files = [str(entry.get("file", "")) for entry in report.get("files", []) if entry.get("file")]
    for path in files:
        if os.path.normpath(path) == exact:
            return path
    for path in reversed(files):
        if not os.path.isabs(path) and exact.endswith(os.sep + os.path.normpath(path)):
            return path
    return ""


def export_problems(report: dict, export: str, expected: Iterable[str]) -> list[str]:
    """What is wrong with an export, by check_animations' entry for it: the game must read
    it (no warning) as its own rig, holding every clip exported."""
    name = export_file(report, export)
    entries = [entry for entry in report.get("files", []) if entry.get("file") == name]
    if not name or not entries:
        return [f"the game's check does not list {Path(export).name} among its files"]
    entry = entries[-1]
    problems = []
    if entry.get("warning"):
        problems.append(str(entry["warning"]))
    if entry.get("rig") != GAME_RIG:
        problems.append(f"the export reads as the rig {entry.get('rig')!r}, not the game's")
    found = {str(clip) for clip in entry.get("clips", [])}
    missing = [clip for clip in expected if clip not in found]
    if missing:
        problems.append(f"the export does not hold the clips {', '.join(missing)}")
    return problems


def clips_shadowed(report: dict, export: str, names: Iterable[str]) -> dict[str, str]:
    """The exported clips the game plays from another file (a later file's clip of the
    same name replaces an earlier one), by check_animations' ``clips``: name -> file."""
    name = export_file(report, export)
    played = report.get("clips", {})
    return {clip: str(played.get(clip, "")) for clip in names if not name or played.get(clip) != name}


def clips_replaced(report: dict, export: str, names: Iterable[str]) -> dict[str, str]:
    """The game's clips the export replaces: each exported clip that a file before the
    export in check_animations' ``files`` (the model or the animations folder) holds,
    name -> the last such file, the one it was played from."""
    name = export_file(report, export)
    earlier: dict[str, str] = {}
    for entry in report.get("files", []):
        if entry.get("file") == name:
            break
        for clip in entry.get("clips", []):
            earlier[str(clip)] = str(entry.get("file", ""))
    return {clip: earlier[clip] for clip in names if clip in earlier}
