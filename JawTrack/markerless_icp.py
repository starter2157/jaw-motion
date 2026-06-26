"""Track B, Pattern 3 — P3-1: markerless jaw tracking by Depth-ICP.

Pattern 1 and 2 both rely on fiducials (colour dots / coded markers). Pattern 3
uses NONE: the IntraOral scan already gives the true geometry of the upper and
lower arches (separate rigid meshes, mm, dental frame), so each arch can be
registered straight onto the per-frame TrueDepth point cloud by Iterative
Closest Point. The jaw motion is then the lower arch relative to the upper,
exactly as before:

    T_jaw(t) = inv(T_cam<-upper(t)) @ T_cam<-lower(t)

Core loop (point-to-point ICP, reusing jaw_tracker.rigid_transform_svd):
    1. transform the source (arch template) by the current pose estimate
    2. nearest-neighbour each transformed source point into the target cloud
    3. DROP correspondences farther than max_corr_dist_mm  (partial overlap —
       teeth are half-occluded by lips/cheeks, so most of the cloud is NOT this
       arch; trimming is what stops ICP from latching onto the wrong teeth)
    4. SVD-fit a rigid update from the surviving pairs, compose onto the pose
    5. repeat until the pose stops moving (or max_iters)

Why this matters: it is markerless (nothing to print, attach, or detect) and it
does NOT depend on texture — so the degraded lower-arch texture that blocks
Pattern 1 is irrelevant here (ICP keys on shape). The cost is lower accuracy when
overlap is small, which is why per-frame seeding + RMSE gating (track_jaw_icp)
and the P3-4 robustness work matter.

Shared types reused: jaw_tracker.FramePose / JawFrame / rigid_transform_svd /
to_homogeneous / invert / save_motion. Depth->cloud backprojection is P3-2.
"""

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from jaw_tracker import (
    FramePose,
    JawFrame,
    invert,
    rigid_transform_svd,
    to_homogeneous,
)


@dataclass(frozen=True)
class ICPConfig:
    """Knobs for one ICP registration."""
    max_iters: int = 50
    tol_mm: float = 1e-4          # stop when the per-step centroid move is below this
    max_corr_dist_mm: float = 3.0  # reject correspondences farther than this (partial overlap)
    min_inliers: int = 3          # need >= this many surviving pairs to fit
    trim_ratio: float = 1.0       # additionally keep only the closest fraction of pairs (1.0 = off)


@dataclass(frozen=True)
class ICPResult:
    """Outcome of one registration; T maps source (dental) -> target (camera)."""
    T: np.ndarray            # (4, 4)
    rmse_mm: float           # inlier RMSE at the final pose
    n_iters: int
    n_inliers: int
    converged: bool


def _apply(T: np.ndarray, pts: np.ndarray) -> np.ndarray:
    return pts @ T[:3, :3].T + T[:3, 3]


def icp_register(source: np.ndarray, target: np.ndarray,
                 init_T: np.ndarray | None = None,
                 config: ICPConfig = ICPConfig()) -> ICPResult:
    """Register source points onto a target cloud by trimmed point-to-point ICP.

    source: (N, 3) arch template vertices in the dental frame.
    target: (M, 3) observed cloud in the camera frame (e.g. backprojected depth).
    init_T: optional 4x4 seed pose (dental -> camera); identity if None. A good
        seed is the previous frame's pose — ICP has a limited basin of convergence.
    Returns the refined pose, inlier RMSE, and convergence diagnostics.
    """
    source = np.asarray(source, dtype=float).reshape(-1, 3)
    target = np.asarray(target, dtype=float).reshape(-1, 3)
    if len(source) < config.min_inliers or len(target) < config.min_inliers:
        raise ValueError(f"need >= {config.min_inliers} points on both sides, "
                         f"got source={len(source)} target={len(target)}")

    tree = cKDTree(target)
    T = np.eye(4) if init_T is None else np.asarray(init_T, dtype=float).copy()

    rmse = float("inf")
    n_inliers = 0
    converged = False
    it = 0
    for it in range(1, config.max_iters + 1):
        moved = _apply(T, source)
        dist, idx = tree.query(moved, k=1)

        keep = dist <= config.max_corr_dist_mm
        if config.trim_ratio < 1.0 and keep.sum() > config.min_inliers:
            # additionally keep only the closest trim_ratio fraction of survivors
            kept_d = np.where(keep, dist, np.inf)
            cutoff = np.quantile(kept_d[np.isfinite(kept_d)], config.trim_ratio)
            keep &= dist <= cutoff

        n_inliers = int(keep.sum())
        if n_inliers < config.min_inliers:
            # not enough overlap to fit — bail with whatever pose we have
            break

        src_in = source[keep]
        dst_in = target[idx[keep]]
        R, t, rmse = rigid_transform_svd(src_in, dst_in)
        T_step = to_homogeneous(R, t)

        # The fit maps the ORIGINAL source to the target, so it replaces T rather
        # than composing onto it (src_in is taken from untransformed `source`).
        delta = np.linalg.norm(T_step[:3, 3] - T[:3, 3])
        T = T_step
        if delta < config.tol_mm:
            converged = True
            break

    return ICPResult(T=T, rmse_mm=rmse, n_iters=it,
                     n_inliers=n_inliers, converged=converged)


def _arch_pose_icp(template: np.ndarray, cloud: np.ndarray,
                   seed: np.ndarray | None, config: ICPConfig) -> FramePose | None:
    """One arch's pose for one frame; None if ICP can't find enough overlap.

    FramePose.n_markers carries the inlier count, rmse_mm the inlier RMSE."""
    res = icp_register(template, cloud, init_T=seed, config=config)
    if res.n_inliers < config.min_inliers:
        return None
    return FramePose(T=res.T, rmse_mm=res.rmse_mm, n_markers=res.n_inliers)


def track_jaw_icp(upper_template: np.ndarray, lower_template: np.ndarray,
                  frames: list[dict], config: ICPConfig = ICPConfig(),
                  rmse_gate_mm: float | None = None) -> list[JawFrame]:
    """Per-frame 6DOF jaw pose from depth clouds, markerless.

    upper_template / lower_template: (N, 3) arch vertices (dental frame, mm).
    frames: [{"frame": int, "t_ms": float, "cloud": (M, 3) camera-frame points}, ...]
        Each cloud is the whole scene; ICP isolates each arch by trimming.
    Each arch is seeded from its own pose in the previous *tracked* frame, so the
    first frame must have enough overlap from the identity/default seed (the
    capture protocol should start near the scan's coordinate convention, or pass
    a seed via the first frame's optional "seed_upper"/"seed_lower").
    Frames whose fit is missing or worse than rmse_gate_mm on either arch are skipped.
    """
    results: list[JawFrame] = []
    seed_up: np.ndarray | None = None
    seed_lo: np.ndarray | None = None
    for f in frames:
        cloud = np.asarray(f["cloud"], dtype=float).reshape(-1, 3)
        up = _arch_pose_icp(upper_template, cloud,
                            f.get("seed_upper", seed_up), config)
        lo = _arch_pose_icp(lower_template, cloud,
                            f.get("seed_lower", seed_lo), config)
        if up is None or lo is None:
            continue
        if rmse_gate_mm is not None and (up.rmse_mm > rmse_gate_mm or lo.rmse_mm > rmse_gate_mm):
            continue
        seed_up, seed_lo = up.T, lo.T  # warm-start the next frame
        results.append(JawFrame(frame=int(f["frame"]), t_ms=float(f.get("t_ms", 0.0)),
                                T_jaw=invert(up.T) @ lo.T, upper=up, lower=lo))
    return results
