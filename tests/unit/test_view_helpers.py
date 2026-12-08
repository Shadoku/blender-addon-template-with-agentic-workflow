"""The quad and hand bounds the add-on can add, held relative to the game's eye (core/view_helpers.py),
and the tool that extracts them from the game's placeholder model (tools/extract_view_helpers.py)."""

import importlib.util
import math
import os
import sys
from pathlib import Path

import pytest
from helpers import ROOT, load_core_module

helpers_module = load_core_module("view_helpers")

PROJECT = os.path.expanduser(os.environ.get("GRAPPLER_PROJECT", ""))
PLACEHOLDER = Path(PROJECT, "game", "base", "models", "player", "player.glb") if PROJECT else None
HAS_PLACEHOLDER = PLACEHOLDER is not None and PLACEHOLDER.is_file()

# check_animations' view for the placeholder model (its camera_plane quad), 2026-12-08.
PLACEHOLDER_QUAD = {
    "middle": (0.0, 1.41670703887939, 0.188159108161926),
    "height": 0.400635480880737,
    "width": 0.690218687057495,
    "toward_eye": (0.0, 0.0, -1.0),
    "up": (0.0, 1.0, 0.0),
    "right": (-1.0, 0.0, 0.0),
}
PLACEHOLDER_EYE = (0.0, 1.41670703887939, -0.126276761293411)
# The placeholder's hand_bounds_l node is scaled 0.92 across: its box from the GLB, rounded.
LEFT_BOUND_X = (0.059, 0.322)
# The stored numbers are rounded to 6 decimals.
TOLERANCE = 1e-5


def load_tool():
    path = ROOT / "tools" / "extract_view_helpers.py"
    spec = importlib.util.spec_from_file_location("extract_view_helpers", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def flat(vertices) -> list[float]:
    """Vertices as one list of numbers (pytest.approx does not compare nested sequences)."""
    return [value for vertex in vertices for value in vertex]


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b, strict=True))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def dot(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


def length(a):
    return math.sqrt(dot(a, a))


def facing(shape) -> tuple[float, float, float]:
    """The sum of the triangles' front normals by their winding (counter-clockwise, as glTF and Blender)."""
    total = (0.0, 0.0, 0.0)
    for a, b, c in shape.triangles:
        va, vb, vc = shape.vertices[a], shape.vertices[b], shape.vertices[c]
        total = tuple(t + n for t, n in zip(total, cross(sub(vb, va), sub(vc, va)), strict=True))
    return total


def middle(shape):
    count = len(shape.vertices)
    return tuple(sum(v[k] for v in shape.vertices) / count for k in range(3))


def directed_edges(shape) -> list[tuple[int, int]]:
    return [edge for a, b, c in shape.triangles for edge in ((a, b), (b, c), (c, a))]


def assert_closed(shape) -> None:
    """Every edge used by exactly two triangles, once each way (closed and consistently wound)."""
    edges = directed_edges(shape)
    assert len(edges) == len(set(edges)), "an edge is used twice the same way"
    for a, b in edges:
        assert (b, a) in edges, f"edge {a}-{b} is open"


def signed_volume(shape) -> float:
    return (
        sum(
            dot(shape.vertices[a], cross(shape.vertices[b], shape.vertices[c])) for a, b, c in shape.triangles
        )
        / 6.0
    )


def test_the_quad_is_a_flat_rectangle_of_the_placeholders_size() -> None:
    quad = helpers_module.quad()
    assert len(quad.vertices) == 4 and len(quad.triangles) == 2
    found = helpers_module.quad_of(quad.vertices, facing(quad))
    assert found["width"] == pytest.approx(PLACEHOLDER_QUAD["width"], abs=TOLERANCE)
    assert found["height"] == pytest.approx(PLACEHOLDER_QUAD["height"], abs=TOLERANCE)
    # Flat: every corner on the plane of the first three.
    a, b, c, d = quad.vertices
    normal = cross(sub(b, a), sub(c, a))
    assert dot(normal, sub(d, a)) == pytest.approx(0.0, abs=1e-9)
    # A rectangle: its diagonals cross at their middles and are as long as each other.
    corners = sorted(quad.vertices, key=lambda v: (v[0], v[1]))
    assert length(sub(corners[0], corners[3])) == pytest.approx(length(sub(corners[1], corners[2])), abs=1e-6)


def test_the_frame_is_the_eyes_the_quad_ahead_down_minus_z_with_its_up_along_y() -> None:
    quad = helpers_module.quad()
    found = helpers_module.quad_of(quad.vertices, facing(quad))
    distance = PLACEHOLDER_QUAD["height"] / 2 / math.tan(math.radians(65.0) / 2)
    assert found["middle"] == pytest.approx((0.0, 0.0, -distance), abs=TOLERANCE)
    assert found["toward_eye"] == pytest.approx((0.0, 0.0, 1.0), abs=1e-6)
    assert found["up"] == pytest.approx((0.0, 1.0, 0.0), abs=1e-6)
    assert found["right"] == pytest.approx((1.0, 0.0, 0.0), abs=1e-6)


def test_the_quads_front_faces_the_eye() -> None:
    quad = helpers_module.quad()
    front = facing(quad)
    # From the quad toward the eye (the frame's origin).
    toward_eye = sub((0.0, 0.0, 0.0), middle(quad))
    assert dot(front, toward_eye) > 0.0


def test_the_eye_worked_back_from_the_stored_quad_is_the_frames_origin() -> None:
    quad = helpers_module.quad()
    found = helpers_module.quad_of(quad.vertices, facing(quad))
    assert helpers_module.eye_of(found) == pytest.approx((0.0, 0.0, 0.0), abs=TOLERANCE)


def test_each_bound_is_closed_and_faces_outward() -> None:
    for shape in (helpers_module.left_bound(), helpers_module.right_bound()):
        assert_closed(shape)
        assert signed_volume(shape) > 0.0, "the triangles face outward"


def test_the_right_bound_is_the_lefts_mirror_across_the_side_axis() -> None:
    left = helpers_module.left_bound()
    right = helpers_module.right_bound()
    assert flat((-x, y, z) for x, y, z in left.vertices) == pytest.approx(flat(right.vertices))
    assert len(right.triangles) == len(left.triangles)
    assert signed_volume(right) == pytest.approx(signed_volume(left))
    # The left bound is on the eye's left (the frame's -X), the right on its right.
    assert middle(left)[0] < 0.0 < middle(right)[0]


def test_helpers_are_named_as_the_game_reads_them() -> None:
    assert list(helpers_module.helpers()) == ["camera_plane", "hand_bounds_l", "hand_bounds_r"]


def test_with_the_placeholders_eye_the_helpers_stand_as_in_the_placeholder() -> None:
    eye, right, up, back = helpers_module.placeholder_frame()
    assert eye == pytest.approx(PLACEHOLDER_EYE, abs=TOLERANCE)
    assert right == pytest.approx(PLACEHOLDER_QUAD["right"], abs=1e-6)
    assert up == pytest.approx(PLACEHOLDER_QUAD["up"], abs=1e-6)
    assert back == pytest.approx(PLACEHOLDER_QUAD["toward_eye"], abs=1e-6)
    placed = helpers_module.placeholder_model_space()
    quad = placed["camera_plane"]
    found = helpers_module.quad_of(quad.vertices, facing(quad))
    for key in ("middle", "toward_eye", "up", "right"):
        assert found[key] == pytest.approx(PLACEHOLDER_QUAD[key], abs=TOLERANCE), key
    assert helpers_module.eye_of(found) == pytest.approx(PLACEHOLDER_EYE, abs=TOLERANCE)
    left = placed["hand_bounds_l"]
    xs = [v[0] for v in left.vertices]
    assert (min(xs), max(xs)) == pytest.approx(LEFT_BOUND_X, abs=1e-3)
    # The game mirrors the left bound across the model's X for a missing right one.
    right_bound = placed["hand_bounds_r"]
    assert flat((-x, y, z) for x, y, z in left.vertices) == pytest.approx(
        flat(right_bound.vertices), abs=1e-9
    )


@pytest.mark.skipif(not HAS_PLACEHOLDER, reason="needs the game's checkout: set GRAPPLER_PROJECT")
def test_in_model_space_the_helpers_are_the_placeholders_own() -> None:
    tool = load_tool()
    meshes = tool.read_meshes(PLACEHOLDER)
    placed = helpers_module.placeholder_model_space()
    for name in ("camera_plane", "hand_bounds_l"):
        truth = meshes[name]
        assert len(placed[name].vertices) == len(truth.vertices), name
        assert flat(placed[name].vertices) == pytest.approx(flat(truth.vertices), abs=TOLERANCE), name
        assert list(placed[name].triangles) == list(truth.triangles), name


@pytest.mark.skipif(not HAS_PLACEHOLDER, reason="needs the game's checkout: set GRAPPLER_PROJECT")
def test_the_tool_writes_the_stored_numbers_again(tmp_path: Path) -> None:
    tool = load_tool()
    module = ROOT / "src" / "grappler_animations" / "core" / "view_helpers.py"
    out = tmp_path / "view_helpers.py"
    out.write_text(module.read_text())
    tool.main([str(PLACEHOLDER), "--out", str(out)])
    assert out.read_text() == module.read_text(), "the stored numbers are not the tool's: run it again"


def test_a_matrix_places_a_shape_and_keeps_its_front() -> None:
    quad = helpers_module.quad()
    # Turned a quarter about Z and moved: a proper turn keeps the winding.
    turned = ((0.0, -1.0, 0.0, 1.0), (1.0, 0.0, 0.0, 2.0), (0.0, 0.0, 1.0, 3.0), (0.0, 0.0, 0.0, 1.0))
    placed = helpers_module.transformed(quad, turned)
    assert placed.vertices[0] == pytest.approx(
        (1.0 - quad.vertices[0][1], 2.0 + quad.vertices[0][0], 3.0 + quad.vertices[0][2])
    )
    assert dot(facing(placed), sub((1.0, 2.0, 3.0), middle(placed))) > 0.0
    # A mirroring matrix turns the triangles round so the front still faces the eye.
    mirrored = ((-1.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0), (0.0, 0.0, 1.0, 0.0), (0.0, 0.0, 0.0, 1.0))
    placed = helpers_module.transformed(quad, mirrored)
    assert dot(facing(placed), sub((0.0, 0.0, 0.0), middle(placed))) > 0.0


def test_the_axis_turn_to_blender_keeps_the_winding() -> None:
    view_module = load_core_module("view")
    eye, right, up, back = helpers_module.placeholder_frame()
    quad = helpers_module.in_frame(
        helpers_module.quad(),
        view_module.to_blender(eye),
        view_module.to_blender(right),
        view_module.to_blender(up),
        view_module.to_blender(back),
    )
    blender_eye = view_module.to_blender(eye)
    assert dot(facing(quad), sub(blender_eye, middle(quad))) > 0.0
    assert middle(quad) == pytest.approx(view_module.to_blender(PLACEHOLDER_QUAD["middle"]), abs=TOLERANCE)


def triangle_points(shape) -> list:
    """Each triangle as its corners' places, rounded, from its least corner on (the winding kept)."""
    found = []
    for triangle in shape.triangles:
        corners = [tuple(round(v, 4) + 0.0 for v in shape.vertices[i]) for i in triangle]
        first = corners.index(min(corners))
        found.append(tuple(corners[first:] + corners[:first]))
    return sorted(found)


@pytest.mark.skipif(not HAS_PLACEHOLDER, reason="needs the game's checkout: set GRAPPLER_PROJECT")
def test_the_right_bound_is_the_placeholders_own_where_it_has_one() -> None:
    meshes = load_tool().read_meshes(PLACEHOLDER)
    if "hand_bounds_r" not in meshes:
        pytest.skip("the placeholder has no hand_bounds_r")
    placed = helpers_module.placeholder_model_space()["hand_bounds_r"]
    assert triangle_points(placed) == triangle_points(meshes["hand_bounds_r"])
