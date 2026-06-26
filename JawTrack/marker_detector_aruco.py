"""Track B, Pattern 2 (markers on a carrier, NOT glued to teeth) — video-side
detection with ArUco coded markers.

Pattern 1 stuck plain dots on enamel; on the real scan that gave us texture that
degraded to mosaic noise, colourless rings that couldn't say which arch they were
on, and mirror-symmetry ambiguity. Pattern 2 sidesteps all of it: the markers sit
on a rigid clutch/splint *carrier* and are ArUco coded, so each marker:

  * carries a unique ID  -> arch is a lookup, not a geometric guess;
  * is detected robustly  -> a controlled printed pattern, not enamel;
  * needs no temporal tracker and no relabelling -> the ID *is* the stable label.

This module only does 2-D detection. The recovered points feed the same 3-D
pipeline as Pattern 1 (marker_localizer -> jaw_tracker -> registration ->
visualize). The carrier's marker geometry lives in a carrier_markers.json with
the SAME schema as dental_markers.json, keyed by marker id:

    {"upper": {"0": [x,y,z], ...}, "lower": {"10": [x,y,z], ...}}

so jaw_tracker consumes it unchanged (ids already match, so no relabel step).

Usage (library):
    dets = detect_aruco(bgr_frame, ArucoConfig(upper_ids=(0,1,2,3),
                                               lower_ids=(10,11,12,13)))
"""

from dataclasses import dataclass, field

import cv2
import numpy as np


@dataclass(frozen=True)
class ArucoConfig:
    """Which ArUco dictionary and which marker ids belong to each carrier."""
    dictionary: int = cv2.aruco.DICT_4X4_50
    upper_ids: tuple[int, ...] = (0, 1, 2, 3)
    lower_ids: tuple[int, ...] = (10, 11, 12, 13)

    def arch_of(self, marker_id: int) -> str | None:
        """'upper' / 'lower' for a known id, else None (ignore stray detections)."""
        if marker_id in self.upper_ids:
            return "upper"
        if marker_id in self.lower_ids:
            return "lower"
        return None


@dataclass(frozen=True)
class ArucoDetection:
    """One detected coded marker. id is the stable label used downstream."""
    id: int
    arch: str
    u: float                 # marker centre (sub-pixel), RGB pixels
    v: float
    corners: np.ndarray = field(repr=False)  # (4, 2) image corners, for PnP later


def _make_detector(config: ArucoConfig) -> "cv2.aruco.ArucoDetector":
    dictionary = cv2.aruco.getPredefinedDictionary(config.dictionary)
    params = cv2.aruco.DetectorParameters()
    params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    return cv2.aruco.ArucoDetector(dictionary, params)


def detect_aruco(bgr: np.ndarray, config: ArucoConfig) -> list[ArucoDetection]:
    """Detect known coded markers in one BGR frame.

    Returns detections only for ids listed in the carrier config (upper/lower),
    each tagged with its arch and sub-pixel centre. Stray/unknown ids are dropped.
    """
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr.ndim == 3 else bgr
    corners, ids, _ = _make_detector(config).detectMarkers(gray)
    if ids is None:
        return []

    detections: list[ArucoDetection] = []
    for marker_corners, marker_id in zip(corners, ids.flatten()):
        arch = config.arch_of(int(marker_id))
        if arch is None:
            continue
        pts = marker_corners.reshape(4, 2)
        cx, cy = pts.mean(axis=0)
        detections.append(ArucoDetection(id=int(marker_id), arch=arch,
                                         u=float(cx), v=float(cy), corners=pts))
    return detections


def detections_to_markers(detections: list[ArucoDetection]) -> list[dict]:
    """Pipeline-friendly dicts (same shape marker_localizer expects). The id is
    the marker label, so no tracker/relabel is needed downstream."""
    return [{"id": str(d.id), "arch": d.arch, "u": d.u, "v": d.v} for d in detections]
