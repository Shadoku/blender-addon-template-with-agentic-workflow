# SPDX-License-Identifier: GPL-3.0-or-later
"""The game's view as a Blender camera.

check_animations.gd reports the view in the model's own space, glTF's axes (Y up,
metres, the model facing +Z), and the placement from that space to the arms'
space, where the eye is at the origin looking down -Z with +Y up. A Blender camera
looks down its own -Z with +Y up too, so the camera's matrix in the model's space
is the placement's inverse; Blender's glTF importer turns Y up into Z up
((x, y, z) -> (x, -z, y)), and the same turn brings that matrix into the space of
the armature the importer made. Nothing here works the eye out: the numbers are
the game's.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

# glTF (Y up) to Blender (Z up), as rows: what Blender's glTF importer does to every place.
GLTF_TO_BLENDER: tuple[tuple[float, float, float], ...] = (
    (1.0, 0.0, 0.0),
    (0.0, 0.0, -1.0),
    (0.0, 1.0, 0.0),
)

Matrix = tuple[tuple[float, float, float, float], ...]


@dataclass(frozen=True)
class Camera:
    """A camera in the armature's space (Blender's axes): ``matrix`` as four rows,
    ``vertical_fov`` the arms' field of view in radians, measured top to bottom."""

    matrix: Matrix
    vertical_fov: float


def to_blender(vector: Sequence[float]) -> tuple[float, float, float]:
    """A place or direction from glTF's axes to Blender's."""
    x, y, z = vector
    return (x, -z, y)


def camera_from_view(view: dict) -> Camera:
    """The camera check_animations' ``view`` describes. Raises ValueError when the view
    has no placement (the model has problems and the game would draw no arms)."""
    placement = view.get("arms_from_model")
    if not placement:
        raise ValueError("the view has no placement: the model has problems, so the game draws no arms")
    # The placement's basis, by columns: the images of the model's axes in the arms' space.
    basis = [[placement[axis][row] for axis in ("x", "y", "z")] for row in range(3)]
    origin = placement["origin"]
    inverse = _inverse3(basis)
    # model = inverse * (arms - origin): the camera's axes are the inverse's columns, its place -inverse * origin.
    place = [-sum(inverse[row][k] * origin[k] for k in range(3)) for row in range(3)]
    turned = [
        [sum(GLTF_TO_BLENDER[row][k] * inverse[k][col] for k in range(3)) for col in range(3)]
        for row in range(3)
    ]
    moved = to_blender(place)
    matrix = (
        *((turned[row][0], turned[row][1], turned[row][2], moved[row]) for row in range(3)),
        (0.0, 0.0, 0.0, 1.0),
    )
    return Camera(matrix=matrix, vertical_fov=math.radians(float(view["arms_fov"])))


def _inverse3(m: list[list[float]]) -> list[list[float]]:
    """A 3 by 3 matrix's inverse by cofactors (the placement is rigid, but nothing here relies on it)."""
    a, b, c = m[0]
    d, e, f = m[1]
    g, h, i = m[2]
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    if abs(det) < 1e-12:
        raise ValueError("the view's placement cannot be undone (its basis is flat)")
    return [
        [(e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det],
        [(f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det],
        [(d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det],
    ]
