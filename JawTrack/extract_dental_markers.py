"""S4 module: auto-extract 3D fiducial-marker positions from an intraoral scan.

Track B, Pattern 1 (markers glued to teeth). Replaces the hand-built
dental_markers.json: given a textured PLY whose markers are dark rings with a
bright hole printed on the buccal tooth surface, it locates each marker's 3D
centre directly in the dental coordinate frame.

Why vertex-colour clustering instead of 2D ring detection on the texture:
the scanner exports a *fragmented UV atlas* (thousands of scrambled triangle
tiles), so a ring can be split across non-adjacent tiles and is unreliable to
find in 2D. Instead we sample the texture colour onto every vertex (trimesh
gives per-vertex UV), keep the dark + low-saturation vertices (the black ring,
not red gum), cluster them in 3D, and keep clusters that look like a ~3 mm
ring: right size, and a brighter hole at the centroid (annulus check).

Output dental_markers.json (mm, dental frame) matches jaw_tracker.py's input:
    {"upper": {"U1": [x,y,z], ...}, "lower": {"L1": [x,y,z], ...}}

Usage:
    python extract_dental_markers.py \
        --upper data/.../UpperJaw.ply --lower data/.../LowerJaw.ply \
        --out output/dental_markers.json [--debug]
"""

import argparse
import json
from dataclasses import dataclass

import numpy as np
import trimesh
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import pdist


@dataclass(frozen=True)
class ExtractConfig:
    """Tunables for marker extraction; defaults fit the first clinic scan."""
    dark_percentile: float = 8.0       # vertices darker than this are ring candidates
    max_saturation: int = 45           # reject coloured (gum) darks; keep neutral black
    cluster_link_mm: float = 2.0       # single-linkage merge distance
    min_cluster_verts: int = 8         # a ring carries many dark vertices
    min_extent_mm: float = 1.0         # reject specks
    max_extent_mm: float = 5.5         # reject shadow/gap blobs (rings are ~3 mm)
    hole_check: bool = True            # require a brighter hole at the ring centre
    hole_radius_frac: float = 0.4      # inner radius (fraction of ring radius) = hole
    hole_brightness_margin: float = 25.0  # hole must be this much brighter than ring
    expected_markers: int = 4          # keep the N best clusters per arch (0 = all)


@dataclass(frozen=True)
class Marker:
    label: str
    center: np.ndarray   # (3,) mm, dental frame
    n_verts: int
    extent_mm: np.ndarray  # (3,)
    ring_brightness: float
    hole_brightness: float


def sample_vertex_colors(mesh: trimesh.Trimesh) -> np.ndarray:
    """Per-vertex RGB (0-255 float).

    Real scans load as TextureVisuals (colour lives in the texture image) —
    .to_color() samples it onto vertices via UV. Meshes that already carry
    per-vertex colours load as ColorVisuals and are used directly.
    """
    visual = mesh.visual
    to_color = getattr(visual, "to_color", None)
    if callable(to_color):
        visual = to_color()
    return np.asarray(visual.vertex_colors[:, :3], dtype=float)


def dark_ring_vertices(vcolors: np.ndarray, config: ExtractConfig) -> np.ndarray:
    """Boolean mask of neutral-dark vertices (the printed black ring)."""
    brightness = vcolors.mean(axis=1)
    saturation = vcolors.max(axis=1) - vcolors.min(axis=1)
    thr = np.percentile(brightness, config.dark_percentile)
    return (brightness <= thr) & (saturation < config.max_saturation)


def _cluster_labels(points: np.ndarray, link_mm: float) -> np.ndarray:
    """Single-linkage spatial cluster ids; one cluster if too few points."""
    if len(points) < 2:
        return np.ones(len(points), dtype=int)
    Z = linkage(points, method="single")
    return fcluster(Z, t=link_mm, criterion="distance")


def detect_markers(mesh: trimesh.Trimesh, arch_prefix: str,
                   config: ExtractConfig) -> list[Marker]:
    """Locate ring markers on one arch mesh; labels sorted left→right by x."""
    V = mesh.vertices.view(np.ndarray)
    vcolors = sample_vertex_colors(mesh)
    brightness = vcolors.mean(axis=1)

    dark = dark_ring_vertices(vcolors, config)
    dark_idx = np.flatnonzero(dark)
    if len(dark_idx) < config.min_cluster_verts:
        return []

    labels = _cluster_labels(V[dark_idx], config.cluster_link_mm)
    candidates: list[Marker] = []
    for c in np.unique(labels):
        members = dark_idx[labels == c]
        if len(members) < config.min_cluster_verts:
            continue
        pts = V[members]
        center = pts.mean(axis=0)
        extent = pts.max(axis=0) - pts.min(axis=0)
        max_ext = float(extent.max())
        if not (config.min_extent_mm <= max_ext <= config.max_extent_mm):
            continue

        ring_b = float(brightness[members].mean())
        hole_b = ring_b
        if config.hole_check:
            ring_radius = float(np.linalg.norm(pts - center, axis=1).mean())
            d_all = np.linalg.norm(V - center, axis=1)
            hole_mask = d_all < max(ring_radius * config.hole_radius_frac, 0.3)
            if not hole_mask.any():
                continue
            hole_b = float(brightness[hole_mask].mean())
            if hole_b - ring_b < config.hole_brightness_margin:
                continue

        candidates.append(Marker(label="", center=center, n_verts=len(members),
                                 extent_mm=extent, ring_brightness=ring_b,
                                 hole_brightness=hole_b))

    # keep the N strongest (most dark vertices) then label left→right by x
    candidates.sort(key=lambda m: -m.n_verts)
    if config.expected_markers > 0:
        candidates = candidates[:config.expected_markers]
    candidates.sort(key=lambda m: m.center[0])
    return [Marker(label=f"{arch_prefix}{i + 1}", center=m.center, n_verts=m.n_verts,
                   extent_mm=m.extent_mm, ring_brightness=m.ring_brightness,
                   hole_brightness=m.hole_brightness)
            for i, m in enumerate(candidates)]


def markers_to_dict(markers: list[Marker]) -> dict[str, list[float]]:
    return {m.label: [round(float(x), 4) for x in m.center] for m in markers}


def min_pair_distance_mm(markers: list[Marker]) -> float:
    """Smallest inter-marker distance — a quick sanity number for the scan."""
    if len(markers) < 2:
        return float("nan")
    pts = np.array([m.center for m in markers])
    return float(pdist(pts).min())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--upper", required=True, help="upper-arch textured PLY")
    ap.add_argument("--lower", required=True, help="lower-arch textured PLY")
    ap.add_argument("--out", default="dental_markers.json")
    ap.add_argument("--expected", type=int, default=ExtractConfig.expected_markers,
                    help="markers expected per arch (0 = keep all that pass)")
    ap.add_argument("--dark-percentile", type=float,
                    default=ExtractConfig.dark_percentile)
    ap.add_argument("--debug", action="store_true",
                    help="print per-marker diagnostics")
    args = ap.parse_args()

    config = ExtractConfig(expected_markers=args.expected,
                           dark_percentile=args.dark_percentile)

    out: dict[str, dict] = {}
    for arch, path, prefix in (("upper", args.upper, "U"), ("lower", args.lower, "L")):
        mesh = trimesh.load(path, process=False)
        markers = detect_markers(mesh, prefix, config)
        out[arch] = markers_to_dict(markers)
        print(f"{arch}: found {len(markers)} markers "
              f"(min pair = {min_pair_distance_mm(markers):.2f} mm)")
        if args.debug:
            for m in markers:
                print(f"   {m.label}: center={np.round(m.center, 2).tolist()} "
                      f"n={m.n_verts} extent={np.round(m.extent_mm, 1).tolist()} "
                      f"ring_b={m.ring_brightness:.0f} hole_b={m.hole_brightness:.0f}")

    with open(args.out, "w") as fh:
        json.dump(out, fh, indent=2)
    print("saved:", args.out)


if __name__ == "__main__":
    main()
