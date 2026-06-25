"""S5 module: visualize recovered jaw motion (Track B, Gap 3).

Plays jaw_motion.json (per-frame 4x4 transforms from jaw_tracker.py) as an
animation: the upper arch is anchored and the lower arch is driven by the
per-frame jaw transform, the same way MetiSmile / Modjaw show the mandible
moving against a fixed maxilla.

Geometry sources, in order of preference:
  - --upper-ply / --lower-ply : the intraoral scan meshes (richest view).
  - --markers dental_markers.json : marker spheres only (works with no mesh).

Coordinate note: jaw_motion.json T(t) is the lower arch's pose in the
upper-anchored dental frame (identity at the bite). We display motion
*relative to the first tracked frame* so the sequence reads as open/close/
lateral excursions even when the two scans were not bite-registered.

Two run modes:
  interactive : an Open3D window with a play/pause loop (use on your machine).
  --render-frames DIR : headless — dumps one PNG per frame (CI / no display).

Usage:
    python visualize_jaw.py ../output/jaw_motion.json \
        --upper-ply ../data/.../UpperJaw.ply --lower-ply ../data/.../LowerJaw.ply
    python visualize_jaw.py ../output/synthetic/jaw_motion.json \
        --markers ../output/dental_markers_real.json --render-frames ../output/frames
"""

import argparse
import json
import os

import numpy as np

MARKER_SPHERE_MM = 1.2
UPPER_RGB = (0.80, 0.80, 0.85)
LOWER_RGB = (0.90, 0.55, 0.45)


def load_motion(path: str) -> list[dict]:
    """Per-frame {frame, t_ms, T(4x4 np)} from a jaw_motion.json file."""
    with open(path) as fh:
        data = json.load(fh)
    frames = []
    for f in data["frames"]:
        frames.append({"frame": int(f["frame"]), "t_ms": float(f.get("t_ms", 0.0)),
                       "T": np.asarray(f["T"], dtype=float)})
    if not frames:
        raise ValueError(f"no frames in {path}")
    return frames


def relative_transforms(frames: list[dict]) -> list[np.ndarray]:
    """Motion of each frame relative to the first (first frame -> identity)."""
    T0_inv = np.linalg.inv(frames[0]["T"])
    return [f["T"] @ T0_inv for f in frames]


def _require_open3d():
    try:
        import open3d as o3d  # noqa: F401
    except ImportError as exc:  # pragma: no cover - env guard
        raise SystemExit(
            "open3d is required for visualization: "
            "pip install open3d (into the 'dent' env)") from exc
    return o3d


def load_arch_mesh(path: str, rgb: tuple[float, float, float]):
    """Read a scan mesh as an Open3D TriangleMesh with a flat colour + normals."""
    o3d = _require_open3d()
    mesh = o3d.io.read_triangle_mesh(path)
    if mesh.is_empty():
        raise SystemExit(f"empty / unreadable mesh: {path}")
    mesh.compute_vertex_normals()
    mesh.paint_uniform_color(list(rgb))
    return mesh


def marker_spheres(markers_path: str, arch: str, rgb: tuple[float, float, float]):
    """Combine one arch's markers into a single sphere mesh (fallback view)."""
    o3d = _require_open3d()
    with open(markers_path) as fh:
        data = json.load(fh)
    combined = o3d.geometry.TriangleMesh()
    for xyz in data.get(arch, {}).values():
        s = o3d.geometry.TriangleMesh.create_sphere(radius=MARKER_SPHERE_MM)
        s.translate(np.asarray(xyz, dtype=float))
        combined += s
    combined.compute_vertex_normals()
    combined.paint_uniform_color(list(rgb))
    return combined


def build_geometry(args):
    """Return (upper, lower) Open3D geometries from meshes or marker spheres."""
    if args.upper_ply and args.lower_ply:
        return (load_arch_mesh(args.upper_ply, UPPER_RGB),
                load_arch_mesh(args.lower_ply, LOWER_RGB))
    if args.markers:
        return (marker_spheres(args.markers, "upper", UPPER_RGB),
                marker_spheres(args.markers, "lower", LOWER_RGB))
    raise SystemExit("need --upper-ply/--lower-ply or --markers for geometry")


def animate_interactive(upper, lower, rel: list[np.ndarray], fps: float) -> None:
    """Open3D window looping the motion; upper fixed, lower driven by rel[t]."""
    o3d = _require_open3d()
    vis = o3d.visualization.Visualizer()
    vis.create_window("JawMotion — Track B", width=1280, height=800)
    vis.add_geometry(upper)
    vis.add_geometry(lower)
    base = np.asarray(lower.vertices)  # rest-pose lower vertices

    state = {"i": 0}

    def step(_vis):
        T = rel[state["i"] % len(rel)]
        lower.vertices = o3d.utility.Vector3dVector(base @ T[:3, :3].T + T[:3, 3])
        lower.compute_vertex_normals()
        _vis.update_geometry(lower)
        state["i"] += 1
        return False

    vis.register_animation_callback(step)
    vis.run()
    vis.destroy_window()


def render_frames(upper, lower, rel: list[np.ndarray], out_dir: str,
                  width: int = 960, height: int = 720) -> int:
    """Headless: write one PNG per frame to out_dir. Returns frames written."""
    o3d = _require_open3d()
    os.makedirs(out_dir, exist_ok=True)
    vis = o3d.visualization.Visualizer()
    vis.create_window(visible=False, width=width, height=height)
    vis.add_geometry(upper)
    vis.add_geometry(lower)
    base = np.asarray(lower.vertices)

    written = 0
    for i, T in enumerate(rel):
        lower.vertices = o3d.utility.Vector3dVector(base @ T[:3, :3].T + T[:3, 3])
        lower.compute_vertex_normals()
        vis.update_geometry(lower)
        vis.poll_events()
        vis.update_renderer()
        vis.capture_screen_image(os.path.join(out_dir, f"jaw_{i:04d}.png"), do_render=True)
        written += 1
    vis.destroy_window()
    return written


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("motion", help="jaw_motion.json from jaw_tracker.py")
    ap.add_argument("--upper-ply", help="upper-arch scan mesh")
    ap.add_argument("--lower-ply", help="lower-arch scan mesh")
    ap.add_argument("--markers", help="dental_markers.json (fallback sphere view)")
    ap.add_argument("--render-frames", metavar="DIR",
                    help="headless: write a PNG per frame instead of opening a window")
    ap.add_argument("--fps", type=float, default=30.0)
    args = ap.parse_args()

    frames = load_motion(args.motion)
    rel = relative_transforms(frames)
    upper, lower = build_geometry(args)

    if args.render_frames:
        n = render_frames(upper, lower, rel, args.render_frames)
        print(f"rendered {n} frames -> {args.render_frames}")
    else:
        print(f"playing {len(rel)} frames (close the window to exit)")
        animate_interactive(upper, lower, rel, args.fps)


if __name__ == "__main__":
    main()
