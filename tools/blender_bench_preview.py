"""Assemble a true-to-CAD preview of the bench accuracy experiment in Blender.

Kit-aware: reads output/bench_print/bench_meta.json and assembles whichever
rig was generated last (mini stands / generic fixture / from-scans models),
with carriers seated at their real tab poses, black squares at the registered
ArUco positions, risers, a coupon stack, and an iPhone stand-in at the capture
distance. Clears previous preview meshes before rebuilding.

Run inside Blender (Scripting tab or MCP socket).
"""
import json
import math
import os

import bpy
from mathutils import Euler, Matrix, Vector

ROOT = "/Users/st/Documents/Project/Intern/JawTracking/CG-Soup-for-Digital-Dentistry"
BP = os.path.join(ROOT, "output/bench_print")
CASTS = ("/Users/st/Documents/Project/Intern/JawTracking/Dental-Resource/"
         "Pizzanu/2026-04-06_100_583_exo/2026-04-06_100_583-")
C_TAB = Vector((0.0, 42.7, 91.574))   # tab-face centre in carrier_print.stl coords

with open(os.path.join(BP, "bench_meta.json")) as fh:
    BM = json.load(fh)
with open(os.path.join(BP, "carrier_markers_bench.json")) as fh:
    MK = json.load(fh)
MODE = ("mini" if BM["mode"].startswith("mini")
        else "generic" if BM["mode"].startswith("generic") else "scans")
STANDS = {"mini": ("mini_stand_lower.stl", "mini_stand_upper.stl"),
          "generic": ("lower_fixture.stl", "upper_fixture.stl"),
          "scans": ("lower_model.stl", "upper_model.stl")}[MODE]

# ---- wipe previous preview (keep lights/cameras) --------------------------------
for ob in list(bpy.data.objects):
    if ob.type in ('MESH', 'FONT'):
        bpy.data.objects.remove(ob, do_unlink=True)


def import_mesh_file(path, name):
    before = set(bpy.data.objects)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".stl":
        try:
            bpy.ops.wm.stl_import(filepath=path)
        except AttributeError:
            bpy.ops.import_mesh.stl(filepath=path)
    else:
        try:
            bpy.ops.wm.ply_import(filepath=path)
        except AttributeError:
            bpy.ops.import_mesh.ply(filepath=path)
    ob = (set(bpy.data.objects) - before).pop()
    ob.name = name
    return ob


def mat(name, rgba):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
    m.diffuse_color = rgba
    return m


def paint(ob, m):
    ob.data.materials.clear()
    ob.data.materials.append(m)


M = {"plate": mat("plate", (0.55, 0.57, 0.60, 1)),
     "carrier": mat("carrier", (0.93, 0.90, 0.82, 1)),
     "cast": mat("cast", (0.95, 0.92, 0.80, 1)),
     "aruco": mat("aruco", (0.02, 0.02, 0.02, 1)),
     "riser": mat("riser", (0.35, 0.37, 0.40, 1)),
     "coupon": mat("coupon", (0.85, 0.45, 0.15, 1)),
     "phone": mat("phone", (0.08, 0.08, 0.10, 1)),
     "table": mat("table", (0.76, 0.72, 0.66, 1))}

# ---- stands / fixtures (already in bench frame W) --------------------------------
paint(import_mesh_file(os.path.join(BP, STANDS[0]), "StandLower"), M["plate"])
paint(import_mesh_file(os.path.join(BP, STANDS[1]), "StandUpper"), M["plate"])

# ---- carriers seated in their bosses ----------------------------------------------
poses = (("CarrierLower", Vector(BM["tab_pose_lower"]["t"]), Matrix.Identity(4)),
         ("CarrierUpper", Vector(BM["tab_pose_upper"]["t"]), Matrix.Rotation(math.pi, 4, 'Y')))
for name, t, R in poses:
    c = import_mesh_file(os.path.join(BP, "carrier_print.stl"), name)
    c.matrix_world = Matrix.Translation(t) @ R @ Matrix.Translation(-C_TAB)
    paint(c, M["carrier"])

# ---- ArUco squares at the registered positions ------------------------------------
marker_ys = []
for arch in ("upper", "lower"):
    for mid, p in MK[arch].items():
        bpy.ops.mesh.primitive_plane_add(size=10, location=(p[0], p[1] - 0.15, p[2]),
                                         rotation=(math.pi / 2, 0, 0))
        ob = bpy.context.active_object
        ob.name = f"ArUco_{arch}_{mid}"
        paint(ob, M["aruco"])
        marker_ys.append(p[1])

# ---- cast stand-ins (generic mode only; scans mode has anatomy in the STL) --------
if MODE == "generic":
    span = BM["post_height_mm"]
    lo = import_mesh_file(CASTS + "LowerJaw.ply", "CastLower")
    bb = [lo.matrix_world @ Vector(c) for c in lo.bound_box]
    ctr = sum(bb, Vector()) / 8
    lo.location = (-ctr.x, -ctr.y, -min(v.z for v in bb))
    paint(lo, M["cast"])
    up = import_mesh_file(CASTS + "UpperJaw.ply", "CastUpper")
    bb = [up.matrix_world @ Vector(c) for c in up.bound_box]
    ctr = sum(bb, Vector()) / 8
    up.location = (-ctr.x, -ctr.y, span - max(v.z for v in bb))
    paint(up, M["cast"])

# ---- risers (front half for mini), table, coupons, phone ---------------------------
plate_bottom = -10.0 if MODE == "mini" else -8.0
riser_y = -15.0 if MODE == "mini" else 12.0
for i, x in enumerate((-18.0, 18.0) if MODE == "mini" else (-25.0, 25.0)):
    r = import_mesh_file(os.path.join(BP, "riser.stl"), f"Riser_{i}")
    r.location = (x, riser_y, plate_bottom - 75.0)
    paint(r, M["riser"])
table_z = plate_bottom - 75.0
bpy.ops.mesh.primitive_plane_add(size=700, location=(0, -80, table_z - 0.2))
paint(bpy.context.active_object, M["table"])
bpy.context.active_object.name = "Table"

z = table_z
for t in (10, 5, 2, 1):
    c = import_mesh_file(os.path.join(BP, f"coupon_{t}mm.stl"), f"Coupon_{t}mm")
    c.location = (-60.0, -60.0, z)
    paint(c, M["coupon"])
    z += t

cam_dist = 250.0 if MODE == "mini" else 300.0
marker_plane_y = sum(marker_ys) / len(marker_ys)
zs = BM["marker_z_span_mm"]
mid_z = (zs[0] + zs[1]) / 2
phone_y = marker_plane_y - cam_dist
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, phone_y - 4.0, mid_z))
ph = bpy.context.active_object
ph.name = "iPhone"
ph.scale = (37.5, 4.0, 75.0)
paint(ph, M["phone"])

cam = bpy.data.objects.get("Camera")
if cam:
    cam.location = (0, phone_y, mid_z)   # at the phone's screen plane, looking +y
    cam.rotation_euler = (math.pi / 2, 0, 0)
    cam.data.lens = 28
    cam.data.clip_start = 5
    cam.data.clip_end = 5000

# ---- viewport: solid shading with material colours, 3/4 view ------------------------
for o in bpy.context.view_layer.objects:
    try:
        o.select_set(False)
    except RuntimeError:
        pass
for area in bpy.context.screen.areas:
    if area.type == 'VIEW_3D':
        space = area.spaces.active
        space.clip_end = 10000
        space.shading.type = 'SOLID'
        space.shading.color_type = 'MATERIAL'
        space.shading.show_cavity = True
        region = next(r for r in area.regions if r.type == 'WINDOW')
        rv3d = space.region_3d
        rv3d.view_perspective = 'PERSP'
        rv3d.view_rotation = Euler((math.radians(70), 0, math.radians(35))).to_quaternion()
        with bpy.context.temp_override(area=area, region=region):
            bpy.ops.view3d.view_all(center=False)
        break

print(f"bench preview assembled (mode={MODE}): stands + 2 carriers + ArUco + "
      f"risers + coupons + iPhone @{cam_dist:.0f}mm")
