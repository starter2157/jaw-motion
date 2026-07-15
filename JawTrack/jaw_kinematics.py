"""S6 module: 6DOF jaw-motion signal processing + accuracy math (Track B).

The measurement core of the "ruler". It turns a jaw_motion.json trajectory
(per-frame 4x4 ``T_jaw`` of the lower arch in the dental frame, identity at the
bite pose — see jaw_tracker.py) into interpretable 6DOF signals, smooths them
correctly on the pose manifold, and provides the pure metric functions used by
precision_analysis.py.

All positions are millimetres, angles degrees, time seconds (derivatives).

Why not just low-pass the 4x4 matrices: element-wise filtering of a rotation
matrix does not return a rotation. We split each pose into a translation vector
(Savitzky-Golay per axis) and a unit quaternion whose sign is made continuous
against the previous frame (undoing the q/-q double cover), filter each
component, then renormalise. For the modest rotations of jaw motion this matches
Slerp-based smoothing to well under sensor noise and mirrors the JTS pipeline.
"""

from __future__ import annotations

import json
from typing import NamedTuple

import numpy as np
from scipy.signal import savgol_filter
from scipy.spatial.transform import Rotation

DEFAULT_SMOOTH_WINDOW = 7
DEFAULT_SMOOTH_POLYORDER = 2
TARGET_RMSE_MM = 0.5  # project accuracy target at the teeth


class Motion(NamedTuple):
    """A loaded jaw_motion.json: parallel arrays plus the raw payload."""
    frame: np.ndarray      # (N,) int frame indices
    t_ms: np.ndarray       # (N,) float timestamps in ms
    T: np.ndarray          # (N, 4, 4) lower-arch pose in the dental frame
    raw: dict              # original parsed JSON (schema-preserving round-trip)


# --------------------------------------------------------------------------- IO

def load_motion(path: str) -> Motion:
    """Parse a jaw_motion.json written by jaw_tracker.save_motion."""
    with open(path) as fh:
        raw = json.load(fh)
    frames = raw["frames"]
    if not frames:
        raise ValueError(f"{path} has no frames")
    frame = np.array([int(f["frame"]) for f in frames])
    t_ms = np.array([float(f.get("t_ms", 0.0)) for f in frames])
    T = np.array([np.asarray(f["T"], dtype=float) for f in frames])
    return Motion(frame=frame, t_ms=t_ms, T=T, raw=raw)


def save_smoothed_motion(motion: Motion, T_smoothed: np.ndarray, path: str) -> None:
    """Write a jaw_motion.json identical to the source but with smoothed poses.

    Every other per-frame field (rmse_mm, n_markers, ...) is preserved so the
    output stays a drop-in input for visualize_jaw / precision_analysis.
    """
    payload = dict(motion.raw)
    payload["smoothed"] = True
    payload["frames"] = [
        {**fr, "T": np.asarray(T_smoothed[i]).tolist()}
        for i, fr in enumerate(motion.raw["frames"])
    ]
    with open(path, "w") as fh:
        json.dump(payload, fh, indent=2)


# ------------------------------------------------------------------ conversions

def transforms_to_tq(T: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Split (N,4,4) into translations (N,3) and sign-continuous quats (N,4 xyzw)."""
    T = np.asarray(T, dtype=float)
    trans = T[:, :3, 3].copy()
    quats = Rotation.from_matrix(T[:, :3, :3]).as_quat()  # (N,4) xyzw
    # Undo the quaternion double cover: keep each frame in the same hemisphere as
    # its predecessor so the per-component signal is continuous for filtering.
    for i in range(1, len(quats)):
        if float(np.dot(quats[i], quats[i - 1])) < 0.0:
            quats[i] = -quats[i]
    return trans, quats


def tq_to_transforms(trans: np.ndarray, quats: np.ndarray) -> np.ndarray:
    """Rebuild (N,4,4) from translations and (unnormalised) quaternions."""
    quats = np.asarray(quats, dtype=float)
    norms = np.linalg.norm(quats, axis=1, keepdims=True)
    quats = quats / np.where(norms == 0.0, 1.0, norms)
    R = Rotation.from_quat(quats).as_matrix()  # (N,3,3)
    N = len(trans)
    T = np.tile(np.eye(4), (N, 1, 1))
    T[:, :3, :3] = R
    T[:, :3, 3] = trans
    return T


# --------------------------------------------------------------------- smoothing

def _odd_window(window: int, n: int, polyorder: int) -> int | None:
    """Largest usable odd window <= min(window, n); None if too few frames."""
    w = min(int(window), n)
    if w % 2 == 0:
        w -= 1  # savgol needs an odd length
    if w <= polyorder or w < 3:
        return None
    return w


def smooth_transforms(T: np.ndarray, window: int = DEFAULT_SMOOTH_WINDOW,
                      polyorder: int = DEFAULT_SMOOTH_POLYORDER) -> np.ndarray:
    """Savitzky-Golay smoothing of a 6DOF pose trajectory (translation + rotation).

    Returns a copy unchanged when the sequence is too short for the filter, so it
    is always safe to call. See the module docstring for the manifold handling.
    """
    T = np.asarray(T, dtype=float)
    n = len(T)
    w = _odd_window(window, n, polyorder)
    if w is None:
        return T.copy()
    trans, quats = transforms_to_tq(T)
    trans_s = savgol_filter(trans, w, polyorder, axis=0)
    quats_s = savgol_filter(quats, w, polyorder, axis=0)
    return tq_to_transforms(trans_s, quats_s)


# ------------------------------------------------------------------ pose helpers

def transform_points(T: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """Apply a single 4x4 transform to (M,3) points -> (M,3)."""
    T = np.asarray(T, dtype=float)
    pts = np.asarray(pts, dtype=float)
    return pts @ T[:3, :3].T + T[:3, 3]


def point_rmse_mm(Ta: np.ndarray, Tb: np.ndarray, pts: np.ndarray) -> float:
    """RMS distance between the same points carried by two transforms.

    This is the clinically meaningful error: how far the teeth land under the
    estimated pose versus the reference pose (RMSE "at the teeth").
    """
    diff = transform_points(Ta, pts) - transform_points(Tb, pts)
    return float(np.sqrt(np.mean(np.sum(diff ** 2, axis=1))))


def geodesic_angle_deg(Ra: np.ndarray, Rb: np.ndarray) -> float:
    """Smallest rotation angle (deg) between two rotation matrices."""
    R = np.asarray(Ra, dtype=float).T @ np.asarray(Rb, dtype=float)
    cos = (np.trace(R) - 1.0) / 2.0
    return float(np.degrees(np.arccos(np.clip(cos, -1.0, 1.0))))


def average_rotation(R: np.ndarray) -> np.ndarray:
    """Chordal L2 mean rotation of a stack (N,3,3) via Markley's quaternion method."""
    quats = Rotation.from_matrix(np.asarray(R, dtype=float)).as_quat()  # (N,4)
    flip = (quats @ quats[0]) < 0.0
    quats = np.where(flip[:, None], -quats, quats)
    M = quats.T @ quats
    _, vecs = np.linalg.eigh(M)
    return Rotation.from_quat(vecs[:, -1]).as_matrix()


def times_seconds(t_ms: np.ndarray, fps: float = 30.0) -> np.ndarray:
    """Timestamps in seconds; fall back to frame index / fps if t_ms is unusable."""
    t = np.asarray(t_ms, dtype=float) / 1000.0
    if t.size < 2 or not np.all(np.diff(t) > 0):
        t = np.arange(t.size, dtype=float) / float(fps)
    return t


# --------------------------------------------------------------------- metrics

def static_precision(T: np.ndarray, pts: np.ndarray) -> dict:
    """Jitter of a nominally static capture — the JTS-comparable precision floor.

    With no real motion the true pose is the mean; the spread about it is the
    system's precision. ``point_precision_rms_mm`` is the headline number to put
    next to JTS's ~0.6 mm.
    """
    T = np.asarray(T, dtype=float)
    P = np.stack([transform_points(Ti, pts) for Ti in T])   # (N, M, 3)
    dev = P - P.mean(axis=0, keepdims=True)
    point_precision_rms_mm = float(np.sqrt(np.mean(np.sum(dev ** 2, axis=2))))

    trans = T[:, :3, 3]
    trans_dev = trans - trans.mean(axis=0, keepdims=True)
    translation_rms_mm = float(np.sqrt(np.mean(np.sum(trans_dev ** 2, axis=1))))

    Rbar = average_rotation(T[:, :3, :3])
    ang = np.array([geodesic_angle_deg(Rbar, Ri) for Ri in T[:, :3, :3]])
    return {
        "point_precision_rms_mm": point_precision_rms_mm,
        "translation_rms_mm": translation_rms_mm,
        "translation_std_xyz_mm": trans.std(axis=0).tolist(),
        "rotation_rms_deg": float(np.sqrt(np.mean(ang ** 2))),
        "n_frames": int(len(T)),
    }


def accuracy_vs_reference(T_est: np.ndarray, T_gt: np.ndarray,
                          pts: np.ndarray, target_mm: float = TARGET_RMSE_MM) -> dict:
    """Per-frame error of an estimated trajectory against a known ground truth."""
    T_est = np.asarray(T_est, dtype=float)
    T_gt = np.asarray(T_gt, dtype=float)
    if len(T_est) != len(T_gt):
        raise ValueError(f"length mismatch: est {len(T_est)} vs gt {len(T_gt)}")
    n = len(T_est)
    per_frame_point = np.array([point_rmse_mm(T_est[i], T_gt[i], pts) for i in range(n)])
    t_err = np.linalg.norm(T_est[:, :3, 3] - T_gt[:, :3, 3], axis=1)
    rot_err = np.array([geodesic_angle_deg(T_est[i][:3, :3], T_gt[i][:3, :3])
                        for i in range(n)])
    point_rmse = float(np.sqrt(np.mean(per_frame_point ** 2)))
    return {
        "point_rmse_mm": point_rmse,
        "point_error_max_mm": float(per_frame_point.max()),
        "translation_rmse_mm": float(np.sqrt(np.mean(t_err ** 2))),
        "translation_error_max_mm": float(t_err.max()),
        "rotation_rmse_deg": float(np.sqrt(np.mean(rot_err ** 2))),
        "rotation_error_max_deg": float(rot_err.max()),
        "target_mm": float(target_mm),
        "target_pass": bool(point_rmse <= target_mm),
        "n_frames": n,
    }


def kinematics_summary(T: np.ndarray, t_s: np.ndarray) -> dict:
    """Peak/RMS translational and angular speed — flags implausible tracking spikes."""
    T = np.asarray(T, dtype=float)
    n = len(T)
    if n < 2:
        return {"peak_translational_speed_mm_s": 0.0, "rms_translational_speed_mm_s": 0.0,
                "peak_angular_speed_deg_s": 0.0, "rms_angular_speed_deg_s": 0.0,
                "n_frames": int(n)}
    t_s = np.asarray(t_s, dtype=float)
    vel = np.gradient(T[:, :3, 3], t_s, axis=0)           # (N,3) mm/s
    speed = np.linalg.norm(vel, axis=1)

    R = T[:, :3, :3]
    ang_speed = np.zeros(n)
    for i in range(n):
        lo, hi = max(i - 1, 0), min(i + 1, n - 1)
        dt = t_s[hi] - t_s[lo]
        if dt > 0:
            ang_speed[i] = geodesic_angle_deg(R[lo], R[hi]) / dt
    return {
        "peak_translational_speed_mm_s": float(speed.max()),
        "rms_translational_speed_mm_s": float(np.sqrt(np.mean(speed ** 2))),
        "peak_angular_speed_deg_s": float(ang_speed.max()),
        "rms_angular_speed_deg_s": float(np.sqrt(np.mean(ang_speed ** 2))),
        "n_frames": int(n),
    }
