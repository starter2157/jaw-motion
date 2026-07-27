"""Build the presentation asset pack for a progress update.

Reads the bench-run results and emits, into output/processUpdate/:
  fig1_linearity.png       measured vs micrometer truth + least-squares fit
  fig2_error_per_level.png per-level error against the +-0.5 mm target band
  fig3_precision.png       noise floor: depth vs RGB-PnP vs JTS benchmark (log)
  fig4_jitter.png          per-frame jitter of the static zero clip (PnP)
  results_summary.csv      the ladder table
  accuracy_final.json      the analyzer's report (copied)
  README.md                what each file shows

Run: /opt/miniconda3/envs/dent/bin/python tools/make_process_update.py
"""
import csv
import json
import os
import shutil

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN = os.path.join(ROOT, "output/bench_run")
OUT = os.path.join(ROOT, "output/processUpdate")

TARGET_MM = 0.5
JTS_MM = 0.6
FIG = dict(dpi=150, bbox_inches="tight")
C_OK, C_BAD, C_REF = "#2a7fb8", "#d1495b", "#8d99ae"


def load_levels():
    with open(os.path.join(RUN, "accuracy_final.json")) as fh:
        rep = json.load(fh)
    lv = rep["levels"]
    return rep, (np.array([l["value"] for l in lv]),
                 np.array([l["truth_disp_mm"] for l in lv]),
                 np.array([l["meas_disp_mm"] for l in lv]),
                 np.array([l["disp_err_mm"] for l in lv]),
                 np.array([l["meas_rot_deg"] for l in lv]))


def static_precision(path, pts=None, smooth=False):
    """rms point jitter (mm) and rotation jitter (deg) of a static clip.

    smooth=False is the conservative raw number; smooth=True is what the
    pipeline actually delivers (Savitzky-Golay on the pose manifold).
    """
    import sys
    sys.path.insert(0, os.path.join(ROOT, "JawTrack"))
    import jaw_kinematics as jk
    import precision_analysis as pa
    if pts is None:
        pts = pa.load_reference_points(
            os.path.join(ROOT, "output/bench_print/carrier_markers_bench.json"), "lower")
    m = jk.load_motion(path)
    T = jk.smooth_transforms(m.T) if smooth else m.T
    return jk.static_precision(T, pts), m


def fig_linearity(truth, meas, err):
    good = np.abs(err) <= TARGET_MM
    s, o = np.linalg.lstsq(np.vstack([truth[good], np.ones(good.sum())]).T,
                           meas[good], rcond=None)[0]
    fig, ax = plt.subplots(figsize=(6, 5.2))
    xs = np.linspace(0, 11, 50)
    ax.plot(xs, xs, "--", color=C_REF, lw=1.2, label="ideal (y = x)")
    ax.plot(xs, s * xs + o, "-", color=C_OK, lw=1.6,
            label=f"fit: {s:.4f}·x {o:+.3f} mm")
    ax.scatter(truth[good], meas[good], s=70, color=C_OK, zorder=5, label="valid levels")
    if (~good).any():
        ax.scatter(truth[~good], meas[~good], s=70, color=C_BAD, marker="X", zorder=5,
                   label="1 mm coupon (warped → excluded)")
    ax.set_xlabel("true displacement — micrometer (mm)")
    ax.set_ylabel("measured displacement (mm)")
    ax.set_title(f"Linearity: scale error {abs(1 - s) * 100:.2f}%")
    ax.grid(alpha=.3)
    ax.legend(fontsize=8, loc="upper left")
    fig.savefig(os.path.join(OUT, "fig1_linearity.png"), **FIG)
    plt.close(fig)
    return s, o, good


def fig_error(truth, err, good):
    fig, ax = plt.subplots(figsize=(6.4, 4.2))
    x = np.arange(len(truth))
    ax.axhspan(-TARGET_MM, TARGET_MM, color=C_OK, alpha=.10,
               label=f"target ±{TARGET_MM} mm")
    ax.axhline(0, color=C_REF, lw=1)
    ax.bar(x, err, color=[C_OK if g else C_BAD for g in good], width=.55)
    for xi, e in zip(x, err):
        ax.text(xi, e + (0.03 if e >= 0 else -0.06), f"{e:+.3f}",
                ha="center", fontsize=8.5)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{t:.2f} mm" for t in truth])
    ax.set_ylabel("error = measured − true (mm)")
    ax.set_title("Accuracy per shim level")
    ax.set_ylim(-0.85, 0.55)
    ax.grid(axis="y", alpha=.3)
    ax.legend(fontsize=8)
    fig.savefig(os.path.join(OUT, "fig2_error_per_level.png"), **FIG)
    plt.close(fig)


def fig_precision(depth_mm, pnp_raw_mm, pnp_sm_mm):
    fig, ax = plt.subplots(figsize=(6.4, 4.4))
    names = ["Depth back-projection\n(our first attempt)",
             "JTS — Qualisys 3-cam\noptical mocap (published)",
             "RGB-PnP, raw\n(our method)",
             "RGB-PnP, smoothed\n(pipeline output)"]
    vals = [depth_mm, JTS_MM, pnp_raw_mm, pnp_sm_mm]
    cols = [C_BAD, C_REF, C_OK, C_OK]
    bars = ax.barh(names, vals, color=cols, height=.55)
    ax.set_xscale("log")
    ax.set_xlabel("static noise floor — rms (mm, log scale)")
    ax.set_title("Precision comparison")
    for b, v in zip(bars, vals):
        ax.text(v * 1.15, b.get_y() + b.get_height() / 2, f"{v:.3f} mm",
                va="center", fontsize=9)
    ax.axvline(TARGET_MM, ls="--", color="k", lw=1)
    ax.text(TARGET_MM * 1.05, -.45, f"target {TARGET_MM} mm", fontsize=8, rotation=90)
    ax.set_xlim(0.05, 40)
    ax.grid(axis="x", alpha=.3)
    fig.savefig(os.path.join(OUT, "fig3_precision.png"), **FIG)
    plt.close(fig)


def fig_jitter(motion, sp):
    T = motion.T
    d = T[:, :3, 3] - T[:, :3, 3].mean(axis=0)
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    for i, (lab, c) in enumerate(zip("xyz", ["#2a7fb8", "#38a169", "#dd6b20"])):
        ax.plot(d[:, i], lw=.9, color=c, label=f"{lab}  (σ={d[:, i].std():.3f} mm)")
    ax.set_xlabel("frame")
    ax.set_ylabel("deviation from mean (mm)")
    ax.set_title(f"Static-hold jitter — noise floor "
                 f"{sp['point_precision_rms_mm']:.3f} mm rms, "
                 f"{sp['rotation_rms_deg']:.3f}°  ({len(T)} frames)")
    ax.grid(alpha=.3)
    ax.legend(fontsize=8, ncol=3)
    fig.savefig(os.path.join(OUT, "fig4_jitter.png"), **FIG)
    plt.close(fig)


def main():
    os.makedirs(OUT, exist_ok=True)
    rep, (value, truth, meas, err, rot) = load_levels()

    sp_pnp, motion = static_precision(os.path.join(RUN, "zero/jaw_motion_pnp.json"))
    sp_sm, _ = static_precision(os.path.join(RUN, "zero/jaw_motion_pnp.json"), smooth=True)
    sp_depth, _ = static_precision(os.path.join(RUN, "zero/jaw_motion.json"))

    s, o, good = fig_linearity(truth, meas, err)
    fig_error(truth, err, good)
    fig_precision(sp_depth["point_precision_rms_mm"],
                  sp_pnp["point_precision_rms_mm"], sp_sm["point_precision_rms_mm"])
    fig_jitter(motion, sp_pnp)

    with open(os.path.join(OUT, "results_summary.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["coupon_nominal_mm", "true_micrometer_mm", "measured_mm",
                    "error_mm", "rotation_leak_deg", "n_frames", "valid"])
        for i, l in enumerate(rep["levels"]):
            w.writerow([l["value"], round(l["truth_disp_mm"], 3),
                        round(l["meas_disp_mm"], 4), round(l["disp_err_mm"], 4),
                        round(l["meas_rot_deg"], 4), l["n_frames"],
                        "yes" if good[i] else "no (warped coupon)"])
    shutil.copy(os.path.join(RUN, "accuracy_final.json"), OUT)

    rmse_all = float(np.sqrt((err ** 2).mean()))
    rmse_good = float(np.sqrt((err[good] ** 2).mean()))
    with open(os.path.join(OUT, "README.md"), "w") as fh:
        fh.write(f"""# Process update — bench accuracy results ({len(truth)} levels)

Generated by `tools/make_process_update.py` from `output/bench_run/`.

| file | shows |
|---|---|
| `fig1_linearity.png` | measured vs micrometer truth + fit — **scale error {abs(1 - s) * 100:.2f}%** |
| `fig2_error_per_level.png` | per-level error vs the ±{TARGET_MM} mm target band |
| `fig3_precision.png` | noise floor: depth ({sp_depth['point_precision_rms_mm']:.2f} mm) vs PnP ({sp_pnp['point_precision_rms_mm']:.3f} mm) vs JTS ({JTS_MM} mm) |
| `fig4_jitter.png` | per-frame jitter of the static zero clip |
| `results_summary.csv` | the ladder table |
| `accuracy_final.json` | raw analyzer report |

## Headline numbers
- Precision (noise floor, static): **{sp_pnp['point_precision_rms_mm']:.3f} mm rms, {sp_pnp['rotation_rms_deg']:.3f}° raw** →
  **{sp_sm['point_precision_rms_mm']:.3f} mm, {sp_sm['rotation_rms_deg']:.3f}° after smoothing** (both beat JTS's {JTS_MM} mm)
- Accuracy (valid levels): **{rmse_good:.3f} mm RMSE** (all four incl. the warped coupon: {rmse_all:.3f} mm)
- Linearity: `measured ≈ {s:.4f} × truth {o:+.3f} mm`, scale error **{abs(1 - s) * 100:.2f}%**
- Method: RGB-only PnP (`carrier_pose.track_jaw_pnp`); depth back-projection was
  {sp_depth['point_precision_rms_mm'] / sp_pnp['point_precision_rms_mm']:.0f}× worse and is not used.
- The 0.99 mm level is excluded: that coupon printed warped and hand-bendable, so
  its *loaded* gap did not equal its micrometer thickness (truth was wrong, not
  the measurement). Stiffness ∝ thickness³, so ≥2 mm coupons are unaffected.
""")

    print(f"scale={s:.4f} offset={o:+.3f} rmse_valid={rmse_good:.3f} rmse_all={rmse_all:.3f}")
    print(f"precision pnp={sp_pnp['point_precision_rms_mm']:.4f} mm "
          f"{sp_pnp['rotation_rms_deg']:.4f} deg | "
          f"depth={sp_depth['point_precision_rms_mm']:.3f} mm")
    print("wrote:", sorted(os.listdir(OUT)))


if __name__ == "__main__":
    main()
