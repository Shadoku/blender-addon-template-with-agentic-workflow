"""The game's view numbers (glTF's axes: Y up, the model facing +Z) as a Blender camera (Z up)."""

import math

import pytest
from helpers import load_core_module

view_module = load_core_module("view")

# check_animations' view for the shipped model (a camera_plane quad), 2026-12-08.
SHIPPED_VIEW = {
    "arms_fov": 65.0,
    "arms_from_model": {
        "origin": [0.0, -1.41670703887939, -0.126276761293411],
        "x": [-1.0, 0.0, 0.0],
        "y": [0.0, 1.0, 0.0],
        "z": [0.0, 0.0, -1.0],
    },
    "eye": [0.0, 1.41670703887939, -0.126276761293411],
    "quad": {
        "height": 0.400635480880737,
        "middle": [0.0, 1.41670703887939, 0.188159108161926],
        "right": [-1.0, 0.0, 0.0],
        "toward_eye": [0.0, 0.0, -1.0],
        "up": [0.0, 1.0, 0.0],
        "width": 0.690218687057495,
    },
}


def column(matrix, index: int) -> list[float]:
    return [matrix[row][index] for row in range(3)]


def test_points_and_directions_turn_from_y_up_to_z_up() -> None:
    assert view_module.to_blender((1.0, 2.0, 3.0)) == (1.0, -3.0, 2.0)
    # The model faces +Z in glTF, so -Y in Blender (towards Blender's front view).
    assert view_module.to_blender((0.0, 0.0, 1.0)) == (0.0, -1.0, 0.0)


def test_shipped_view_puts_the_camera_at_the_eye() -> None:
    camera = view_module.camera_from_view(SHIPPED_VIEW)
    assert column(camera.matrix, 3) == pytest.approx([0.0, 0.126276761293411, 1.41670703887939])
    assert camera.matrix[3] == pytest.approx([0.0, 0.0, 0.0, 1.0])


def test_shipped_view_looks_at_the_quad_the_way_the_model_faces() -> None:
    camera = view_module.camera_from_view(SHIPPED_VIEW)
    # A Blender camera looks down its local -Z with +Y up.
    looking = [-v for v in column(camera.matrix, 2)]
    assert looking == pytest.approx([0.0, -1.0, 0.0])
    assert column(camera.matrix, 1) == pytest.approx([0.0, 0.0, 1.0])
    # The quad's middle is straight ahead of the eye.
    middle = view_module.to_blender(SHIPPED_VIEW["quad"]["middle"])
    eye = column(camera.matrix, 3)
    ahead = [m - e for m, e in zip(middle, eye, strict=True)]
    length = math.sqrt(sum(a * a for a in ahead))
    assert [a / length for a in ahead] == pytest.approx(looking)


def test_the_arms_field_of_view_is_vertical_in_radians() -> None:
    camera = view_module.camera_from_view(SHIPPED_VIEW)
    assert camera.vertical_fov == pytest.approx(math.radians(65.0))


def test_a_turned_placement_is_undone() -> None:
    # The eye at (1, 2, 3) in the model's space, looking along the model's +X with +Y up:
    # arms' -Z ahead is the model's +X, so the arms' Z axis is the model's -X.
    # arms = basis * model + origin, the basis given by the images of the model's axes.
    view = {
        "arms_fov": 50.0,
        "arms_from_model": {
            "x": [0.0, 0.0, -1.0],
            "y": [0.0, 1.0, 0.0],
            "z": [1.0, 0.0, 0.0],
            "origin": [-3.0, -2.0, 1.0],
        },
        "eye": [1.0, 2.0, 3.0],
        "quad": None,
    }
    camera = view_module.camera_from_view(view)
    assert column(camera.matrix, 3) == pytest.approx(list(view_module.to_blender((1.0, 2.0, 3.0))))
    assert [-v for v in column(camera.matrix, 2)] == pytest.approx([1.0, 0.0, 0.0])
    assert column(camera.matrix, 1) == pytest.approx([0.0, 0.0, 1.0])
    assert camera.vertical_fov == pytest.approx(math.radians(50.0))


def test_a_view_without_placement_is_refused() -> None:
    with pytest.raises(ValueError, match="problems"):
        view_module.camera_from_view({"arms_fov": 65.0})
