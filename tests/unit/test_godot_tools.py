"""The game's tools as the add-on runs them: command lines, their JSON, the paths."""

import json
import subprocess
from pathlib import Path

import pytest
from helpers import load_core_module

tools = load_core_module("godot_tools")

GODOT = "/opt/godot/godot"
PROJECT = "/work/grappler"


# --------------------------------------------------------------------------- commands
def test_check_command_without_a_model() -> None:
    assert tools.check_command(GODOT, PROJECT) == [
        GODOT,
        "--headless",
        "--path",
        PROJECT,
        "-s",
        "tools/check_animations.gd",
        "--",
        "--json",
    ]


def test_check_command_with_a_model() -> None:
    command = tools.check_command(GODOT, PROJECT, model="/tmp/other.glb")
    assert command[-3:] == ["--model", "/tmp/other.glb", "--json"]


def test_list_command() -> None:
    assert tools.list_command(GODOT, PROJECT, "/clips/source.glb") == [
        GODOT,
        "--headless",
        "--path",
        PROJECT,
        "-s",
        "tools/make_clip.gd",
        "--",
        "--source",
        "/clips/source.glb",
        "--list",
        "--json",
    ]


def test_make_clip_command_with_every_option() -> None:
    command = tools.make_clip_command(
        GODOT,
        PROJECT,
        source="/clips/source.glb",
        clip="Punch_Jab",
        bones=["legs", "arms"],
        out="/tmp/x/clip.glb",
        base="swing_idle",
        model="/tmp/model.glb",
        method="reach",
        name="jab",
    )
    assert command[:7] == [GODOT, "--headless", "--path", PROJECT, "-s", "tools/make_clip.gd", "--"]
    assert command[7:] == [
        "--source",
        "/clips/source.glb",
        "--clip",
        "Punch_Jab",
        "--bones",
        "arms,legs",
        "--base",
        "swing_idle",
        "--model",
        "/tmp/model.glb",
        "--method",
        "reach",
        "--name",
        "jab",
        "--out",
        "/tmp/x/clip.glb",
        "--json",
    ]


def test_make_clip_command_leaves_out_empty_options() -> None:
    command = tools.make_clip_command(
        GODOT, PROJECT, source="/s.glb", clip="Walk", bones={"arms"}, out="/tmp/o.glb"
    )
    for option in ("--base", "--model", "--method", "--name"):
        assert option not in command
    assert command[-1] == "--json"


def test_make_clip_command_wants_a_glb_out() -> None:
    with pytest.raises(tools.ToolError, match="glb"):
        tools.make_clip_command(GODOT, PROJECT, source="/s.glb", clip="Walk", bones=["arms"], out="/o.fbx")


def test_make_clip_command_wants_a_clip() -> None:
    with pytest.raises(tools.ToolError, match="clip"):
        tools.make_clip_command(GODOT, PROJECT, source="/s.glb", clip="", bones=["arms"], out="/o.glb")


def test_bones_argument_keeps_the_table_order() -> None:
    assert tools.bones_argument(["feet", "arm_l", "arms"]) == "arms,arm_l,feet"


def test_bones_argument_refuses_nothing() -> None:
    with pytest.raises(tools.ToolError, match="bone set"):
        tools.bones_argument([])


def test_bones_argument_passes_bone_names_after_the_sets() -> None:
    # The tool takes a bone's game name as a set of one; it, not the add-on, refuses a wrong name.
    assert tools.bones_argument({"thigh_l", "arms", "hand_r"}) == "arms,hand_r,thigh_l"


def test_bone_sets_are_the_plans() -> None:
    assert tools.BONE_SETS == ("arms", "arm_l", "arm_r", "hands", "legs", "leg_l", "leg_r", "feet")
    assert tools.METHODS == ("angles", "reach")


# --------------------------------------------------------------------------- output
BANNER = "Godot Engine v4.7.2.stable.official - https://godotengine.org\n\n"


def test_parse_report_reads_the_last_line() -> None:
    report = {"ok": True, "rig": "game", "clips": []}
    assert tools.parse_report(BANNER + json.dumps(report) + "\n") == report


def test_parse_report_skips_trailing_blank_lines() -> None:
    assert tools.parse_report(BANNER + '{"ok": true}\n\n  \n') == {"ok": True}


def test_parse_report_raises_the_tools_error() -> None:
    out = BANNER + json.dumps({"ok": False, "error": "no such file x.glb"}) + "\n"
    with pytest.raises(tools.ToolError, match=r"^no such file x\.glb$"):
        tools.parse_report(out, stderr="make_clip: no such file x.glb\n", returncode=1)


def test_parse_report_keeps_a_report_that_is_not_ok_without_an_error() -> None:
    # check_animations exits 1 with a whole report when the model has problems.
    report = {"ok": False, "problems": ["no arms"], "warnings": [], "view": {"arms_fov": 65.0}}
    assert tools.parse_report(json.dumps(report), returncode=1) == report


def test_parse_report_without_json_names_stderr() -> None:
    with pytest.raises(tools.ToolError, match="SCRIPT ERROR: Parse Error"):
        tools.parse_report(BANNER, stderr="SCRIPT ERROR: Parse Error: x\n", returncode=1)


def test_parse_report_refuses_a_line_that_is_not_an_object() -> None:
    with pytest.raises(tools.ToolError, match="no JSON"):
        tools.parse_report("[1, 2]\n")


# --------------------------------------------------------------------------- running
class FakeRun:
    def __init__(self, stdout: str = "", stderr: str = "", returncode: int = 0, raises=None) -> None:
        self.stdout, self.stderr, self.returncode, self.raises = stdout, stderr, returncode, raises
        self.calls: list[tuple[list[str], dict]] = []

    def __call__(self, command, **kwargs):
        self.calls.append((command, kwargs))
        if self.raises is not None:
            raise self.raises
        return subprocess.CompletedProcess(command, self.returncode, self.stdout, self.stderr)


def test_run_tool_redirects_stdin_and_sets_a_timeout() -> None:
    fake = FakeRun(stdout='{"ok": true}\n')
    assert tools.run_tool(["godot"], PROJECT, timeout=7, run=fake) == {"ok": True}
    [(command, kwargs)] = fake.calls
    assert command == ["godot"]
    assert kwargs["stdin"] is subprocess.DEVNULL
    assert kwargs["timeout"] == 7
    assert kwargs["cwd"] == PROJECT
    assert kwargs["capture_output"] is True and kwargs["text"] is True


def test_run_tool_turns_a_timeout_into_a_tool_error() -> None:
    fake = FakeRun(raises=subprocess.TimeoutExpired(["godot"], 7))
    with pytest.raises(tools.ToolError, match="did not finish in 7 s"):
        tools.run_tool(["godot", "-s", "tools/make_clip.gd"], PROJECT, timeout=7, run=fake)


def test_run_tool_turns_a_missing_binary_into_a_tool_error() -> None:
    fake = FakeRun(raises=FileNotFoundError(2, "No such file", "/no/godot"))
    with pytest.raises(tools.ToolError, match="Godot"):
        tools.run_tool(["/no/godot"], PROJECT, run=fake)


# --------------------------------------------------------------------------- paths
def test_resolve_project_prefers_the_override(tmp_path: Path) -> None:
    (tmp_path / "project.godot").write_text("")
    assert tools.resolve_project(str(tmp_path), "/elsewhere") == str(tmp_path)
    assert tools.resolve_project("", str(tmp_path)) == str(tmp_path)


def test_resolve_project_wants_a_godot_project(tmp_path: Path) -> None:
    with pytest.raises(tools.ToolError, match="project folder"):
        tools.resolve_project("", "")
    with pytest.raises(tools.ToolError, match=r"project\.godot"):
        tools.resolve_project(str(tmp_path), "")


def test_resolve_godot_order(tmp_path: Path) -> None:
    binary = tmp_path / "godot"
    binary.write_text("")
    binary.chmod(0o755)
    other = str(binary)
    assert tools.resolve_godot(other, "/pref/godot", {}, lambda _: None) == other
    assert tools.resolve_godot("", other, {}, lambda _: None) == other
    assert tools.resolve_godot("", "", {"GODOT": other}, lambda _: None) == other
    assert tools.resolve_godot("", "", {}, lambda name: other if name == "godot" else None) == other


def test_resolve_godot_refuses_a_missing_binary() -> None:
    with pytest.raises(tools.ToolError, match="Godot"):
        tools.resolve_godot("", "", {}, lambda _: None)
    with pytest.raises(tools.ToolError, match="/no/such/godot"):
        tools.resolve_godot("/no/such/godot", "", {}, lambda _: None)


def test_project_paths() -> None:
    assert tools.default_model(PROJECT) == f"{PROJECT}/game/base/models/player/player.glb"
    assert tools.animations_folder(PROJECT) == f"{PROJECT}/game/base/models/player/animations"


def test_export_path_adds_the_extension() -> None:
    assert tools.export_path("/a/animations", "jabs") == "/a/animations/jabs.glb"
    assert tools.export_path("/a/animations", "jabs.glb") == "/a/animations/jabs.glb"
    assert tools.export_path("/a/animations", "jabs.GLB") == "/a/animations/jabs.GLB"


def test_export_path_refuses_bad_names() -> None:
    for name in ("", "  ", "sub/jabs", "..", "jabs.fbx"):
        with pytest.raises(tools.ToolError):
            tools.export_path("/a", name)


def test_same_folder(tmp_path: Path) -> None:
    (tmp_path / "x").mkdir()
    assert tools.same_folder(str(tmp_path / "x"), str(tmp_path / "x") + "/")
    assert tools.same_folder(str(tmp_path / "x" / ".." / "x"), str(tmp_path / "x"))
    assert not tools.same_folder(str(tmp_path), str(tmp_path / "x"))


# --------------------------------------------------------------------------- reports
CHECK_REPORT = {
    "ok": True,
    "problems": [],
    "warnings": ["models/player/player.glb: a stray mesh"],
    "clips": {"swing_idle": "models/player/animations/base.glb", "Idle_Loop": "a.glb"},
    "files": [{"file": "a.glb", "rig": "", "clips": [], "warning": "a.glb has no skeleton"}],
}


def test_check_messages_lists_problems_then_warnings() -> None:
    report = dict(CHECK_REPORT, problems=["no arm bones"])
    assert tools.check_messages(report) == [
        ("ERROR", "no arm bones"),
        ("WARNING", "models/player/player.glb: a stray mesh"),
    ]


def test_base_clip_names_are_sorted_case_blind() -> None:
    assert tools.base_clip_names(CHECK_REPORT) == ["Idle_Loop", "swing_idle"]


def test_source_clip_names() -> None:
    report = {"ok": True, "rig": "mixamo", "clips": [{"name": "Walk"}, {"name": "Jab"}]}
    assert tools.source_clip_names(report) == ["Walk", "Jab"]


def test_export_problems_none_when_every_clip_reads_back_in_the_games_rig() -> None:
    listing = {"ok": True, "rig": "game", "clips": [{"name": "jab"}, {"name": "cross"}]}
    assert tools.export_problems(listing, ["jab", "cross"]) == []


def test_export_problems_names_a_missing_clip_and_another_rig() -> None:
    listing = {"ok": True, "rig": "mixamo", "clips": [{"name": "jab"}]}
    problems = tools.export_problems(listing, ["jab", "cross"])
    assert any("cross" in p for p in problems)
    assert any("mixamo" in p for p in problems)


def test_clips_shadowed_names_clips_another_file_plays() -> None:
    report = {
        "clips": {"jab": "models/player/animations/zz.glb", "cross": "models/player/animations/mine.glb"}
    }
    assert tools.clips_shadowed(
        report, "/p/game/base/models/player/animations/mine.glb", ["jab", "cross"]
    ) == {"jab": "models/player/animations/zz.glb"}
