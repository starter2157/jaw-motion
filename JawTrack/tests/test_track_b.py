"""Track B unit + synthetic end-to-end tests (no clinic data required).

Synthetic ground truth replaces clinic recordings until real data arrives:
known rigid transforms are applied to fabricated marker sets, and the
pipeline must recover them within the project specs (fit RMSE <= 0.5 mm,
scale tolerance 0.1 mm).

Run:  pytest tests/ -v
"""

import math
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from jaw_tracker import (  # noqa: E402
    assign_arches,
    invert,
    match_by_geometry,
    relabel_frames,
    relabel_frames_geometric,
    rigid_transform_svd,
    solve_arch_pose,
    to_homogeneous,
    track_jaw,
)
from marker_localizer import (  # noqa: E402
    CameraIntrinsics,
    back_project,
    localize_frame,
    sample_depth,
)
from registration import apply_transform, register_points  # noqa: E402
from scale_verify import aggregate_frames, pairwise_distances, verify_scale  # noqa: E402


def rotation(axis, angle_rad: float) -> np.ndarray:
    """Rodrigues rotation matrix about a (not necessarily unit) axis."""
    axis = np.asarray(axis, dtype=float)
    axis = axis / np.linalg.norm(axis)
    K = np.array([[0, -axis[2], axis[1]],
                  [axis[2], 0, -axis[0]],
                  [-axis[1], axis[0], 0]])
    return np.eye(3) + math.sin(angle_rad) * K + (1 - math.cos(angle_rad)) * (K @ K)


# Synthetic marker layouts (mm, dental frame) — 4 dots per arch like the clinic protocol
UPPER = {
    "U1": np.array([-15.0, 0.0, 5.0]),
    "U2": np.array([-5.0, 8.0, 2.0]),
    "U3": np.array([5.0, 8.0, 2.0]),
    "U4": np.array([15.0, 0.0, 5.0]),
}
LOWER = {
    "L1": np.array([-14.0, -2.0, -5.0]),
    "L2": np.array([-4.0, 6.0, -8.0]),
    "L3": np.array([6.0, 6.0, -8.0]),
    "L4": np.array([14.0, -2.0, -5.0]),
}
DENTAL = {"upper": UPPER, "lower": LOWER}


def transform_points(points: dict, R: np.ndarray, t: np.ndarray,
                     noise_mm: float = 0.0, rng=None) -> dict:
    out = {}
    for k, p in points.items():
        q = R @ p + t
        if noise_mm > 0:
            q = q + rng.normal(0, noise_mm, 3)
        out[k] = q
    return out


# ---------------------------------------------------------------- jaw_tracker

class TestRigidTransformSVD:
    def test_recovers_exact_transform(self):
        rng = np.random.default_rng(0)
        R_true = rotation([1, 2, 3], 0.7)
        t_true = np.array([10.0, -5.0, 30.0])
        src = rng.normal(0, 10, (6, 3))

        R, t, rmse = rigid_transform_svd(src, src @ R_true.T + t_true)

        np.testing.assert_allclose(R, R_true, atol=1e-9)
        np.testing.assert_allclose(t, t_true, atol=1e-9)
        assert rmse < 1e-9

    def test_noisy_points_meet_spec(self):
        rng = np.random.default_rng(1)
        R_true = rotation([0, 1, 0], 0.3)
        t_true = np.array([0.0, 0.0, 400.0])
        src = np.array(list(UPPER.values()))
        dst = src @ R_true.T + t_true + rng.normal(0, 0.05, src.shape)

        R, t, rmse = rigid_transform_svd(src, dst)

        assert rmse <= 0.5  # project spec: RMSE <= 0.5 mm
        assert np.linalg.norm(t - t_true) < 0.5

    def test_no_reflection_on_planar_points(self):
        # coplanar markers are the degenerate case that can flip the SVD solution
        src = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0], [10, 10, 0]], dtype=float)
        R_true = rotation([1, 0, 0], 1.2)

        R, _, _ = rigid_transform_svd(src, src @ R_true.T)

        assert np.linalg.det(R) == pytest.approx(1.0)
        np.testing.assert_allclose(R, R_true, atol=1e-9)

    def test_rejects_too_few_points(self):
        with pytest.raises(ValueError):
            rigid_transform_svd(np.zeros((2, 3)), np.zeros((2, 3)))


class TestArchPose:
    def test_uses_common_labels_only(self):
        R_true = rotation([0, 0, 1], 0.5)
        t_true = np.array([1.0, 2.0, 3.0])
        observed = transform_points(UPPER, R_true, t_true)
        observed["stray"] = np.array([99.0, 99.0, 99.0])

        pose = solve_arch_pose(UPPER, observed)

        assert pose.n_markers == 4
        np.testing.assert_allclose(pose.T, to_homogeneous(R_true, t_true), atol=1e-9)

    def test_none_when_markers_missing(self):
        observed = {"U1": UPPER["U1"], "U2": UPPER["U2"]}
        assert solve_arch_pose(UPPER, observed) is None


# asymmetric layouts so distance-matching is unambiguous (no mirror symmetry)
AU = {"U1": np.array([-15.0, 0.0, 5.0]), "U2": np.array([-4.0, 8.0, 2.0]),
      "U3": np.array([6.0, 7.0, 1.0]), "U4": np.array([14.0, 1.0, 6.0])}
AL = {"L1": np.array([-14.0, -2.0, -5.0]), "L2": np.array([-3.0, 6.0, -8.0]),
      "L3": np.array([7.0, 5.0, -7.0]), "L4": np.array([13.0, -1.0, -6.0])}
ADENTAL = {"upper": AU, "lower": AL}


class TestArchAssignmentNoColor:
    """#2: assign arch to colourless (black-ring) markers by geometry alone."""

    def test_assigns_correct_arch_without_colour(self):
        R_cam = rotation([0, 1, 0], 0.3)
        t_cam = np.array([10.0, -5.0, 400.0])
        R_jaw = rotation([1, 0, 0], 0.2)            # lower arch opened
        upper_cam = transform_points(AU, R_cam, t_cam)
        lower_cam = transform_points(transform_points(AL, R_jaw, np.array([0.0, -1.0, 0.0])),
                                     R_cam, t_cam)
        items = list(upper_cam.items()) + list(lower_cam.items())
        rng = np.random.default_rng(3)
        rng.shuffle(items)
        observed = {f"m{i}": pt for i, (_, pt) in enumerate(items)}
        truth_arch = {f"m{i}": lbl[0] for i, (lbl, _) in enumerate(items)}

        mapping = assign_arches(observed, ADENTAL)

        assert set(mapping) == set(observed)             # every point assigned
        for oid, label in mapping.items():
            assert label[0] == truth_arch[oid]           # U->upper, L->lower

    def test_relabel_geometric_enables_tracking(self):
        # bite pose (camera frame == dental, jaw closed), colourless ids
        cam = {**AU, **AL}
        frame = {"frame": 0, "t_ms": 0.0,
                 "points": {f"m{i}": v.tolist() for i, (_, v) in enumerate(cam.items())}}

        relabeled = relabel_frames_geometric(ADENTAL, [frame])
        result = track_jaw(ADENTAL, relabeled)

        assert set(relabeled[0]["points"]) == set(AU) | set(AL)
        np.testing.assert_allclose(result[0].T_jaw, np.eye(4), atol=1e-9)

    def test_raises_when_one_arch_missing(self):
        observed = {f"m{i}": v for i, v in enumerate(AU.values())}  # upper only
        with pytest.raises(ValueError):
            assign_arches(observed, ADENTAL)


class TestAutoLabeling:
    def test_match_by_geometry_recovers_labels(self):
        R = rotation([3, 1, 2], 1.1)
        moved = transform_points(UPPER, R, np.array([5.0, 6.0, 7.0]))
        observed = {f"upper_{i}": moved[k] for i, k in enumerate(["U3", "U1", "U4", "U2"])}

        mapping = match_by_geometry(UPPER, observed)

        assert mapping == {"upper_0": "U3", "upper_1": "U1",
                           "upper_2": "U4", "upper_3": "U2"}

    def test_relabel_frames_applies_first_frame_mapping(self):
        R = rotation([0, 1, 0], 0.2)
        t = np.array([0.0, 0.0, 350.0])
        points = {**{f"upper_{i}": (R @ UPPER[k] + t)
                     for i, k in enumerate(["U1", "U2", "U3", "U4"])},
                  **{f"lower_{i}": (R @ LOWER[k] + t)
                     for i, k in enumerate(["L1", "L2", "L3", "L4"])}}
        frames = [{"frame": 0, "t_ms": 0.0,
                   "points": {k: v.tolist() for k, v in points.items()}}]

        relabeled = relabel_frames(DENTAL, frames)

        assert set(relabeled[0]["points"]) == set(UPPER) | set(LOWER)


class TestTrackJaw:
    def test_recovers_hinge_opening_motion(self):
        rng = np.random.default_rng(2)
        # camera pose: both arches seen from ~40 cm away at an angle
        R_cam = rotation([0, 1, 0], 0.4)
        t_cam = np.array([20.0, -10.0, 400.0])
        hinge_point = np.array([0.0, -40.0, -10.0])  # condyle-ish axis offset

        frames, truths = [], []
        for i, angle in enumerate(np.linspace(0, 0.35, 8)):  # opening up to ~20 deg
            R_jaw = rotation([1, 0, 0], angle)
            t_jaw = hinge_point - R_jaw @ hinge_point
            lower_dental = transform_points(LOWER, R_jaw, t_jaw)
            cam_pts = {
                **transform_points(UPPER, R_cam, t_cam, noise_mm=0.05, rng=rng),
                **transform_points(lower_dental, R_cam, t_cam, noise_mm=0.05, rng=rng),
            }
            frames.append({"frame": i, "t_ms": i * 33.3, "points": cam_pts})
            truths.append(to_homogeneous(R_jaw, t_jaw))

        result = track_jaw(DENTAL, frames)

        assert len(result) == len(frames)
        for jf, T_true in zip(result, truths):
            # rotation error in degrees
            dR = jf.T_jaw[:3, :3] @ T_true[:3, :3].T
            angle_err = math.degrees(math.acos(np.clip((np.trace(dR) - 1) / 2, -1, 1)))
            assert angle_err < 1.0
            assert np.linalg.norm(jf.T_jaw[:3, 3] - T_true[:3, 3]) < 0.5
            assert jf.upper.rmse_mm <= 0.5 and jf.lower.rmse_mm <= 0.5

    def test_identity_at_bite_pose(self):
        cam_pts = {**UPPER, **LOWER}  # camera frame == dental frame, jaw closed
        result = track_jaw(DENTAL, [{"frame": 0, "t_ms": 0.0, "points": cam_pts}])
        np.testing.assert_allclose(result[0].T_jaw, np.eye(4), atol=1e-9)

    def test_skips_frames_with_occluded_arch(self):
        cam_pts = {**UPPER, "L1": LOWER["L1"]}  # lower arch mostly occluded
        result = track_jaw(DENTAL, [{"frame": 0, "t_ms": 0.0, "points": cam_pts}])
        assert result == []


class TestTransforms:
    def test_invert_round_trip(self):
        T = to_homogeneous(rotation([1, 1, 0], 0.8), np.array([3.0, -2.0, 9.0]))
        np.testing.assert_allclose(invert(T) @ T, np.eye(4), atol=1e-12)


# ------------------------------------------------------------ marker_localizer

K = CameraIntrinsics(fx=590.0, fy=590.0, cx=320.0, cy=240.0, width=640, height=480)


class TestBackProjection:
    def test_round_trip_projection(self):
        p_mm = np.array([12.0, -8.0, 410.0])  # camera frame, ~41 cm away
        u = K.fx * p_mm[0] / p_mm[2] + K.cx
        v = K.fy * p_mm[1] / p_mm[2] + K.cy

        recovered = back_project(u, v, p_mm[2] / 1000.0, K)

        np.testing.assert_allclose(recovered, p_mm, atol=1e-9)

    def test_sample_depth_median_ignores_invalid(self):
        depth = np.full((480, 640), np.nan, dtype=np.float32)
        depth[238:243, 318:323] = 0.4
        depth[240, 320] = 0.0  # invalid hole at the center

        assert sample_depth(depth, 320, 240) == pytest.approx(0.4)

    def test_sample_depth_out_of_bounds_is_nan(self):
        depth = np.full((480, 640), 0.4, dtype=np.float32)
        assert math.isnan(sample_depth(depth, -5, 10))
        assert math.isnan(sample_depth(depth, 10, 1000))

    def test_localize_frame_scales_rgb_coordinates(self):
        depth = np.full((480, 640), 0.4, dtype=np.float32)
        # detection at the center of a 1920x1440 RGB frame -> depth pixel (320, 240)
        markers = [{"id": "upper_0", "u": 960.0, "v": 720.0}]

        points = localize_frame(markers, depth, K, rgb_size=(1920, 1440))

        np.testing.assert_allclose(points["upper_0"], [0.0, 0.0, 400.0], atol=1e-9)

    def test_localize_frame_drops_markers_without_depth(self):
        depth = np.full((480, 640), np.nan, dtype=np.float32)
        markers = [{"id": "upper_0", "u": 320.0, "v": 240.0}]
        assert localize_frame(markers, depth, K) == {}


# ---------------------------------------------------------------- scale_verify

class TestScaleVerify:
    def test_passes_for_rigidly_moved_markers(self):
        moved = transform_points({**UPPER, **LOWER},
                                 rotation([1, 0, 1], 0.9), np.array([4.0, 5.0, 6.0]))
        report = verify_scale(DENTAL, moved)
        assert report.passed
        assert report.max_abs_delta_mm == pytest.approx(0.0, abs=1e-9)

    def test_fails_for_scaled_markers(self):
        scaled = {k: 1.01 * v for k, v in {**UPPER, **LOWER}.items()}  # 1% scale error
        report = verify_scale(DENTAL, scaled)
        assert not report.passed
        assert report.max_abs_delta_mm > 0.1

    def test_ignores_cross_arch_pairs(self):
        report = verify_scale(DENTAL, {**UPPER, **LOWER})
        n_same_arch = len(pairwise_distances(UPPER)) + len(pairwise_distances(LOWER))
        assert len(report.pairs) == n_same_arch

    def test_aggregate_frames_takes_median(self):
        frames = [
            {"points": {"U1": [0.0, 0.0, 0.0]}},
            {"points": {"U1": [0.0, 0.0, 2.0]}},
            {"points": {"U1": [0.0, 0.0, 100.0]}},  # outlier frame
        ]
        np.testing.assert_allclose(aggregate_frames(frames)["U1"], [0.0, 0.0, 2.0])


# ---------------------------------------------------------------- registration

class TestRegistration:
    def test_recovers_known_transform(self):
        R_true = rotation([2, 0, 1], 0.6)
        t_true = np.array([-7.0, 3.0, 12.0])
        src = {**UPPER, **LOWER}
        dst = transform_points(src, R_true, t_true)

        T, rmse, n = register_points(src, dst)

        assert n == 8
        assert rmse < 1e-9
        np.testing.assert_allclose(T, to_homogeneous(R_true, t_true), atol=1e-9)

    def test_apply_transform_round_trip(self):
        T = to_homogeneous(rotation([0, 1, 1], 0.4), np.array([1.0, 2.0, 3.0]))
        pts = np.array(list(UPPER.values()))
        np.testing.assert_allclose(apply_transform(invert(T), apply_transform(T, pts)),
                                   pts, atol=1e-12)

    def test_rejects_insufficient_overlap(self):
        with pytest.raises(ValueError):
            register_points({"A": UPPER["U1"]}, {"A": UPPER["U1"]})


# -------------------------------------------------------------- marker_detector

cv2 = pytest.importorskip("cv2")
from marker_detector import DetectorConfig, MarkerTracker, detect_in_frame  # noqa: E402


def synthetic_frame(upper_centers, lower_centers, radius=8):
    """BGR frame with blue dots (upper arch) and green dots (lower arch)."""
    img = np.full((480, 640, 3), 255, dtype=np.uint8)
    for u, v in upper_centers:
        cv2.circle(img, (u, v), radius, (255, 0, 0), -1)  # blue in BGR
    for u, v in lower_centers:
        cv2.circle(img, (u, v), radius, (0, 200, 0), -1)  # green in BGR
    return img


class TestMarkerDetector:
    def test_detects_dots_with_subpixel_accuracy(self):
        upper = [(100, 100), (200, 120)]
        lower = [(150, 300)]
        img = synthetic_frame(upper, lower)

        detections = detect_in_frame(img, DetectorConfig())

        found = {"upper": [], "lower": []}
        for d in detections:
            found[d.arch].append((d.u, d.v))
        assert len(found["upper"]) == 2 and len(found["lower"]) == 1
        for (u, v), (du, dv) in zip(sorted(upper), sorted(found["upper"])):
            assert abs(u - du) < 1.0 and abs(v - dv) < 1.0

    def test_rejects_non_circular_blobs(self):
        img = np.full((480, 640, 3), 255, dtype=np.uint8)
        cv2.rectangle(img, (100, 100), (220, 112), (255, 0, 0), -1)  # elongated bar

        detections = detect_in_frame(img, DetectorConfig())

        assert detections == []

    def test_tracker_keeps_ids_across_motion(self):
        tracker = MarkerTracker(max_jump_px=60.0)
        frame1 = detect_in_frame(synthetic_frame([(100, 100), (300, 100)], []),
                                 DetectorConfig())
        frame2 = detect_in_frame(synthetic_frame([(110, 105), (310, 95)], []),
                                 DetectorConfig())

        ids1 = {round(d.u, -1): mid for mid, d in tracker.update(frame1)}
        ids2 = {round(d.u, -1): mid for mid, d in tracker.update(frame2)}

        assert ids1[100.0] == ids2[110.0]
        assert ids1[300.0] == ids2[310.0]

    def test_tracker_assigns_new_id_for_new_marker(self):
        tracker = MarkerTracker(max_jump_px=60.0)
        tracker.update(detect_in_frame(synthetic_frame([(100, 100)], []), DetectorConfig()))
        labeled = tracker.update(detect_in_frame(
            synthetic_frame([(102, 101), (400, 200)], []), DetectorConfig()))

        ids = sorted(mid for mid, _ in labeled)
        assert ids == ["upper_0", "upper_1"]


# --- extract_dental_markers (scan-side auto-extract, Pattern 1) ---------------

trimesh = pytest.importorskip("trimesh")
from extract_dental_markers import (  # noqa: E402
    ExtractConfig,
    detect_markers,
    min_pair_distance_mm,
)


def synthetic_ring_mesh(centers, ring_radius=1.5, n_ring=24, bg_grid=22):
    """Flat textured-like mesh: dark rings with bright holes on a bright plane.

    Each center gets a circle of dark vertices (the printed ring) plus one
    bright vertex at the hole. A bright background grid makes the dark rings a
    small minority so the percentile threshold isolates them. Colours are
    greyscale (saturation 0), matching real neutral-black markers.
    """
    verts, colors = [], []
    xs = np.linspace(-12, 12, bg_grid)
    ys = np.linspace(-6, 6, bg_grid)
    for x in xs:
        for y in ys:
            verts.append([x, y, 0.0])
            colors.append([210, 210, 210, 255])
    for cx, cy in centers:
        for k in range(n_ring):
            a = 2 * math.pi * k / n_ring
            verts.append([cx + ring_radius * math.cos(a),
                          cy + ring_radius * math.sin(a), 0.0])
            colors.append([35, 35, 35, 255])          # dark ring
        verts.append([cx, cy, 0.0])
        colors.append([245, 245, 245, 255])           # bright hole
    verts = np.array(verts, dtype=float)
    faces = np.array([[0, 1, 2]])                     # dummy; verts read directly
    return trimesh.Trimesh(vertices=verts, faces=faces,
                           vertex_colors=np.array(colors, dtype=np.uint8),
                           process=False)


class TestExtractDentalMarkers:
    def test_finds_both_rings_with_bright_holes(self):
        mesh = synthetic_ring_mesh([(-5.0, 0.0), (5.0, 0.0)])
        markers = detect_markers(mesh, "L", ExtractConfig(expected_markers=0))

        assert [m.label for m in markers] == ["L1", "L2"]   # sorted left→right by x
        assert markers[0].center[0] == pytest.approx(-5.0, abs=0.3)
        assert markers[1].center[0] == pytest.approx(5.0, abs=0.3)
        assert markers[0].hole_brightness > markers[0].ring_brightness

    def test_rejects_solid_dark_blob_without_hole(self):
        mesh = synthetic_ring_mesh([(0.0, 0.0)])
        mesh.visual.vertex_colors[-1] = [35, 35, 35, 255]   # fill the hole -> no annulus
        markers = detect_markers(mesh, "U", ExtractConfig(expected_markers=0))

        assert markers == []

    def test_min_pair_distance_matches_geometry(self):
        mesh = synthetic_ring_mesh([(-5.0, 0.0), (5.0, 0.0)])
        markers = detect_markers(mesh, "L", ExtractConfig(expected_markers=0))

        assert min_pair_distance_mm(markers) == pytest.approx(10.0, abs=0.5)


# --- extract_markers_relief (method 2: convexity, texture-independent) --------

from extract_markers_relief import (  # noqa: E402
    ReliefConfig,
    ReliefMarker,
    compare_methods,
    detect_markers_relief,
    vertex_relief,
)


def synthetic_bump_mesh(centers, bump_height=0.4, disc_radius=1.5, spacing=0.5):
    """Triangle-soup plane (z=0) with raised flat-top discs (the stickers).

    Vertices within disc_radius of a centre are lifted to z=bump_height, so each
    disc is a convex cap above the base plane. Returns the mesh plus explicit +z
    outward normals (the base is a plane, so we skip face-derived normals and
    feed relief() a clean orientation — same trick the colour test uses to read
    vertices directly off a dummy face).
    """
    xs = np.arange(-12, 12 + spacing, spacing)
    ys = np.arange(-6, 6 + spacing, spacing)
    gx, gy = np.meshgrid(xs, ys)
    pts = np.column_stack([gx.ravel(), gy.ravel(), np.zeros(gx.size)])
    for cx, cy in centers:
        on_disc = np.hypot(pts[:, 0] - cx, pts[:, 1] - cy) <= disc_radius
        pts[on_disc, 2] = bump_height
    mesh = trimesh.Trimesh(vertices=pts, faces=np.array([[0, 1, 2]]), process=False)
    normals = np.tile([0.0, 0.0, 1.0], (len(pts), 1))
    return mesh, normals


class TestExtractRelief:
    def test_finds_both_bumps_left_to_right(self):
        mesh, normals = synthetic_bump_mesh([(-5.0, 0.0), (5.0, 0.0)])
        markers = detect_markers_relief(mesh, "L", ReliefConfig(expected_markers=0),
                                        normals=normals)

        assert [m.label for m in markers] == ["L1", "L2"]
        assert markers[0].center[0] == pytest.approx(-5.0, abs=0.4)
        assert markers[1].center[0] == pytest.approx(5.0, abs=0.4)
        assert markers[0].relief_mm > 0  # caps protrude above the base plane

    def test_flat_surface_yields_no_markers(self):
        mesh, normals = synthetic_bump_mesh([])  # no stickers -> flat enamel
        markers = detect_markers_relief(mesh, "U", ReliefConfig(expected_markers=0),
                                        normals=normals)
        assert markers == []

    def test_relief_is_positive_on_bump_near_zero_on_flat(self):
        mesh, normals = synthetic_bump_mesh([(0.0, 0.0)])
        relief = vertex_relief(mesh, ReliefConfig().smooth_radius_mm, normals=normals)
        on_disc = np.hypot(mesh.vertices[:, 0], mesh.vertices[:, 1]) <= 1.5
        far = np.hypot(mesh.vertices[:, 0], mesh.vertices[:, 1]) > 5.0

        assert relief[on_disc].mean() > 0.1
        assert abs(relief[far].mean()) < 0.05

    def test_compare_methods_matches_and_flags_extras(self):
        def mk(label, x):
            return ReliefMarker(label, np.array([x, 0.0, 0.0]), 20,
                                np.array([3.0, 3.0, 0.4]), 0.3)
        color = [mk("L1", -5.0), mk("L2", 5.0)]                    # method 1: 2 found
        relief = [mk("L1", -5.1), mk("L2", 5.05), mk("L3", 10.0)]  # method 2: 3 found

        report = compare_methods(color, relief)

        assert report["n_matched"] == 2
        assert report["max_match_dist_mm"] == pytest.approx(0.1, abs=0.02)
        assert report["color_only"] == 0
        assert report["relief_only"] == 1  # the marker only method 2 recovered


# --- method 2 variants A1 band-pass / A2 curvature (reject cusp over-trigger) -

from extract_markers_relief import (  # noqa: E402
    detect_markers_bandpass,
    detect_markers_curvature,
    detect_markers_geometry,
    vertex_curvature,
)


def synthetic_bump_and_dome_mesh(disc_center=(-5.0, 0.0), dome_center=(6.0, 0.0),
                                 bump_height=0.4, disc_radius=1.5,
                                 dome_height=0.45, dome_radius=4.0, spacing=0.4):
    """Plane with a flat-top disc (sharp-rimmed marker) AND a broad gentle dome
    (a tooth-scale convexity / cusp). The dome is what single-scale relief
    over-triggers on; band-pass and curvature should keep only the disc."""
    xs = np.arange(-12, 12 + spacing, spacing)
    ys = np.arange(-6, 6 + spacing, spacing)
    gx, gy = np.meshgrid(xs, ys)
    pts = np.column_stack([gx.ravel(), gy.ravel(), np.zeros(gx.size)])
    r_dome = np.hypot(pts[:, 0] - dome_center[0], pts[:, 1] - dome_center[1])
    pts[:, 2] += dome_height * np.clip(1 - (r_dome / dome_radius) ** 2, 0, None)
    on_disc = np.hypot(pts[:, 0] - disc_center[0], pts[:, 1] - disc_center[1]) <= disc_radius
    pts[on_disc, 2] = bump_height
    mesh = trimesh.Trimesh(vertices=pts, faces=np.array([[0, 1, 2]]), process=False)
    normals = np.tile([0.0, 0.0, 1.0], (len(pts), 1))
    return mesh, normals


class TestGeometryMethods:
    def test_bandpass_finds_the_marker_disc(self):
        mesh, normals = synthetic_bump_and_dome_mesh()
        markers = detect_markers_bandpass(mesh, "L", ReliefConfig(mode="bandpass",
                                          expected_markers=0), normals=normals)

        # the sharp marker-scale disc at (-5,0) is recovered
        assert any(np.hypot(m.center[0] + 5.0, m.center[1]) < 1.5 for m in markers)

    def test_curvature_rejects_broad_dome(self):
        mesh, normals = synthetic_bump_and_dome_mesh()
        markers = detect_markers_curvature(mesh, "L", ReliefConfig(mode="curvature",
                                           expected_markers=0), normals=normals)

        assert any(np.hypot(m.center[0] + 5.0, m.center[1]) < 1.0 for m in markers)  # disc
        assert all(m.center[0] < 2.0 for m in markers)  # gentle dome at x=+6 rejected

    def test_single_scale_relief_does_over_trigger_on_dome(self):
        # the contrast that motivates A1/A2: A0 also flags the dome region
        mesh, normals = synthetic_bump_and_dome_mesh()
        markers = detect_markers_relief(mesh, "L", ReliefConfig(expected_markers=0),
                                        normals=normals)
        assert any(m.center[0] > 2.0 for m in markers)  # a false marker on the dome

    def test_curvature_finds_disc_rims_left_to_right(self):
        mesh, normals = synthetic_bump_mesh([(-5.0, 0.0), (5.0, 0.0)])
        markers = detect_markers_curvature(mesh, "L", ReliefConfig(mode="curvature",
                                           expected_markers=0), normals=normals)

        assert [m.label for m in markers] == ["L1", "L2"]
        assert markers[0].center[0] == pytest.approx(-5.0, abs=0.5)
        assert markers[1].center[0] == pytest.approx(5.0, abs=0.5)

    def test_curvature_peaks_on_sharp_rim_not_on_smooth_dome(self):
        mesh, normals = synthetic_bump_and_dome_mesh()
        curv = vertex_curvature(mesh, ReliefConfig().curvature_radius_mm, normals=normals)
        near_disc = np.hypot(mesh.vertices[:, 0] + 5.0, mesh.vertices[:, 1]) <= 2.0
        near_dome = np.hypot(mesh.vertices[:, 0] - 6.0, mesh.vertices[:, 1]) <= 2.0

        assert curv[near_disc].max() > 3 * curv[near_dome].max()

    def test_geometry_dispatch_matches_named_detector(self):
        mesh, normals = synthetic_bump_mesh([(-5.0, 0.0)])
        cfg = ReliefConfig(mode="curvature", expected_markers=0)
        via_dispatch = detect_markers_geometry(mesh, "L", cfg, normals=normals)
        direct = detect_markers_curvature(mesh, "L", cfg, normals=normals)

        assert [m.label for m in via_dispatch] == [m.label for m in direct]

    def test_geometry_dispatch_rejects_unknown_mode(self):
        mesh, normals = synthetic_bump_mesh([(-5.0, 0.0)])
        with pytest.raises(ValueError):
            detect_markers_geometry(mesh, "L", ReliefConfig(mode="nope"), normals=normals)


# --- extract_markers_render2d (method B1: panorama unwrap + 2D ring detect) ----

from extract_markers_render2d import (  # noqa: E402
    Marker2D,
    Render2DConfig,
    _merge_close,
    detect_markers_render2d,
    project_panorama,
)

ARCH_R = 25.0  # synthetic arch radius (mm)


def synthetic_arch_wall(ring_thetas, R=ARCH_R, h_half=4.0, r_in=1.0, r_out=1.5,
                        dtheta=0.01, dh=0.15, theta_span=1.4):
    """A curved buccal wall (cylinder segment) of grey vertices carrying dark
    ring markers (annulus + bright hole) at given arch angles. Laid out so world
    x = R*sin(theta) is monotonic along the arch (left→right labelling works)."""
    verts, colors = [], []
    thetas = np.arange(-theta_span, theta_span + dtheta, dtheta)
    hs = np.arange(-h_half, h_half + dh, dh)
    for th in thetas:
        for h in hs:
            col = [200, 200, 200, 255]
            for thc in ring_thetas:
                d = math.hypot(R * (th - thc), h)
                if r_in <= d <= r_out:
                    col = [30, 30, 30, 255]       # dark ring band
                    break
                if d < r_in:
                    col = [235, 235, 235, 255]     # bright hole
                    break
            verts.append([R * math.sin(th), -R * math.cos(th), h])
            colors.append(col)
    return trimesh.Trimesh(vertices=np.array(verts, float),
                           faces=np.array([[0, 1, 2]]),
                           vertex_colors=np.array(colors, np.uint8), process=False)


def _ring_center_3d(theta, R=ARCH_R):
    return np.array([R * math.sin(theta), -R * math.cos(theta), 0.0])


class TestRender2D:
    def test_recovers_ring_centers_on_curved_arch(self):
        thetas = [-0.6, 0.0, 0.6]
        mesh = synthetic_arch_wall(thetas)
        markers = detect_markers_render2d(mesh, "U", Render2DConfig(expected_markers=0))

        assert [m.label for m in markers] == ["U1", "U2", "U3"]
        expected = sorted((_ring_center_3d(t) for t in thetas), key=lambda p: p[0])
        for m, e in zip(markers, expected):
            assert np.linalg.norm(m.center - e) < 2.0  # back-projected onto surface
            assert m.circularity > 0.35  # roundness gate (PCA eigenvalue ratio)

    def test_panorama_unrolls_to_constant_radius(self):
        mesh = synthetic_arch_wall([0.0])
        V = mesh.vertices.view(np.ndarray)
        image, posmap, valid = project_panorama(V, np.full((len(V), 3), 200.0),
                                                Render2DConfig())
        # most pixels are filled and the stored positions sit on the R=25 wall
        assert valid.mean() > 0.5
        pts = posmap[valid]
        radii = np.hypot(pts[:, 0], pts[:, 1])  # dist from arch centre (origin)
        assert np.nanmedian(radii) == pytest.approx(ARCH_R, abs=2.0)

    def test_blank_wall_yields_no_markers(self):
        mesh = synthetic_arch_wall([])  # uniform grey, no rings
        markers = detect_markers_render2d(mesh, "L", Render2DConfig(expected_markers=0))
        assert markers == []

    def test_merge_close_fuses_split_ring_arcs(self):
        def mk(x, npx):
            return Marker2D("", np.array([x, 5.0, 3.0]), npx, np.array([2.0, 2.0, 2.0]), 0.6)
        # two arcs of one ring 1.8 mm apart + a real second marker 5 mm away
        out = _merge_close([mk(-4.3, 53), mk(-2.5, 19), mk(1.2, 40)], dist_mm=2.5)

        centers = sorted(round(float(m.center[0]), 1) for m in out)
        assert len(out) == 2
        assert centers[1] == pytest.approx(1.2, abs=0.1)        # untouched
        assert -4.3 < centers[0] < -2.5                          # weighted merge of the arcs


# --- extract_markers_fusion (route C1: ensemble of colour + render2d) ----------

from extract_markers_fusion import (  # noqa: E402
    FusionConfig,
    _fuse,
    detect_markers_fusion,
)


class TestFusion:
    def test_fuse_marks_agreement_and_singletons(self):
        tagged = [("color", np.array([-3.0, 5.0, 3.0])),
                  ("render2d", np.array([-3.4, 5.0, 3.2])),  # agrees with the colour one
                  ("color", np.array([20.0, 5.0, 3.0]))]     # lone colour proposal
        fused = sorted(_fuse(tagged, merge_dist_mm=2.5, n_detectors=2),
                       key=lambda f: f.center[0])

        assert len(fused) == 2
        assert fused[0].n_cues == 2 and fused[0].confidence == 1.0
        assert fused[0].methods == ("color", "render2d")
        assert fused[1].n_cues == 1 and fused[1].confidence == 0.5

    def test_fusion_unions_detectors_on_arch_wall(self):
        # render2d fires on the curved wall (colour's annulus check is flat-tuned);
        # min_cues=1 must still surface those markers tagged with their cue
        mesh = synthetic_arch_wall([-0.6, 0.0, 0.6])
        markers = detect_markers_fusion(mesh, "U", FusionConfig(expected_markers=0,
                                                                min_cues=1))

        assert len(markers) >= 3
        assert all(m.n_cues >= 1 and m.methods for m in markers)

    def test_fusion_min_cues_two_requires_agreement(self):
        # only one detector fires here -> requiring two-cue agreement keeps nothing
        mesh = synthetic_arch_wall([-0.6, 0.0, 0.6])
        agreed = detect_markers_fusion(mesh, "U", FusionConfig(expected_markers=0,
                                                               min_cues=2))
        assert agreed == []


# --- marker_detector_aruco (Pattern 2: coded markers on a carrier) -------------

from marker_detector_aruco import (  # noqa: E402
    ArucoConfig,
    detect_aruco,
    detections_to_markers,
)


def aruco_scene(placements, dict_id=cv2.aruco.DICT_4X4_50, marker_px=64):
    """White frame with real ArUco markers pasted at given {id: (cx, cy)}."""
    d = cv2.aruco.getPredefinedDictionary(dict_id)
    img = np.full((480, 640, 3), 255, dtype=np.uint8)
    truth = {}
    for mid, (cx, cy) in placements.items():
        m = cv2.aruco.generateImageMarker(d, mid, marker_px)
        x0, y0 = int(cx - marker_px // 2), int(cy - marker_px // 2)
        img[y0:y0 + marker_px, x0:x0 + marker_px] = cv2.cvtColor(m, cv2.COLOR_GRAY2BGR)
        truth[mid] = (cx, cy)
    return img, truth


class TestArucoDetector:
    def test_detects_ids_arch_and_centres(self):
        cfg = ArucoConfig(upper_ids=(0, 1), lower_ids=(10,))
        placements = {0: (120, 120), 1: (320, 140), 10: (210, 340)}
        img, truth = aruco_scene(placements)

        by_id = {d.id: d for d in detect_aruco(img, cfg)}

        assert set(by_id) == set(placements)
        for mid, (cx, cy) in truth.items():
            assert abs(by_id[mid].u - cx) < 2.0 and abs(by_id[mid].v - cy) < 2.0
        assert by_id[0].arch == "upper" and by_id[10].arch == "lower"

    def test_ignores_ids_not_on_the_carrier(self):
        cfg = ArucoConfig(upper_ids=(0,), lower_ids=(10,))
        img, _ = aruco_scene({0: (120, 120), 5: (320, 320)})  # id 5 not configured

        assert [d.id for d in detect_aruco(img, cfg)] == [0]

    def test_detections_to_markers_uses_id_as_label(self):
        cfg = ArucoConfig(upper_ids=(0,), lower_ids=(10,))
        img, _ = aruco_scene({0: (120, 120), 10: (320, 320)})

        markers = detections_to_markers(detect_aruco(img, cfg))
        ids = sorted(m["id"] for m in markers)
        assert ids == ["0", "10"]
        assert all(set(m) == {"id", "arch", "u", "v"} for m in markers)

    def test_coded_ids_track_without_relabel(self):
        # carrier_markers.json keyed by ArUco id -> jaw_tracker consumes directly
        carrier = {"upper": {"0": AU["U1"], "1": AU["U2"], "2": AU["U3"]},
                   "lower": {"10": AL["L1"], "11": AL["L2"], "12": AL["L3"]}}
        pts = {**carrier["upper"], **carrier["lower"]}  # bite pose, camera == dental
        result = track_jaw(carrier, [{"frame": 0, "t_ms": 0.0, "points": pts}])

        np.testing.assert_allclose(result[0].T_jaw, np.eye(4), atol=1e-9)


# --- carrier_pose (Pattern 2 P2-1: RGB-only carrier 6DOF via PnP) --------------

from carrier_pose import solve_pose_pnp, track_jaw_pnp  # noqa: E402


def _project(p_cam, k):
    return [k.fx * p_cam[0] / p_cam[2] + k.cx, k.fy * p_cam[1] / p_cam[2] + k.cy]


# Pattern-2 carrier: markers must SPAN DEPTH (non-coplanar) or RGB-only PnP is
# two-fold ambiguous. ~+/-9 mm z spread mimics markers on posts at varied depth.
CU = {"U1": np.array([-15.0, 0.0, 9.0]), "U2": np.array([-5.0, 8.0, -7.0]),
      "U3": np.array([6.0, 7.0, 8.0]), "U4": np.array([14.0, 1.0, -8.0])}
CL = {"L1": np.array([-14.0, -2.0, -9.0]), "L2": np.array([-3.0, 6.0, 7.0]),
      "L3": np.array([7.0, 5.0, -8.0]), "L4": np.array([13.0, -1.0, 6.0])}
CARRIER = {"upper": CU, "lower": CL}


class TestCarrierPosePnP:
    def test_recovers_jaw_pose_from_rgb_only(self):
        R_cam = rotation([0, 1, 0], 0.2)
        t_cam = np.array([15.0, -8.0, 420.0])
        R_jaw = rotation([1, 0, 0], 0.15)
        t_jaw = np.array([0.0, -1.0, 0.0])
        pts = {k: _project(R_cam @ p + t_cam, K) for k, p in CU.items()}
        pts.update({k: _project(R_cam @ (R_jaw @ p + t_jaw) + t_cam, K)
                    for k, p in CL.items()})

        result = track_jaw_pnp(CARRIER, [{"frame": 0, "t_ms": 0.0, "points": pts}], K)

        assert len(result) == 1
        T_true = to_homogeneous(R_jaw, t_jaw)
        dR = result[0].T_jaw[:3, :3] @ T_true[:3, :3].T
        ang = math.degrees(math.acos(np.clip((np.trace(dR) - 1) / 2, -1, 1)))
        assert ang < 1.0
        assert np.linalg.norm(result[0].T_jaw[:3, 3] - t_jaw) < 0.5
        assert result[0].upper.rmse_mm < 0.5  # reprojection (px)

    def test_identity_at_bite_pose(self):
        t_cam = np.array([0.0, 0.0, 400.0])
        pts = {k: _project(p + t_cam, K) for k, p in {**CU, **CL}.items()}

        result = track_jaw_pnp(CARRIER, [{"frame": 0, "t_ms": 0.0, "points": pts}], K)

        np.testing.assert_allclose(result[0].T_jaw, np.eye(4), atol=1e-2)

    def test_skips_frame_with_too_few_markers(self):
        pts = {"U1": [100, 100], "U2": [110, 110], "U3": [120, 120], "L1": [200, 200]}
        assert track_jaw_pnp(CARRIER, [{"frame": 0, "t_ms": 0.0, "points": pts}], K) == []

    def test_solve_pose_pnp_rejects_too_few_points(self):
        with pytest.raises(ValueError):
            solve_pose_pnp(np.zeros((2, 3)), np.zeros((2, 2)), K)


# --- carrier_registration (Pattern 2 P2-2: carrier -> dental frame) ------------

from carrier_registration import (  # noqa: E402
    jaw_motion_to_dental,
    register_carrier_to_dental,
    register_carriers,
)


def _apply(R, t, pts):
    return {k: R @ v + t for k, v in pts.items()}


class TestCarrierRegistration:
    def test_registration_recovers_rigid_transform(self):
        R = rotation([1, 2, 0], 0.5)
        t = np.array([3.0, -4.0, 7.0])
        dental = _apply(R, t, CU)

        T, rmse, n = register_carrier_to_dental(CU, dental)

        assert n == 4 and rmse < 1e-9
        np.testing.assert_allclose(T, to_homogeneous(R, t), atol=1e-9)

    def test_identity_registration_is_passthrough(self):
        # carrier already defined in the dental frame -> mapping is a no-op
        jf = track_jaw_pnp(CARRIER, [{"frame": 0, "t_ms": 0.0, "points":
            {k: _project(p + np.array([0.0, 0.0, 400.0]), K)
             for k, p in {**CU, **CL}.items()}}], K)
        mapped = jaw_motion_to_dental(jf, np.eye(4), np.eye(4))
        np.testing.assert_allclose(mapped[0].T_jaw, jf[0].T_jaw, atol=1e-9)

    def test_maps_jaw_motion_into_dental_frame(self):
        # known carrier->dental registrations and a known dental-frame jaw motion;
        # track in carrier frame from RGB, then recover the dental jaw transform
        T_uc2d = (rotation([0, 1, 0], 0.4), np.array([2.0, 1.0, -3.0]))
        T_lc2d = (rotation([1, 0, 1], 0.3), np.array([-1.0, 2.0, 4.0]))
        UD = _apply(*T_uc2d, CU)          # upper carrier markers in maxilla frame
        LD = _apply(*T_lc2d, CL)          # lower carrier markers in mandible frame
        R_jaw_d = rotation([1, 0, 0], 0.18)
        t_jaw_d = np.array([0.0, -1.5, 0.0])
        R_cam, t_cam = rotation([0, 1, 0], 0.2), np.array([12.0, -6.0, 430.0])

        pts = {k: _project(R_cam @ p + t_cam, K) for k, p in UD.items()}          # upper
        lower_max = _apply(R_jaw_d, t_jaw_d, LD)                                   # mandible moved
        pts.update({k: _project(R_cam @ p + t_cam, K) for k, p in lower_max.items()})

        tracked = track_jaw_pnp(CARRIER, [{"frame": 0, "t_ms": 0.0, "points": pts}], K)
        reg = register_carriers(CARRIER, {"upper": UD, "lower": LD})
        dental = jaw_motion_to_dental(tracked, reg["upper"], reg["lower"])

        T_true = to_homogeneous(R_jaw_d, t_jaw_d)
        dR = dental[0].T_jaw[:3, :3] @ T_true[:3, :3].T
        ang = math.degrees(math.acos(np.clip((np.trace(dR) - 1) / 2, -1, 1)))
        assert ang < 1.0
        assert np.linalg.norm(dental[0].T_jaw[:3, 3] - t_jaw_d) < 0.5


# ----------------------------------------------- markerless_icp (Pattern 3, P3-1)

from markerless_icp import ICPConfig, icp_register, track_jaw_icp  # noqa: E402


def _arch_template(rng, n=200, center=(0.0, 0.0, 0.0), size=(30.0, 18.0, 8.0)):
    """A reproducible, asymmetric point set standing in for an arch mesh.
    Randomness gives unique nearest-neighbour matches so ICP has no symmetry trap."""
    pts = (rng.random((n, 3)) - 0.5) * np.array(size) + np.array(center)
    return pts


def _angle_deg(Ra, Rb):
    dR = Ra @ Rb.T
    return math.degrees(math.acos(np.clip((np.trace(dR) - 1) / 2, -1, 1)))


class TestMarkerlessICP:
    def test_recovers_known_transform_from_identity_seed(self):
        rng = np.random.default_rng(0)
        src = _arch_template(rng)
        R = rotation([0.2, 1.0, 0.3], math.radians(8))
        t = np.array([2.0, -1.5, 3.0])
        tgt = src @ R.T + t
        res = icp_register(src, tgt)
        assert res.converged
        assert _angle_deg(res.T[:3, :3], R) < 0.5
        assert np.linalg.norm(res.T[:3, 3] - t) < 0.2
        assert res.rmse_mm < 1e-3

    def test_partial_overlap_trims_distractor_cloud(self):
        rng = np.random.default_rng(1)
        src = _arch_template(rng)
        R = rotation([0, 0, 1], math.radians(6))
        t = np.array([1.0, 2.0, -1.0])
        visible = (src @ R.T + t)[:120]          # only part of the arch is seen
        distractor = _arch_template(rng, n=300, center=(0.0, 60.0, 0.0))  # other tissue, far away
        tgt = np.vstack([visible, distractor])
        assert len(distractor) > len(visible)    # the scene is mostly NOT this arch
        res = icp_register(src, tgt, config=ICPConfig(max_corr_dist_mm=3.0))
        # recovering the pose despite distractors outnumbering the visible arch
        # is the evidence that far correspondences were trimmed out of the fit
        assert _angle_deg(res.T[:3, :3], R) < 1.0
        assert np.linalg.norm(res.T[:3, 3] - t) < 0.5

    def test_recovers_jaw_motion_markerless(self):
        rng = np.random.default_rng(2)
        upper = _arch_template(rng, center=(0.0, 6.0, 5.0))
        lower = _arch_template(rng, center=(0.0, -6.0, -5.0))
        # camera pose of the (fixed) maxilla, and the mandible's motion relative to it
        T_cam_up = to_homogeneous(rotation([0, 1, 0], math.radians(5)),
                                  np.array([1.0, -1.0, 2.0]))
        T_jaw = to_homogeneous(rotation([1, 0, 0], math.radians(7)),
                               np.array([0.0, -2.0, 0.5]))
        T_cam_lo = T_cam_up @ T_jaw
        cloud = np.vstack([upper @ T_cam_up[:3, :3].T + T_cam_up[:3, 3],
                           lower @ T_cam_lo[:3, :3].T + T_cam_lo[:3, 3]])
        frame = {"frame": 0, "t_ms": 0.0, "cloud": cloud,
                 "seed_upper": T_cam_up, "seed_lower": T_cam_lo}
        tracked = track_jaw_icp(upper, lower, [frame], rmse_gate_mm=0.5)
        assert len(tracked) == 1
        assert _angle_deg(tracked[0].T_jaw[:3, :3], T_jaw[:3, :3]) < 1.0
        assert np.linalg.norm(tracked[0].T_jaw[:3, 3] - T_jaw[:3, 3]) < 0.5

    def test_skips_frame_without_enough_overlap(self):
        rng = np.random.default_rng(3)
        upper = _arch_template(rng, center=(0.0, 6.0, 5.0))
        lower = _arch_template(rng, center=(0.0, -6.0, -5.0))
        cloud = _arch_template(rng, n=50, center=(0.0, 500.0, 0.0))  # nowhere near either arch
        tracked = track_jaw_icp(upper, lower, [{"frame": 0, "cloud": cloud}],
                                config=ICPConfig(max_corr_dist_mm=2.0))
        assert tracked == []


# ------------------------------------------- depth_cloud (Pattern 3, P3-2)

from depth_cloud import depth_to_cloud, voxel_downsample  # noqa: E402


def _render_depth(points_cam, k, shape=(480, 640)):
    """Rasterise (N,3) camera-frame mm points into a depth map (meters, NaN bg).
    Nearest point wins each pixel; used to round-trip P3-2 <-> P3-1."""
    depth = np.full(shape, np.nan)
    for x, y, z in points_cam:
        if z <= 0:
            continue
        u = int(round(x * k.fx / z + k.cx))
        v = int(round(y * k.fy / z + k.cy))
        if 0 <= u < shape[1] and 0 <= v < shape[0]:
            if np.isnan(depth[v, u]) or z / 1000.0 < depth[v, u]:
                depth[v, u] = z / 1000.0
    return depth


class TestDepthCloud:
    def test_backprojects_constant_plane(self):
        depth = np.full((K.height, K.width), 0.30)  # 300 mm fronto-parallel plane
        cloud = depth_to_cloud(depth, K)
        assert cloud.shape == (K.height * K.width, 3)
        assert np.allclose(cloud[:, 2], 300.0)      # all Z = 300 mm
        # the pixel at the principal point (cx, cy) projects to X = Y = 0
        centre = cloud[np.argmin(np.hypot(cloud[:, 0], cloud[:, 1]))]
        assert abs(centre[0]) < 1.0 and abs(centre[1]) < 1.0

    def test_masks_invalid_and_out_of_range(self):
        depth = np.full((10, 10), 0.30)
        depth[0, 0] = np.nan                        # invalid
        depth[0, 1] = 0.0                           # invalid
        depth[1, 1] = 1.50                          # 1500 mm, outside band
        cloud = depth_to_cloud(depth, K, z_range_mm=(100.0, 500.0))
        assert len(cloud) == 100 - 3
        assert cloud[:, 2].max() <= 500.0

    def test_voxel_downsample_reduces_and_stays_local(self):
        rng = np.random.default_rng(7)
        pts = rng.random((5000, 3)) * np.array([20.0, 20.0, 20.0])
        out = voxel_downsample(pts, voxel_mm=2.0)
        assert len(out) < len(pts)
        # every output centroid sits inside the cloud's bounds (no invented points)
        assert (out.min(axis=0) >= pts.min(axis=0) - 1e-9).all()
        assert (out.max(axis=0) <= pts.max(axis=0) + 1e-9).all()
        # ~ (20/2)^3 = 1000 voxels at most
        assert len(out) <= 11 ** 3

    def test_cloud_feeds_icp_end_to_end(self):
        rng = np.random.default_rng(8)
        # an arch template in the dental frame, placed in front of the camera
        template = _arch_template(rng, n=400, center=(0.0, 0.0, 0.0),
                                  size=(40.0, 25.0, 10.0))
        R = rotation([0.1, 1.0, 0.2], math.radians(5))
        t = np.array([3.0, -2.0, 320.0])           # ~32 cm from the camera
        cam_pts = template @ R.T + t
        depth = _render_depth(cam_pts, K)
        cloud = voxel_downsample(depth_to_cloud(depth, K, z_range_mm=(200.0, 450.0)), 1.0)
        res = icp_register(template, cloud,
                           init_T=to_homogeneous(R, t),   # seed = true pose (refinement test)
                           config=ICPConfig(max_corr_dist_mm=3.0))
        assert _angle_deg(res.T[:3, :3], R) < 1.5
        assert np.linalg.norm(res.T[:3, 3] - t) < 1.0


from depth_cloud import clouds_from_depth_dir  # noqa: E402


class TestDepthDirLoader:
    def test_enumerates_frames_in_numeric_order(self, tmp_path):
        depth = np.full((K.height, K.width), 0.30)
        for fr in (0, 2, 1):                         # written out of order on purpose
            np.save(tmp_path / f"depth_{fr:06d}.npy", depth)
        frames = clouds_from_depth_dir(str(tmp_path), "depth_{frame:06d}.npy", K, fps=30.0)
        assert [f["frame"] for f in frames] == [0, 1, 2]    # sorted by frame number
        assert all(len(f["cloud"]) > 0 for f in frames)
        assert frames[1]["t_ms"] == pytest.approx(1 / 30 * 1000)

    def test_loaded_clouds_track_jaw_motion(self, tmp_path):
        rng = np.random.default_rng(9)
        upper = _arch_template(rng, n=400, center=(0.0, 6.0, 0.0), size=(40, 18, 10))
        lower = _arch_template(rng, n=400, center=(0.0, -6.0, 0.0), size=(40, 18, 10))
        T_cam_up = to_homogeneous(rotation([0, 1, 0], math.radians(4)),
                                  np.array([2.0, -1.0, 320.0]))
        T_jaw = to_homogeneous(rotation([1, 0, 0], math.radians(6)),
                               np.array([0.0, -1.5, 0.4]))
        T_cam_lo = T_cam_up @ T_jaw
        for fr in (0, 1):
            scene = np.vstack([upper @ T_cam_up[:3, :3].T + T_cam_up[:3, 3],
                               lower @ T_cam_lo[:3, :3].T + T_cam_lo[:3, 3]])
            np.save(tmp_path / f"depth_{fr:06d}.npy", _render_depth(scene, K))
        frames = clouds_from_depth_dir(str(tmp_path), "depth_{frame:06d}.npy", K,
                                       z_range_mm=(200.0, 450.0), voxel_mm=1.0)
        # markerless capture needs an initial pose seed (production: known start pose)
        frames[0]["seed_upper"], frames[0]["seed_lower"] = T_cam_up, T_cam_lo
        tracked = track_jaw_icp(upper, lower, frames,
                                config=ICPConfig(max_corr_dist_mm=3.0), rmse_gate_mm=1.0)
        assert len(tracked) == 2
        for jf in tracked:
            assert _angle_deg(jf.T_jaw[:3, :3], T_jaw[:3, :3]) < 1.5
            assert np.linalg.norm(jf.T_jaw[:3, 3] - T_jaw[:3, 3]) < 1.0


# ----------------------------- extract_markers_sphere (3D-printed dome markers)

from extract_markers_sphere import (  # noqa: E402
    SphereConfig,
    detect_markers_sphere,
    fit_sphere,
)


def synthetic_dome_mesh(specs, plane_x=12.0, spacing=0.35):
    """Plane z=0 with 3D-printed spherical-cap domes. Each spec = (cx, cy, R, a):
    sphere radius of curvature R, base radius a; cap z(r)=sqrt(R^2-r^2)-sqrt(R^2-a^2).
    Returns mesh + explicit +z normals (same dummy-face trick as the relief tests)."""
    xs = np.arange(-plane_x, plane_x + spacing, spacing)
    ys = np.arange(-6.0, 6.0 + spacing, spacing)
    gx, gy = np.meshgrid(xs, ys)
    pts = np.column_stack([gx.ravel(), gy.ravel(), np.zeros(gx.size)])
    for cx, cy, R, a in specs:
        r = np.hypot(pts[:, 0] - cx, pts[:, 1] - cy)
        on = r <= a
        pts[on, 2] = np.sqrt(R ** 2 - r[on] ** 2) - np.sqrt(R ** 2 - a ** 2)
    mesh = trimesh.Trimesh(vertices=pts, faces=np.array([[0, 1, 2]]), process=False)
    normals = np.tile([0.0, 0.0, 1.0], (len(pts), 1))
    return mesh, normals


class TestSphereFitMarkers:
    def test_fit_sphere_recovers_centre_and_radius(self):
        rng = np.random.default_rng(11)
        true_c, true_r = np.array([2.0, -3.0, 5.0]), 4.0
        dirs = rng.normal(size=(200, 3))
        dirs /= np.linalg.norm(dirs, axis=1, keepdims=True)
        pts = true_c + true_r * dirs
        c, r, resid = fit_sphere(pts)
        assert np.linalg.norm(c - true_c) < 1e-6
        assert r == pytest.approx(true_r, abs=1e-6)
        assert resid < 1e-6

    def test_identifies_domes_by_size_not_position(self):
        # radius classes (2,3,4); place them so SIZE order != x order to prove the
        # id comes from the fitted radius, not left-to-right position
        cfg = SphereConfig(expected_radii_mm=(2.0, 3.0, 4.0), radius_tol_mm=0.4)
        mesh, normals = synthetic_dome_mesh([(-6.0, 0.0, 4.0, 1.6),    # biggest R, leftmost
                                             (0.0, 0.0, 2.0, 1.6),     # smallest R, centre
                                             (6.0, 0.0, 3.0, 1.6)])    # middle R, rightmost
        markers = detect_markers_sphere(mesh, "U", cfg, normals=normals)
        by_label = {m.label: m for m in markers}
        assert set(by_label) == {"U1", "U2", "U3"}
        assert by_label["U1"].radius_mm == pytest.approx(2.0, abs=0.4)  # class 0
        assert by_label["U2"].radius_mm == pytest.approx(3.0, abs=0.4)  # class 1
        assert by_label["U3"].radius_mm == pytest.approx(4.0, abs=0.4)  # class 2
        # sphere centre sits under the cap apex: its x,y match the printed dome
        assert by_label["U1"].center[0] == pytest.approx(0.0, abs=0.5)   # the R=2 dome
        assert by_label["U3"].center[0] == pytest.approx(-6.0, abs=0.5)  # the R=4 dome

    def test_sphere_gate_rejects_wrong_radius_cusp(self):
        # a raised broad dome (R=8) seeds as a candidate but matches no size class
        cfg = SphereConfig(expected_radii_mm=(2.0, 3.0), radius_tol_mm=0.4)
        mesh, normals = synthetic_dome_mesh([(-5.0, 0.0, 2.0, 1.6),   # real marker
                                             (5.0, 0.0, 8.0, 2.6)])   # cusp-like, wrong R
        markers = detect_markers_sphere(mesh, "L", cfg, normals=normals)
        assert [m.label for m in markers] == ["L1"]          # only the R=2 dome kept
        assert markers[0].radius_mm == pytest.approx(2.0, abs=0.4)

    def test_flat_surface_yields_no_domes(self):
        cfg = SphereConfig(expected_radii_mm=(2.0, 3.0))
        mesh, normals = synthetic_dome_mesh([])
        assert detect_markers_sphere(mesh, "U", cfg, normals=normals) == []


# ------------------------------------- validate_capture (iPhone session format)

import json  # noqa: E402

from validate_capture import validate_session  # noqa: E402


def _write_session(root, n=3, depth_shape=(48, 64), rgb_shape=(96, 128),
                   depth_value=0.3, intr=None, t_ms=None):
    """Materialise a minimal capture session directory (defaults are valid)."""
    (root / "rgb").mkdir(parents=True)
    (root / "depth").mkdir(parents=True)
    img = np.full((rgb_shape[0], rgb_shape[1], 3), 128, np.uint8)
    for i in range(n):
        cv2.imwrite(str(root / "rgb" / f"rgb_{i:06d}.jpg"), img)
        d = np.full(depth_shape, depth_value, np.float32)
        d[0, 0] = np.nan                          # one honest hole
        np.save(root / "depth" / f"depth_{i:06d}.npy", d)
    if intr is None:
        intr = {"fx": 60.0, "fy": 60.0, "cx": depth_shape[1] / 2, "cy": depth_shape[0] / 2,
                "width": depth_shape[1], "height": depth_shape[0]}
    (root / "intrinsics.json").write_text(json.dumps(intr))
    if t_ms is None:
        t_ms = [i * 33.3 for i in range(n)]
    (root / "session.json").write_text(json.dumps({"t_ms": t_ms}))
    return root


class TestValidateCapture:
    def test_valid_session_passes(self, tmp_path):
        _write_session(tmp_path / "s1")
        assert validate_session(str(tmp_path / "s1")) == []

    def test_catches_format_violations(self, tmp_path):
        # millimetre depth values + 16:9 rgb next to 4:3 depth + intrinsics at
        # the wrong resolution: each must be flagged
        root = _write_session(tmp_path / "s2", depth_value=300.0, rgb_shape=(72, 128),
                              intr={"fx": 1500.0, "fy": 1500.0, "cx": 960.0, "cy": 720.0,
                                    "width": 1920, "height": 1440})
        problems = "\n".join(validate_session(str(root)))
        assert "METERS" in problems                 # mm mistaken for m
        assert "aspect" in problems                 # 16:9 vs 4:3
        assert "DEPTH RESOLUTION" in problems       # intrinsics not at depth res

    def test_catches_unpaired_frames(self, tmp_path):
        root = _write_session(tmp_path / "s3")
        (root / "depth" / "depth_000002.npy").unlink()   # drop one depth of a pair
        problems = "\n".join(validate_session(str(root)))
        assert "frame numbers differ" in problems
