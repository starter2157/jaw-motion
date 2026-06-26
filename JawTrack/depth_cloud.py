"""Track B, Pattern 3 — P3-2: TrueDepth depth map -> camera-frame point cloud.

P3-1 (markerless_icp) registers each arch mesh onto a per-frame point cloud.
This module produces that cloud from a depth map, reusing the SAME pinhole model
as marker_localizer.back_project but vectorised over every pixel instead of a
handful of marker pixels:

    Z = depth * 1000           (m -> mm)
    X = (u - cx) * Z / fx
    Y = (v - cy) * Z / fy

On top of the projection it does the two things ICP needs to be fast and not get
distracted by the rest of the scene:
  - MASK   invalid depth (NaN / <= 0) and, optionally, depths outside a working
    range (z_range_mm) so far-away background / the opposite arch's surroundings
    are dropped before ICP ever sees them.
  - DOWNSAMPLE to a voxel grid so a 640x480 frame (~300k points) collapses to a
    few thousand evenly-spaced points — ICP cost is dominated by the source size,
    but a uniform target also stabilises nearest-neighbour matching.

Depth-map I/O conventions (real-data, validated later — C-P3a) follow
marker_localizer: one float32 .npy per frame, METERS, NaN/0 = invalid, intrinsics
at the depth resolution. The math here is exercised synthetically now.
"""

import glob
import os
import re

import numpy as np

from marker_localizer import M_TO_MM, CameraIntrinsics


def depth_to_cloud(depth_m: np.ndarray, K: CameraIntrinsics,
                   z_range_mm: tuple[float, float] | None = None,
                   stride: int = 1) -> np.ndarray:
    """Back-project a depth map (meters) to an (N, 3) camera-frame cloud in mm.

    depth_m: (H, W) float array; NaN or <= 0 marks invalid pixels (dropped).
    z_range_mm: optional (zmin, zmax) inclusive band on Z (mm) to keep — use it to
        cut background; None keeps every valid pixel.
    stride: take every `stride`-th pixel in each axis (cheap pre-downsample).
    """
    depth_m = np.asarray(depth_m, dtype=float)
    if depth_m.ndim != 2:
        raise ValueError(f"depth map must be 2-D (H, W), got shape {depth_m.shape}")
    if stride > 1:
        depth_m = depth_m[::stride, ::stride]

    h, w = depth_m.shape
    # pixel centres; account for stride so intrinsics still line up
    us = (np.arange(w) * stride).astype(float)
    vs = (np.arange(h) * stride).astype(float)
    uu, vv = np.meshgrid(us, vs)

    z = depth_m * M_TO_MM
    valid = np.isfinite(z) & (z > 0)
    if z_range_mm is not None:
        zmin, zmax = z_range_mm
        valid &= (z >= zmin) & (z <= zmax)

    z = z[valid]
    uu = uu[valid]
    vv = vv[valid]
    x = (uu - K.cx) * z / K.fx
    y = (vv - K.cy) * z / K.fy
    return np.stack([x, y, z], axis=1)


def voxel_downsample(points: np.ndarray, voxel_mm: float) -> np.ndarray:
    """Average points within each voxel of an axis-aligned grid -> (M, 3).

    Keeps one representative (the centroid) per occupied voxel, so density is
    roughly uniform regardless of how the sensor sampled the surface. Pure NumPy
    (no Open3D) to stay headless and dependency-light.
    """
    points = np.asarray(points, dtype=float).reshape(-1, 3)
    if voxel_mm <= 0:
        raise ValueError(f"voxel_mm must be > 0, got {voxel_mm}")
    if len(points) == 0:
        return points

    keys = np.floor(points / voxel_mm).astype(np.int64)
    # unique voxel -> inverse index, then mean the points falling in each
    _, inverse, counts = np.unique(keys, axis=0, return_inverse=True, return_counts=True)
    inverse = inverse.ravel()  # older NumPy returns a column vector here
    sums = np.zeros((counts.shape[0], 3), dtype=float)
    np.add.at(sums, inverse, points)
    return sums / counts[:, None]


def _pattern_to_regex(pattern: str) -> re.Pattern:
    """Turn a depth filename pattern like 'depth_{frame:06d}.npy' into a regex
    that captures the frame number, so a directory can be enumerated."""
    # escape literals, then replace the {frame...} field with a digit group
    field = re.search(r"\{frame[^}]*\}", pattern)
    if not field:
        raise ValueError(f"pattern must contain a {{frame}} field, got {pattern!r}")
    head = re.escape(pattern[:field.start()])
    tail = re.escape(pattern[field.end():])
    return re.compile(f"^{head}(\\d+){tail}$")


def clouds_from_depth_dir(depth_dir: str, pattern: str, K: CameraIntrinsics,
                          z_range_mm: tuple[float, float] | None = None,
                          voxel_mm: float | None = None, stride: int = 1,
                          fps: float = 30.0) -> list[dict]:
    """Markerless frame loader: every depth .npy in a directory -> a point cloud.

    Unlike marker_localizer.localize_all (which needs a detections frame list),
    Pattern 3 has no detections — it just consumes each depth map. Files are
    matched against `pattern`, ordered by the frame number embedded in the name;
    t_ms is derived from `fps`. Returns the frame dicts that track_jaw_icp expects:
        [{"frame": int, "t_ms": float, "cloud": (M, 3)}, ...]
    """
    rx = _pattern_to_regex(pattern)
    found: list[tuple[int, str]] = []
    for path in glob.glob(os.path.join(depth_dir, "*")):
        m = rx.match(os.path.basename(path))
        if m:
            found.append((int(m.group(1)), path))
    found.sort()

    frames: list[dict] = []
    for frame, path in found:
        cloud = depth_to_cloud(np.load(path), K, z_range_mm=z_range_mm, stride=stride)
        if voxel_mm is not None and len(cloud):
            cloud = voxel_downsample(cloud, voxel_mm)
        frames.append({"frame": frame, "t_ms": frame / fps * 1000.0, "cloud": cloud})
    return frames
