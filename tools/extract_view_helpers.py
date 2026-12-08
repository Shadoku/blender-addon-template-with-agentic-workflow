#!/usr/bin/env python3
"""Extract the quad and the left hand's bounds from a player model GLB into core/view_helpers.py.

    python3 tools/extract_view_helpers.py <player.glb> [--out <view_helpers.py>]

Plain Python, no Blender. Reads the GLB's ``camera_plane`` and ``hand_bounds_l`` meshes through
their nodes' transforms (and their parents'), into the model's space (glTF's axes), with
corners nearer than the game's CORNER_MERGE taken as one, works the eye out from the quad as
the game does (core/view_helpers.quad_of() and eye_of()), and writes the block between the
module's GENERATED markers: the eye and its frame in the model's space, and both shapes in
the eye's frame, rounded to ROUND_DECIMALS. The same model gives the same file.
"""

import argparse
import importlib.util
import json
import math
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "src" / "grappler_animations" / "core" / "view_helpers.py"
BEGIN = "# BEGIN GENERATED"
END = "# END GENERATED"
ROUND_DECIMALS = 6
CORNER_MERGE = 1e-4  # the game's PlayerModel.CORNER_MERGE, metres
COMPONENTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
FORMATS = {5121: "B", 5123: "H", 5125: "I", 5126: "f"}


def load_view_helpers():
    spec = importlib.util.spec_from_file_location("view_helpers_for_tool", MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


view_helpers = load_view_helpers()


# --------------------------------------------------------------------------- reading the GLB
def read_glb(path: Path) -> tuple[dict, bytes]:
    data = Path(path).read_bytes()
    magic, _version, _length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF":
        raise ValueError(f"{path} is not a GLB")
    offset, document, binary = 12, None, b""
    while offset < len(data):
        size, kind = struct.unpack_from("<I4s", data, offset)
        chunk = data[offset + 8 : offset + 8 + size]
        if kind == b"JSON":
            document = json.loads(chunk)
        elif kind == b"BIN\x00":
            binary = chunk
        offset += 8 + size
    return document, binary


def accessor_values(document: dict, binary: bytes, index: int) -> list[tuple]:
    accessor = document["accessors"][index]
    view = document["bufferViews"][accessor["bufferView"]]
    form = FORMATS[accessor["componentType"]]
    count = COMPONENTS[accessor["type"]]
    item = struct.calcsize("<" + form * count)
    stride = view.get("byteStride", item)
    start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    return [
        struct.unpack_from("<" + form * count, binary, start + i * stride) for i in range(accessor["count"])
    ]


def node_matrix(node: dict) -> list[list[float]]:
    """A node's local transform as 4 rows."""
    if "matrix" in node:
        m = node["matrix"]  # column-major
        return [[m[col * 4 + row] for col in range(4)] for row in range(4)]
    x, y, z, w = node.get("rotation", (0.0, 0.0, 0.0, 1.0))
    sx, sy, sz = node.get("scale", (1.0, 1.0, 1.0))
    tx, ty, tz = node.get("translation", (0.0, 0.0, 0.0))
    turn = [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]
    return [
        [turn[0][0] * sx, turn[0][1] * sy, turn[0][2] * sz, tx],
        [turn[1][0] * sx, turn[1][1] * sy, turn[1][2] * sz, ty],
        [turn[2][0] * sx, turn[2][1] * sy, turn[2][2] * sz, tz],
        [0.0, 0.0, 0.0, 1.0],
    ]


def multiply(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    return [[sum(a[row][k] * b[k][col] for k in range(4)) for col in range(4)] for row in range(4)]


def read_meshes(path: Path) -> dict:
    """Every mesh node of the GLB's scene by its node's name, as a view_helpers.Shape in the
    model's space: corners within CORNER_MERGE welded (a file repeats a corner per face),
    triangles counter-clockwise from their front (turned round under a mirroring node)."""
    document, binary = read_glb(path)
    scene = document["scenes"][document.get("scene", 0)]
    found = {}
    pending = [
        (index, [[float(row == col) for col in range(4)] for row in range(4)]) for index in scene["nodes"]
    ]
    while pending:
        index, parent = pending.pop(0)
        node = document["nodes"][index]
        matrix = multiply(parent, node_matrix(node))
        pending.extend((child, matrix) for child in node.get("children", []))
        if "mesh" in node:
            found[node.get("name", f"node{index}")] = _mesh_shape(document, binary, node["mesh"], matrix)
    return found


def _mesh_shape(document: dict, binary: bytes, mesh: int, matrix: list[list[float]]):
    vertices: list[tuple[float, float, float]] = []
    triangles: list[tuple[int, int, int]] = []
    for primitive in document["meshes"][mesh]["primitives"]:
        if primitive.get("mode", 4) != 4:
            continue
        positions = accessor_values(document, binary, primitive["attributes"]["POSITION"])
        if "indices" in primitive:
            indices = [value[0] for value in accessor_values(document, binary, primitive["indices"])]
        else:
            indices = list(range(len(positions)))
        ids = [_weld(vertices, position) for position in positions]
        for k in range(0, len(indices) - 2, 3):
            triangles.append((ids[indices[k]], ids[indices[k + 1]], ids[indices[k + 2]]))
    shape = view_helpers.Shape(tuple(vertices), tuple(triangles))
    return view_helpers.transformed(shape, matrix)


def _weld(vertices: list, position: tuple) -> int:
    for index, known in enumerate(vertices):
        if math.dist(known, position) < CORNER_MERGE:
            return index
    vertices.append(tuple(float(v) for v in position))
    return len(vertices) - 1


# --------------------------------------------------------------------------- the eye's frame
def eye_frame(quad_shape) -> tuple:
    """The eye the game works out from the quad and its axes: right, up and back (toward the eye)."""
    quad = view_helpers.quad_of(quad_shape.vertices, view_helpers.facing_of(quad_shape))
    return view_helpers.eye_of(quad), quad["right"], quad["up"], quad["toward_eye"]


def to_frame(shape, eye, right, up, back):
    def local(point):
        offset = [point[k] - eye[k] for k in range(3)]
        return tuple(sum(offset[k] * axis[k] for k in range(3)) for axis in (right, up, back))

    return view_helpers.Shape(tuple(local(v) for v in shape.vertices), shape.triangles)


# --------------------------------------------------------------------------- writing
def number(value: float) -> str:
    return repr(round(value, ROUND_DECIMALS) + 0.0)  # + 0.0 writes -0.0 as 0.0


def vector(values) -> str:
    return "(" + ", ".join(number(v) for v in values) + ")"


def block(model: Path, eye, right, up, back, quad, left) -> str:
    lines = [
        f"{BEGIN} by tools/extract_view_helpers.py from {model.name}; do not edit by hand",
        "# The placeholder's eye and the frame's axes in its model space (glTF's axes).",
        f"PLACEHOLDER_EYE: Vector = {vector(eye)}",
        f"PLACEHOLDER_RIGHT: Vector = {vector(right)}",
        f"PLACEHOLDER_UP: Vector = {vector(up)}",
        f"PLACEHOLDER_BACK: Vector = {vector(back)}",
    ]
    for name, shape in (("QUAD", quad), ("LEFT_BOUND", left)):
        lines.append(f"{name}_VERTICES: tuple[Vector, ...] = (")
        lines += [f"    {vector(v)}," for v in shape.vertices]
        lines.append(")")
        lines.append(f"{name}_TRIANGLES: tuple[Triangle, ...] = (")
        lines += [f"    ({a}, {b}, {c})," for a, b, c in shape.triangles]
        lines.append(")")
    lines.append(END)
    return "\n".join(lines)


def splice(text: str, generated: str) -> str:
    start = text.index(BEGIN)
    finish = text.index(END, start) + len(END)
    return text[:start] + generated + text[finish:]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("model", type=Path, help="the player model GLB")
    parser.add_argument("--out", type=Path, default=MODULE, help="the module to write (default: core's)")
    args = parser.parse_args(argv)
    meshes = read_meshes(args.model)
    missing = [name for name in (view_helpers.QUAD_NAME, view_helpers.LEFT_BOUND_NAME) if name not in meshes]
    if missing:
        print(f"{args.model} has no {', '.join(missing)}", file=sys.stderr)
        return 1
    eye, right, up, back = eye_frame(meshes[view_helpers.QUAD_NAME])
    quad = to_frame(meshes[view_helpers.QUAD_NAME], eye, right, up, back)
    left = to_frame(meshes[view_helpers.LEFT_BOUND_NAME], eye, right, up, back)
    generated = block(args.model, eye, right, up, back, quad, left)
    args.out.write_text(splice(args.out.read_text(), generated))
    print(f"wrote {args.out}: quad {len(quad.vertices)} corners, left bound {len(left.vertices)} vertices")
    return 0


if __name__ == "__main__":
    sys.exit(main())
