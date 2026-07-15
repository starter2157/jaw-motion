"""Set the Arm3 arch radius (the big U bend between Arm12 and Arm45).

Edit R_CENTER below — the sheet-centreline radius:
  - current design: 1.452 (legs 2.904 apart centre-to-centre)
  - sane range with the R=1.0 L-bends and current heights: ~0.5 .. 1.6
    (too large -> the rims drop below the Arm12 bend; the script stops
     with a clear message rather than building a broken chain)

What stays fixed: the U's centre (CY) and the apex height. What moves:
both legs slide symmetrically to the new spacing, then the two L-pieces
(Arm12 / Arm45) are rebuilt via blender_build_arm_l.py so every joint —
arch rims, dome hug, platform face — stays flush.

Run inside Blender (Scripting tab) or via the MCP socket. Idempotent.
"""
import math

import bmesh
import bpy
from mathutils import Vector

R_CENTER = 1.452   # <-- EDIT ME: new centreline radius
ARM_L_BUILDER = ("/Users/st/Documents/Project/Intern/JawTracking/"
                 "CG-Soup-for-Digital-Dentistry/tools/blender_build_arm_l.py")

HALF_W, SEG_ARCH, TH = 2.5, 32, 0.4


def bbox(ob):
    pts = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    return ((min(p.y for p in pts), max(p.y for p in pts)),
            (min(p.z for p in pts), max(p.z for p in pts)))


arch = bpy.data.objects["Arm3"]
(y3a, y3b), (_, apex) = bbox(arch)          # keep apex = total height
CY = (y3a + y3b) / 2                        # keep the U centred
R_IN, R_OUT = R_CENTER - TH / 2, R_CENTER + TH / 2
CZ = apex - R_OUT                           # new rim height

z0h1 = bbox(bpy.data.objects["Arm12"])[1][0]
need = (z0h1 + TH / 2) + 1.0                # Arm12 L-bend centre height
assert need <= CZ + 1e-6, (f"R_CENTER={R_CENTER} too large: rim z={CZ:.3f} "
                           f"drops below the Arm12 bend (needs >= {need:.3f})")
assert R_CENTER > TH, "R_CENTER too small: the legs would overlap"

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
last = 4 * SEG_ARCH
faces.append([last, last + 2, last + 3, last + 1])

me = bpy.data.meshes.new("Arm3_arch")
me.from_pydata(verts, [], faces)
me.validate()
bm = bmesh.new()
bm.from_mesh(me)
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
bm.to_mesh(me)
bm.free()

old = arch.data
for mat in old.materials:
    me.materials.append(mat)
arch.data = me
arch.location = (0.0, CY, CZ)
arch.rotation_euler = (0.0, 0.0, 0.0)
arch.scale = (1.0, 1.0, 1.0)
if old.users == 0:
    bpy.data.meshes.remove(old)
print(f"Arm3 rebuilt: R_centre={R_CENTER:.3f}  rims at z={CZ:.3f}  "
      f"apex z={apex:.3f}  legs now {2 * R_CENTER:.3f} apart")

# re-flush both L-pieces around the new rims
with open(ARM_L_BUILDER, encoding="utf-8") as fh:
    exec(compile(fh.read(), ARM_L_BUILDER, "exec"), {"__name__": "__main__"})
print("Arm12 / Arm45 re-flushed to the new rims")
