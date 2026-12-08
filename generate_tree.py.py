#!/usr/bin/env python3
import bpy
import bmesh
import math
import mathutils
import random
import time
from mathutils import Vector, Matrix

# -----------------------------------------------------------------------------
# User tunable parameters
# -----------------------------------------------------------------------------
SEED                = 12345        # Reproducibility seed.

TRUNK_HEIGHT        = 6.5          # Approx total trunk height (m).
TRUNK_BASE_RADIUS   = 0.55         # Trunk radius at root (m).

MIN_BRANCH_LEN      = 1.2
MIN_BRANCH_THICK    = 0.025        # Radius (m). Below this -> leaf tip.
RING_RESOLUTION     = 14           # Sides of each cross-section ring.

LEAVES_PER_TIP      = 14           # Leaf cards per terminal branch.
LEAF_BASE_SIZE      = 0.35         # Base leaf card size.

GROUND_SIZE         = 40           # Size of the ground plane (m).

# -----------------------------------------------------------------------------
# Scene reset
# -----------------------------------------------------------------------------
def reset_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for block in (bpy.data.meshes, bpy.data.materials,
                  bpy.data.curves, bpy.data.lights, bpy.data.cameras):
        for item in list(block):
            if item.users == 0:
                block.remove(item)

    world = bpy.data.worlds.get('World') or bpy.data.worlds.new('World')
    bpy.context.scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get('Background')
    if bg:
        bg.inputs[0].default_value = (0.35, 0.5, 0.95, 1.0)
        bg.inputs[1].default_value = 1.0

    try:
        bpy.context.scene.render.engine = 'CYCLES'
    except Exception:
        pass

reset_scene()

# -----------------------------------------------------------------------------
# Global RNG and helpers
# -----------------------------------------------------------------------------
rng = random.Random(SEED)

def rand(lo, hi):
    return rng.uniform(lo, hi)

def V(x, y, z=0.0):
    return Vector((x, y, z))

# -----------------------------------------------------------------------------
# Procedural bark material
# -----------------------------------------------------------------------------
def make_bark_material():
    mat = bpy.data.materials.new(name="Bark")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    texco   = nt.nodes.new('ShaderNodeTexCoord')
    mapping = nt.nodes.new('ShaderNodeMapping')
    mapping.inputs['Scale'].default_value = (1.0, 1.0, 0.25)

    blotch_noise = nt.nodes.new('ShaderNodeTexNoise')
    blotch_noise.inputs['Scale'].default_value     = 0.8
    blotch_noise.inputs['Detail'].default_value    = 4.0
    blotch_noise.inputs['Roughness'].default_value = 0.6

    grain = nt.nodes.new('ShaderNodeTexNoise')
    grain.inputs['Scale'].default_value            = 14.0
    grain.inputs['Detail'].default_value           = 6.0
    grain.inputs['Roughness'].default_value        = 0.65

    flakes = nt.nodes.new('ShaderNodeTexVoronoi')
    flakes.inputs['Scale'].default_value           = 8.0
    flakes.feature = 'F1'

    blotch_ramp = nt.nodes.new('ShaderNodeValToRGB')
    blotch_ramp.color_ramp.elements[0].position = 0.25
    blotch_ramp.color_ramp.elements[0].color    = (0.10, 0.06, 0.03, 1)
    blotch_ramp.color_ramp.elements[1].position = 0.75
    blotch_ramp.color_ramp.elements[1].color    = (0.28, 0.18, 0.11, 1)

    grain_ramp = nt.nodes.new('ShaderNodeValToRGB')
    grain_ramp.color_ramp.interpolation = 'EASE'
    grain_ramp.color_ramp.elements[0].position = 0.35
    grain_ramp.color_ramp.elements[0].color    = (0.55, 0.55, 0.55, 1)
    grain_ramp.color_ramp.elements[1].position = 0.65
    grain_ramp.color_ramp.elements[1].color    = (0.20, 0.20, 0.20, 1)

    mix_mul = nt.nodes.new('ShaderNodeMixRGB')
    mix_mul.blend_type = 'MULTIPLY'
    mix_mul.inputs['Fac'].default_value = 0.55

    vor_mix = nt.nodes.new('ShaderNodeMixRGB')
    vor_mix.blend_type = 'ADD'
    vor_mix.inputs['Fac'].default_value = 0.15

    ao = nt.nodes.new('ShaderNodeAmbientOcclusion')
    ao.inputs['Distance'].default_value = 0.25

    ao_mix = nt.nodes.new('ShaderNodeMixRGB')
    ao_mix.blend_type = 'MULTIPLY'
    ao_mix.inputs['Fac'].default_value = 0.35

    out = nt.nodes.new('ShaderNodeOutputMaterial')
    bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled')
    bsdf.inputs['Roughness'].default_value = 0.92
    bsdf.inputs['Specular IOR Level'].default_value = 0.15

    L = nt.links
    L.new(texco.outputs['Object'], mapping.inputs['Vector'])
    L.new(mapping.outputs['Vector'], blotch_noise.inputs['Vector'])
    L.new(mapping.outputs['Vector'], grain.inputs['Vector'])
    L.new(mapping.outputs['Vector'], flakes.inputs['Vector'])
    L.new(blotch_noise.outputs['Fac'], blotch_ramp.inputs['Fac'])
    L.new(grain.outputs['Fac'], grain_ramp.inputs['Fac'])
    L.new(blotch_ramp.outputs['Color'], mix_mul.inputs['Color1'])
    L.new(grain_ramp.outputs['Color'], mix_mul.inputs['Color2'])
    L.new(mix_mul.outputs['Color'], vor_mix.inputs['Color1'])
    L.new(flakes.outputs['Distance'], vor_mix.inputs['Fac'])
    L.new(vor_mix.outputs['Color'], ao_mix.inputs['Color1'])
    L.new(ao.outputs['Color'], ao_mix.inputs['Color2'])
    L.new(ao_mix.outputs['Color'], bsdf.inputs['Base Color'])
    L.new(bsdf.outputs['BSDF'], out.inputs['Surface'])

    bump = nt.nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = 0.45
    bump.inputs['Distance'].default_value = 0.02
    L.new(grain.outputs['Fac'], bump.inputs['Height'])
    L.new(bump.outputs['Normal'], bsdf.inputs['Normal'])

    return mat

def make_leaf_material():
    mat = bpy.data.materials.new(name="Leaves")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    texco = nt.nodes.new('ShaderNodeTexCoord')
    noise = nt.nodes.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value  = 3.5
    noise.inputs['Detail'].default_value = 4.0

    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.interpolation = 'LINEAR'
    ramp.color_ramp.elements[0].position = 0.25
    ramp.color_ramp.elements[0].color    = (0.04, 0.20, 0.02, 1)
    ramp.color_ramp.elements[1].position = 0.75
    ramp.color_ramp.elements[1].color    = (0.18, 0.48, 0.06, 1)

    bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled')
    bsdf.inputs['Roughness'].default_value = 0.45
    bsdf.inputs['Specular IOR Level'].default_value = 0.2
    out = nt.nodes.new('ShaderNodeOutputMaterial')

    L = nt.links
    L.new(texco.outputs['Object'], noise.inputs['Vector'])
    L.new(noise.outputs['Fac'], ramp.inputs['Fac'])
    L.new(ramp.outputs['Color'], bsdf.inputs['Base Color'])
    L.new(bsdf.outputs['BSDF'], out.inputs['Surface'])

    return mat

def make_ground_material():
    mat = bpy.data.materials.new(name="Ground")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    texco = nt.nodes.new('ShaderNodeTexCoord')
    noise = nt.nodes.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value  = 1.0
    noise.inputs['Detail'].default_value = 8.0

    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.interpolation = 'EASE'
    ramp.color_ramp.elements[0].position = 0.2
    ramp.color_ramp.elements[0].color    = (0.14, 0.24, 0.06, 1)
    ramp.color_ramp.elements[1].position = 0.8
    ramp.color_ramp.elements[1].color    = (0.34, 0.46, 0.14, 1)

    bump = nt.nodes.new('ShaderNodeBump')
    bump.inputs['Strength'].default_value = 0.2
    bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled')
    bsdf.inputs['Roughness'].default_value = 0.95
    out = nt.nodes.new('ShaderNodeOutputMaterial')

    L = nt.links
    L.new(texco.outputs['Object'], noise.inputs['Vector'])
    L.new(noise.outputs['Fac'], ramp.inputs['Fac'])
    L.new(ramp.outputs['Color'], bsdf.inputs['Base Color'])
    L.new(noise.outputs['Fac'], bump.inputs['Height'])
    L.new(bump.outputs['Normal'], bsdf.inputs['Normal'])
    L.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
    return mat

BARK   = make_bark_material()
LEAVES = make_leaf_material()
GROUND = make_ground_material()

# -----------------------------------------------------------------------------
# Geometry store
# -----------------------------------------------------------------------------
class TreeStore:
    vertices  = []
    faces     = []
    materials = []
    leaf_tips = []

    @classmethod
    def clear(cls):
        cls.vertices.clear()
        cls.faces.clear()
        cls.materials.clear()
        cls.leaf_tips.clear()

def add_cylinder_segment(start_v, start_r, end_v, end_r, sides=RING_RESOLUTION):
    diff = end_v - start_v
    if diff.length < 1e-6:
        return

    tang = diff.normalized()
    up_ref = Vector((0, 0, 1))
    rot_mat = up_ref.rotation_difference(tang).to_matrix()

    base = len(TreeStore.vertices)
    for ring_center, rad in ((start_v, start_r), (end_v, end_r)):
        for k in range(sides):
            t = 2.0 * math.pi * k / sides
            jitter = 1.0 + (rng.random() - 0.5) * 0.04
            local_pt = Vector((math.cos(t) * rad * jitter,
                               math.sin(t) * rad * jitter,
                               0.0))
            world_pt = ring_center + (rot_mat @ local_pt)
            TreeStore.vertices.append(tuple(world_pt))

    for k in range(sides):
        i0 = base + k
        i1 = base + ((k + 1) % sides)
        i2 = base + sides + k
        i3 = base + sides + ((k + 1) % sides)
        TreeStore.faces.append((i0, i1, i3, i2))
        TreeStore.materials.append(0)  # 0 = Bark

def add_leaf_cluster(tip_pos, branch_dir):
    tang = branch_dir.normalized()
    for _ in range(LEAVES_PER_TIP):
        offset = Vector((rand(-0.45, 0.45), rand(-0.45, 0.45), rand(-0.35, 0.45)))
        center = tip_pos + offset

        leaf_dir = (tang + Vector((rand(-1, 1), rand(-1, 1), rand(-0.5, 0.8)))).normalized()
        side = leaf_dir.cross(Vector((0, 0, 1)))
        if side.length < 1e-4:
            side = Vector((1, 0, 0))
        side.normalize()
        up = side.cross(leaf_dir).normalized()

        size = LEAF_BASE_SIZE * rand(0.65, 1.25)
        v0 = center
        v1 = center + leaf_dir * (size * 0.5) + side * (size * 0.35) + up * (size * 0.1)
        v2 = center + leaf_dir * (size * 1.1)
        v3 = center + leaf_dir * (size * 0.5) - side * (size * 0.35) + up * (size * 0.1)

        base = len(TreeStore.vertices)
        TreeStore.vertices.extend([tuple(v0), tuple(v1), tuple(v2), tuple(v3)])
        TreeStore.faces.append((base, base + 1, base + 2, base + 3))
        TreeStore.materials.append(1)  # 1 = Leaves

# -----------------------------------------------------------------------------
# Ground, Lights & Camera
# -----------------------------------------------------------------------------
def add_ground():
    bpy.ops.mesh.primitive_plane_add(size=GROUND_SIZE)
    g = bpy.context.object
    g.name = 'Ground'
    g.data.materials.append(GROUND)
    g.location = (0, 0, 0.0)

def add_lights_and_camera():
    sun_data = bpy.data.lights.new('Sun', type='SUN')
    sun_data.energy = 4.0
    sun_data.angle  = math.radians(3.0)
    sun_data.color  = (1.0, 0.97, 0.90)
    sun = bpy.data.objects.new('Sun', sun_data)
    bpy.context.collection.objects.link(sun)
    sun.rotation_euler = (math.radians(55), 0.0, math.radians(35))

    area_data = bpy.data.lights.new('Sky', type='AREA')
    area_data.energy = 120
    area_data.size   = 25
    area = bpy.data.objects.new('Sky', area_data)
    bpy.context.collection.objects.link(area)
    area.location = (0, 0, 22)

    cam_data = bpy.data.cameras.new('Camera')
    cam_data.lens = 45
    cam = bpy.data.objects.new('Camera', cam_data)
    bpy.context.collection.objects.link(cam)
    cam.location = (8.5, -13.0, 5.0)
    bpy.context.scene.camera = cam

    tgt = bpy.data.objects.new('CamTarget', None)
    bpy.context.collection.objects.link(tgt)
    tgt.location = (0, 0, 4.2)
    con = cam.constraints.new('TRACK_TO')
    con.target = tgt
    con.track_axis = 'TRACK_NEGATIVE_Z'
    con.up_axis = 'UP_Y'

# -----------------------------------------------------------------------------
# Build Tree
# -----------------------------------------------------------------------------
def build_tree():
    t0 = time.time()
    TreeStore.clear()

    # Build segmented trunk
    trunk_steps = 6
    curr_pos = V(0, 0, 0)
    curr_r   = TRUNK_BASE_RADIUS
    trunk_dir = V(rand(-0.08, 0.08), rand(-0.08, 0.08), 1.0).normalized()

    for s in range(trunk_steps):
        t = (s + 1) / trunk_steps
        # Root flare on first segment
        r_start = curr_r * (1.28 if s == 0 else 1.0)
        next_r  = TRUNK_BASE_RADIUS * (1.0 - 0.65 * t)
        trunk_dir = (trunk_dir + V(rand(-0.06, 0.06), rand(-0.06, 0.06), 0.1)).normalized()
        next_pos = curr_pos + trunk_dir * (TRUNK_HEIGHT / trunk_steps)
        add_cylinder_segment(curr_pos, r_start, next_pos, next_r, sides=16)

        # Spawn mid-trunk scaffold branches on upper half
        if s >= 2:
            for b in range(2):
                az = rand(0, math.pi * 2)
                b_dir = (trunk_dir * 0.4 + V(math.cos(az), math.sin(az), 0.45)).normalized()
                b_len = rand(2.2, 3.2) * (1.15 - 0.3 * t)
                stack_seed = (next_pos, next_r * 0.65, next_pos + b_dir * b_len, b_dir, 1)
                grow_branch_stack(stack_seed)

        curr_pos = next_pos
        curr_r   = next_r

    # Crown top branches
    for c in range(3):
        az = (2.0 * math.pi / 3.0) * c + rand(-0.3, 0.3)
        b_dir = (trunk_dir * 0.5 + V(math.cos(az) * 0.8, math.sin(az) * 0.8, 0.6)).normalized()
        b_len = rand(2.0, 2.8)
        grow_branch_stack((curr_pos, curr_r * 0.75, curr_pos + b_dir * b_len, b_dir, 1))

    # Build single merged mesh
    mesh = bpy.data.meshes.new("TreeMesh")
    mesh.from_pydata(TreeStore.vertices, [], TreeStore.faces)
    mesh.materials.append(BARK)
    mesh.materials.append(LEAVES)

    for poly, mat_idx in zip(mesh.polygons, TreeStore.materials):
        poly.material_index = mat_idx
        poly.use_smooth = (mat_idx == 0)

    mesh.update()
    tree_obj = bpy.data.objects.new("Tree", mesh)
    bpy.context.collection.objects.link(tree_obj)

    print(f"Tree generated in {time.time() - t0:.2f}s "
          f"({len(TreeStore.vertices)} verts, {len(TreeStore.faces)} faces)")

def grow_branch_stack(initial_tuple):
    stack = [initial_tuple]
    while stack:
        start_v, radius, end_v, up_dir, level = stack.pop()

        if radius < MIN_BRANCH_THICK or level > 5:
            add_leaf_cluster(start_v, up_dir)
            continue

        end_r = radius * 0.72
        add_cylinder_segment(start_v, radius, end_v, end_r, sides=max(6, 14 - level * 2))

        if level >= 3:
            add_leaf_cluster(end_v, up_dir)

        n_children = 2 if level > 1 else 3
        base_az = math.atan2(up_dir.y, up_dir.x)

        for i in range(n_children):
            spread = rand(1.4, 2.3)
            az = base_az + (i - (n_children - 1) / 2.0) * (spread / max(1, n_children - 1)) + rand(-0.25, 0.25)
            radial = V(math.cos(az), math.sin(az), 0.0)
            new_dir = (up_dir * 0.65 + radial * 0.55 + V(0, 0, 0.22)).normalized()

            child_r   = end_r * rand(0.65, 0.78)
            child_len = (end_v - start_v).length * rand(0.70, 0.85)
            child_end = end_v + new_dir * child_len

            stack.append((end_v, child_r, child_end, new_dir, level + 1))

# Run everything
add_ground()
add_lights_and_camera()
build_tree()
