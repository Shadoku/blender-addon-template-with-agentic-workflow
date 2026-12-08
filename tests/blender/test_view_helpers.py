"""Add Quad and Hand Bounds: the game's helper meshes placed before the Grappler Eye camera
(core/view_helpers.py holds the shapes), with no game."""

import math

import bpy
import pytest
from mathutils import Euler, Vector

NAMES = ("camera_plane", "hand_bounds_l", "hand_bounds_r")


def add() -> set[str]:
    return bpy.ops.grappler_animations.add_view_helpers()


def make_camera(addon, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0)) -> bpy.types.Object:
    name = addon.operators.CAMERA_NAME
    camera = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    bpy.context.scene.collection.objects.link(camera)
    camera.location = location
    camera.rotation_euler = Euler(rotation)
    bpy.context.view_layer.update()
    return camera


def world_vertices(ob: bpy.types.Object) -> list[Vector]:
    return [ob.matrix_world @ v.co for v in ob.data.vertices]


def face_middle_and_normal(ob: bpy.types.Object) -> tuple[Vector, Vector]:
    """The mesh's middle and its faces' summed normal, in world space."""
    points = world_vertices(ob)
    middle = sum(points, Vector()) / len(points)
    normal = Vector()
    for polygon in ob.data.polygons:
        a, b, c = (points[i] for i in polygon.vertices)
        normal += (b - a).cross(c - a)
    return middle, normal


def test_adds_the_three_helpers_with_the_stored_shapes(addon) -> None:
    make_camera(addon)
    assert add() == {"FINISHED"}
    shapes = addon.core.view_helpers.helpers()
    for name in NAMES:
        ob = bpy.data.objects[name]
        assert ob.type == "MESH"
        assert len(ob.data.vertices) == len(shapes[name].vertices), name
        assert len(ob.data.polygons) == len(shapes[name].triangles), name
        assert all(len(p.vertices) == 3 for p in ob.data.polygons), name
        assert ob.parent is None
        # Identity: the vertices carry the place.
        assert [x for row in ob.matrix_world for x in row] == pytest.approx(
            [float(r == c) for r in range(4) for c in range(4)]
        )
        assert bpy.context.scene in ob.users_scene
    assert bpy.data.objects["camera_plane"].display_type != "WIRE"
    assert bpy.data.objects["hand_bounds_l"].display_type == "WIRE"
    assert bpy.data.objects["hand_bounds_r"].display_type == "WIRE"


def test_objects_carry_identity_transforms(addon) -> None:
    make_camera(addon, (1.0, 2.0, 3.0), (0.3, 0.2, 0.1))
    add()
    for name in NAMES:
        ob = bpy.data.objects[name]
        assert tuple(ob.location) == pytest.approx((0.0, 0.0, 0.0))
        assert tuple(ob.rotation_euler) == pytest.approx((0.0, 0.0, 0.0))
        assert tuple(ob.scale) == pytest.approx((1.0, 1.0, 1.0))


def test_a_second_run_adds_nothing(addon) -> None:
    make_camera(addon)
    add()
    before = set(bpy.data.objects)
    meshes = set(bpy.data.meshes)
    assert add() == {"FINISHED"}
    assert set(bpy.data.objects) == before
    assert set(bpy.data.meshes) == meshes


def test_an_existing_quad_is_left_alone(addon) -> None:
    make_camera(addon)
    mine = bpy.data.objects.new("camera_plane", bpy.data.meshes.new("mine"))
    bpy.context.scene.collection.objects.link(mine)
    assert add() == {"FINISHED"}
    assert bpy.data.objects["camera_plane"] == mine
    assert len(mine.data.vertices) == 0
    assert "camera_plane.001" not in bpy.data.objects
    assert "hand_bounds_l" in bpy.data.objects and "hand_bounds_r" in bpy.data.objects


def test_the_quad_stands_ahead_of_a_moved_and_turned_camera_facing_it(addon) -> None:
    camera = make_camera(
        addon, (1.5, -2.0, 0.75), (math.radians(70.0), math.radians(10.0), math.radians(35.0))
    )
    add()
    quad = bpy.data.objects["camera_plane"]
    middle, normal = face_middle_and_normal(quad)
    eye = camera.matrix_world.translation
    looking = -(camera.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
    up = (camera.matrix_world.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
    ahead = middle - eye
    height = addon.core.view_helpers.quad_of(
        addon.core.view_helpers.QUAD_VERTICES,
        addon.core.view_helpers.facing_of(addon.core.view_helpers.quad()),
    )["height"]
    distance = height / 2 / math.tan(math.radians(65.0) / 2)
    assert ahead.length == pytest.approx(distance, abs=1e-5)
    assert tuple(ahead.normalized()) == pytest.approx(tuple(looking), abs=1e-5)
    assert normal.normalized().dot(-looking) == pytest.approx(1.0, abs=1e-6), "its front faces the camera"
    # Its up edge runs along the camera's up.
    points = world_vertices(quad)
    heights = sorted(p.dot(up) for p in points)
    assert heights[-1] - heights[0] == pytest.approx(height, abs=1e-5)


def test_the_bounds_stand_on_the_cameras_left_and_right(addon) -> None:
    camera = make_camera(addon, (0.0, 0.0, 0.0), (math.radians(90.0), 0.0, 0.0))
    add()
    right = camera.matrix_world.to_3x3() @ Vector((1.0, 0.0, 0.0))
    left_middle = sum(world_vertices(bpy.data.objects["hand_bounds_l"]), Vector()) / 16
    right_middle = sum(world_vertices(bpy.data.objects["hand_bounds_r"]), Vector()) / 16
    assert left_middle.dot(right) < 0.0 < right_middle.dot(right)


def test_a_camera_under_the_armature_places_them_in_world_space(addon, make_armature) -> None:
    rig = make_armature()
    rig.location = (0.0, 5.0, 0.0)
    camera = make_camera(addon, (0.0, 0.0, 1.0))
    camera.parent = rig
    bpy.context.view_layer.update()
    add()
    middle, _normal = face_middle_and_normal(bpy.data.objects["camera_plane"])
    eye = camera.matrix_world.translation
    assert eye.y == pytest.approx(5.0)
    assert (middle - eye).length == pytest.approx(0.314436, abs=1e-5)


def test_without_a_camera_they_stand_as_in_the_placeholder(addon) -> None:
    assert add() == {"FINISHED"}
    view = addon.core.view
    helpers = addon.core.view_helpers
    for name, shape in helpers.placeholder_model_space().items():
        expected = [view.to_blender(v) for v in shape.vertices]
        found = [tuple(v) for v in world_vertices(bpy.data.objects[name])]
        assert [x for v in found for x in v] == pytest.approx([x for v in expected for x in v], abs=1e-6), (
            name
        )
    middle, normal = face_middle_and_normal(bpy.data.objects["camera_plane"])
    eye = Vector(view.to_blender(helpers.PLACEHOLDER_EYE))
    assert normal.dot(eye - middle) > 0.0


def test_the_objects_go_in_the_armatures_collection(addon, make_armature) -> None:
    collection = bpy.data.collections.new("Model")
    bpy.context.scene.collection.children.link(collection)
    rig = make_armature()
    bpy.context.scene.collection.objects.unlink(rig)
    collection.objects.link(rig)
    addon.properties.get_settings(bpy.context).armature = rig.name
    make_camera(addon)
    add()
    for name in NAMES:
        assert list(bpy.data.objects[name].users_collection) == [collection], name


def test_without_an_armature_they_go_in_the_scenes_collection(addon) -> None:
    make_camera(addon)
    add()
    for name in NAMES:
        assert list(bpy.data.objects[name].users_collection) == [bpy.context.scene.collection], name


def test_the_report_names_what_was_added_and_skipped(addon) -> None:
    make_camera(addon)
    existing = bpy.data.objects.new("hand_bounds_r", bpy.data.meshes.new("mine"))
    bpy.context.scene.collection.objects.link(existing)
    added, skipped = addon.operators.add_view_helpers(bpy.context)[:2]
    assert added == ["camera_plane", "hand_bounds_l"]
    assert skipped == ["hand_bounds_r"]
