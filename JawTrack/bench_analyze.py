"""Bench accuracy analysis: known-displacement / known-tilt ladder (Track B).

precision_analysis.py gives the static jitter floor and a frame-by-frame
comparison against a full ground-truth trajectory. The bench test is different:
several *static holds*, each at a displacement (or tilt) we know from a
caliper-measured coupon. This tool reduces each hold to its mean pose, measures
the change from the zero pose, and compares it to the known coupon value.

Each clip = one jaw_motion.json (one shim level, recorded as its own short
capture). Averaging the static frames IS the denoiser, so no smoothing is
needed. Reference points are the lower-arch marker centres from the carrier
file (the physical points the rigid body carries); the displacement metric is
point-based and, for a pure translation, equals the translation magnitude.

Two modes:
  translation  each coupon lifts the upper by its thickness -> known |Δ| in mm;
               truth rotation is 0 (the rotation column is a leakage check).
  tilt         different coupons on the 3 posts tilt the plate; truth angle =
               atan(Δ / baseline) deg (default baseline 41 mm), Δ = back-minus-
               front coupon difference (the translation column is the check).

Exit code 0 = pass, 1 = target missed. Usage:
    python bench_analyze.py --zero run_zero/jaw_motion.json \
        --level 1  run_1mm/jaw_motion.json \
        --level 2  run_2mm/jaw_motion.json \
        --level 5  run_5mm/jaw_motion.json \
        --level 10 run_10mm/jaw_motion.json \
        --dental-markers ../output/bench_print/carrier_markers_bench.json \
        --mode translation --report accuracy.json
"""

import argparse
import json
import sys
from dataclasses import dataclass

import numpy as np

import jaw_kinematics as jk
import precision_analysis as pa


@dataclass(frozen=True)
class LevelResult:
    value: float           # coupon thickness / difference (mm) that defines truth
    truth_disp_mm: float
    truth_rot_deg: float
    meas_disp_mm: float
    meas_rot_deg: float
    n_frames: int

    @property
    def disp_err_mm(self) -> float:
        return self.meas_disp_mm - self.truth_disp_mm

    @property
    def rot_err_deg(self) -> float:
        return self.meas_rot_deg - self.truth_rot_deg


def mean_pose(path: str) -> tuple[np.ndarray, int]:
    """Average 4x4 pose of a static hold: mean translation + chordal-mean rotation."""
    motion = jk.load_motion(path)
    T = motion.T
    M = np.eye(4)
    M[:3, :3] = jk.average_rotation(T[:, :3, :3])
    M[:3, 3] = T[:, :3, 3].mean(axis=0)
    return M, int(len(T))


AXES = {"x": 0, "y": 1, "z": 2}


def measure(zero: np.ndarray, level: np.ndarray, pts: np.ndarray,
            axis: str | None = None) -> tuple[float, float]:
    """Displacement (mm) and rotation angle (deg) of a level vs the zero hold.

    axis=None  -> full 3-D point displacement magnitude (use when the fixture
                  constrains all three axes, e.g. pinned/keyed stands).
    axis='z'   -> component along that bench axis only. Correct when the shims
                  constrain ONE axis and the stack is free to be re-placed
                  laterally between clips: the unconstrained components carry
                  re-placement scatter, not tracking error.
    """
    disp = jk.transform_points(level, pts) - jk.transform_points(zero, pts)
    if axis is None:
        disp_mm = float(np.sqrt(np.mean(np.sum(disp ** 2, axis=1))))
    else:
        disp_mm = float(abs(np.mean(disp[:, AXES[axis]])))
    rot_deg = jk.geodesic_angle_deg(zero[:3, :3], level[:3, :3])
    return disp_mm, rot_deg


def analyze_levels(zero_path: str, levels: list[tuple[float, str]], pts: np.ndarray,
                   mode: str, baseline_mm: float,
                   axis: str | None = None) -> list[LevelResult]:
    zero, _ = mean_pose(zero_path)
    out: list[LevelResult] = []
    for value, path in levels:
        Tk, n = mean_pose(path)
        d_mm, r_deg = measure(zero, Tk, pts, axis)
        if mode == "translation":
            truth_disp, truth_rot = float(value), 0.0
        else:  # tilt: value = back-minus-front coupon difference (mm)
            truth_disp, truth_rot = float("nan"), float(np.degrees(np.arctan(value / baseline_mm)))
        out.append(LevelResult(value, truth_disp, truth_rot, d_mm, r_deg, n))
    return out


def rms(xs: list[float]) -> float:
    a = np.asarray([x for x in xs if np.isfinite(x)], dtype=float)
    return float(np.sqrt(np.mean(a ** 2))) if a.size else float("nan")


def report(results: list[LevelResult], mode: str, target_mm: float,
           rot_target_deg: float) -> dict:
    if mode == "translation":
        primary = [r.disp_err_mm for r in results]
        primary_rms, unit, tgt = rms(primary), "mm", target_mm
        passed = all(abs(r.disp_err_mm) <= target_mm for r in results)
    else:
        primary = [r.rot_err_deg for r in results]
        primary_rms, unit, tgt = rms(primary), "deg", rot_target_deg
        passed = all(abs(r.rot_err_deg) <= rot_target_deg for r in results)

    print(f"bench accuracy — mode={mode}  levels={len(results)}  target={tgt:g} {unit}")
    print(f"{'coupon':>8} {'truth_mm':>9} {'meas_mm':>9} {'err_mm':>8} "
          f"{'truth_deg':>10} {'meas_deg':>9} {'err_deg':>8} {'n':>4}")
    for r in results:
        print(f"{r.value:>8.2f} {r.truth_disp_mm:>9.3f} {r.meas_disp_mm:>9.3f} "
              f"{r.disp_err_mm:>8.3f} {r.truth_rot_deg:>10.3f} {r.meas_rot_deg:>9.3f} "
              f"{r.rot_err_deg:>8.3f} {r.n_frames:>4d}")
    verdict = "PASS" if passed else "FAIL"
    print(f"primary error RMSE = {primary_rms:.4f} {unit}  ->  {verdict} "
          f"(target {tgt:g} {unit})")
    print("(in translation mode the deg columns are leakage; in tilt mode the mm "
          "columns are leakage — both should stay small)")
    return {
        "mode": mode, "target": tgt, "unit": unit, "passed": passed,
        "primary_error_rms": primary_rms,
        "levels": [{"value": r.value, "truth_disp_mm": r.truth_disp_mm,
                    "meas_disp_mm": r.meas_disp_mm, "disp_err_mm": r.disp_err_mm,
                    "truth_rot_deg": r.truth_rot_deg, "meas_rot_deg": r.meas_rot_deg,
                    "rot_err_deg": r.rot_err_deg, "n_frames": r.n_frames}
                   for r in results],
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zero", required=True, help="jaw_motion.json of the zero-pose hold")
    ap.add_argument("--level", nargs=2, action="append", metavar=("VALUE_MM", "MOTION_JSON"),
                    required=True, help="coupon value (mm) + its jaw_motion.json; repeatable")
    ap.add_argument("--dental-markers", help="carrier_markers_bench.json for lower ref points")
    ap.add_argument("--arch", default="lower")
    ap.add_argument("--mode", choices=["translation", "tilt"], default="translation")
    ap.add_argument("--baseline", type=float, default=41.0,
                    help="tilt mode: post baseline in mm (mini stand = 41)")
    ap.add_argument("--axis", choices=sorted(AXES),
                    help="measure displacement along this bench axis only "
                         "(use when the shims constrain one axis and the stack "
                         "is re-placed laterally between clips)")
    ap.add_argument("--target-mm", type=float, default=jk.TARGET_RMSE_MM)
    ap.add_argument("--rot-target-deg", type=float, default=0.5)
    ap.add_argument("--report", help="optional path for a JSON report")
    args = ap.parse_args()

    levels = [(float(v), p) for v, p in args.level]
    pts = pa.load_reference_points(args.dental_markers, args.arch)
    results = analyze_levels(args.zero, levels, pts, args.mode, args.baseline, args.axis)
    payload = report(results, args.mode, args.target_mm, args.rot_target_deg)

    if args.report:
        with open(args.report, "w") as fh:
            json.dump(payload, fh, indent=2)
        print("saved report:", args.report)
    sys.exit(0 if payload["passed"] else 1)


if __name__ == "__main__":
    main()
