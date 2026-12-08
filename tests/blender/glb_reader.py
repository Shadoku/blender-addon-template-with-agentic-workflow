"""Reads what the tests need from a GLB: its JSON, and each animation's rotation keys by node name."""

import json
import math
import struct
from pathlib import Path


def glb_json(path: str | Path) -> dict:
    data = Path(path).read_bytes()
    assert data[:4] == b"glTF", f"{path} is not a GLB"
    length = struct.unpack_from("<I", data, 12)[0]
    return json.loads(data[20 : 20 + length])


def _binary(path: str | Path) -> bytes:
    data = Path(path).read_bytes()
    json_length = struct.unpack_from("<I", data, 12)[0]
    start = 20 + json_length
    bin_length = struct.unpack_from("<I", data, start)[0]
    return data[start + 8 : start + 8 + bin_length]


def _floats(document: dict, binary: bytes, accessor_index: int) -> list[tuple[float, ...]]:
    accessor = document["accessors"][accessor_index]
    assert accessor["componentType"] == 5126, "only float accessors are read"
    width = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[accessor["type"]]
    view = document["bufferViews"][accessor["bufferView"]]
    offset = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    stride = view.get("byteStride", 4 * width)
    return [struct.unpack_from(f"<{width}f", binary, offset + i * stride) for i in range(accessor["count"])]


def rotation_keys(path: str | Path) -> dict[str, dict[str, list[tuple[float, ...]]]]:
    """animation name -> node name -> the rotation channel's quaternions (x, y, z, w), key by key."""
    document = glb_json(path)
    binary = _binary(path)
    result: dict[str, dict[str, list[tuple[float, ...]]]] = {}
    for animation in document.get("animations", []):
        tracks: dict[str, list[tuple[float, ...]]] = {}
        for channel in animation["channels"]:
            if channel["target"]["path"] != "rotation":
                continue
            sampler = animation["samplers"][channel["sampler"]]
            name = document["nodes"][channel["target"]["node"]].get("name", "")
            tracks[name] = _floats(document, binary, sampler["output"])
        result[animation.get("name", "")] = tracks
    return result


def quaternion_angle(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    """The angle in degrees between two unit quaternions' turns. By the chord, 4 asin(|a - b| / 2)
    with b on a's side, not 2 acos(a . b): acos near 1 turns float32 rounding into hundredths of a
    degree."""
    if sum(x * y for x, y in zip(a, b, strict=True)) < 0.0:
        b = tuple(-y for y in b)
    chord = math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b, strict=True)))
    return math.degrees(4.0 * math.asin(min(1.0, chord / 2.0)))
