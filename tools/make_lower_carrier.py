"""Fuse the conforming clip + a SHORT arm + a marker plate into one print-ready STL.

Takes the tooth-hugging clip from make_conforming_clip.py and grows the rest of
the lower carrier onto it as a single watertight solid (manifold3d boolean union
— reliable on clean parametric parts, unlike Blender boolean on the raw scan):

    clip (conforms to the incisors)
      └─ short stiff arm  (out past the lip)
           └─ marker plate (vertical, faces the camera)
                └─ 2 raised posts  (non-coplanar depth -> RGB-PnP is unambiguous)

Everything is built in the scan's OCCLUSAL-ALIGNED frame (z = occlusal up,
`fwd` = anterior/labial in the occlusal plane) then mapped back to the scan's raw
frame, so the STL drops straight onto the scan in the same coordinates.

LEVER-ARM shortening (item 2): pose error at the teeth = angular_error x arm.
The schematic arm put the markers ~40 mm forward; --reach defaults to 20 mm here
(markers must still clear the lip), roughly halving the amplification. The tool
prints the resulting marker->clip lever so the trade-off is explicit.

Usage:
    /opt/miniconda3/envs/dent/bin/python tools/make_lower_carrier.py \
        --scan data/IntraOral_JawTrack/2026-06-10_100_591-LowerJaw.ply \
        --clip output/markers/clip_front_conforming.stl \
        --out  output/markers/lower_carrier.stl
"""

import argparse

import numpy as np
import trimesh

from make_conforming_clip import anterior_centre, occlusal_basis


def _xform(mesh: trimesh.Trimesh, R: np.ndarray, t: np.ndarray) -> trimesh.Trimesh:
    """Apply v -> v @ R.T + t (R may be non-homogeneous rotation)."""
    m = mesh.copy()
    T = np.eye(4); T[:3, :3] = R; T[:3, 3] = t
    m.apply_transform(T)
    return m


def _capsule_chain(points: list[np.ndarray], r: float) -> trimesh.Trimesh:
    parts = []
    for a, b in zip(points[:-1], points[1:]):
        parts.append(trimesh.creation.cylinder(radius=r, segment=[a, b], sections=24))
    for p in points:
        parts.append(trimesh.creation.icosphere(radius=r, subdivisions=2).apply_translation(p))
    return trimesh.boolean.union(parts, engine="manifold")


def _oriented_box(extents, frame: np.ndarray, centre: np.ndarray) -> trimesh.Trimesh:
    box = trimesh.creation.box(extents=extents)
    return _xform(box, frame, centre)


def build_carrier(scan: trimesh.Trimesh, clip: trimesh.Trimesh, *, reach=20.0,
                  drop=12.0, arm_r=2.6, plate=(38.0, 28.0, 3.0),
                  posts=((-9.0, 11.0, 12.0), (9.0, 11.0, 16.0)),
                  post_r=2.0, pad=(11.0, 11.0, 2.0)):
    V = np.asarray(scan.vertices)
    c0, B = occlusal_basis(V)
    A = (V - c0) @ B
    cx, cy, zt = anterior_centre(A)

    incisor = np.array([cx, cy, zt])
    arch_ctr = np.array([np.median(A[:, 0]), np.median(A[:, 1]), zt])
    fwd = incisor - arch_ctr; fwd[2] = 0.0; fwd /= np.linalg.norm(fwd)   # anterior/labial
    up = np.array([0.0, 0.0, 1.0])                                        # occlusal up
    right = np.cross(up, fwd)
    # marker plate frame: local x->right, y->up, z->fwd (normal faces the camera)
    Mp = np.stack([right, up, fwd], axis=1)

    clipA = _xform(clip, B, -B @ c0)   # raw -> aligned  (aligned = (v-c0) @ B)

    # arm: from inside the clip, forward + down, to the plate back (short)
    p0 = incisor + fwd * 3 + up * -2
    p1 = incisor + fwd * (reach * 0.5) + up * -(drop * 0.6)
    p_end = incisor + fwd * reach + up * -drop
    arm = _capsule_chain([p0, p1, p_end], arm_r)

    centre = p_end + fwd * (plate[2] / 2)      # plate sits just ahead of the arm end
    parts = [clipA, arm, _oriented_box(plate, Mp, centre)]
    marker_pts = []
    for (lx, ly, lz) in posts:                 # raised markers -> non-coplanar depth
        base = centre + Mp @ np.array([lx, ly, plate[2] / 2])
        tip = centre + Mp @ np.array([lx, ly, plate[2] / 2 + lz])
        parts.append(trimesh.creation.cylinder(radius=post_r, segment=[base, tip], sections=20))
        parts.append(_oriented_box(pad, Mp, tip + Mp @ np.array([0, 0, pad[2] / 2])))
        marker_pts.append(tip)
    # the 3 flat markers live on the plate face (ArUco stickers) — record their points
    for (lx, ly) in [(-15, 0), (15, 0), (4, -12)]:
        marker_pts.append(centre + Mp @ np.array([lx, ly, plate[2] / 2]))

    carrier = trimesh.boolean.union(parts, engine="manifold")
    carrier = _xform(carrier, B.T, c0)         # aligned -> raw

    lever = float(np.linalg.norm(np.mean(marker_pts, axis=0) - incisor))
    spread = max(np.linalg.norm(a - b) for a in marker_pts for b in marker_pts)
    return carrier, lever, spread


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scan", required=True)
    ap.add_argument("--clip", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--reach", type=float, default=20.0, help="anterior arm reach, mm")
    ap.add_argument("--drop", type=float, default=12.0, help="how far below the crowns, mm")
    args = ap.parse_args()

    scan = trimesh.load(args.scan, process=False, force="mesh")
    clip = trimesh.load(args.clip, force="mesh")
    carrier, lever, spread = build_carrier(scan, clip, reach=args.reach, drop=args.drop)
    carrier.export(args.out)
    ext = carrier.bounds[1] - carrier.bounds[0]
    print(f"[carrier] {args.out}")
    print(f"[carrier] watertight={carrier.is_watertight} faces={len(carrier.faces)} "
          f"size={np.round(ext, 1).tolist()} mm volume={carrier.volume:.0f} mm3")
    print(f"[carrier] marker->clip lever = {lever:.1f} mm  (schematic was ~40; "
          f"error at teeth scales with this)")
    print(f"[carrier] marker spread (baseline) = {spread:.1f} mm")


if __name__ == "__main__":
    main()
