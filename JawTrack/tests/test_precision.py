"""Ruler tests: 6DOF smoothing + precision/accuracy metrics (jaw_kinematics /
precision_analysis). Synthetic ground truth — no clinic data required.

Run:  pytest tests/test_precision.py -v
"""

import json
import math
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import jaw_kinematics as jk  # noqa: E402
from precision_analysis import (  # noqa: E402
    DEFAULT_REF_POINTS,
    PrecisionReport,
    analyze,
    load_reference_points,
)


def rot_z(deg: float) -> np.ndarray:
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def make_T(R: np.ndarray, t) -> np.ndarray:
    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = np.asarray(t, dtype=float)
    return T


def motion_payload(Ts, t_ms) -> dict:
    return {
        "coordinate_frame": "dental", "units": "mm",
        "frames": [
            {"frame": i, "t_ms": float(t_ms[i]), "T": np.asarray(T).tolist(),
             "rmse_mm": {"upper": 0.01, "lower": 0.02},
             "n_markers": {"upper": 4, "lower": 4}}
            for i, T in enumerate(Ts)
        ],
    }


def make_motion(Ts, t_ms=None) -> jk.Motion:
    Ts = np.asarray(Ts, dtype=float)
    n = len(Ts)
    if t_ms is None:
        t_ms = np.arange(n) * 1000.0 / 30.0
    t_ms = np.asarray(t_ms, dtype=float)
    return jk.Motion(frame=np.arange(n), t_ms=t_ms, T=Ts, raw=motion_payload(Ts, t_ms))


def is_rotation(R: np.ndarray, tol: float = 1e-9) -> bool:
    return (np.allclose(R @ R.T, np.eye(3), atol=tol)
            and abs(np.linalg.det(R) - 1.0) < tol)


# ------------------------------------------------------------------ conversions

def test_tq_roundtrip_recovers_transforms():
    Ts = np.stack([make_T(rot_z(a), [a * 0.1, -a * 0.05, 1.0]) for a in range(0, 40, 4)])
    trans, quats = jk.transforms_to_tq(Ts)
    back = jk.tq_to_transforms(trans, quats)
    assert np.allclose(back, Ts, atol=1e-9)


def test_transforms_to_tq_enforces_quaternion_continuity():
    # rotations straddling large angles must not flip hemisphere frame-to-frame
    Ts = np.stack([make_T(rot_z(a), [0, 0, 0]) for a in range(-160, 161, 20)])
    _, quats = jk.transforms_to_tq(Ts)
    dots = np.sum(quats[1:] * quats[:-1], axis=1)
    assert np.all(dots >= 0.0)


# --------------------------------------------------------------------- smoothing

def test_smooth_preserves_constant_velocity_ramp():
    # savgol (polyorder 2) reproduces a linear translation ramp exactly
    Ts = np.stack([make_T(np.eye(3), [0.5 * i, -0.2 * i, 1.0]) for i in range(30)])
    out = jk.smooth_transforms(Ts, window=7, polyorder=2)
    assert np.allclose(out[:, :3, 3], Ts[:, :3, 3], atol=1e-6)


def test_smooth_reduces_static_jitter():
    rng = np.random.default_rng(0)
    base = np.tile(np.eye(4), (60, 1, 1))
    noisy = base.copy()
    noisy[:, :3, 3] += rng.normal(scale=0.2, size=(60, 3))
    out = jk.smooth_transforms(noisy, window=11, polyorder=2)
    raw_std = noisy[:, :3, 3].std()
    smooth_std = out[:, :3, 3].std()
    assert smooth_std < raw_std * 0.7


def test_smooth_outputs_valid_rotations():
    Ts = np.stack([make_T(rot_z(a), [0, 0, 0]) for a in range(-100, 101, 5)])
    out = jk.smooth_transforms(Ts, window=9, polyorder=2)
    assert all(is_rotation(T[:3, :3], tol=1e-6) for T in out)


def test_smooth_tracks_rotation_without_blowup():
    Ts = np.stack([make_T(rot_z(a), [0, 0, 0]) for a in range(-100, 101, 4)])
    out = jk.smooth_transforms(Ts, window=7, polyorder=2)
    max_dev = max(jk.geodesic_angle_deg(Ts[i][:3, :3], out[i][:3, :3])
                  for i in range(len(Ts)))
    assert max_dev < 1.0


def test_smooth_too_short_sequence_is_returned_unchanged():
    # fewer frames than the minimum filter width (3 for polyorder 2) -> exact copy
    Ts = np.stack([make_T(np.eye(3), [i, 0, 0]) for i in range(2)])
    out = jk.smooth_transforms(Ts, window=7, polyorder=2)
    assert np.array_equal(out, Ts)


def test_smooth_even_window_and_oversized_window_are_handled():
    Ts = np.stack([make_T(np.eye(3), [0.3 * i, 0, 1.0]) for i in range(11)])
    even = jk.smooth_transforms(Ts, window=8, polyorder=2)
    huge = jk.smooth_transforms(Ts, window=999, polyorder=2)
    assert even.shape == Ts.shape and huge.shape == Ts.shape
    assert all(is_rotation(T[:3, :3]) for T in even)


# ------------------------------------------------------------------ pose helpers

def test_point_rmse_zero_for_identical_transforms():
    T = make_T(rot_z(12.0), [1.0, 2.0, 3.0])
    assert jk.point_rmse_mm(T, T, DEFAULT_REF_POINTS) == pytest.approx(0.0, abs=1e-12)


def test_point_rmse_equals_pure_translation_offset():
    delta = np.array([0.3, -0.1, 0.05])
    Ta = make_T(np.eye(3), [0, 0, 0])
    Tb = make_T(np.eye(3), delta)
    assert jk.point_rmse_mm(Ta, Tb, DEFAULT_REF_POINTS) == pytest.approx(
        float(np.linalg.norm(delta)), abs=1e-9)


def test_point_rmse_matches_manual_rotation():
    Ta = np.eye(4)
    Tb = make_T(rot_z(2.0), [0, 0, 0])
    diff = DEFAULT_REF_POINTS @ Tb[:3, :3].T - DEFAULT_REF_POINTS
    expected = math.sqrt(np.mean(np.sum(diff ** 2, axis=1)))
    assert jk.point_rmse_mm(Ta, Tb, DEFAULT_REF_POINTS) == pytest.approx(expected, abs=1e-9)


def test_geodesic_angle_deg_known_values():
    assert jk.geodesic_angle_deg(np.eye(3), np.eye(3)) == pytest.approx(0.0, abs=1e-9)
    assert jk.geodesic_angle_deg(np.eye(3), rot_z(30.0)) == pytest.approx(30.0, abs=1e-6)
    assert jk.geodesic_angle_deg(rot_z(10.0), rot_z(-20.0)) == pytest.approx(30.0, abs=1e-6)


def test_average_rotation_is_symmetric_mean():
    Rs = np.stack([rot_z(-20.0), rot_z(0.0), rot_z(20.0)])
    assert jk.geodesic_angle_deg(jk.average_rotation(Rs), np.eye(3)) < 1e-6


def test_times_seconds_falls_back_when_tms_flat():
    t = jk.times_seconds(np.zeros(5), fps=30.0)
    assert np.allclose(np.diff(t), 1.0 / 30.0)


# ---------------------------------------------------------------- static precision

def test_static_precision_zero_for_constant_pose():
    Ts = np.tile(make_T(rot_z(5.0), [1.0, 0.0, 2.0]), (20, 1, 1))
    sp = jk.static_precision(Ts, DEFAULT_REF_POINTS)
    assert sp["point_precision_rms_mm"] == pytest.approx(0.0, abs=1e-9)
    assert sp["translation_rms_mm"] == pytest.approx(0.0, abs=1e-9)
    assert sp["rotation_rms_deg"] == pytest.approx(0.0, abs=1e-6)


def test_static_precision_recovers_injected_translation_noise():
    rng = np.random.default_rng(1)
    sigma = 0.15
    Ts = np.tile(np.eye(4), (400, 1, 1)).copy()
    Ts[:, :3, 3] += rng.normal(scale=sigma, size=(400, 3))
    sp = jk.static_precision(Ts, DEFAULT_REF_POINTS)
    # per-axis std ~ sigma; translation rms ~ sigma*sqrt(3)
    assert np.allclose(sp["translation_std_xyz_mm"], sigma, atol=0.03)
    assert sp["translation_rms_mm"] == pytest.approx(sigma * math.sqrt(3), abs=0.05)


# ------------------------------------------------------------------ accuracy

def test_accuracy_zero_when_est_equals_gt():
    Ts = np.stack([make_T(rot_z(a), [0.2 * a, 0, 1.0]) for a in range(10)])
    ac = jk.accuracy_vs_reference(Ts, Ts, DEFAULT_REF_POINTS)
    assert ac["point_rmse_mm"] == pytest.approx(0.0, abs=1e-9)
    assert ac["rotation_rmse_deg"] == pytest.approx(0.0, abs=1e-9)
    assert ac["target_pass"] is True


def test_accuracy_translation_offset_matches_and_flags_target():
    gt = np.stack([make_T(np.eye(3), [0, 0, 1.0]) for _ in range(8)])
    est_small = gt.copy()
    est_small[:, 0, 3] += 0.3
    ac = jk.accuracy_vs_reference(est_small, gt, DEFAULT_REF_POINTS, target_mm=0.5)
    assert ac["translation_rmse_mm"] == pytest.approx(0.3, abs=1e-9)
    assert ac["point_rmse_mm"] == pytest.approx(0.3, abs=1e-9)
    assert ac["rotation_rmse_deg"] == pytest.approx(0.0, abs=1e-9)
    assert ac["target_pass"] is True

    est_big = gt.copy()
    est_big[:, 0, 3] += 0.9
    ac_big = jk.accuracy_vs_reference(est_big, gt, DEFAULT_REF_POINTS, target_mm=0.5)
    assert ac_big["target_pass"] is False


def test_accuracy_rotation_error_matches_manual():
    gt = np.stack([make_T(np.eye(3), [0, 0, 1.0]) for _ in range(6)])
    est = np.stack([make_T(rot_z(1.5), [0, 0, 1.0]) for _ in range(6)])
    ac = jk.accuracy_vs_reference(est, gt, DEFAULT_REF_POINTS)
    assert ac["rotation_rmse_deg"] == pytest.approx(1.5, abs=1e-6)
    diff = DEFAULT_REF_POINTS @ rot_z(1.5).T - DEFAULT_REF_POINTS
    expected = math.sqrt(np.mean(np.sum(diff ** 2, axis=1)))
    assert ac["point_rmse_mm"] == pytest.approx(expected, abs=1e-9)


def test_accuracy_length_mismatch_raises():
    a = np.tile(np.eye(4), (5, 1, 1))
    b = np.tile(np.eye(4), (4, 1, 1))
    with pytest.raises(ValueError):
        jk.accuracy_vs_reference(a, b, DEFAULT_REF_POINTS)


# ------------------------------------------------------------------ kinematics

def test_kinematics_constant_velocity():
    v = 5.0  # mm per frame
    fps = 30.0
    Ts = np.stack([make_T(np.eye(3), [v * i, 0, 1.0]) for i in range(20)])
    t_s = np.arange(20) / fps
    kin = jk.kinematics_summary(Ts, t_s)
    assert kin["peak_translational_speed_mm_s"] == pytest.approx(v * fps, rel=1e-6)
    assert kin["peak_angular_speed_deg_s"] == pytest.approx(0.0, abs=1e-9)


# --------------------------------------------------------------- report / IO

def test_load_reference_points_from_dental_markers(tmp_path):
    dm = {"upper": {"U1": [0, 0, 0], "U2": [1, 0, 0], "U3": [0, 1, 0]},
          "lower": {"L1": [0, 0, 0], "L2": [2, 0, 0], "L3": [0, 2, 0], "L4": [2, 2, 0]}}
    p = tmp_path / "dental_markers.json"
    p.write_text(json.dumps(dm))
    pts = load_reference_points(str(p), "lower")
    assert pts.shape == (4, 3)


def test_load_reference_points_falls_back_when_too_few():
    assert load_reference_points(None).shape == DEFAULT_REF_POINTS.shape


def test_load_and_save_smoothed_motion_roundtrip(tmp_path):
    Ts = np.stack([make_T(rot_z(0.5 * i), [0.3 * i, 0, 1.0]) for i in range(12)])
    src = tmp_path / "jaw_motion.json"
    src.write_text(json.dumps(motion_payload(Ts, np.arange(12) * 33.0)))
    motion = jk.load_motion(str(src))
    assert motion.T.shape == (12, 4, 4)
    T_s = jk.smooth_transforms(motion.T)
    out = tmp_path / "smoothed.json"
    jk.save_smoothed_motion(motion, T_s, str(out))
    reloaded = json.loads(out.read_text())
    assert reloaded["smoothed"] is True
    # non-pose fields preserved
    assert reloaded["frames"][0]["rmse_mm"] == {"upper": 0.01, "lower": 0.02}
    assert np.allclose(np.asarray(reloaded["frames"][5]["T"]), T_s[5])


def test_analyze_static_report_passes_and_serializes():
    Ts = np.tile(make_T(np.eye(3), [0, 0, 1.0]), (25, 1, 1))
    report = analyze(make_motion(Ts), DEFAULT_REF_POINTS)
    assert isinstance(report, PrecisionReport)
    assert report.accuracy is None
    assert report.passed is True
    json.dumps(report.to_dict())  # must be JSON-serialisable


def test_analyze_accuracy_path_flags_failure():
    gt = np.stack([make_T(np.eye(3), [0, 0, 1.0]) for _ in range(15)])
    est = gt.copy()
    est[:, 0, 3] += 1.0  # 1 mm off, target 0.5
    report = analyze(make_motion(est), DEFAULT_REF_POINTS,
                     ground_truth=make_motion(gt), smooth=True)
    assert report.accuracy is not None
    assert report.passed is False
