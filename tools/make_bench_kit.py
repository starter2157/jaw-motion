"""Generate the bench accuracy-test print kit from the real intraoral scans.

Outputs (output/bench_print/):
  lower_model.stl   solid lower jaw + pedestal plate + 4 bite-zero posts + carrier boss/recess
  upper_model.stl   solid upper jaw (teeth down) + pedestal plate + carrier boss/recess
  coupon_{1,2,5,10}mm.stl   shim coupons (print >=6 of each; verify with caliper)
  riser.stl         riser block (print 2) so the lower carrier platform clears the table
  carrier_markers_bench.json   ArUco id -> xyz (mm) in the bench frame at the zero pose
                               (feed to run_pipeline --marker-mode aruco --dental-markers ...)
  bench_meta.json   transforms + fixture numbers for the protocol

Bench frame W = the lower scan's own coordinate frame (anterior = -y, up = +z).
Zero pose = upper pedestal resting directly on the 4 posts (2 mm tooth clearance
designed in). Shim tests: coupons of known thickness on the posts lift the upper
assembly by exactly that amount (+z translation) = ground truth.

Requires the carrier meta from tools/blender_finalize_carrier.py (run it first).
Run: /opt/miniconda3/envs/dent/bin/python tools/make_bench_kit.py \
         [--upper X-UpperJaw.ply --lower X-LowerJaw.ply] [--separate-frames]

--separate-frames: the two scans are NOT bite-aligned (e.g. the 2026-06-10 pair);
x/y is then re-centred by bounding box. Default assumes an exocad-style occluded
pair and preserves the scanner's x/y alignment.
"""
import argparse
import json
import os

import numpy as np
import trimesh

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data/IntraOral_JawTrack")
OUT = os.path.join(ROOT, "output/bench_print")

PITCH = 0.45          # voxel pitch (mm) for solidifying the open scan shells
CLEAR = 2.0           # tooth clearance at the zero pose (mm)
PLATE_T = 8.0         # pedestal plate thickness
MARGIN = 8.0          # plate margin around the combined model footprint
POST_D = 10.0         # bite-zero post diameter
POST_INSET = 9.0      # post centre inset from plate corners
BOSS_W, BOSS_H, BOSS_T = 44.0, 22.0, 8.0   # carrier mounting boss
FOOT_W, FOOT_H, FOOT_T = 35.0, 14.0, 3.5   # carrier glue foot (from finalize script)
REC_CLEAR, REC_DEPTH = 0.5, 1.2            # recess clearance + depth
COUPONS = (1.0, 2.0, 5.0, 10.0)
COUPON_SIDE = 18.0
RISER = (40.0, 25.0, 75.0)                 # riser block w x d x h


def box(extents, center):
    b = trimesh.creation.box(extents=extents)
    b.apply_translation(center)
    return b


def solidify(mesh, teeth_up: bool):
    """Open intraoral shell -> printable solid via voxel column fill."""
    vg = mesh.voxelized(PITCH)
    occ = vg.matrix.copy()
    nx, ny, nz = occ.shape
    zi = np.arange(nz)
    solid = np.zeros_like(occ)
    any_col = occ.any(axis=2)
    if teeth_up:
        colmax = np.where(any_col, occ.shape[2] - 1 - np.argmax(occ[:, :, ::-1], axis=2), -1)
        solid = zi[None, None, :] <= colmax[:, :, None]
    else:
        colmin = np.where(any_col, np.argmax(occ, axis=2), nz)
        solid = zi[None, None, :] >= colmin[:, :, None]
    solid &= any_col[:, :, None]
    out = trimesh.voxel.VoxelGrid(solid, transform=vg.transform).marching_cubes
    # marching_cubes may return voxel-index coords; force world mm if so
    if np.linalg.norm(out.bounds.mean(axis=0) - mesh.bounds.mean(axis=0)) > 5.0:
        out.apply_transform(vg.transform)
    assert np.linalg.norm(out.bounds.mean(axis=0) - mesh.bounds.mean(axis=0)) < 5.0, \
        f"solidified mesh misplaced: {out.bounds} vs scan {mesh.bounds}"
    trimesh.smoothing.filter_taubin(out, iterations=5)
    return out


def union(meshes):
    return trimesh.boolean.union(meshes, engine="manifold")


def cyl(d, h, center):
    c = trimesh.creation.cylinder(radius=d / 2, height=h, sections=48)
    c.apply_translation(center)
    return c


def build_mini(meta):
    """Minimal P2 rig: no tooth models at all — two small carrier stands.

    Bottom stand: plate + carrier boss/recess + 3 coupon posts.
    Top stand: plate + boss/recess + counterweight ridge (sized to balance the
    carrier's forward overhang; the rubber band is still mandatory). The top
    stand rests freely on the posts/coupons — placement by eye is fine: any
    constant offset only shifts the reported zero and cancels in the deltas.
    Coupons on the 3 posts lift the top stand by exactly their thickness.
    """
    PW, PD, PT = 70.0, 55.0, 10.0     # plate footprint / thickness
    SPAN = 26.0                       # post height = zero-pose separation
    y0 = -PD / 2                      # front face (anterior, toward camera)
    post_xy = [(-23.0, y0 + 7), (23.0, y0 + 7), (0.0, PD / 2 - 7)]

    bottom = [box((PW, PD, PT), (0, 0, -PT / 2))]
    bottom += [cyl(POST_D, SPAN, (px, py, SPAN / 2)) for px, py in post_xy]
    bottom.append(box((BOSS_W, BOSS_T + 2.0, BOSS_H), (0, y0 - BOSS_T / 2 + 1.0, -BOSS_H / 2)))

    top = [box((PW, PD, PT), (0, 0, SPAN + PT / 2))]
    top.append(box((PW, 12.0, 16.0), (0, PD / 2 - 6.0, SPAN + PT + 8.0)))   # ridge
    top.append(box((BOSS_W, BOSS_T + 2.0, BOSS_H), (0, y0 - BOSS_T / 2 + 1.0, SPAN + BOSS_H / 2)))

    boss_face_y = y0 - BOSS_T
    rec_floor_y = boss_face_y + REC_DEPTH
    lo_cz, up_cz = -BOSS_H / 2, SPAN + BOSS_H / 2

    def recess(cz):
        return box((FOOT_W + REC_CLEAR, REC_DEPTH + 0.01, FOOT_H + REC_CLEAR),
                   (0.0, boss_face_y + REC_DEPTH / 2, cz))

    print("boolean union mini stands...")
    bot_asm = trimesh.boolean.difference([union(bottom), recess(lo_cz)], engine="manifold")
    top_asm = trimesh.boolean.difference([union(top), recess(up_cz)], engine="manifold")

    m_tab = {k: np.array(v) for k, v in meta["markers_tab_mm"].items()}
    R_up = np.diag([-1.0, 1.0, -1.0])
    markers = {"lower": {}, "upper": {}}
    for name, v in m_tab.items():
        markers["lower"][str(meta["id_map"]["lower"][name])] = \
            [round(x, 3) for x in (v + np.array([0.0, rec_floor_y, lo_cz]))]
        markers["upper"][str(meta["id_map"]["upper"][name])] = \
            [round(x, 3) for x in (R_up @ v + np.array([0.0, rec_floor_y, up_cz]))]
    with open(os.path.join(OUT, "carrier_markers_bench.json"), "w") as fh:
        json.dump({"upper": markers["upper"], "lower": markers["lower"]}, fh, indent=2)

    for t in COUPONS:
        box((COUPON_SIDE, COUPON_SIDE, t), (0, 0, t / 2)).export(
            os.path.join(OUT, f"coupon_{int(t)}mm.stl"))
    box(RISER, (0, 0, RISER[2] / 2)).export(os.path.join(OUT, "riser.stl"))
    bot_asm.export(os.path.join(OUT, "mini_stand_lower.stl"))
    top_asm.export(os.path.join(OUT, "mini_stand_upper.stl"))

    zs = [v[2] for arch in markers.values() for v in arch.values()]
    bench_meta = {
        "mode": "mini (no tooth models; carrier stands only; P2 bench)",
        "frame": "W = bottom plate frame; origin at plate-top centre; camera side = -y",
        "post_height_mm": SPAN, "post_xy": [[round(a, 1), round(b, 1)] for a, b in post_xy],
        "coupons_per_step": 3,
        "stability": "counterweight ridge + rubber band; top stand rests freely on the posts",
        "recess_floor_y": round(rec_floor_y, 3),
        "tab_pose_lower": {"t": [0.0, round(rec_floor_y, 3), lo_cz], "R": "identity"},
        "tab_pose_upper": {"t": [0.0, round(rec_floor_y, 3), up_cz], "R": "rotY(pi)"},
        "marker_z_span_mm": [round(min(zs), 1), round(max(zs), 1)],
        "shim_truth": "coupon thickness t on all 3 posts => top stand translates (0,0,+t)",
        "riser_note": "place risers under the FRONT half of the bottom plate",
    }
    with open(os.path.join(OUT, "bench_meta.json"), "w") as fh:
        json.dump(bench_meta, fh, indent=2)

    for name, m in (("mini_stand_lower", bot_asm), ("mini_stand_upper", top_asm)):
        print(f"{name}: watertight={m.is_watertight} faces={len(m.faces)} "
              f"size={np.round(m.extents, 1).tolist()} vol={m.volume / 1000:.0f}cm3")
    print("marker z span (mm):", bench_meta["marker_z_span_mm"],
          "-> camera ~25 cm (mini rig fits the closer frame)")
    print("wrote:", sorted(os.listdir(OUT)))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--upper", default=os.path.join(DATA, "2026-06-10_100_591-UpperJaw.ply"))
    ap.add_argument("--lower", default=os.path.join(DATA, "2026-06-10_100_591-LowerJaw.ply"))
    ap.add_argument("--separate-frames", action="store_true",
                    help="scans are not bite-aligned: re-centre x/y by bounding box")
    ap.add_argument("--generic", action="store_true",
                    help="no scan files: build bare fixture plates to glue an "
                         "existing physical model onto (P2 bench only)")
    ap.add_argument("--mini", action="store_true",
                    help="no tooth models at all: minimal carrier stands + "
                         "3-post coupon mechanism (fastest path to numbers)")
    ap.add_argument("--footprint", type=float, nargs=2, default=(90.0, 80.0),
                    metavar=("W", "D"), help="generic plate footprint (mm)")
    ap.add_argument("--lower-height", type=float, default=40.0,
                    help="generic: measured height of the physical lower model (mm)")
    ap.add_argument("--upper-height", type=float, default=40.0,
                    help="generic: measured height of the physical upper model (mm)")
    ap.add_argument("--gap", type=float, default=5.0,
                    help="generic: tooth gap at the zero pose (mm)")
    args = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "carrier_meta.json")) as fh:
        meta = json.load(fh)

    if args.mini:
        build_mini(meta)
        return

    if args.generic:
        lo = up = None
        T_upper_zero = None
        fw, fd = args.footprint
        x0, x1, y0, y1 = -fw / 2, fw / 2, -fd / 2, fd / 2
        zpl_top = 0.0                     # glue the physical lower model here
        zpu_bot = args.lower_height + args.gap + args.upper_height
        print(f"generic fixture: footprint {fw:.0f}x{fd:.0f} mm, models "
              f"{args.lower_height:.0f}+{args.upper_height:.0f} mm, gap {args.gap:.0f} "
              f"-> post span {zpu_bot:.1f} mm")
    else:
        lower = trimesh.load(args.lower, process=False)
        upper = trimesh.load(args.upper, process=False)

        print("solidifying lower...")
        lo = solidify(lower, teeth_up=True)
        print("  lower solid:", len(lo.faces), "faces, watertight", lo.is_watertight)
        print("solidifying upper...")
        up = solidify(upper, teeth_up=False)
        print("  upper solid:", len(up.faces), "faces, watertight", up.is_watertight)

        # ---- zero-pose placement of the upper (pure translation) ---------------
        lb, ub = lo.bounds, up.bounds
        if args.separate_frames:
            dx = (lb[0][0] + lb[1][0]) / 2 - (ub[0][0] + ub[1][0]) / 2
            dy = (lb[0][1] + lb[1][1]) / 2 - (ub[0][1] + ub[1][1]) / 2
        else:
            dx = dy = 0.0    # bite-aligned input: keep the scanner's x/y alignment
        dz = (lb[1][2] + CLEAR) - ub[0][2]
        up.apply_translation([dx, dy, dz])
        T_upper_zero = [dx, dy, dz]
        ub = up.bounds

        # ---- shared plate footprint ---------------------------------------------
        x0 = min(lb[0][0], ub[0][0]) - MARGIN
        x1 = max(lb[1][0], ub[1][0]) + MARGIN
        y0 = min(lb[0][1], ub[0][1]) - MARGIN
        y1 = max(lb[1][1], ub[1][1]) + MARGIN
        zpl_top = lb[0][2]                # lower plate top = lower model bottom
        zpu_bot = ub[1][2]                # upper plate bottom = upper model top

    lower_plate = box((x1 - x0, y1 - y0, PLATE_T),
                      ((x0 + x1) / 2, (y0 + y1) / 2, zpl_top - PLATE_T / 2))
    upper_plate = box((x1 - x0, y1 - y0, PLATE_T),
                      ((x0 + x1) / 2, (y0 + y1) / 2, zpu_bot + PLATE_T / 2))

    # ---- 4 bite-zero posts on the lower plate ------------------------------------
    posts = []
    post_xy = [(x0 + POST_INSET, y0 + POST_INSET), (x1 - POST_INSET, y0 + POST_INSET),
               (x0 + POST_INSET, y1 - POST_INSET), (x1 - POST_INSET, y1 - POST_INSET)]
    post_h = zpu_bot - zpl_top
    for px, py in post_xy:
        c = trimesh.creation.cylinder(radius=POST_D / 2, height=post_h, sections=48)
        c.apply_translation([px, py, zpl_top + post_h / 2])
        posts.append(c)

    # ---- carrier bosses (anterior faces) + foot recesses --------------------------
    # lower boss: top flush with plate top, extends downward
    lob_c = (0.0, y0 - BOSS_T / 2, zpl_top - BOSS_H / 2)
    lower_boss = box((BOSS_W, BOSS_T + 2.0, BOSS_H),
                     (lob_c[0], lob_c[1] + 1.0, lob_c[2]))   # +2/+1: overlap into plate
    # upper boss: bottom flush with upper plate bottom, extends upward
    upper_boss = box((BOSS_W, BOSS_T + 2.0, BOSS_H),
                     (0.0, y0 - BOSS_T / 2 + 1.0, zpu_bot + BOSS_H / 2))

    def recess(center_y_face, cz):
        return box((FOOT_W + REC_CLEAR, REC_DEPTH + 0.01, FOOT_H + REC_CLEAR),
                   (0.0, center_y_face + REC_DEPTH / 2, cz))

    boss_face_y = y0 - BOSS_T                     # front face of both bosses
    lo_rec_cz = zpl_top - BOSS_H / 2
    up_rec_cz = zpu_bot + BOSS_H / 2
    lower_recess = recess(boss_face_y, lo_rec_cz)
    upper_recess = recess(boss_face_y, up_rec_cz)

    print("boolean union lower assembly...")
    lower_asm = union(([lo] if lo is not None else []) + [lower_plate, *posts, lower_boss])
    lower_asm = trimesh.boolean.difference([lower_asm, lower_recess], engine="manifold")
    print("boolean union upper assembly...")
    upper_asm = union(([up] if up is not None else []) + [upper_plate, upper_boss])
    upper_asm = trimesh.boolean.difference([upper_asm, upper_recess], engine="manifold")

    # ---- carrier tab poses -> marker positions in W at the zero pose --------------
    rec_floor_y = boss_face_y + REC_DEPTH
    m_tab = {k: np.array(v) for k, v in meta["markers_tab_mm"].items()}
    p_low = np.array([0.0, rec_floor_y, lo_rec_cz])
    p_up = np.array([0.0, rec_floor_y, up_rec_cz])
    R_low = np.diag([1.0, 1.0, 1.0])
    R_up = np.diag([-1.0, 1.0, -1.0])            # flipped 180 deg about y
    markers = {"lower": {}, "upper": {}}
    for name, v in m_tab.items():
        markers["lower"][str(meta["id_map"]["lower"][name])] = \
            [round(x, 3) for x in (R_low @ v + p_low)]
        markers["upper"][str(meta["id_map"]["upper"][name])] = \
            [round(x, 3) for x in (R_up @ v + p_up)]
    with open(os.path.join(OUT, "carrier_markers_bench.json"), "w") as fh:
        json.dump({"upper": markers["upper"], "lower": markers["lower"]}, fh, indent=2)

    # ---- coupons + risers -----------------------------------------------------------
    for t in COUPONS:
        box((COUPON_SIDE, COUPON_SIDE, t), (0, 0, t / 2)).export(
            os.path.join(OUT, f"coupon_{int(t)}mm.stl"))
    box(RISER, (0, 0, RISER[2] / 2)).export(os.path.join(OUT, "riser.stl"))

    lname = "lower_fixture" if args.generic else "lower_model"
    uname = "upper_fixture" if args.generic else "upper_model"
    lower_asm.export(os.path.join(OUT, f"{lname}.stl"))
    upper_asm.export(os.path.join(OUT, f"{uname}.stl"))

    all_marker_z = [v[2] for arch in markers.values() for v in arch.values()]
    bench_meta = {
        "mode": "generic-fixture (glue physical models; P2 bench only)" if args.generic
                else "from-scans",
        "source_scans": None if args.generic else {
            "upper": os.path.basename(args.upper),
            "lower": os.path.basename(args.lower),
            "bite_aligned_input": not args.separate_frames},
        "frame": ("W = lower plate frame; origin at plate-top centre; anterior = -y"
                  if args.generic else
                  "W = lower scan coords; anterior = -y; up = +z; zero pose = posts touching"),
        "T_upper_zero_translation_mm": None if T_upper_zero is None else
                                       [round(v, 3) for v in T_upper_zero],
        "tooth_clearance_mm": CLEAR,
        "post_height_mm": round(post_h, 2),
        "post_xy": [[round(a, 1), round(b, 1)] for a, b in post_xy],
        "recess_floor_y": round(rec_floor_y, 3),
        "tab_pose_lower": {"t": [0.0, round(rec_floor_y, 3), round(lo_rec_cz, 3)], "R": "identity"},
        "tab_pose_upper": {"t": [0.0, round(rec_floor_y, 3), round(up_rec_cz, 3)], "R": "rotY(pi)"},
        "marker_z_span_mm": [round(min(all_marker_z), 1), round(max(all_marker_z), 1)],
        "shim_truth": "coupon of thickness t => upper assembly translates (0,0,+t) in W",
    }
    with open(os.path.join(OUT, "bench_meta.json"), "w") as fh:
        json.dump(bench_meta, fh, indent=2)

    for name, m in ((lname, lower_asm), (uname, upper_asm)):
        print(f"{name}: watertight={m.is_watertight} faces={len(m.faces)} "
              f"size={np.round(m.extents, 1).tolist()} vol={m.volume / 1000:.0f}cm3")
    print("marker z span (mm):", bench_meta["marker_z_span_mm"],
          "-> camera distance ~28-30 cm to frame everything")
    print("wrote:", sorted(os.listdir(OUT)))


if __name__ == "__main__":
    main()
