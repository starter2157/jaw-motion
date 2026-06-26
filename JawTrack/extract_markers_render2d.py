"""S4 marker extraction method B1 — render the buccal surface to a clean 2-D
panorama, detect the rings there, back-project to 3-D.

Why this route (Track B, Pattern 1): the colour method (extract_dental_markers)
samples the texture per-vertex and clusters in 3-D — it works but the scanner's
*fragmented UV atlas* limits recall (lower arch: 2/4). The geometry methods
(extract_markers_relief) are a dead end on this clinic scan because the stickers
are near-flush printed rings with no usable relief. So the real signal is the
printed colour, and the cleanest place to read a *round* shape is a 2-D image.

Instead of an offscreen GL renderer (fragile, headless), we rasterise the
coloured vertices ourselves into a panorama that unrolls the dental arch:

    1. PCA gives the occlusal frame: the two large-variance axes span the
       occlusal plane, the small-variance axis is "up" (tooth height).
    2. Each vertex → (arc-angle θ around the arch, height) and a radius r.
       Rasterise into an (height × arc) image; where several vertices land on a
       pixel the largest-r (outermost = buccal, cheek-facing) one wins the
       z-buffer. This hides the lingual side and unrolls all buccal faces into
       one flat strip — no atlas seams.
    3. Detect dark low-saturation rings in 2-D (cv2 connected components +
       circularity), then back-project each ring to 3-D by averaging the stored
       surface positions of its pixels.

Output matches jaw_tracker.py's input (mm, dental frame):
    {"upper": {"U1": [x,y,z], ...}, "lower": {"L1": [x,y,z], ...}}

Usage:
    python extract_markers_render2d.py \
        --upper data/.../UpperJaw.ply --lower data/.../LowerJaw.ply \
        --out output/dental_markers_2d.json [--debug-image out.png]
"""

import argparse
import json
from dataclasses import dataclass

import cv2
import numpy as np
import trimesh

from extract_dental_markers import (
    markers_to_dict,
    min_pair_distance_mm,
    sample_vertex_colors,
)


@dataclass(frozen=True)
class Render2DConfig:
    """Tunables for the panorama-render ring detector."""
    pixel_mm: float = 0.3            # panorama resolution (mm per pixel)
    dark_percentile: float = 10.0   # pixels darker than this are ring candidates
    contrast_margin: float = 25.0   # ring must be this much below the median bright
    max_saturation: int = 50        # reject coloured (gum) darks; keep neutral black
    close_px: int = 2               # morphological close to bridge broken ring arcs
    min_radius_mm: float = 0.8      # marker rings are ~1.5 mm radius
    max_radius_mm: float = 3.0
    min_roundness: float = 0.40     # sqrt(min/max PCA eigenvalue); rejects gum-line FPs
    merge_dist_mm: float = 2.5      # fuse split arcs of one ring (markers are >5 mm apart)
    expected_markers: int = 4       # keep the N best per arch (0 = all that pass)


@dataclass(frozen=True)
class Marker2D:
    """A marker found in the panorama; .label/.center match the other methods'
    output so markers_to_dict / compare_methods work by duck typing."""
    label: str
    center: np.ndarray      # (3,) mm, dental frame (back-projected)
    n_px: int
    extent_mm: np.ndarray   # (3,)
    circularity: float


def occlusal_frame(V: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Centroid + principal axes (rows, descending variance); axes[2] = up."""
    c = V.mean(axis=0)
    _, _, Wt = np.linalg.svd(V - c, full_matrices=False)
    return c, Wt


def project_panorama(V: np.ndarray, C: np.ndarray, config: Render2DConfig
                     ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Unroll the arch into an (H,W,3) colour image + (H,W,3) 3-D position map +
    (H,W) validity mask. Outermost (buccal) vertex wins each pixel."""
    c, axes = occlusal_frame(V)
    rel = V - c
    a = rel @ axes[0]
    b = rel @ axes[1]
    up = rel @ axes[2]
    theta = np.arctan2(b, a)
    r = np.hypot(a, b)
    arc = theta * float(np.median(r))          # arc length (mm) along the arch

    arc0, up0 = arc.min(), up.min()
    W = max(int((arc.max() - arc0) / config.pixel_mm) + 1, 8)
    H = max(int((up.max() - up0) / config.pixel_mm) + 1, 8)
    ui = np.clip(((arc - arc0) / config.pixel_mm).astype(int), 0, W - 1)
    vi = np.clip(((up - up0) / config.pixel_mm).astype(int), 0, H - 1)

    order = np.argsort(r)                       # ascending: larger r overwrites
    image = np.zeros((H, W, 3), np.uint8)
    posmap = np.full((H, W, 3), np.nan)
    valid = np.zeros((H, W), bool)
    image[vi[order], ui[order]] = C[order].astype(np.uint8)
    posmap[vi[order], ui[order]] = V[order]
    valid[vi[order], ui[order]] = True
    return image, posmap, valid


def _dark_mask(image: np.ndarray, valid: np.ndarray,
               config: Render2DConfig) -> np.ndarray:
    brightness = image.mean(axis=2)
    saturation = image.max(axis=2).astype(int) - image.min(axis=2)
    if not valid.any():
        return np.zeros(valid.shape, np.uint8)
    thr = np.percentile(brightness[valid], config.dark_percentile)
    # absolute contrast gate: the "darkest 10%" of a uniform (markerless) region
    # are not real rings — require pixels meaningfully below the median brightness
    floor = np.median(brightness[valid]) - config.contrast_margin
    dark = (valid & (brightness <= thr) & (brightness < floor)
            & (saturation < config.max_saturation))
    dark = dark.astype(np.uint8)
    if config.close_px > 0:
        k = np.ones((config.close_px * 2 + 1,) * 2, np.uint8)
        dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, k)
    return dark


def _merge_close(cands: list[Marker2D], dist_mm: float) -> list[Marker2D]:
    """Greedily fuse candidates whose 3-D centres are within dist_mm — a single
    ring whose dark arc broke into separate components becomes one marker."""
    cands = sorted(cands, key=lambda m: -m.n_px)
    used = [False] * len(cands)
    merged: list[Marker2D] = []
    for i, seed in enumerate(cands):
        if used[i]:
            continue
        group = [seed]
        used[i] = True
        for j in range(i + 1, len(cands)):
            if not used[j] and np.linalg.norm(cands[j].center - seed.center) <= dist_mm:
                group.append(cands[j])
                used[j] = True
        w = float(sum(g.n_px for g in group))
        center = sum(g.center * g.n_px for g in group) / w
        extent = np.maximum.reduce([g.extent_mm for g in group])
        merged.append(Marker2D(label="", center=center, n_px=int(w),
                               extent_mm=extent,
                               circularity=max(g.circularity for g in group)))
    return merged


def detect_markers_render2d(mesh: trimesh.Trimesh, arch_prefix: str,
                            config: Render2DConfig) -> list[Marker2D]:
    """Locate ring markers via the 2-D panorama; labels sorted left→right by x."""
    V = mesh.vertices.view(np.ndarray)
    C = sample_vertex_colors(mesh)
    image, posmap, valid = project_panorama(V, C, config)
    dark = _dark_mask(image, valid, config)

    n_lbl, labels, _, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
    min_r_px = config.min_radius_mm / config.pixel_mm
    max_r_px = config.max_radius_mm / config.pixel_mm

    candidates: list[Marker2D] = []
    for i in range(1, n_lbl):
        ys, xs = np.nonzero(labels == i)
        if len(xs) < 5:
            continue
        # marker-sized? min-enclosing circle survives a broken ring (only arcs lit)
        _, r_enc = cv2.minEnclosingCircle(np.column_stack([xs, ys]).astype(np.float32))
        if not (min_r_px <= r_enc <= max_r_px):
            continue
        # round, not an elongated gum-line streak: PCA eigenvalue ratio of the pixels
        d = np.column_stack([xs, ys]).astype(float)
        d -= d.mean(axis=0)
        evals = np.linalg.eigvalsh(d.T @ d / len(d))
        roundness = float((evals[0] / evals[1]) ** 0.5) if evals[1] > 0 else 0.0
        if roundness < config.min_roundness:
            continue

        pix = (labels == i) & valid
        pts = posmap[pix]
        pts = pts[~np.isnan(pts).any(axis=1)]
        if len(pts) < 4:
            continue
        candidates.append(Marker2D(
            label="", center=pts.mean(axis=0), n_px=int(pix.sum()),
            extent_mm=pts.max(axis=0) - pts.min(axis=0),
            circularity=roundness))

    # fuse arcs of the same ring that landed in separate components, then keep
    # the roundest/biggest, then label left→right by x
    candidates = _merge_close(candidates, config.merge_dist_mm)
    candidates.sort(key=lambda m: (-m.circularity, -m.n_px))
    if config.expected_markers > 0:
        candidates = candidates[:config.expected_markers]
    candidates.sort(key=lambda m: m.center[0])
    return [Marker2D(label=f"{arch_prefix}{i + 1}", center=m.center, n_px=m.n_px,
                     extent_mm=m.extent_mm, circularity=m.circularity)
            for i, m in enumerate(candidates)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--upper", required=True, help="upper-arch textured PLY")
    ap.add_argument("--lower", required=True, help="lower-arch textured PLY")
    ap.add_argument("--out", default="dental_markers_2d.json")
    ap.add_argument("--expected", type=int, default=Render2DConfig.expected_markers,
                    help="markers expected per arch (0 = keep all that pass)")
    ap.add_argument("--debug-image", help="write the {arch} panorama PNGs (prefix)")
    args = ap.parse_args()

    config = Render2DConfig(expected_markers=args.expected)
    out: dict[str, dict] = {}
    for arch, path, prefix in (("upper", args.upper, "U"), ("lower", args.lower, "L")):
        mesh = trimesh.load(path, process=False)
        markers = detect_markers_render2d(mesh, prefix, config)
        out[arch] = markers_to_dict(markers)
        print(f"{arch}: found {len(markers)} markers "
              f"(min pair = {min_pair_distance_mm(markers):.2f} mm)")
        for m in markers:
            print(f"   {m.label}: center={np.round(m.center, 2).tolist()} "
                  f"circ={m.circularity:.2f} n_px={m.n_px}")
        if args.debug_image:
            V = mesh.vertices.view(np.ndarray)
            image, _, _ = project_panorama(V, sample_vertex_colors(mesh), config)
            cv2.imwrite(f"{args.debug_image}_{arch}.png",
                        cv2.cvtColor(image, cv2.COLOR_RGB2BGR))

    with open(args.out, "w") as fh:
        json.dump(out, fh, indent=2)
    print("saved:", args.out)


if __name__ == "__main__":
    main()
