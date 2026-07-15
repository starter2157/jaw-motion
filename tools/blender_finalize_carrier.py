"""Build the PRINT version of the carrier from the live Blender design.

Reads the design objects (Arm12 / Arm3 / Arm45 / MarkerPlatform) for their
live dimensions, then rebuilds a print copy in a "PrintKit" collection:

- sheet thickness 0.5 u (= 3.5 mm at the print scale 1 u = 7 mm; stiffness fix)
- Arm12's dome-hugging end (cap is obsolete per dental prof) becomes a flat
  GLUE FOOT: 5 u wide x 2 u tall x 0.5 u thick vertical plate
- MarkerPlatform gets 5 ArUco pads (12x12 mm base): TL/BR low (1 mm),
  TR/BL/centre raised (8 mm) - kills the planar-PnP flip ambiguity
- all junctions get ~0.35-0.7 mm deliberate overlap, then exact boolean union
- exports output/bench_print/carrier_print.stl at 1 u = 7 mm
- writes output/bench_print/carrier_meta.json: marker centres in the TAB frame
  (origin = glue-face centre, axes = carrier axes) + foot/pad dimensions

The user's design objects are NOT modified. Idempotent (re-run replaces the
print copy). Run inside Blender (Scripting tab or MCP socket).
"""
import json
import math
import os

import bmesh
import bpy
from mathutils import Matrix, Vector

SCALE_MM = 7.0            # 1 Blender unit -> mm on the printed part
TH = 0.5                  # print sheet thickness (u) = 3.5 mm
R_C = 1.0                 # L-bend centreline radius (u), same as design
HALF_W = 2.5              # part width x in [-2.5, 2.5] (u)
OV = 0.05                 # junction overlap (u) so booleans never see coplanar faces
SEG_BEND, SEG_ARCH = 20, 32
FOOT_H, FOOT_T = 2.0, 0.5          # glue foot: 5 u wide x 2 u tall x 0.5 u thick
PAD_BASE = 12.0 / SCALE_MM         # ArUco pad base 12x12 mm
PAD_LOW, PAD_HIGH = 1.0 / SCALE_MM, 8.0 / SCALE_MM
PAD_OFF = 11.5 / SCALE_MM          # corner pad centre offset from platform centre
OUT_DIR = ("/Users/st/Documents/Project/Intern/JawTracking/"
           "CG-Soup-for-Digital-Dentistry/output/bench_print")

D = bpy.data.objects
if bpy.context.mode != 'OBJECT':
    bpy.ops.object.mode_set(mode='OBJECT')


def bbox(ob):
    pts = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    return ((min(p.y for p in pts), max(p.y for p in pts)),
            (min(p.z for p in pts), max(p.z for p in pts)))


def mesh_obj(name, me, coll):
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    return ob


def finish(me):
    me.validate()
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    return me


def profile_mesh(name, prof):
    m = len(prof)
    verts = [(-HALF_W, y, z) for y, z in prof] + [(HALF_W, y, z) for y, z in prof]
    faces = [[i, (i + 1) % m, m + (i + 1) % m, m + i] for i in range(m)]
    faces.append(list(range(m - 1, -1, -1)))
    faces.append(list(range(m, 2 * m)))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    return finish(me)


def box_mesh(name, x0, x1, y0, y1, z0, z1):
    verts = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    faces = [[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1],
             [2, 3, 7, 6], [0, 2, 6, 4], [1, 5, 7, 3]]
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    return finish(me)


def arc(pts, cy, cz, r, a0_deg, a1_deg):
    a0, a1 = math.radians(a0_deg), math.radians(a1_deg)
    for i in range(SEG_BEND + 1):
        t = a0 + (a1 - a0) * i / SEG_BEND
        p = (cy + r * math.cos(t), cz + r * math.sin(t))
        if not pts or abs(p[0] - pts[-1][0]) > 1e-6 or abs(p[1] - pts[-1][1]) > 1e-6:
            pts.append(p)


# ---- live design measurements -------------------------------------------------
(ay_a, ay_b), (az_a, az_b) = bbox(D["Arm3"])
apex = az_b
R_out_old = az_b - az_a                    # arch bbox height = old outer radius
R_center = R_out_old - 0.2                 # old sheet was 0.4 u
CY = (ay_a + ay_b) / 2
cyv1 = ay_b - 0.2                          # leg centrelines (unchanged)
cyv2 = ay_a + 0.2
z0h1 = bbox(D["Arm12"])[1][0]              # L1 horizontal bottom (old)
z0h2 = bbox(D["Arm45"])[1][0]
cz1, cz2 = z0h1 + 0.2, z0h2 + 0.2          # horizontal centrelines (kept)
(py_a, py_b), (pz_a, pz_b) = bbox(D["MarkerPlatform"])
pzc = (pz_a + pz_b) / 2                    # platform centre z
CZ = apex - (R_center + TH / 2)            # new arch centre / leg top
R_IN, R_OUT = R_center - TH / 2, R_center + TH / 2

# ---- fresh PrintKit collection -------------------------------------------------
if "PrintKit" in bpy.data.collections:
    coll = bpy.data.collections["PrintKit"]
    for ob in list(coll.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
else:
    coll = bpy.data.collections.new("PrintKit")
    bpy.context.scene.collection.children.link(coll)

parts = []

# ---- arch (th 0.5, same centreline radius, apex kept) --------------------------
verts, faces = [], []
for i in range(SEG_ARCH + 1):
    t = math.pi * i / SEG_ARCH
    c, s = math.cos(t), math.sin(t)
    verts += [(-HALF_W, R_IN * c, R_IN * s), (HALF_W, R_IN * c, R_IN * s),
              (-HALF_W, R_OUT * c, R_OUT * s), (HALF_W, R_OUT * c, R_OUT * s)]
for i in range(SEG_ARCH):
    b, n = 4 * i, 4 * (i + 1)
    faces += [[b + 2, b + 3, n + 3, n + 2], [b, n, n + 1, b + 1],
              [b, b + 2, n + 2, n], [b + 1, n + 1, n + 3, b + 3]]
faces.append([0, 1, 3, 2])
faces.append([4 * SEG_ARCH, 4 * SEG_ARCH + 2, 4 * SEG_ARCH + 3, 4 * SEG_ARCH + 1])
me = bpy.data.meshes.new("P_arch")
me.from_pydata(verts, [], faces)
arch = mesh_obj("P_arch", finish(me), coll)
arch.location = (0.0, CY, CZ)
parts.append(arch)

# ---- L1: arch rim -> bend -> horizontal run -> glue-foot overlap --------------
c1y, c1z = cyv1 + R_C, cz1 + R_C
run_end = 5.6                                       # foot back plane
p = []
p.append((c1y, cz1 - TH / 2))
p.append((run_end + OV * 2, cz1 - TH / 2))          # into the foot
p.append((run_end + OV * 2, cz1 + TH / 2))
p.append((c1y, cz1 + TH / 2))
arc(p, c1y, c1z, R_C - TH / 2, -90, -180)
p += [(cyv1 + TH / 2, CZ + OV), (cyv1 - TH / 2, CZ + OV), (cyv1 - TH / 2, c1z)]
arc(p, c1y, c1z, R_C + TH / 2, 180, 270)
l1 = mesh_obj("P_arm12", profile_mesh("P_arm12", p), coll)
parts.append(l1)

foot = mesh_obj("P_foot", box_mesh("P_foot", -HALF_W, HALF_W,
                                   run_end, run_end + FOOT_T,
                                   cz1 - FOOT_H / 2, cz1 + FOOT_H / 2), coll)
parts.append(foot)
tab_origin = Vector((0.0, run_end + FOOT_T, cz1))   # glue-face centre (u)

# ---- L2: arch rim -> bend -> horizontal run -> into platform ------------------
c2y, c2z = cyv2 - R_C, cz2 + R_C
plat_back = py_a + TH                                # new platform back face
q = []
q.append((plat_back - OV * 2, cz2 - TH / 2))
q.append((c2y, cz2 - TH / 2))
arc(q, c2y, c2z, R_C + TH / 2, -90, 0)
q += [(cyv2 + TH / 2, CZ + OV), (cyv2 - TH / 2, CZ + OV), (cyv2 - TH / 2, c2z)]
arc(q, c2y, c2z, R_C - TH / 2, 0, -90)
q.append((plat_back - OV * 2, cz2 + TH / 2))
l2 = mesh_obj("P_arm45", profile_mesh("P_arm45", q), coll)
parts.append(l2)

# ---- platform (front face kept, thickened backwards) + ArUco pads -------------
plat = mesh_obj("P_platform", box_mesh("P_platform", -HALF_W, HALF_W,
                                       py_a, py_a + TH, pz_a, pz_b), coll)
parts.append(plat)

pad_layout = {   # name: (x, z, height_u)  - TR/BL/centre raised, TL/BR low
    "TL": (-PAD_OFF, pzc + PAD_OFF, PAD_LOW),
    "TR": (PAD_OFF, pzc + PAD_OFF, PAD_HIGH),
    "C": (0.0, pzc, PAD_HIGH),
    "BL": (-PAD_OFF, pzc - PAD_OFF, PAD_HIGH),
    "BR": (PAD_OFF, pzc - PAD_OFF, PAD_LOW),
}
markers_tab = {}
for name, (px, pz, h) in pad_layout.items():
    pad = mesh_obj(f"P_pad_{name}", box_mesh(
        f"P_pad_{name}", px - PAD_BASE / 2, px + PAD_BASE / 2,
        py_a - h, py_a + OV, pz - PAD_BASE / 2, pz + PAD_BASE / 2), coll)
    parts.append(pad)
    top = Vector((px, py_a - h, pz)) - tab_origin
    markers_tab[name] = [round(v * SCALE_MM, 3) for v in top]

# ---- union -> single print mesh ------------------------------------------------
base = parts[0]
for other in parts[1:]:
    mod = base.modifiers.new("u", 'BOOLEAN')
    mod.operation = 'UNION'
    mod.solver = 'EXACT'
    mod.object = other
    bpy.context.view_layer.objects.active = base
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.data.objects.remove(other, do_unlink=True)
base.name = "CarrierPrint"

bm = bmesh.new()
bm.from_mesh(base.data)
nm = [e for e in bm.edges if not e.is_manifold]
stats = (len(base.data.vertices), len(base.data.polygons), len(nm))
bm.free()

# ---- export ---------------------------------------------------------------------
os.makedirs(OUT_DIR, exist_ok=True)
for o in bpy.context.view_layer.objects:
    try:
        o.select_set(False)
    except RuntimeError:
        pass
base.select_set(True)
bpy.context.view_layer.objects.active = base
stl_path = os.path.join(OUT_DIR, "carrier_print.stl")
try:
    bpy.ops.wm.stl_export(filepath=stl_path, export_selected_objects=True,
                          global_scale=SCALE_MM)
except AttributeError:
    bpy.ops.export_mesh.stl(filepath=stl_path, use_selection=True,
                            global_scale=SCALE_MM)

meta = {
    "scale_mm_per_unit": SCALE_MM,
    "sheet_thickness_mm": TH * SCALE_MM,
    "foot_mm": {"w": 2 * HALF_W * SCALE_MM, "h": FOOT_H * SCALE_MM,
                "t": FOOT_T * SCALE_MM},
    "tab_frame": "origin = glue-face centre; +x right, +y into the model, +z up",
    "markers_tab_mm": markers_tab,
    "pad_base_mm": PAD_BASE * SCALE_MM,
    "pad_heights_mm": {"TL": 1.0, "TR": 8.0, "C": 8.0, "BL": 8.0, "BR": 1.0},
    "id_map": {"upper": {"TL": 0, "TR": 1, "C": 2, "BL": 3, "BR": 4},
               "lower": {"TL": 10, "TR": 11, "C": 12, "BL": 13, "BR": 14}},
    "marker_size_mm": 10.0,
}
with open(os.path.join(OUT_DIR, "carrier_meta.json"), "w") as fh:
    json.dump(meta, fh, indent=2)

print(f"carrier: verts={stats[0]} faces={stats[1]} non_manifold_edges={stats[2]}")
print(f"tab origin (u): {tuple(round(v, 3) for v in tab_origin)}")
print("markers in tab frame (mm):", json.dumps(markers_tab))
print("exported:", stl_path)
