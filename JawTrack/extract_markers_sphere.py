"""S4 module: marker extraction route SPH — sphere-fit on 3D-printed dome markers.

Track B, "Pattern 1.5" (3D-printed relief markers). The relief routes A0–A2
(extract_markers_relief) found the 2026-06-10 *flush printed* fiducials had no
usable relief, so geometry detection over-triggered on natural tooth cusps. A
purpose-made **3D-printed hemispherical dome** brings back deliberate, known
geometry — and a sphere is the ideal fiducial: its centre is recoverable from
any partial view, and a printed dome's radius of curvature is a manufacturing
constant we can DESIGN to encode the marker id (see docs/printed_marker_spec.md).

This module turns that geometry into detection + identification:
  1. SEED — score vertices by relief/band-pass (raised regions), cluster them.
     Relief alone over-triggers (cusps are raised too) — that's fine here,
     it is only a candidate generator.
  2. VERIFY — fit a sphere to each candidate cluster. A real dome fits a tight
     sphere of an EXPECTED radius; a tooth cusp does not (loose fit / wrong
     radius). This sphere gate is the discriminator plain relief lacked.
  3. IDENTIFY — the fitted radius selects a size class, so the marker's id comes
     straight from its geometry: no colour, no constellation matching. Domes are
     printed at distinct radii of curvature (vary the dome HEIGHT at a fixed small
     base, so the lateral footprint stays below the cusp scale for step 1).

Centre returned = the fitted SPHERE CENTRE: a single rigid 3-D point per marker,
pose-invariant and robust to which cap vertices the scan happened to capture —
the same landmark whether seen in the intraoral scan or (later) a depth frame.

Output matches jaw_tracker's dental_markers.json (mm, dental frame), so the rest
of the pipeline is unchanged:
    {"upper": {"U1": [x,y,z], ...}, "lower": {"L1": [x,y,z], ...}}
"""

from dataclasses import dataclass, replace

import numpy as np
import trimesh

from extract_dental_markers import _cluster_labels
from extract_markers_relief import vertex_bandpass, vertex_relief


@dataclass(frozen=True)
class SphereConfig:
    """Tunables for sphere-fit dome detection + size-coded identification."""
    use_score: str = "relief"          # candidate seeding: relief (A0) | bandpass (A1)
    smooth_radius_mm: float = 3.0       # relief neighbourhood (A0)
    small_radius_mm: float = 1.0        # band-pass fine scale (A1)
    large_radius_mm: float = 5.0        # band-pass coarse scale (A1)
    score_percentile: float = 90.0      # keep vertices more raised than this
    min_score_mm: float = 0.05          # absolute floor so a flat scan yields nothing
    cluster_link_mm: float = 1.5        # single-linkage merge distance
    min_cluster_verts: int = 8          # a dome carries many raised vertices
    # --- sphere gate + size-coded id ---
    # default = the finalized printed kit (docs/printed_marker_spec.md, base Ø3mm,
    # heights 0.80/0.58/0.40/0.25mm); re-measure after printing and override.
    expected_radii_mm: tuple[float, ...] = (1.806, 2.230, 3.013, 4.625)  # radius-of-curvature classes
    radius_tol_mm: float = 0.2          # fitted R must land within this of a class (< half the 0.42mm min gap)
    max_fit_residual_mm: float = 0.15   # sphere fit must be tight (a true cap, not a cusp)


@dataclass(frozen=True)
class SphereMarker:
    """A dome marker found by sphere fitting. .label/.center duck-type as Marker
    so markers_to_dict / min_pair_distance_mm work unchanged."""
    label: str
    center: np.ndarray      # (3,) mm — the fitted sphere centre (rigid landmark)
    radius_mm: float        # fitted radius of curvature
    size_class: int         # index into config.expected_radii_mm (the id code)
    fit_residual_mm: float  # RMS distance of cap vertices from the fitted sphere
    n_verts: int


def fit_sphere(points: np.ndarray) -> tuple[np.ndarray, float, float]:
    """Algebraic least-squares sphere fit -> (centre (3,), radius, RMS residual mm).

    Solves |p - c|^2 = r^2, linear in (c, r^2 - |c|^2):
        2 p.c + (r^2 - |c|^2) = |p|^2
    Needs >= 4 non-coplanar points (a dome cap provides them)."""
    P = np.asarray(points, dtype=float).reshape(-1, 3)
    if len(P) < 4:
        raise ValueError(f"need >= 4 points to fit a sphere, got {len(P)}")
    A = np.hstack([2.0 * P, np.ones((len(P), 1))])
    b = np.sum(P * P, axis=1)
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    centre = sol[:3]
    radius = float(np.sqrt(max(sol[3] + centre @ centre, 0.0)))
    residual = float(np.sqrt(np.mean((np.linalg.norm(P - centre, axis=1) - radius) ** 2)))
    return centre, radius, residual


def _seed_scores(mesh: trimesh.Trimesh, config: SphereConfig,
                 normals: np.ndarray | None) -> np.ndarray:
    if config.use_score == "bandpass":
        return vertex_bandpass(mesh, config.small_radius_mm, config.large_radius_mm, normals)
    if config.use_score == "relief":
        return vertex_relief(mesh, config.smooth_radius_mm, normals)
    raise ValueError(f"unknown use_score {config.use_score!r}; choose relief|bandpass")


def detect_markers_sphere(mesh: trimesh.Trimesh, arch_prefix: str,
                          config: SphereConfig,
                          normals: np.ndarray | None = None) -> list[SphereMarker]:
    """Find 3D-printed dome markers by sphere fitting; id by fitted radius.

    Labels are f"{arch_prefix}{size_class+1}" — derived from geometry, so the
    same physical dome gets the same id in every scan regardless of pose."""
    V = mesh.vertices.view(np.ndarray)
    scores = _seed_scores(mesh, config, normals)
    thr = max(float(np.percentile(scores, config.score_percentile)), config.min_score_mm)
    hot = np.flatnonzero(scores >= thr)
    if len(hot) < config.min_cluster_verts:
        return []

    labels = _cluster_labels(V[hot], config.cluster_link_mm)
    best_by_class: dict[int, SphereMarker] = {}
    for c in np.unique(labels):
        members = hot[labels == c]
        if len(members) < config.min_cluster_verts:
            continue
        centre, radius, residual = fit_sphere(V[members])
        if residual > config.max_fit_residual_mm:
            continue  # not a clean spherical cap (e.g. a tooth cusp)
        diffs = [abs(radius - er) for er in config.expected_radii_mm]
        k = int(np.argmin(diffs))
        if diffs[k] > config.radius_tol_mm:
            continue  # radius doesn't match any printed size class
        cand = SphereMarker(label="", center=centre, radius_mm=radius, size_class=k,
                            fit_residual_mm=residual, n_verts=len(members))
        # one marker per size class: keep the tightest-fitting candidate
        if k not in best_by_class or residual < best_by_class[k].fit_residual_mm:
            best_by_class[k] = cand

    return [replace(best_by_class[k], label=f"{arch_prefix}{k + 1}")
            for k in sorted(best_by_class)]
