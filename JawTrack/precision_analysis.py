"""S6 module: precision & accuracy report for recovered jaw motion (Track B).

The "ruler". Given a jaw_motion.json it reports, in millimetres and degrees:

  * static precision  — the jitter floor of a nominally motionless capture,
    the number to place next to the JTS optical-mocap benchmark (~0.6 mm);
  * accuracy          — when a ground-truth trajectory is supplied (a bench test
    with known displacements), per-frame error at the teeth vs. the 0.5 mm target;
  * kinematics        — peak translational / angular speed, to catch glitches.

Poses are smoothed on the manifold first (see jaw_kinematics.py) unless
--no-smooth is given. The clinically meaningful error is point-based ("RMSE at
the teeth"): reference points are taken from the lower arch of a dental scan
when available, else a canonical proxy constellation.

Exit code: 0 = pass (or informational), 1 = accuracy target missed. CI-friendly.

Usage:
    # precision floor from a static hold:
    python precision_analysis.py jaw_motion.json --dental-markers dental_markers.json
    # accuracy vs a known-displacement bench trajectory:
    python precision_analysis.py est_motion.json --ground-truth truth_motion.json \
        --dental-markers dental_markers.json --report precision_report.json
"""

import argparse
import json
import sys
from dataclasses import asdict, dataclass, field

import numpy as np

import jaw_kinematics as jk

# Canonical lower-arch proxy (mm, dental frame) used only when no scan points are
# given — spans ~30 mm so rotation contributes to the point metric, like real teeth.
DEFAULT_REF_POINTS = np.array([
    [-14.0, -2.0, -5.0], [-4.0, 6.0, -8.0], [6.0, 6.0, -8.0], [14.0, -2.0, -5.0],
])


def load_reference_points(dental_markers_path: str | None, arch: str = "lower") -> np.ndarray:
    """Lower-arch marker coordinates from a dental scan, or the canonical proxy."""
    if not dental_markers_path:
        return DEFAULT_REF_POINTS.copy()
    with open(dental_markers_path) as fh:
        dental = json.load(fh)
    pts = [np.asarray(v, dtype=float) for v in dental.get(arch, {}).values()]
    if len(pts) < 3:
        return DEFAULT_REF_POINTS.copy()
    return np.array(pts)


@dataclass(frozen=True)
class PrecisionReport:
    n_frames: int
    smoothed: bool
    ref_points_source: str
    static_precision: dict
    kinematics: dict
    accuracy: dict | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """True unless an accuracy check ran and missed the target."""
        return True if self.accuracy is None else bool(self.accuracy["target_pass"])

    def to_dict(self) -> dict:
        return asdict(self)


def analyze(motion: jk.Motion, ref_points: np.ndarray, ground_truth: jk.Motion | None = None,
            smooth: bool = True, window: int = jk.DEFAULT_SMOOTH_WINDOW,
            polyorder: int = jk.DEFAULT_SMOOTH_POLYORDER, target_mm: float = jk.TARGET_RMSE_MM,
            fps: float = 30.0, ref_points_source: str = "canonical proxy") -> PrecisionReport:
    """Compute the precision/accuracy/kinematics report for one trajectory."""
    T = jk.smooth_transforms(motion.T, window, polyorder) if smooth else motion.T
    t_s = jk.times_seconds(motion.t_ms, fps)
    notes: list[str] = []

    accuracy = None
    if ground_truth is not None:
        gt = ground_truth.T
        if len(gt) != len(T):
            n = min(len(gt), len(T))
            notes.append(f"est/gt frame count differ ({len(T)} vs {len(gt)}); "
                         f"compared first {n}")
            accuracy = jk.accuracy_vs_reference(T[:n], gt[:n], ref_points, target_mm)
        else:
            accuracy = jk.accuracy_vs_reference(T, gt, ref_points, target_mm)

    return PrecisionReport(
        n_frames=int(len(T)),
        smoothed=bool(smooth),
        ref_points_source=ref_points_source,
        static_precision=jk.static_precision(T, ref_points),
        kinematics=jk.kinematics_summary(T, t_s),
        accuracy=accuracy,
        notes=notes,
    )


def print_report(report: PrecisionReport) -> None:
    sp = report.static_precision
    kin = report.kinematics
    print(f"frames={report.n_frames}  smoothed={report.smoothed}  "
          f"ref_points={report.ref_points_source}")
    print("static precision (jitter floor):")
    print(f"  point precision  = {sp['point_precision_rms_mm']:.4f} mm rms "
          f"(JTS optical-mocap benchmark ~0.6 mm)")
    print(f"  translation      = {sp['translation_rms_mm']:.4f} mm rms  "
          f"xyz std {[round(x, 4) for x in sp['translation_std_xyz_mm']]}")
    print(f"  rotation         = {sp['rotation_rms_deg']:.4f} deg rms")
    print("kinematics:")
    print(f"  peak speed       = {kin['peak_translational_speed_mm_s']:.2f} mm/s, "
          f"{kin['peak_angular_speed_deg_s']:.2f} deg/s")
    if report.accuracy is not None:
        ac = report.accuracy
        verdict = "PASS" if ac["target_pass"] else "FAIL"
        print(f"accuracy vs ground truth (target {ac['target_mm']:.2f} mm):")
        print(f"  point RMSE @teeth = {ac['point_rmse_mm']:.4f} mm "
              f"(max {ac['point_error_max_mm']:.4f}) -> {verdict}")
        print(f"  translation RMSE = {ac['translation_rmse_mm']:.4f} mm "
              f"(max {ac['translation_error_max_mm']:.4f})")
        print(f"  rotation RMSE    = {ac['rotation_rmse_deg']:.4f} deg "
              f"(max {ac['rotation_error_max_deg']:.4f})")
    for note in report.notes:
        print(f"note: {note}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("motion", help="jaw_motion.json to analyse")
    ap.add_argument("--ground-truth", help="jaw_motion.json of known ground-truth poses")
    ap.add_argument("--dental-markers", help="dental_markers.json for lower-arch ref points")
    ap.add_argument("--arch", default="lower", help="arch to take ref points from")
    ap.add_argument("--no-smooth", action="store_true", help="skip Savitzky-Golay smoothing")
    ap.add_argument("--window", type=int, default=jk.DEFAULT_SMOOTH_WINDOW)
    ap.add_argument("--polyorder", type=int, default=jk.DEFAULT_SMOOTH_POLYORDER)
    ap.add_argument("--target-mm", type=float, default=jk.TARGET_RMSE_MM)
    ap.add_argument("--fps", type=float, default=30.0,
                    help="fallback frame rate when t_ms is missing/non-monotonic")
    ap.add_argument("--report", help="optional path for a JSON report")
    ap.add_argument("--smoothed-out", help="optional path to write the smoothed jaw_motion.json")
    args = ap.parse_args()

    motion = jk.load_motion(args.motion)
    ground_truth = jk.load_motion(args.ground_truth) if args.ground_truth else None
    ref_points = load_reference_points(args.dental_markers, args.arch)
    ref_source = (f"{args.dental_markers}:{args.arch}"
                  if args.dental_markers and len(ref_points) >= 3
                  else "canonical proxy")

    report = analyze(motion, ref_points, ground_truth,
                     smooth=not args.no_smooth, window=args.window, polyorder=args.polyorder,
                     target_mm=args.target_mm, fps=args.fps, ref_points_source=ref_source)
    print_report(report)

    if args.smoothed_out:
        T_s = jk.smooth_transforms(motion.T, args.window, args.polyorder)
        jk.save_smoothed_motion(motion, T_s, args.smoothed_out)
        print("saved smoothed motion:", args.smoothed_out)
    if args.report:
        with open(args.report, "w") as fh:
            json.dump(report.to_dict(), fh, indent=2)
        print("saved report:", args.report)

    sys.exit(0 if report.passed else 1)


if __name__ == "__main__":
    main()
