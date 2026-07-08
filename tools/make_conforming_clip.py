"""Carve a print-ready anterior clip that conforms to a real tooth scan.

Pure Python (trimesh + scipy + skimage) — no Blender. The Blender-boolean route
(kept in tools/make_conforming_clip_blender_attempt.py) fails on real data:
voxel-remeshing the OPEN scan shell yields a thin closed skin, not a filled
solid, so the boolean shreds the clip block into slivers instead of carving a
cavity (measured: 74 fragments, largest 0.7 mm).

Approach = the classic dental "blockout + offset + shell", done in a voxel grid:
  1. PCA-align the scan so the occlusal normal is +z (the raw scan is tilted;
     a global z crown-band otherwise selects one molar row).
  2. Anterior (incisor) bow = near-midline strip of the crown band.
  3. Voxelize the scan surface around the clip block (dense surface sampling).
  4. HEIGHTFIELD FILL: fill every voxel column downward from its highest
     surface voxel -> a solid "seating envelope". This blocks out undercuts,
     which is exactly what a rigid clip needs to seat vertically.
  5. Grow the solid by --clearance via a Euclidean distance transform.
  6. clip = block AND NOT grown-solid -> marching cubes -> back to the scan's
     raw frame -> STL (mm, same frame as the scan, ready to print).

NOTE: blockout removes ALL undercuts, so this prototype has no snap retention —
it seats and locates but will not grip hard. Retention (engaging the last few
tenths of undercut, or a spot of dental adhesive) is a later refinement.

Usage:
    /opt/miniconda3/envs/dent/bin/python tools/make_conforming_clip.py \
        --scan data/IntraOral_JawTrack/2026-06-10_100_591-LowerJaw.ply \
        --out output/markers/clip_front_conforming.stl
"""

import argparse

import numpy as np
import trimesh
from scipy import ndimage


def occlusal_basis(V: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(c0, B): raw = c0 + aligned @ B.T; B columns = arch axes, z = occlusal."""
    c0 = V.mean(axis=0)
    Vc = V - c0
    _, e = np.linalg.eigh(Vc.T @ Vc / len(Vc))
    zax = e[:, 0] if e[2, 0] >= 0 else -e[:, 0]
    xax = e[:, 2] - zax * (e[:, 2] @ zax)
    xax /= np.linalg.norm(xax)
    yax = np.cross(zax, xax)
    return c0, np.stack([xax, yax, zax], axis=1)


def anterior_centre(A: np.ndarray, crown_band_mm: float = 6.0,
                    strip_halfwidth_mm: float = 7.0) -> tuple[float, float, float]:
    """Centre (x, y) and crown-top z of the incisor bow, in aligned coords."""
    ztop = np.percentile(A[:, 2], 98)
    crowns = A[A[:, 2] > ztop - crown_band_mm]
    mx = (crowns[:, 0].min() + crowns[:, 0].max()) / 2.0
    strip = crowns[np.abs(crowns[:, 0] - mx) < strip_halfwidth_mm]
    if len(strip) < 50:
        raise ValueError("anterior strip too sparse — unexpected scan orientation?")
    return (float(np.median(strip[:, 0])), float(np.median(strip[:, 1])),
            float(np.percentile(strip[:, 2], 98)))


def conforming_clip(scan: trimesh.Trimesh, clearance_mm: float = 0.15,
                    voxel_mm: float = 0.1, width_mm: float = 26.0,
                    depth_mm: float = 15.0, height_mm: float = 11.0,
                    seat_above_mm: float = 2.0,
                    n_surface_samples: int = 800_000) -> trimesh.Trimesh:
    """Build the conforming clip mesh (in the scan's raw frame)."""
    from skimage.measure import marching_cubes

    V = np.asarray(scan.vertices, dtype=float)
    c0, B = occlusal_basis(V)
    A = (V - c0) @ B
    cx, cy, zt = anterior_centre(A)

    lo = np.array([cx - width_mm / 2, cy - depth_mm / 2,
                   zt + seat_above_mm - height_mm])
    hi = np.array([cx + width_mm / 2, cy + depth_mm / 2, zt + seat_above_mm])

    # dense surface points around the block (vertices alone are ~0.35 mm apart)
    pts, _ = trimesh.sample.sample_surface(scan, n_surface_samples)
    P = (np.asarray(pts, dtype=float) - c0) @ B
    m = 1.0  # rasterize a margin so border columns see the surface
    sel = np.all((P > lo - m) & (P < hi + m), axis=1)
    P = np.vstack([P[sel], A[np.all((A > lo - m) & (A < hi + m), axis=1)]])
    if len(P) < 100:
        raise ValueError("no scan surface inside the clip block — placement failed")

    shape = np.ceil((hi - lo) / voxel_mm).astype(int)
    idx = np.floor((P - lo) / voxel_mm).astype(int)
    keep = np.all((idx >= 0) & (idx < shape), axis=1)
    occ = np.zeros(shape, dtype=bool)
    occ[tuple(idx[keep].T)] = True

    # 4. heightfield fill (blockout): solid below the highest surface hit
    rev = occ[:, :, ::-1]
    has = rev.any(axis=2)
    top = shape[2] - 1 - rev.argmax(axis=2)          # z index of highest hit
    zidx = np.arange(shape[2])[None, None, :]
    solid = has[:, :, None] & (zidx <= top[:, :, None])

    # 5. clearance growth
    dist = ndimage.distance_transform_edt(~solid, sampling=voxel_mm)
    grown = dist <= clearance_mm                      # includes solid (dist 0)

    # 6. carve, close at the borders, mesh, un-align
    clip_vox = ~grown
    clip_vox = np.pad(clip_vox, 1, constant_values=False)
    verts, faces, _, _ = marching_cubes(clip_vox.astype(np.float32), level=0.5,
                                        spacing=(voxel_mm,) * 3)
    verts = verts + (lo - voxel_mm)                   # undo the 1-voxel pad
    mesh = trimesh.Trimesh(vertices=verts @ B.T + c0, faces=faces, process=True)
    parts = mesh.split(only_watertight=False)
    best = max(parts, key=lambda p: len(p.faces))
    if best.volume < 0:                               # marching-cubes winding is inverted
        best.invert()
    return best


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scan", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--clearance", type=float, default=0.15)
    ap.add_argument("--voxel", type=float, default=0.1)
    ap.add_argument("--width", type=float, default=26.0)
    ap.add_argument("--depth", type=float, default=15.0)
    ap.add_argument("--height", type=float, default=11.0)
    ap.add_argument("--seat-above", type=float, default=2.0)
    args = ap.parse_args()

    scan = trimesh.load(args.scan, process=False, force="mesh")
    clip = conforming_clip(scan, clearance_mm=args.clearance, voxel_mm=args.voxel,
                           width_mm=args.width, depth_mm=args.depth,
                           height_mm=args.height, seat_above_mm=args.seat_above)
    clip.export(args.out)
    ext = clip.bounds[1] - clip.bounds[0]
    print(f"[clip] {args.out}")
    print(f"[clip] watertight={clip.is_watertight}  faces={len(clip.faces)}  "
          f"size={np.round(ext, 1).tolist()} mm  volume={clip.volume:.0f} mm3")


if __name__ == "__main__":
    main()
