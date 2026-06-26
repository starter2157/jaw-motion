"""S4 module: marker extraction method 2 — surface RELIEF (convexity).

Track B, Pattern 1. The companion to extract_dental_markers.py, which finds
markers by *colour* (dark ring in the texture). This module finds the same
fiducial markers by their *geometry* instead: a stuck-on fiducial dot is a
physical sticker that sits slightly proud of the smooth tooth surface, so it
shows up on the scan mesh as a small raised cap (a convex bump). We measure how
far each vertex protrudes from its locally-smoothed surface and cluster the
raised vertices into ~3 mm discs.

Why a second method: the first clinic lower-arch scan degrades to texture
mosaic-noise, so the colour method recovers only 2/4 rings. Relief is
texture-independent — a raised sticker still pokes out where the colour is
unreadable — so in principle it can cross-check or rescue markers the colour
method misses. Both methods emit the *same* dental_markers.json schema, so
jaw_tracker.py consumes either, and `--method both` runs them side-by-side.

KNOWN LIMITATION (measured on the 2026-06-10 scan): raw single-scale relief
over-triggers on real teeth — molar cusps and crown convexity are themselves
raised at a ~3 mm scale, so the most-raised vertices are tooth anatomy, not the
stickers, and they did not coincide with the colour markers. On that scan the
fiducials read as near-flush *printed* rings with little physical relief. So
this baseline validates the mechanism (see the synthetic tests) but is not yet
discriminative on real anatomy; the next step is scale-separation — band-pass
relief (small-scale minus large-scale) or a flat-top/plateau test — to isolate
sticker-scale caps from global tooth curvature. Treat `both` as diagnostic and
keep colour as the source of truth downstream until that lands.

Relief, per vertex v with outward normal N(v):
    relief(v) = (v - centroid(neighbours within smooth_radius)) · N(v)
A bump's vertices sit above the base surface their neighbourhood averages out
to, giving positive relief; flat enamel gives ~0. We keep the most-raised
vertices, 3D-cluster them, and filter by disc size — no colour, no hole/annulus
check (the whole sticker is raised, not just a ring).

Output dental_markers.json (mm, dental frame) matches jaw_tracker.py's input:
    {"upper": {"U1": [x,y,z], ...}, "lower": {"L1": [x,y,z], ...}}

Usage:
    python extract_markers_relief.py \
        --upper data/.../UpperJaw.ply --lower data/.../LowerJaw.ply \
        --out output/dental_markers_relief.json [--method both] [--debug]
"""

import argparse
import json
from dataclasses import dataclass

import numpy as np
import trimesh
from scipy.spatial import cKDTree

from extract_dental_markers import (
    ExtractConfig,
    _cluster_labels,
    detect_markers,
    markers_to_dict,
    min_pair_distance_mm,
)


@dataclass(frozen=True)
class ReliefConfig:
    """Tunables for relief (convexity) marker extraction.

    Defaults assume a ~3 mm fiducial sticker raised a few tenths of a mm on an
    intraoral scan measured in millimetres.
    """
    smooth_radius_mm: float = 3.0      # neighbourhood scale for the base surface
    relief_percentile: float = 92.0    # keep vertices more raised than this
    min_relief_mm: float = 0.05        # absolute floor so a flat scan yields nothing
    cluster_link_mm: float = 2.0       # single-linkage merge distance
    min_cluster_verts: int = 8         # a cap carries many raised vertices
    min_extent_mm: float = 1.0         # reject specks
    max_extent_mm: float = 5.5         # reject ridges/edges (caps are ~3 mm)
    expected_markers: int = 4          # keep the N best clusters per arch (0 = all)
    # --- method-2 variants (see detect_markers_geometry) ---
    mode: str = "single"               # single (A0) | bandpass (A1) | curvature (A2)
    small_radius_mm: float = 1.0       # A1: fine smoothing scale (~ marker radius)
    large_radius_mm: float = 5.0       # A1: coarse scale (tooth curvature) to subtract
    curvature_radius_mm: float = 0.8   # A2: neighbourhood for the edge high-pass
    curvature_percentile: float = 95.0  # A2: keep vertices sharper than this
    min_curvature_mm: float = 0.02     # A2: absolute floor so a flat scan yields nothing


@dataclass(frozen=True)
class ReliefMarker:
    """A marker found by relief; .label/.center match Marker so the shared
    markers_to_dict / min_pair_distance_mm helpers work by duck typing."""
    label: str
    center: np.ndarray     # (3,) mm, dental frame
    n_verts: int
    extent_mm: np.ndarray  # (3,)
    relief_mm: float       # mean protrusion of the cap vertices


def vertex_relief(mesh: trimesh.Trimesh, smooth_radius_mm: float,
                  normals: np.ndarray | None = None) -> np.ndarray:
    """Signed protrusion (mm) of each vertex above its local surface.

    relief(v) = (v - mean(neighbours within R)) · N(v), with N the outward
    vertex normal. Positive = pokes out (a bump), ~0 = flat, negative = pit.
    normals defaults to mesh.vertex_normals; pass an explicit array for meshes
    whose faces don't give a reliable orientation (e.g. synthetic test planes).
    """
    V = mesh.vertices.view(np.ndarray)
    N = mesh.vertex_normals if normals is None else np.asarray(normals, dtype=float)
    tree = cKDTree(V)
    neighbourhoods = tree.query_ball_point(V, smooth_radius_mm, workers=-1)
    relief = np.zeros(len(V))
    for i, idx in enumerate(neighbourhoods):
        if len(idx) < 2:
            continue
        centroid = V[idx].mean(axis=0)
        relief[i] = float(np.dot(V[i] - centroid, N[i]))
    return relief


def _smoothed_positions(V: np.ndarray, tree: cKDTree, radius_mm: float) -> np.ndarray:
    """Per-vertex mean of neighbours within radius (a surface low-pass)."""
    P = V.copy()
    for i, idx in enumerate(tree.query_ball_point(V, radius_mm, workers=-1)):
        if idx:
            P[i] = V[idx].mean(axis=0)
    return P


def vertex_bandpass(mesh: trimesh.Trimesh, small_radius_mm: float,
                    large_radius_mm: float,
                    normals: np.ndarray | None = None) -> np.ndarray:
    """A1 — band-pass relief (difference-of-smoothings, DoG on the surface).

    band(v) = (smooth_small(v) - smooth_large(v)) · N(v). A marker-scale cap
    differs between the two smoothing scales → strong signal; a gentle cusp dome
    looks the same at both scales → ~0. This is the fix for single-scale relief
    over-triggering on natural tooth curvature.
    """
    V = mesh.vertices.view(np.ndarray)
    N = mesh.vertex_normals if normals is None else np.asarray(normals, dtype=float)
    tree = cKDTree(V)
    p_small = _smoothed_positions(V, tree, small_radius_mm)
    p_large = _smoothed_positions(V, tree, large_radius_mm)
    return np.einsum("ij,ij->i", p_small - p_large, N)


def vertex_curvature(mesh: trimesh.Trimesh, radius_mm: float,
                     normals: np.ndarray | None = None) -> np.ndarray:
    """A2 — normal-projected Laplacian |(mean(neighbours) - v) · N(v)| (mm).

    A high-pass that peaks on the sticker's sharp raised rim (a height step along
    the normal) and stays ~0 on flat enamel and on smooth cusp domes — so it keys
    on the marker *edge*, the feature teeth don't have. Projecting onto the normal
    (rather than the full 3-D Laplacian) ignores purely in-plane neighbour
    asymmetry, e.g. at a mesh boundary, which is not real curvature.
    """
    V = mesh.vertices.view(np.ndarray)
    N = mesh.vertex_normals if normals is None else np.asarray(normals, dtype=float)
    tree = cKDTree(V)
    laplacian = _smoothed_positions(V, tree, radius_mm) - V
    return np.abs(np.einsum("ij,ij->i", laplacian, N))


def _markers_from_scores(V: np.ndarray, scores: np.ndarray, thr: float,
                         arch_prefix: str, config: ReliefConfig) -> list[ReliefMarker]:
    """Cluster the above-threshold vertices into size-filtered markers.

    Shared core for every method-2 variant: a per-vertex score + a threshold in,
    labelled markers out. Centre = cluster centroid (the disc centre, whether the
    score lights up the whole cap or just its rim)."""
    hot_idx = np.flatnonzero(scores >= thr)
    if len(hot_idx) < config.min_cluster_verts:
        return []

    labels = _cluster_labels(V[hot_idx], config.cluster_link_mm)
    candidates: list[ReliefMarker] = []
    for c in np.unique(labels):
        members = hot_idx[labels == c]
        if len(members) < config.min_cluster_verts:
            continue
        pts = V[members]
        extent = pts.max(axis=0) - pts.min(axis=0)
        max_ext = float(extent.max())
        if not (config.min_extent_mm <= max_ext <= config.max_extent_mm):
            continue
        candidates.append(ReliefMarker(
            label="", center=pts.mean(axis=0), n_verts=len(members),
            extent_mm=extent, relief_mm=float(scores[members].mean())))

    # keep the N strongest, then label left→right by x (matches colour method)
    candidates.sort(key=lambda m: -m.relief_mm)
    if config.expected_markers > 0:
        candidates = candidates[:config.expected_markers]
    candidates.sort(key=lambda m: m.center[0])
    return [ReliefMarker(label=f"{arch_prefix}{i + 1}", center=m.center,
                         n_verts=m.n_verts, extent_mm=m.extent_mm,
                         relief_mm=m.relief_mm)
            for i, m in enumerate(candidates)]


def detect_markers_relief(mesh: trimesh.Trimesh, arch_prefix: str,
                          config: ReliefConfig,
                          normals: np.ndarray | None = None) -> list[ReliefMarker]:
    """A0 — single-scale relief. Locate raised-cap markers; labels L→R by x."""
    V = mesh.vertices.view(np.ndarray)
    scores = vertex_relief(mesh, config.smooth_radius_mm, normals)
    thr = max(float(np.percentile(scores, config.relief_percentile)),
              config.min_relief_mm)
    return _markers_from_scores(V, scores, thr, arch_prefix, config)


def detect_markers_bandpass(mesh: trimesh.Trimesh, arch_prefix: str,
                            config: ReliefConfig,
                            normals: np.ndarray | None = None) -> list[ReliefMarker]:
    """A1 — band-pass relief; rejects gentle cusp curvature that A0 over-triggers on."""
    V = mesh.vertices.view(np.ndarray)
    scores = vertex_bandpass(mesh, config.small_radius_mm, config.large_radius_mm,
                             normals)
    thr = max(float(np.percentile(scores, config.relief_percentile)),
              config.min_relief_mm)
    return _markers_from_scores(V, scores, thr, arch_prefix, config)


def detect_markers_curvature(mesh: trimesh.Trimesh, arch_prefix: str,
                             config: ReliefConfig,
                             normals: np.ndarray | None = None) -> list[ReliefMarker]:
    """A2 — curvature-rim; keys on the sticker's sharp raised edge."""
    V = mesh.vertices.view(np.ndarray)
    scores = vertex_curvature(mesh, config.curvature_radius_mm, normals)
    thr = max(float(np.percentile(scores, config.curvature_percentile)),
              config.min_curvature_mm)
    return _markers_from_scores(V, scores, thr, arch_prefix, config)


GEOMETRY_METHODS = {
    "single": detect_markers_relief,        # A0
    "bandpass": detect_markers_bandpass,    # A1
    "curvature": detect_markers_curvature,  # A2
}


def detect_markers_geometry(mesh: trimesh.Trimesh, arch_prefix: str,
                            config: ReliefConfig,
                            normals: np.ndarray | None = None) -> list[ReliefMarker]:
    """Dispatch to the method-2 variant named by config.mode (kept side-by-side)."""
    try:
        detector = GEOMETRY_METHODS[config.mode]
    except KeyError:
        raise ValueError(f"unknown geometry mode {config.mode!r}; "
                         f"choose from {sorted(GEOMETRY_METHODS)}")
    return detector(mesh, arch_prefix, config, normals)


def compare_methods(color_markers: list, relief_markers: list,
                    match_tol_mm: float = 2.0) -> dict:
    """Match colour vs relief markers by nearest centre and report agreement.

    Returns counts, the list of matched-pair centre distances, and how many
    markers each method found that the other missed (within match_tol_mm).
    """
    c_pts = [np.asarray(m.center, dtype=float) for m in color_markers]
    r_pts = [np.asarray(m.center, dtype=float) for m in relief_markers]
    matched: list[tuple[str, str, float]] = []
    used_r: set[int] = set()
    for cm, cp in zip(color_markers, c_pts):
        best_j, best_d = -1, float("inf")
        for j, rp in enumerate(r_pts):
            if j in used_r:
                continue
            d = float(np.linalg.norm(cp - rp))
            if d < best_d:
                best_j, best_d = j, d
        if best_j >= 0 and best_d <= match_tol_mm:
            used_r.add(best_j)
            matched.append((cm.label, relief_markers[best_j].label, best_d))
    dists = [d for _, _, d in matched]
    return {
        "n_color": len(color_markers),
        "n_relief": len(relief_markers),
        "n_matched": len(matched),
        "matched": matched,
        "max_match_dist_mm": max(dists) if dists else float("nan"),
        "mean_match_dist_mm": float(np.mean(dists)) if dists else float("nan"),
        "color_only": len(color_markers) - len(matched),
        "relief_only": len(relief_markers) - len(matched),
    }


def _print_markers(tag: str, arch: str, markers: list) -> None:
    is_relief = bool(markers) and isinstance(markers[0], ReliefMarker)
    extra = (lambda m: f"relief={m.relief_mm:.3f}mm") if is_relief \
        else (lambda m: f"n={m.n_verts}")
    print(f"  [{tag}] {arch}: {len(markers)} markers "
          f"(min pair = {min_pair_distance_mm(markers):.2f} mm)")
    for m in markers:
        print(f"      {m.label}: center={np.round(m.center, 2).tolist()} {extra(m)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--upper", required=True, help="upper-arch textured PLY")
    ap.add_argument("--lower", required=True, help="lower-arch textured PLY")
    ap.add_argument("--out", default="dental_markers_relief.json",
                    help="written for --method relief or both (relief result)")
    ap.add_argument("--method", choices=["relief", "color", "both"], default="relief",
                    help="relief (method 2), color (method 1), or both side-by-side")
    ap.add_argument("--geometry-method", choices=list(GEOMETRY_METHODS), default="single",
                    help="method-2 variant: single (A0), bandpass (A1), curvature (A2)")
    ap.add_argument("--expected", type=int, default=ReliefConfig.expected_markers,
                    help="markers expected per arch (0 = keep all that pass)")
    ap.add_argument("--smooth-radius", type=float,
                    default=ReliefConfig.smooth_radius_mm)
    ap.add_argument("--relief-percentile", type=float,
                    default=ReliefConfig.relief_percentile)
    ap.add_argument("--debug", action="store_true", help="print per-marker diagnostics")
    args = ap.parse_args()

    relief_cfg = ReliefConfig(expected_markers=args.expected,
                              smooth_radius_mm=args.smooth_radius,
                              relief_percentile=args.relief_percentile,
                              mode=args.geometry_method)
    color_cfg = ExtractConfig(expected_markers=args.expected)

    relief_out: dict[str, dict] = {}
    for arch, path, prefix in (("upper", args.upper, "U"), ("lower", args.lower, "L")):
        mesh = trimesh.load(path, process=False)
        cmarks: list = []
        rmarks: list = []
        if args.method in ("relief", "both"):
            rmarks = detect_markers_geometry(mesh, prefix, relief_cfg)
            relief_out[arch] = markers_to_dict(rmarks)
        if args.method in ("color", "both"):
            cmarks = detect_markers(mesh, prefix, color_cfg)

        if args.method == "both":
            _print_markers("color", arch, cmarks)
            _print_markers("relief", arch, rmarks)
            cmp = compare_methods(cmarks, rmarks)
            print(f"  -> matched {cmp['n_matched']} "
                  f"(max Δ={cmp['max_match_dist_mm']:.2f} mm); "
                  f"color-only={cmp['color_only']} relief-only={cmp['relief_only']}")
        elif args.method == "relief":
            _print_markers("relief", arch, rmarks)
        else:
            _print_markers("color", arch, cmarks)

    if args.method in ("relief", "both"):
        with open(args.out, "w") as fh:
            json.dump(relief_out, fh, indent=2)
        print("saved (relief):", args.out)


if __name__ == "__main__":
    main()
