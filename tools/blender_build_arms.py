"""Rebuild the carrier arms in the open .blend (JawMotion Pattern-2 carrier design).

- Arm2/3/4 (Cube.004/.005/.006): second U — two straight 0.4 legs + half-circle
  arch, same construction as the tooth cap, same footprint and overall height.
- Arm1 (Cube.003): connector tooth-cap <-> U. Keeps its z-band, width and
  thickness; its cap-side end is trimmed to the cap dome's outer curve so it
  hugs the arch with zero gap.
- Arm5 (Cube.007): connector U <-> MarkerPlatform, cut exactly flush to both.
- Renames Cube.00x -> Arm1..Arm5. MarkerPlatform and the tooth cap are untouched.

Every joint is flush by construction. Idempotent: all measurements are taken
from the live scene, so it is safe to re-run. Run from Blender's Scripting tab
(Open -> Run Script) or via the Blender MCP bridge.
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

HALF_W = 2.5      # every part spans x in [-2.5, 2.5]
SEG_ARCH = 32     # arch resolution
SEG_END = 14      # resolution of Arm1's dome-hugging end

D = bpy.data.objects


def get(*names):
    for n in names:
        if n in D:
            return D[n]
    raise KeyError(f"none of {names} found in scene")


def bbox(ob):
    pts = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    return ((min(p.x for p in pts), max(p.x for p in pts)),
            (min(p.y for p in pts), max(p.y for p in pts)),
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
    """Closed (y, z) profile polygon -> solid extruded across x = +-HALF_W."""
    m = len(prof)
    verts = [(-HALF_W, y, z) for y, z in prof] + [(HALF_W, y, z) for y, z in prof]
    faces = [[i, (i + 1) % m, m + (i + 1) % m, m + i] for i in range(m)]
    faces.append(list(range(m - 1, -1, -1)))
    faces.append(list(range(m, 2 * m)))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    return finish(me)


def box_mesh(name, y0, y1, z0, z1):
    return profile_mesh(name, [(y0, z0), (y1, z0), (y1, z1), (y0, z1)])


def arch_mesh(name, r_in, r_out):
    """Half-annulus ribbon (local coords, centre at origin, apex up +z)."""
    verts, faces = [], []
    for i in range(SEG_ARCH + 1):
        t = math.pi * i / SEG_ARCH
        c, s = math.cos(t), math.sin(t)
        verts += [(-HALF_W, r_in * c, r_in * s), (HALF_W, r_in * c, r_in * s),
                  (-HALF_W, r_out * c, r_out * s), (HALF_W, r_out * c, r_out * s)]
    for i in range(SEG_ARCH):
        b, n = 4 * i, 4 * (i + 1)
        faces += [[b + 2, b + 3, n + 3, n + 2],   # outer surface
                  [b, n, n + 1, b + 1],           # inner surface
                  [b, b + 2, n + 2, n],           # side x=-HALF_W
                  [b + 1, n + 1, n + 3, b + 3]]   # side x=+HALF_W
    faces.append([0, 1, 3, 2])                    # rim -> leg on +y side
    last = 4 * SEG_ARCH
    faces.append([last, last + 2, last + 3, last + 1])  # rim -> leg on -y side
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


def swap(ob, me, origin=None):
    """Replace ob's mesh (keeps materials); origin defaults to the new bbox centre."""
    if origin is None:
        origin = recentre(me)
    old = ob.data
    for mat in old.materials:
        me.materials.append(mat)
    ob.data = me
    ob.location = origin
    ob.rotation_euler = (0.0, 0.0, 0.0)
    ob.scale = (1.0, 1.0, 1.0)
    if old.users == 0:
        bpy.data.meshes.remove(old)


# ---- resolve objects (works before and after renaming) ----------------------
arm1 = get("Arm1", "Cube.003")
arm2 = get("Arm2", "Cube.004")
arm3 = get("Arm3", "Cube.005")
arm4 = get("Arm4", "Cube.006")
arm5 = get("Arm5", "Cube.007")
plat = get("MarkerPlatform")
cap1, cap2, cap3 = D["ToothCap1"], D["ToothCap2"], D["ToothCap3"]

# ---- live measurements -------------------------------------------------------
(_, (y2a, y2b), (z2a, z2b)) = bbox(arm2)   # riser leg
(_, (y4a, y4b), (z4a, z4b)) = bbox(arm4)   # front leg
(_, (y1a, y1b), (z1a, z1b)) = bbox(arm1)   # cap connector
(_, (y5a, y5b), (z5a, z5b)) = bbox(arm5)   # platform connector
(_, (ypa, ypb), _) = bbox(plat)
apex = max(z2b, z4b, bbox(arm3)[2][1])     # preserve the assembly's total height

th = ((y2b - y2a) + (y4b - y4a)) / 2       # live sheet thickness (0.4)
cy2, cy4 = (y2a + y2b) / 2, (y4a + y4b) / 2
CY, RC = (cy2 + cy4) / 2, abs(cy2 - cy4) / 2
R_IN, R_OUT = RC - th / 2, RC + th / 2
CZ = apex - R_OUT                          # arch centre = new top of both legs

# cap dome parameters (for Arm1's curved end)
cap_th = bbox(cap3)[1][1] - bbox(cap3)[1][0]
cyc, czc = cap2.location.y, cap2.location.z
Rc_out = abs(cap1.location.y - cap3.location.y) / 2 + cap_th / 2
assert z1b <= czc + Rc_out + 1e-6, "Arm1 z-band reaches above the cap dome apex"

# ---- Arm2 / Arm4: straight legs, flat joint ends, tops at the arch rim ------
swap(arm2, box_mesh("Arm2_leg", y2a, y2b, z2a, CZ))
swap(arm4, box_mesh("Arm4_leg", y4a, y4b, z4a, CZ))

# ---- Arm3: half-circle arch spanning leg centreline to leg centreline -------
swap(arm3, arch_mesh("Arm3_arch", R_IN, R_OUT), Vector((0.0, CY, CZ)))

# ---- Arm1: cap connector, dome-hugging end (zero-gap against the cap arch) --
prof = [(y2b, z1a)]
for i in range(SEG_END + 1):
    z = z1a + (z1b - z1a) * i / SEG_END
    y = cyc - math.sqrt(max(Rc_out ** 2 - (z - czc) ** 2, 0.0))
    prof.append((y, z))
prof.append((y2b, z1b))
swap(arm1, profile_mesh("Arm1_conn", prof))

# ---- Arm5: platform connector, exact flush to both neighbours ---------------
standing = abs(z5b - z4a) < 0.05           # does Arm4 stand on Arm5's top face?
if (ypa + ypb) / 2 < cy4:                  # platform in front of the leg (-y)
    yA, yB = ypb, (y4b if standing else y4a)
else:                                      # platform behind the leg (+y)
    yA, yB = (y4a if standing else y4b), ypa
swap(arm5, box_mesh("Arm5_conn", min(yA, yB), max(yA, yB), z5a, z5b))

# ---- rename to the shared vocabulary ----------------------------------------
for ob, name in ((arm1, "Arm1"), (arm2, "Arm2"), (arm3, "Arm3"),
                 (arm4, "Arm4"), (arm5, "Arm5")):
    if ob.name != name:
        ob.name = name

# ---- smooth shading on the rebuilt parts -------------------------------------
for o in bpy.context.view_layer.objects:
    try:
        o.select_set(False)
    except RuntimeError:
        pass
for o in (arm1, arm2, arm3, arm4, arm5):
    o.select_set(True)
bpy.context.view_layer.objects.active = arm1
try:
    bpy.ops.object.shade_auto_smooth(angle=math.radians(35))
except Exception as exc:  # older/newer Blender: keep flat shading rather than fail
    print("shading skipped:", exc)

# ---- joint audit --------------------------------------------------------------
print(f"U (Arm2|Arm3|Arm4): legs y={cy2:.3f}/{cy4:.3f}  R_in/out={R_IN:.3f}/{R_OUT:.3f}  "
      f"arch centre z={CZ:.3f}  apex z={CZ + R_OUT:.3f} (before: {apex:.3f})")
print(f"Arm1: from Arm2 face y={y2b:.3f} to cap dome (R={Rc_out:.3f} @ y={cyc:.3f}, z={czc:.3f}), "
      f"z-band [{z1a:.3f}, {z1b:.3f}] kept")
print(f"Arm5: {'standing-on' if standing else 'side-butt'} joint, y span "
      f"[{min(yA, yB):.3f}, {max(yA, yB):.3f}], z-band [{z5a:.3f}, {z5b:.3f}] kept")
print("flush joints: cap-dome|Arm1 (curved, zero gap) ; Arm1|Arm2 face ; "
      "Arm2|Arm3 rim ; Arm3|Arm4 rim ; Arm4|Arm5 ; Arm5|MarkerPlatform face")
