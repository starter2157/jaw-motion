"""Blender-headless: carve an anterior tooth clip that conforms to a real scan.

Offline, reproducible replacement for the live-Blender attempt (2026-06-26 —
the interactive session proved the recipe but kept corrupting state). One
command in, one print-ready(ish) STL out:

    /Applications/Blender.app/Contents/MacOS/Blender --background --python \
        tools/make_conforming_clip.py -- \
        --scan data/IntraOral_JawTrack/2026-06-10_100_591-LowerJaw.ply \
        --out output/markers/clip_front_conforming_raw.stl \
        [--clearance 0.15] [--voxel 0.3] [--width 26 --depth 15 --height 11]

Recipe (each step exists because live testing showed it's required):
  1. import scan, APPLY TRANSFORM, recalc normals  — bmesh reads local coords;
     un-applied transforms were the root cause of "boolean carved nothing".
  2. auto-locate the anterior (incisor) region: crown band = top few mm of the
     arch; the anterior side is the y-extreme band whose crown points span the
     NARROWEST x range (incisors cluster at the midline; the posterior band
     contains both molar rows -> wide/bimodal x spread).
  3. duplicate scan -> voxel REMESH into a watertight solid (the raw intraoral
     scan is an open noisy shell; every boolean solver chokes on it directly).
  4. grow the solid by --clearance via a Displace-along-normals modifier so the
     printed cavity is loose by that much (0.15 mm default ≈ resin-printer fit).
  5. subtract it (EXACT boolean) from a clip block whose bottom sits below the
     crown tops -> teeth punch an open channel through the block = wearable.
  6. export STL. Post-process/verify with tools/verify_conforming_clip.py
     (largest component, watertightness, measured clearance, fit plot).
"""

import argparse
import sys

import bpy
import numpy as np
from mathutils import Vector


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--scan", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--clearance", type=float, default=0.15, help="cavity gap, mm")
    ap.add_argument("--voxel", type=float, default=0.3, help="remesh voxel size, mm")
    ap.add_argument("--width", type=float, default=26.0, help="clip x-span, mm")
    ap.add_argument("--depth", type=float, default=15.0, help="clip y-span, mm")
    ap.add_argument("--height", type=float, default=11.0, help="clip z-span, mm")
    ap.add_argument("--crown-band-mm", type=float, default=6.0)
    ap.add_argument("--seat-above-mm", type=float, default=2.0,
                    help="how far the block top sits above the crown tops")
    return ap.parse_args(argv)


def apply_all(obj) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)


def main() -> None:
    args = parse_args()
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)

    # 1. import + normalize
    bpy.ops.wm.ply_import(filepath=args.scan)
    scan = bpy.context.view_layer.objects.active or bpy.context.selected_objects[0]
    scan.name = "scan"
    apply_all(scan)
    import bmesh
    bm = bmesh.new(); bm.from_mesh(scan.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(scan.data); bm.free()

    # 2. anterior detection — in an OCCLUSAL-ALIGNED frame. Measured on the real
    #    scan: the occlusal plane is tilted vs the file axes, so a global z band
    #    selects one molar row instead of the crowns; PCA-align first (smallest
    #    variance axis = occlusal normal), then the incisors are simply the
    #    near-midline strip of the crown band (the U-bow — posterior rows sit
    #    far from the midline).
    V = np.array([v.co[:] for v in scan.data.vertices])
    c0 = V.mean(axis=0)
    Vc = V - c0
    _, e = np.linalg.eigh(Vc.T @ Vc / len(Vc))
    zax = e[:, 0] if e[2, 0] >= 0 else -e[:, 0]      # occlusal normal, pointing up-ish
    xax = e[:, 2] - zax * (e[:, 2] @ zax)
    xax /= np.linalg.norm(xax)
    yax = np.cross(zax, xax)
    B = np.stack([xax, yax, zax], axis=1)            # raw = c0 + B @ aligned
    A = Vc @ B                                        # aligned coords

    ztop = np.percentile(A[:, 2], 98)
    crowns = A[A[:, 2] > ztop - args.crown_band_mm]
    mx = (crowns[:, 0].min() + crowns[:, 0].max()) / 2.0
    strip = crowns[np.abs(crowns[:, 0] - mx) < 7.0]   # near-midline = incisor bow
    if len(strip) < 50:
        raise SystemExit("[clip] anterior strip too sparse — check scan orientation")
    cxA = float(np.median(strip[:, 0]))
    cyA = float(np.median(strip[:, 1]))
    ztA = float(np.percentile(strip[:, 2], 98))
    print(f"[clip] aligned frame: crowns={len(crowns)} strip={len(strip)} "
          f"anterior centre=({cxA:.1f}, {cyA:.1f}) crown top z={ztA:.1f}")

    # 3. watertight cutter
    bpy.ops.object.select_all(action="DESELECT")
    scan.select_set(True); bpy.context.view_layer.objects.active = scan
    bpy.ops.object.duplicate()
    cutter = bpy.context.view_layer.objects.active
    cutter.name = "cutter"
    rm = cutter.modifiers.new("rm", "REMESH")
    rm.mode = "VOXEL"; rm.voxel_size = args.voxel
    bpy.ops.object.modifier_apply(modifier="rm")

    # 4. clearance (Displace along normals grows the solid; skip when 0 so the
    #    step can be isolated while debugging boolean failures)
    if args.clearance > 0:
        disp = cutter.modifiers.new("clear", "DISPLACE")
        disp.mid_level = 0.0; disp.strength = args.clearance
        bpy.ops.object.modifier_apply(modifier="clear")
    print(f"[clip] cutter: {len(cutter.data.vertices)} verts, "
          f"voxel {args.voxel} mm + clearance {args.clearance} mm")

    # 5. clip block, bottom open so the teeth punch through. Built in the
    #    aligned frame (its "down" = true occlusal direction) then rotated back.
    czA = ztA + args.seat_above_mm - args.height / 2.0
    centre_raw = c0 + B @ np.array([cxA, cyA, czA])
    from mathutils import Matrix
    bpy.ops.mesh.primitive_cube_add(size=1, location=tuple(centre_raw))
    clip = bpy.context.view_layer.objects.active
    clip.name = "clip"
    clip.scale = (args.width, args.depth, args.height)
    clip.rotation_euler = Matrix(B.tolist()).to_euler()   # B's columns are the axes
    apply_all(clip)
    boo = clip.modifiers.new("fit", "BOOLEAN")
    boo.operation = "DIFFERENCE"; boo.solver = "EXACT"; boo.object = cutter
    bpy.ops.object.modifier_apply(modifier="fit")
    print(f"[clip] carved: {len(clip.data.vertices)} verts "
          "(hundreds+ = tooth detail; 8 = boolean failed)")

    # 6. export just the clip
    bpy.data.objects.remove(cutter, do_unlink=True)
    bpy.data.objects.remove(scan, do_unlink=True)
    bpy.ops.object.select_all(action="DESELECT")
    clip.select_set(True); bpy.context.view_layer.objects.active = clip
    bpy.ops.wm.stl_export(filepath=args.out, export_selected_objects=True,
                          global_scale=1.0, ascii_format=False)
    print(f"[clip] exported {args.out}")


if __name__ == "__main__":
    main()
