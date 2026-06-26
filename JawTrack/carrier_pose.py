"""Track B, Pattern 2 — P2-1: carrier 6DOF pose from RGB alone (PnP).

Pattern 1 needed TrueDepth: detect a marker in 2-D, read its depth, back-project
to a 3-D point, then fit two arches by 3-D<->3-D SVD (jaw_tracker). With a rigid
carrier whose ArUco marker layout is KNOWN (carrier_markers.json, mm in the
carrier/dental frame), we can instead solve the carrier's pose directly from the
2-D detections + camera intrinsics by Perspective-n-Point — no depth map at all.

Per frame, per arch:
    cv2.solvePnP(known 3-D marker points, their 2-D image points, K)  ->  pose
and the jaw motion is the lower carrier relative to the upper, exactly as in
jaw_tracker:
    T_jaw(t) = inv(T_cam<-upper(t)) @ T_cam<-lower(t)

Why this matters: Pattern 2 can run from an ordinary RGB video (plus a one-time
camera calibration), so it does not block on the TrueDepth capture, and PnP over
several coded markers is robust. Depth, if available, can still refine later.

Inputs reuse the shared types: carrier markers load like dental_markers.json
(jaw_tracker.load_labeled_points), poses are jaw_tracker.FramePose / JawFrame,
intrinsics are marker_localizer.CameraIntrinsics.

CARRIER DESIGN CONSTRAINT (feeds P2-3): RGB-only PnP of a near-coplanar marker
set is two-fold ambiguous (the classic planar-PnP flip), so the carrier's markers
MUST span depth — place them on posts / a curved or stepped surface, not one flat
plate (a few mm of z spread is enough). If markers end up coplanar, disambiguate
with depth or temporal continuity (seed each frame from the previous pose).
"""

import argparse
import json

import cv2
import numpy as np

import jaw_tracker
from jaw_tracker import MIN_MARKERS_PER_ARCH, FramePose, JawFrame, invert, to_homogeneous
from marker_localizer import CameraIntrinsics


def solve_pose_pnp(object_pts: np.ndarray, image_pts: np.ndarray,
                   K: CameraIntrinsics) -> tuple[np.ndarray, float]:
    """Rigid pose T (4x4, maps object/carrier frame -> camera frame) + mean
    reprojection error (pixels), via PnP. Needs >= 3 non-degenerate points.
    """
    object_pts = np.asarray(object_pts, dtype=np.float64).reshape(-1, 3)
    image_pts = np.asarray(image_pts, dtype=np.float64).reshape(-1, 2)
    if len(object_pts) < MIN_MARKERS_PER_ARCH:
        raise ValueError(f"need >= {MIN_MARKERS_PER_ARCH} points, got {len(object_pts)}")

    k_mat = np.array([[K.fx, 0.0, K.cx], [0.0, K.fy, K.cy], [0.0, 0.0, 1.0]])
    dist = np.zeros((4, 1))  # iPhone frames are rectified before use
    ok, rvec, tvec = cv2.solvePnP(object_pts, image_pts, k_mat, dist,
                                  flags=cv2.SOLVEPNP_SQPNP)
    if not ok:
        raise ValueError("solvePnP failed to find a pose")

    R, _ = cv2.Rodrigues(rvec)
    T = to_homogeneous(R, tvec.ravel())
    proj, _ = cv2.projectPoints(object_pts, rvec, tvec, k_mat, dist)
    reproj_px = float(np.sqrt(np.mean(np.sum(
        (proj.reshape(-1, 2) - image_pts) ** 2, axis=1))))
    return T, reproj_px


def solve_arch_pose_pnp(template: dict[str, np.ndarray],
                        observed_2d: dict[str, np.ndarray],
                        K: CameraIntrinsics) -> FramePose | None:
    """Carrier-arch pose from labelled 2-D detections; None if < 3 in common.

    FramePose.rmse_mm here carries the reprojection error in PIXELS (PnP has no
    metric residual), kept in the shared field so JawFrame stays uniform."""
    keys = sorted(set(template) & set(observed_2d))
    if len(keys) < MIN_MARKERS_PER_ARCH:
        return None
    obj = np.array([template[k] for k in keys], dtype=float)
    img = np.array([observed_2d[k] for k in keys], dtype=float)
    T, reproj_px = solve_pose_pnp(obj, img, K)
    return FramePose(T=T, rmse_mm=reproj_px, n_markers=len(keys))


def track_jaw_pnp(carrier: dict[str, dict[str, np.ndarray]],
                  frames: list[dict], K: CameraIntrinsics) -> list[JawFrame]:
    """Per-frame 6DOF jaw pose from 2-D coded-marker detections (no depth).

    carrier: {"upper": {id: xyz_mm}, "lower": {id: xyz_mm}} (carrier/dental frame)
    frames:  [{"frame": int, "t_ms": float, "points": {id: [u, v]}}, ...]
    Frames where either arch has < 3 visible markers are skipped.
    """
    results: list[JawFrame] = []
    for f in frames:
        pts2d = {k: np.asarray(v, dtype=float) for k, v in f["points"].items()}
        upper = solve_arch_pose_pnp(carrier["upper"], pts2d, K)
        lower = solve_arch_pose_pnp(carrier["lower"], pts2d, K)
        if upper is None or lower is None:
            continue
        T_jaw = invert(upper.T) @ lower.T
        results.append(JawFrame(frame=int(f["frame"]), t_ms=float(f.get("t_ms", 0.0)),
                                T_jaw=T_jaw, upper=upper, lower=lower))
    return results


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("carrier_markers", help="carrier_markers.json (mm, keyed by id)")
    ap.add_argument("detections2d", help="per-frame 2D detections json "
                                         '{"frames":[{"frame","t_ms","points":{id:[u,v]}}]}')
    ap.add_argument("intrinsics", help="camera intrinsics json")
    ap.add_argument("--out", default="jaw_motion.json")
    args = ap.parse_args()

    carrier = jaw_tracker.load_labeled_points(args.carrier_markers)
    K = CameraIntrinsics.from_json(args.intrinsics)
    with open(args.detections2d) as fh:
        frames = json.load(fh)["frames"]

    jaw_frames = track_jaw_pnp(carrier, frames, K)
    if not jaw_frames:
        raise SystemExit("no frame had >= 3 visible markers on both arches")
    jaw_tracker.save_motion(jaw_frames, args.out)
    reproj = [max(jf.upper.rmse_mm, jf.lower.rmse_mm) for jf in jaw_frames]
    print(f"tracked {len(jaw_frames)}/{len(frames)} frames (RGB-only PnP)")
    print(f"reprojection (px): median={np.median(reproj):.3f} max={np.max(reproj):.3f}")
    print("saved:", args.out)


if __name__ == "__main__":
    main()
