"""Merge Arm1+Arm2 -> "Arm12" and Arm4+Arm5 -> "Arm45": continuous L-pieces
with a smooth quarter-circle bend (centreline radius R_C) replacing the sharp
corner. Sheet thickness and every mating end are preserved:
  - Arm12: top end flush on Arm3's +y rim, other end hugs the tooth-cap dome.
  - Arm45: top end flush on Arm3's -y rim, other end flush on MarkerPlatform.
The bend's outer surface is tangent to the old outer faces, so the outer
envelope does not grow. Idempotent: measures the live scene; safe to re-run
before or after the merge has happened.
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

R_C = 1.0        # bend radius at the sheet centreline
HALF_W = 2.5     # every part spans x in [-2.5, 2.5]
SEG_BEND = 20    # quarter-arc resolution
SEG_DOME = 14    # resolution of the dome-hugging end

D = bpy.data.objects
if bpy.context.mode != 'OBJECT':
    bpy.ops.object.mode_set(mode='OBJECT')


def bbox(ob):
    pts = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    return ((min(p.y for p in pts), max(p.y for p in pts)),
            (min(p.z for p in pts), max(p.z for p in pts)))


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


def recentre(me):
    lo = Vector((min(v.co.x for v in me.vertices),
                 min(v.co.y for v in me.vertices),
                 min(v.co.z for v in me.vertices)))
    hi = Vector((max(v.co.x for v in me.vertices),
                 max(v.co.y for v in me.vertices),
                 max(v.co.z for v in me.vertices)))
    c = (lo + hi) / 2
    me.transform(Matrix.Translation(-c))
    return c


class Prof:
    """Profile assembler that drops duplicate consecutive points."""

    def __init__(self):
        self.pts = []

    def add(self, pts):
        for p in pts:
            if not self.pts or (abs(p[0] - self.pts[-1][0]) > 1e-6
                                or abs(p[1] - self.pts[-1][1]) > 1e-6):
                self.pts.append(p)

    def arc(self, cy, cz, r, a0_deg, a1_deg):
        a0, a1 = math.radians(a0_deg), math.radians(a1_deg)
        self.add([(cy + r * math.cos(a0 + (a1 - a0) * i / SEG_BEND),
                   cz + r * math.sin(a0 + (a1 - a0) * i / SEG_BEND))
                  for i in range(SEG_BEND + 1)])

    def close(self):
        if (abs(self.pts[0][0] - self.pts[-1][0]) < 1e-6
                and abs(self.pts[0][1] - self.pts[-1][1]) < 1e-6):
            self.pts.pop()
        return self.pts


def swap_merge(keep_name, other_name, new_name, me):
    """Put me into <keep_name>'s object (inheriting both parts' materials),
    rename it <new_name>, delete <other_name>."""
    keep = D[keep_name] if keep_name in D else D[new_name]
    mats = list(keep.data.materials)
    if other_name in D:
        other = D[other_name]
        mats += [m for m in other.data.materials if m not in mats]
        me_old_other = other.data
        bpy.data.objects.remove(other, do_unlink=True)
        if me_old_other.users == 0:
            bpy.data.meshes.remove(me_old_other)
    for m in mats:
        me.materials.append(m)
    origin = recentre(me)
    old = keep.data
    keep.data = me
    keep.location = origin
    keep.rotation_euler = (0.0, 0.0, 0.0)
    keep.scale = (1.0, 1.0, 1.0)
    if old.users == 0:
        bpy.data.meshes.remove(old)
    keep.name = new_name
    return keep


# ---- live measurements -------------------------------------------------------
(y3a, y3b), (z3a, _) = bbox(D["Arm3"])          # arch rims: y extents, bottom z
th = (bbox(D["Arm2"])[0][1] - bbox(D["Arm2"])[0][0]) if "Arm2" in D else 0.4
(_, ypb) = bbox(D["MarkerPlatform"])[0][0], bbox(D["MarkerPlatform"])[0][1]

z0h1 = bbox(D["Arm1"] if "Arm1" in D else D["Arm12"])[1][0]   # L1 horiz bottom
z0h2 = bbox(D["Arm5"] if "Arm5" in D else D["Arm45"])[1][0]   # L2 horiz bottom
z1h1, z1h2 = z0h1 + th, z0h2 + th

cap1, cap2, cap3 = D["ToothCap1"], D["ToothCap2"], D["ToothCap3"]
cap_th = bbox(cap3)[0][1] - bbox(cap3)[0][0]
cyc, czc = cap2.location.y, cap2.location.z
Rc_out = abs(cap1.location.y - cap3.location.y) / 2 + cap_th / 2
dome_y = lambda z: cyc - math.sqrt(max(Rc_out ** 2 - (z - czc) ** 2, 0.0))
assert z1h1 <= czc + Rc_out + 1e-6, "L1 horizontal band reaches above the cap dome"

R_I, R_O = R_C - th / 2, R_C + th / 2

# ---- L1 = Arm1 + Arm2 (bend: heading -y -> heading +z) -----------------------
cyv1 = y3b - th / 2                 # vertical segment centreline
c1y, c1z = cyv1 + R_C, (z0h1 + th / 2) + R_C
assert c1z <= z3a + 1e-6, "L1 bend does not fit below the arch rim"
assert c1y <= dome_y(z1h1) - 1e-6, "L1 bend collides with the cap dome"

p = Prof()
p.add([(c1y, z0h1), (dome_y(z0h1), z0h1)])                    # bottom edge
p.add([(dome_y(z0h1 + (z1h1 - z0h1) * i / SEG_DOME),
        z0h1 + (z1h1 - z0h1) * i / SEG_DOME) for i in range(SEG_DOME + 1)])
p.add([(c1y, z1h1)])                                          # top edge back
p.arc(c1y, c1z, R_I, -90, -180)                               # inner bend
p.add([(y3b, z3a), (y3b - th, z3a), (y3b - th, c1z)])         # end + outer face
p.arc(c1y, c1z, R_O, 180, 270)                                # outer bend
arm12 = swap_merge("Arm1", "Arm2", "Arm12", profile_mesh("Arm12", p.close()))

# ---- L2 = Arm4 + Arm5 (bend: heading -z -> heading -y) -----------------------
cyv2 = y3a + th / 2
c2y, c2z = cyv2 - R_C, (z0h2 + th / 2) + R_C
assert c2z <= z3a + 1e-6, "L2 bend does not fit below the arch rim"
assert c2y >= ypb + 1e-6, "L2 bend collides with the MarkerPlatform"

q = Prof()
q.add([(ypb, z0h2), (c2y, z0h2)])                             # bottom edge
q.arc(c2y, c2z, R_O, -90, 0)                                  # outer bend
q.add([(y3a + th, z3a), (y3a, z3a), (y3a, c2z)])              # up, end, down
q.arc(c2y, c2z, R_I, 0, -90)                                  # inner bend
q.add([(ypb, z1h2)])                                          # top edge to platform
arm45 = swap_merge("Arm4", "Arm5", "Arm45", profile_mesh("Arm45", q.close()))

# ---- shading ------------------------------------------------------------------
for o in bpy.context.view_layer.objects:
    try:
        o.select_set(False)
    except RuntimeError:
        pass
for o in (arm12, arm45):
    o.select_set(True)
bpy.context.view_layer.objects.active = arm12
try:
    bpy.ops.object.shade_auto_smooth(angle=math.radians(35))
except Exception as exc:
    print("shading skipped:", exc)

# ---- audit --------------------------------------------------------------------
(_, (za12, zb12)) = bbox(arm12)
(_, (za45, zb45)) = bbox(arm45)
print(f"Arm12: bend centre ({c1y:.3f},{c1z:.3f}) R_c={R_C} th={th:.3f} "
      f"top@z={zb12:.3f} (arch rim {z3a:.3f}) bottom@z={za12:.3f} (was {z0h1:.3f})")
print(f"Arm45: bend centre ({c2y:.3f},{c2z:.3f}) R_c={R_C} "
      f"top@z={zb45:.3f} (arch rim {z3a:.3f}) bottom@z={za45:.3f} (was {z0h2:.3f})")
print(f"flush: Arm12|arch rim y[{y3b - th:.3f},{y3b:.3f}] ; dome-hug end kept ; "
      f"Arm45|arch rim y[{y3a:.3f},{y3a + th:.3f}] ; platform face y={ypb:.3f}")
