"""Track B orchestrator: IntraOral scan + iPhone video -> JawMotion (Gap 3).

One command runs the whole Pattern-1 pipeline, calling each stage's library
functions in-process (no shell glue):

    PLY scans        --extract-->  dental_markers.json   (extract_dental_markers)
    RGB video/frames --detect-->   detections.json       (marker_detector)
    + depth + K      --localize--> points3d.json         (marker_localizer)
    + dental markers --track-->    jaw_motion.json        (jaw_tracker, auto-label)
    + scan meshes    --visualize-> Open3D window / PNGs   (visualize_jaw)

Stages whose inputs are absent are skipped with a clear note, so the same
command works both now (scans only -> markers + viz of any existing motion)
and later when the TrueDepth recording arrives (full end-to-end).

Note: the video stage still uses the HSV detector (Pattern-1 method 1). The
dark-ring / relief detector (Gap 1) is pending real video — swap it in via
--detector-config without changing this orchestrator.

Usage:
    python run_pipeline.py \
        --upper-ply ../data/.../UpperJaw.ply --lower-ply ../data/.../LowerJaw.ply \
        --video ../data/.../truedepth.mp4 --depth-dir ../data/.../depth \
        --intrinsics ../data/.../intrinsics.json --out-dir ../output/run01 [--render]
"""

import argparse
import json
import os

import numpy as np

import depth_cloud
import extract_dental_markers as extract
import extract_markers_fusion as extract_fusion
import extract_markers_relief as extract_relief
import extract_markers_render2d as extract_render2d
import jaw_kinematics
import jaw_tracker
import marker_detector
import marker_detector_aruco
import marker_localizer
import markerless_icp
import precision_analysis
import visualize_jaw


def _log(stage: str, msg: str) -> None:
    print(f"[{stage}] {msg}")


def stage_markers(args, out_dir: str) -> str | None:
    """Produce dental_markers.json from the scans, or reuse one provided."""
    if args.dental_markers:
        _log("markers", f"using provided {args.dental_markers}")
        return args.dental_markers
    if not (args.upper_ply and args.lower_ply):
        _log("markers", "skipped (need --upper-ply and --lower-ply, or --dental-markers)")
        return None

    import trimesh
    method = args.extract_method
    color_cfg = extract.ExtractConfig(expected_markers=args.expected_markers)
    relief_cfg = extract_relief.ReliefConfig(expected_markers=args.expected_markers)

    def _extract(mesh, prefix):
        """markers used downstream + a one-line note comparing the methods."""
        if method == "color":
            return extract.detect_markers(mesh, prefix, color_cfg), ""
        if method == "relief":
            return extract_relief.detect_markers_relief(mesh, prefix, relief_cfg), ""
        if method == "render2d":
            r2 = extract_render2d.detect_markers_render2d(
                mesh, prefix, extract_render2d.Render2DConfig(
                    expected_markers=args.expected_markers))
            cm = extract.detect_markers(mesh, prefix, color_cfg)
            cmp = extract_relief.compare_methods(cm, r2)
            return r2, (f" [vs colour: colour={cmp['n_color']} matched={cmp['n_matched']} "
                        f"maxΔ={cmp['max_match_dist_mm']:.2f}mm]")
        if method == "fusion":
            fm = extract_fusion.detect_markers_fusion(
                mesh, prefix, extract_fusion.FusionConfig(
                    expected_markers=args.expected_markers, min_cues=args.min_cues))
            n_both = sum(1 for x in fm if x.n_cues == 2)
            return fm, f" [fusion: {n_both}/{len(fm)} confirmed by both cues]"
        # both: run each and report agreement, but feed the *colour* result
        # downstream — on real teeth raw relief over-triggers on natural cusp
        # convexity, so it is a comparison/diagnostic here, not the source of
        # truth. Pass --extract-method relief to force it.
        cm = extract.detect_markers(mesh, prefix, color_cfg)
        rm = extract_relief.detect_markers_relief(mesh, prefix, relief_cfg)
        cmp = extract_relief.compare_methods(cm, rm)
        note = (f" [vs relief: relief={cmp['n_relief']} matched={cmp['n_matched']} "
                f"maxΔ={cmp['max_match_dist_mm']:.2f}mm — using colour downstream]")
        return cm, note

    out = {}
    for arch, path, prefix in (("upper", args.upper_ply, "U"),
                               ("lower", args.lower_ply, "L")):
        mesh = trimesh.load(path, process=False)
        markers, note = _extract(mesh, prefix)
        out[arch] = extract.markers_to_dict(markers)
        _log("markers", f"{arch}: {len(markers)} markers (method={method}){note}")
        if len(markers) < jaw_tracker.MIN_MARKERS_PER_ARCH:
            _log("markers", f"  WARNING: {arch} has < {jaw_tracker.MIN_MARKERS_PER_ARCH} "
                            "markers — tracking will skip this arch (rescan needed)")
    path = os.path.join(out_dir, "dental_markers.json")
    with open(path, "w") as fh:
        json.dump(out, fh, indent=2)
    _log("markers", f"saved {path}")
    return path


def _aruco_config_from_markers(markers_path: str):
    """Pattern 2: derive which ArUco ids are upper/lower from the carrier file
    (its keys ARE the marker ids), so no extra id args are needed."""
    with open(markers_path) as fh:
        carrier = json.load(fh)
    return marker_detector_aruco.ArucoConfig(
        upper_ids=tuple(int(k) for k in carrier.get("upper", {})),
        lower_ids=tuple(int(k) for k in carrier.get("lower", {})))


def stage_detect(args, out_dir: str) -> str | None:
    """Detect markers in the RGB video / frame directory."""
    source = args.video or args.frames_dir
    if not source:
        _log("detect", "skipped (no --video / --frames-dir)")
        return None

    if args.marker_mode == "aruco":
        if not args.dental_markers:
            _log("detect", "skipped (aruco mode needs --dental-markers carrier file)")
            return None
        cfg = _aruco_config_from_markers(args.dental_markers)
        frames = []
        for i, t_ms, bgr in marker_detector.iter_frames(source, args.fps):
            if bgr is None:
                continue
            dets = marker_detector_aruco.detect_aruco(bgr, cfg)
            frames.append({"frame": i, "t_ms": t_ms,
                           "markers": marker_detector_aruco.detections_to_markers(dets)})
    else:
        config = (marker_detector.DetectorConfig.from_json(args.detector_config)
                  if args.detector_config else marker_detector.DetectorConfig())
        tracker = marker_detector.MarkerTracker(config.max_track_jump_px)
        frames = []
        for i, t_ms, bgr in marker_detector.iter_frames(source, args.fps):
            if bgr is None:
                continue
            labeled = tracker.update(marker_detector.detect_in_frame(bgr, config))
            frames.append({"frame": i, "t_ms": t_ms,
                           "markers": [{"id": mid, "arch": d.arch, "u": d.u, "v": d.v,
                                        "radius_px": d.radius_px, "score": d.score}
                                       for mid, d in labeled]})
    path = os.path.join(out_dir, "detections.json")
    with open(path, "w") as fh:
        json.dump({"frames": frames}, fh, indent=2)
    n = sum(len(f["markers"]) for f in frames)
    _log("detect", f"{n} detections over {len(frames)} frames -> {path}")
    return path


def stage_localize(args, detections_path: str, out_dir: str) -> str | None:
    """Back-project detections to 3D camera-frame points using depth + K."""
    if not detections_path:
        _log("localize", "skipped (no detections)")
        return None
    if not (args.depth_dir and args.intrinsics):
        _log("localize", "skipped (need --depth-dir and --intrinsics)")
        return None
    K = marker_localizer.CameraIntrinsics.from_json(args.intrinsics)
    with open(detections_path) as fh:
        frames = json.load(fh)["frames"]
    rgb_size = tuple(args.rgb_size) if args.rgb_size else None
    results = marker_localizer.localize_all(frames, args.depth_dir, args.depth_pattern,
                                            K, rgb_size)
    path = os.path.join(out_dir, "points3d.json")
    with open(path, "w") as fh:
        json.dump({"units": "mm", "coordinate_frame": "camera", "frames": results}, fh, indent=2)
    n = sum(len(f["points"]) for f in results)
    _log("localize", f"{n} points over {len(results)} frames -> {path}")
    return path


def stage_track(markers_path: str, points_path: str, out_dir: str) -> str | None:
    """Solve per-frame 6DOF jaw motion (auto-labelled) -> jaw_motion.json."""
    if not (markers_path and points_path):
        _log("track", "skipped (need dental markers and points3d)")
        return None
    dental = jaw_tracker.load_labeled_points(markers_path)
    with open(points_path) as fh:
        frames = json.load(fh)["frames"]
    # Pattern 2 (ArUco): ids already ARE the carrier labels -> no relabel.
    # Pattern 1 colour detector tags arch in the id (upper_/lower_) -> relabel by
    # geometry within the tagged arch. Colourless ring detector -> geometric arch
    # assignment too.
    first_pts = next((f["points"] for f in frames if f.get("points")), {})
    carrier_labels = set(dental["upper"]) | set(dental["lower"])
    try:
        if set(first_pts) & carrier_labels:
            mode = "ids already carrier labels (no relabel)"
        elif any(k.startswith(("upper", "lower")) for k in first_pts):
            frames = jaw_tracker.relabel_frames(dental, frames)
            mode = "relabel by id prefix"
        else:
            frames = jaw_tracker.relabel_frames_geometric(dental, frames)
            mode = "relabel by geometry"
    except ValueError as exc:
        _log("track", f"auto-label failed: {exc}")
        return None
    _log("track", f"arch labelling: {mode}")
    jaw_frames = jaw_tracker.track_jaw(dental, frames)
    if not jaw_frames:
        _log("track", "no frame had >= 3 markers on both arches")
        return None
    path = os.path.join(out_dir, "jaw_motion.json")
    jaw_tracker.save_motion(jaw_frames, path)
    rmse = [max(jf.upper.rmse_mm, jf.lower.rmse_mm) for jf in jaw_frames]
    _log("track", f"{len(jaw_frames)} frames, median RMSE {np.median(rmse):.3f} mm -> {path}")
    return path


def stage_track_markerless(args, out_dir: str) -> str | None:
    """Pattern 3: markerless jaw motion by ICP of the arch meshes onto per-frame
    depth clouds — no marker extraction, no detection, no localization stages."""
    if not (args.upper_ply and args.lower_ply):
        _log("track", "markerless skipped (need --upper-ply and --lower-ply meshes)")
        return None
    if not (args.depth_dir and args.intrinsics):
        _log("track", "markerless skipped (need --depth-dir and --intrinsics)")
        return None

    import trimesh
    K = marker_localizer.CameraIntrinsics.from_json(args.intrinsics)
    # arch meshes are 130-170k vertices; voxel-thin them to keep ICP fast
    up = depth_cloud.voxel_downsample(
        np.asarray(trimesh.load(args.upper_ply, process=False).vertices), args.template_voxel_mm)
    lo = depth_cloud.voxel_downsample(
        np.asarray(trimesh.load(args.lower_ply, process=False).vertices), args.template_voxel_mm)
    _log("track", f"templates: upper={len(up)} lower={len(lo)} pts "
                  f"(voxel {args.template_voxel_mm} mm)")

    z_range = tuple(args.z_range) if args.z_range else None
    frames = depth_cloud.clouds_from_depth_dir(
        args.depth_dir, args.depth_pattern, K, z_range_mm=z_range,
        voxel_mm=args.cloud_voxel_mm, fps=args.fps)
    if not frames:
        _log("track", f"markerless skipped (no depth maps matched {args.depth_pattern})")
        return None

    cfg = markerless_icp.ICPConfig(max_corr_dist_mm=args.icp_max_corr_mm)
    jaw_frames = markerless_icp.track_jaw_icp(up, lo, frames, cfg,
                                              rmse_gate_mm=args.icp_rmse_gate_mm)
    if not jaw_frames:
        _log("track", "markerless: no frame registered on both arches "
                      "(check seed pose / depth range / overlap)")
        return None
    path = os.path.join(out_dir, "jaw_motion.json")
    jaw_tracker.save_motion(jaw_frames, path)
    rmse = [max(jf.upper.rmse_mm, jf.lower.rmse_mm) for jf in jaw_frames]
    _log("track", f"markerless ICP: {len(jaw_frames)}/{len(frames)} frames, "
                  f"median fit RMSE {np.median(rmse):.3f} mm -> {path}")
    return path


def stage_precision(args, motion_path: str | None, markers_path: str | None,
                    out_dir: str) -> str | None:
    """S6 "ruler" (opt-in): smooth the trajectory and/or write a precision report.

    Purely additive — controlled by --smooth / --precision-report and skipped
    otherwise. Any failure here is logged and never aborts the run. Returns the
    path to a smoothed jaw_motion.json when --smooth is set (so the viewer shows
    the smoothed motion), else None.
    """
    if not motion_path or not (args.smooth or args.precision_report):
        return None
    try:
        motion = jaw_kinematics.load_motion(motion_path)
        ref_points = precision_analysis.load_reference_points(markers_path, "lower")
        ref_source = (f"{markers_path}:lower"
                      if markers_path and len(ref_points) >= 3 else "canonical proxy")
        smoothed_path = None
        if args.smooth:
            T_s = jaw_kinematics.smooth_transforms(
                motion.T, args.smooth_window, args.smooth_polyorder)
            smoothed_path = os.path.join(out_dir, "jaw_motion_smoothed.json")
            jaw_kinematics.save_smoothed_motion(motion, T_s, smoothed_path)
            _log("precision", f"smoothed motion -> {smoothed_path}")
        if args.precision_report:
            gt = jaw_kinematics.load_motion(args.ground_truth) if args.ground_truth else None
            report = precision_analysis.analyze(
                motion, ref_points, ground_truth=gt, smooth=args.smooth,
                window=args.smooth_window, polyorder=args.smooth_polyorder,
                fps=args.fps, ref_points_source=ref_source)
            report_path = os.path.join(out_dir, "precision_report.json")
            with open(report_path, "w") as fh:
                json.dump(report.to_dict(), fh, indent=2)
            sp = report.static_precision
            msg = f"point precision {sp['point_precision_rms_mm']:.3f} mm rms"
            if report.accuracy is not None:
                ac = report.accuracy
                msg += (f"; accuracy {ac['point_rmse_mm']:.3f} mm @teeth "
                        f"({'PASS' if ac['target_pass'] else 'FAIL'} vs "
                        f"{ac['target_mm']:.2f} mm)")
            _log("precision", f"{msg} -> {report_path}")
        return smoothed_path
    except Exception as exc:  # optional post-stage: report, never abort the run
        _log("precision", f"skipped (error: {exc})")
        return None


def stage_visualize(args, motion_path: str, markers_path: str) -> None:
    """Open the viewer (or render PNGs) for the recovered motion."""
    motion = motion_path or args.motion
    if not motion:
        _log("visualize", "skipped (no jaw_motion.json produced or provided)")
        return
    frames = visualize_jaw.load_motion(motion)
    rel = visualize_jaw.relative_transforms(frames)
    viz_args = argparse.Namespace(upper_ply=args.upper_ply, lower_ply=args.lower_ply,
                                  markers=markers_path)
    upper, lower = visualize_jaw.build_geometry(viz_args)
    if args.render:
        out = os.path.join(args.out_dir, "frames")
        n = visualize_jaw.render_frames(upper, lower, rel, out)
        _log("visualize", f"rendered {n} frames -> {out}")
    else:
        _log("visualize", f"opening viewer for {len(rel)} frames")
        visualize_jaw.animate_interactive(upper, lower, rel, args.fps)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--upper-ply")
    ap.add_argument("--lower-ply")
    ap.add_argument("--dental-markers", help="reuse an existing dental_markers.json")
    ap.add_argument("--extract-method",
                    choices=["color", "relief", "render2d", "fusion", "both"],
                    default="fusion",
                    help="scan marker extractor: color (M1), relief/convexity (M2), "
                         "render2d (B1: panorama 2D ring detect), fusion (C1: ensemble "
                         "of colour+render2d with confidence — default/best), or both "
                         "(compare colour vs relief)")
    ap.add_argument("--min-cues", type=int, default=1,
                    help="fusion: keep markers backed by >= this many detectors (1 or 2)")
    ap.add_argument("--expected-markers", type=int, default=extract.ExtractConfig.expected_markers)
    ap.add_argument("--video")
    ap.add_argument("--frames-dir")
    ap.add_argument("--track-mode", choices=["marker", "markerless"], default="marker",
                    help="marker: fiducial pipeline (Pattern 1/2). markerless: Pattern 3 "
                         "Depth-ICP — register the arch meshes onto per-frame depth clouds, "
                         "no markers/detection/localization (needs --upper/lower-ply, "
                         "--depth-dir, --intrinsics)")
    ap.add_argument("--marker-mode", choices=["ring", "aruco"], default="ring",
                    help="video marker detector: ring (Pattern 1, dots on teeth) or "
                         "aruco (Pattern 2, coded markers on a carrier — ids from "
                         "the --dental-markers carrier file)")
    ap.add_argument("--template-voxel-mm", type=float, default=0.8,
                    help="markerless: voxel size to thin the arch mesh templates")
    ap.add_argument("--cloud-voxel-mm", type=float, default=0.8,
                    help="markerless: voxel size to downsample each depth cloud")
    ap.add_argument("--z-range", type=float, nargs=2, metavar=("ZMIN_MM", "ZMAX_MM"),
                    help="markerless: keep only depth in this mm band (cuts background)")
    ap.add_argument("--icp-max-corr-mm", type=float, default=3.0,
                    help="markerless: reject ICP correspondences farther than this")
    ap.add_argument("--icp-rmse-gate-mm", type=float, default=None,
                    help="markerless: skip frames whose ICP fit RMSE exceeds this")
    ap.add_argument("--detector-config")
    ap.add_argument("--depth-dir")
    ap.add_argument("--intrinsics")
    ap.add_argument("--depth-pattern", default="depth_{frame:06d}.npy")
    ap.add_argument("--rgb-size", type=int, nargs=2, metavar=("W", "H"))
    ap.add_argument("--motion", help="reuse an existing jaw_motion.json (skip earlier stages)")
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--out-dir", default="../output/run")
    ap.add_argument("--render", action="store_true",
                    help="headless: render PNG frames instead of opening a window")
    ap.add_argument("--no-visualize", action="store_true")
    ap.add_argument("--smooth", action="store_true",
                    help="S6 ruler: Savitzky-Golay smooth the 6DOF trajectory, write "
                         "jaw_motion_smoothed.json and visualize the smoothed motion")
    ap.add_argument("--precision-report", action="store_true",
                    help="S6 ruler: write precision_report.json (JTS-comparable jitter "
                         "floor + accuracy vs --ground-truth if given)")
    ap.add_argument("--ground-truth",
                    help="S6 ruler: jaw_motion.json of known poses -> RMSE-at-teeth vs target")
    ap.add_argument("--smooth-window", type=int, default=jaw_kinematics.DEFAULT_SMOOTH_WINDOW,
                    help="S6 ruler: Savitzky-Golay window (odd; auto-shrinks for short clips)")
    ap.add_argument("--smooth-polyorder", type=int,
                    default=jaw_kinematics.DEFAULT_SMOOTH_POLYORDER,
                    help="S6 ruler: Savitzky-Golay polynomial order")
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    if args.track_mode == "markerless":
        # Pattern 3: meshes + depth -> motion directly; no marker/detect/localize.
        markers_path = None
        motion_path = stage_track_markerless(args, args.out_dir)
    else:
        markers_path = stage_markers(args, args.out_dir)
        detections_path = stage_detect(args, args.out_dir)
        points_path = stage_localize(args, detections_path, args.out_dir)
        motion_path = stage_track(markers_path, points_path, args.out_dir)
    smoothed_path = stage_precision(args, motion_path, markers_path, args.out_dir)
    if not args.no_visualize:
        stage_visualize(args, smoothed_path or motion_path, markers_path)
    _log("done", f"outputs in {args.out_dir}")


if __name__ == "__main__":
    main()
