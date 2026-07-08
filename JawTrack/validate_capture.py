"""Validate a JawTrackCapture session against the pipeline's format contract.

Run this on the FIRST test capture from the iPhone app (and again before any
clinic visit): it fails loudly on every mismatch that would silently break the
pipeline later (wrong units, 16:9 rgb next to 4:3 depth, missing intrinsics,
non-paired frames, ...).

Expected session layout (see JawTrackCapture/SETUP.md):
    session_*/rgb/rgb_000000.jpg     4:3 colour frames, contiguous numbering
    session_*/depth/depth_000000.npy float32 METERS, NaN/0 = invalid
    session_*/intrinsics.json        fx fy cx cy width height AT DEPTH RESOLUTION
    session_*/session.json           t_ms per frame (optional but recommended)

Usage:
    python validate_capture.py /path/to/session_YYYYMMDD_HHmmss
"""

import argparse
import glob
import json
import os
import re
import sys

import numpy as np

# plausible working ranges for an intraoral TrueDepth clip
DEPTH_MEDIAN_RANGE_M = (0.05, 1.5)   # subject should sit ~0.15-0.5 m away
MAX_INVALID_FRACTION = 0.9           # >90% NaN over the whole map = something is wrong
ASPECT_TOL = 0.02                    # rgb and depth aspect ratios must match


def _numbered(paths: list[str], pattern: str) -> tuple[list[int], list[str]]:
    rx = re.compile(pattern)
    pairs = sorted((int(m.group(1)), p) for p in paths
                   if (m := rx.match(os.path.basename(p))))
    return [i for i, _ in pairs], [p for _, p in pairs]


def validate_session(session_dir: str) -> list[str]:
    """Return a list of problems (empty = session is pipeline-ready)."""
    problems: list[str] = []

    def check(ok: bool, msg: str) -> bool:
        if not ok:
            problems.append(msg)
        return ok

    rgb_paths = glob.glob(os.path.join(session_dir, "rgb", "*.jpg")) + \
        glob.glob(os.path.join(session_dir, "rgb", "*.png"))
    depth_paths = glob.glob(os.path.join(session_dir, "depth", "*.npy"))
    rgb_idx, rgb_paths = _numbered(rgb_paths, r"rgb_(\d{6})\.(?:jpg|png)$")
    depth_idx, depth_paths = _numbered(depth_paths, r"depth_(\d{6})\.npy$")

    if not check(len(rgb_paths) > 0, "no rgb frames found (rgb/rgb_%06d.jpg)"):
        return problems
    if not check(len(depth_paths) > 0, "no depth frames found (depth/depth_%06d.npy)"):
        return problems
    check(rgb_idx == depth_idx,
          f"rgb/depth frame numbers differ (rgb {len(rgb_idx)}, depth {len(depth_idx)}, "
          "must be identical pairs)")
    check(rgb_idx == list(range(len(rgb_idx))),
          "frame numbers are not contiguous from 000000 "
          "(iter_frames indexes by sorted order, so gaps shift ids)")

    # --- depth content ---
    d = np.load(depth_paths[0])
    check(d.ndim == 2, f"depth is not 2-D (shape {d.shape})")
    check(d.dtype == np.float32, f"depth dtype {d.dtype}, expected float32")
    valid = np.isfinite(d) & (d > 0)
    frac_invalid = 1.0 - valid.mean()
    check(frac_invalid <= MAX_INVALID_FRACTION,
          f"{frac_invalid:.0%} of depth pixels invalid — sensor blocked or too close?")
    if valid.any():
        med = float(np.median(d[valid]))
        if med > 20.0:          # meters this large only make sense if units are mm
            msg = f"median depth {med:.1f} — values look like MILLIMETRES, expected METERS"
        elif med > DEPTH_MEDIAN_RANGE_M[1]:
            msg = (f"median depth {med:.2f} m — subject too far "
                   f"(film the face at ~0.2-0.4 m, got a background/room shot?)")
        else:
            msg = (f"median depth {med:.3f} m — subject too close "
                   "(TrueDepth degrades below ~0.15 m)")
        check(DEPTH_MEDIAN_RANGE_M[0] <= med <= DEPTH_MEDIAN_RANGE_M[1], msg)

    # --- intrinsics ---
    intr_path = os.path.join(session_dir, "intrinsics.json")
    if check(os.path.exists(intr_path), "intrinsics.json missing"):
        with open(intr_path) as fh:
            K = json.load(fh)
        missing = [k for k in ("fx", "fy", "cx", "cy", "width", "height") if k not in K]
        if check(not missing, f"intrinsics.json missing fields {missing}"):
            check((K["width"], K["height"]) == (d.shape[1], d.shape[0]),
                  f"intrinsics {K['width']}x{K['height']} != depth map "
                  f"{d.shape[1]}x{d.shape[0]} (must be AT DEPTH RESOLUTION)")
            check(0.3 * K["width"] < K["fx"] < 3.0 * K["width"],
                  f"fx {K['fx']:.0f} implausible for width {K['width']}")
            check(abs(K["cx"] / K["width"] - 0.5) < 0.2 and abs(K["cy"] / K["height"] - 0.5) < 0.2,
                  "principal point far from image centre — wrong scaling?")

    # --- rgb content: loadable + aspect matches depth ---
    try:
        import cv2
        img = cv2.imread(rgb_paths[0])
        if check(img is not None, f"cannot read {rgb_paths[0]}"):
            ar_rgb = img.shape[1] / img.shape[0]
            ar_d = d.shape[1] / d.shape[0]
            check(abs(ar_rgb - ar_d) < ASPECT_TOL,
                  f"rgb aspect {ar_rgb:.3f} != depth aspect {ar_d:.3f} — "
                  "marker_localizer's plain (u,v) rescale would skew; capture 4:3 rgb")
    except ImportError:
        problems.append("cv2 unavailable — rgb frames not checked")

    # --- timestamps (optional session.json) ---
    sess_path = os.path.join(session_dir, "session.json")
    if os.path.exists(sess_path):
        with open(sess_path) as fh:
            meta = json.load(fh)
        t = meta.get("t_ms", [])
        check(len(t) == len(rgb_idx),
              f"session.json has {len(t)} t_ms entries for {len(rgb_idx)} frames")
        if len(t) > 1:
            dt = np.diff(t)
            check((dt > 0).all(), "t_ms not strictly increasing")
            check(float(np.median(dt)) < 100.0,
                  f"median frame interval {np.median(dt):.0f} ms (>10 fps expected)")
    return problems


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("session_dir", help="session_YYYYMMDD_HHmmss directory from the app")
    args = ap.parse_args()

    problems = validate_session(args.session_dir)
    n_rgb = len(glob.glob(os.path.join(args.session_dir, "rgb", "*.jpg")))
    if problems:
        print(f"FAIL — {len(problems)} problem(s) in {args.session_dir}:")
        for p in problems:
            print("  ✗", p)
        sys.exit(1)
    print(f"PASS — {args.session_dir} ({n_rgb} frames) is pipeline-ready.")
    print("next: run_pipeline.py --frames-dir <session>/rgb --depth-dir <session>/depth "
          "--intrinsics <session>/intrinsics.json")


if __name__ == "__main__":
    main()
