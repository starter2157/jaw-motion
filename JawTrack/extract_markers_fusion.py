"""S4 marker extraction route C1 — multi-cue ENSEMBLE fusion.

Track B, Pattern 1. Rather than a single signal, fuse the independent detectors
that actually carry information on real scans:

    cue 1 = colour  : extract_dental_markers.detect_markers (3-D dark-ring cluster)
    cue 2 = render2d: extract_markers_render2d (2-D panorama ring detect)

(The geometry/relief route is deliberately excluded — on the real clinic scan it
keys on tooth cusps, not the flush printed markers, so adding it would only inject
noise.) Each detector proposes 3-D centres; we cluster proposals that land within
a marker's width and score each fused marker by how many independent cues agree:

    confidence = n_cues / n_detectors      (1.0 = both agree, 0.5 = one only)

This buys two things a single method can't:
  * precision — require min_cues=2 to keep only markers both methods confirm;
  * graceful recall — min_cues=1 unions the two, catching markers one method
    misses (e.g. a ring the colour clustering split but render2d caught).

It does NOT manufacture signal: a marker absent from both cues (e.g. the lower
posterior teeth whose texture degraded to mosaic noise) stays unrecoverable — by
design, fusion reports confidence, it doesn't hallucinate.

Output matches jaw_tracker.py's input (mm, dental frame):
    {"upper": {"U1": [x,y,z], ...}, "lower": {"L1": [x,y,z], ...}}

Usage:
    python extract_markers_fusion.py \
        --upper data/.../UpperJaw.ply --lower data/.../LowerJaw.ply \
        --out output/dental_markers_fused.json [--min-cues 2]
"""

import argparse
import json
from dataclasses import dataclass

import numpy as np
import trimesh

from extract_dental_markers import (
    ExtractConfig,
    detect_markers,
    markers_to_dict,
    min_pair_distance_mm,
)
from extract_markers_render2d import Render2DConfig, detect_markers_render2d


@dataclass(frozen=True)
class FusionConfig:
    """Tunables for the ensemble. Sub-detectors run with expected_markers=0 so
    fusion, not each detector, decides the final count."""
    merge_dist_mm: float = 2.5      # proposals within this fuse into one marker
    min_cues: int = 1               # keep markers backed by >= this many detectors
    expected_markers: int = 4       # keep the N most-confident per arch (0 = all)


@dataclass(frozen=True)
class FusedMarker:
    """.label/.center match the other methods so markers_to_dict / compare_methods
    work by duck typing; methods/confidence expose the ensemble agreement."""
    label: str
    center: np.ndarray        # (3,) mm, dental frame
    n_cues: int
    methods: tuple[str, ...]
    confidence: float


def _fuse(tagged: list[tuple[str, np.ndarray]], merge_dist_mm: float,
          n_detectors: int) -> list[FusedMarker]:
    """Greedily cluster (method, centre) proposals within merge_dist_mm; each
    cluster becomes one marker tagged with the distinct methods that found it."""
    used = [False] * len(tagged)
    fused: list[FusedMarker] = []
    for i, (_, ci) in enumerate(tagged):
        if used[i]:
            continue
        group = [tagged[i]]
        used[i] = True
        for j in range(i + 1, len(tagged)):
            if not used[j] and np.linalg.norm(tagged[j][1] - ci) <= merge_dist_mm:
                group.append(tagged[j])
                used[j] = True
        methods = tuple(sorted({name for name, _ in group}))
        center = np.mean([c for _, c in group], axis=0)
        fused.append(FusedMarker(label="", center=center, n_cues=len(methods),
                                 methods=methods,
                                 confidence=len(methods) / n_detectors))
    return fused


def detect_markers_fusion(mesh: trimesh.Trimesh, arch_prefix: str,
                          config: FusionConfig) -> list[FusedMarker]:
    """Fuse colour + render2d marker proposals; labels sorted left→right by x."""
    color = detect_markers(mesh, arch_prefix, ExtractConfig(expected_markers=0))
    r2 = detect_markers_render2d(mesh, arch_prefix, Render2DConfig(expected_markers=0))
    tagged = ([("color", np.asarray(m.center, dtype=float)) for m in color]
              + [("render2d", np.asarray(m.center, dtype=float)) for m in r2])

    fused = _fuse(tagged, config.merge_dist_mm, n_detectors=2)
    fused = [f for f in fused if f.n_cues >= config.min_cues]

    fused.sort(key=lambda f: -f.confidence)
    if config.expected_markers > 0:
        fused = fused[:config.expected_markers]
    fused.sort(key=lambda f: f.center[0])
    return [FusedMarker(label=f"{arch_prefix}{i + 1}", center=f.center,
                        n_cues=f.n_cues, methods=f.methods, confidence=f.confidence)
            for i, f in enumerate(fused)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--upper", required=True, help="upper-arch textured PLY")
    ap.add_argument("--lower", required=True, help="lower-arch textured PLY")
    ap.add_argument("--out", default="dental_markers_fused.json")
    ap.add_argument("--min-cues", type=int, default=FusionConfig.min_cues,
                    help="1 = union (recall), 2 = both detectors agree (precision)")
    ap.add_argument("--expected", type=int, default=FusionConfig.expected_markers,
                    help="markers expected per arch (0 = keep all that pass)")
    args = ap.parse_args()

    config = FusionConfig(min_cues=args.min_cues, expected_markers=args.expected)
    out: dict[str, dict] = {}
    for arch, path, prefix in (("upper", args.upper, "U"), ("lower", args.lower, "L")):
        mesh = trimesh.load(path, process=False)
        markers = detect_markers_fusion(mesh, prefix, config)
        out[arch] = markers_to_dict(markers)
        n_both = sum(1 for m in markers if m.n_cues == 2)
        print(f"{arch}: {len(markers)} markers ({n_both} high-confidence, "
              f"min pair = {min_pair_distance_mm(markers):.2f} mm)")
        for m in markers:
            print(f"   {m.label}: center={np.round(m.center, 2).tolist()} "
                  f"conf={m.confidence:.1f} cues={'+'.join(m.methods)}")

    with open(args.out, "w") as fh:
        json.dump(out, fh, indent=2)
    print("saved:", args.out)


if __name__ == "__main__":
    main()
