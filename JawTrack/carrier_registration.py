"""Track B, Pattern 2 — P2-2: carrier -> dental (anatomy) registration.

carrier_pose.track_jaw_pnp tracks the carriers and returns jaw motion in the
*upper carrier* frame. For a clinically useful result (and for the Exocad / Team-1
export) the motion must be in the *dental* frame — the mandible's pose relative to
the maxilla, in tooth coordinates.

The bridge is a one-time rigid registration per arch. Scan each carrier WHILE it
is seated on the teeth: that scan carries the carrier's markers AND the teeth in
one (dental) frame, so we know each marker in two frames — carrier and dental —
and a rigid fit gives T_dental<-carrier (registration.register_points).

With both static registrations, the per-frame carrier camera poses (already in
JawFrame.upper.T / .lower.T) are re-expressed against the dental frames:

    T_cam<-upper_dental(t) = T_cam<-upper_carrier(t) @ inv(T_updental<-upcarrier)
    T_cam<-lower_dental(t) = T_cam<-lower_carrier(t) @ inv(T_lodental<-locarrier)
    T_jaw_dental(t)        = inv(T_cam<-upper_dental) @ T_cam<-lower_dental

If a carrier is instead defined directly in the dental frame (markers measured
from the on-teeth scan), its registration is identity and this is a no-op.
"""

import numpy as np

import registration
from jaw_tracker import JawFrame, invert


def register_carrier_to_dental(carrier_pts: dict[str, np.ndarray],
                               dental_pts: dict[str, np.ndarray]
                               ) -> tuple[np.ndarray, float, int]:
    """Rigid T mapping carrier-frame marker positions -> dental-frame positions
    (+ fit RMSE, n). Both dicts keyed by the same marker ids; needs >= 3 shared."""
    return registration.register_points(carrier_pts, dental_pts)


def register_carriers(carrier: dict[str, dict[str, np.ndarray]],
                      dental_on_teeth: dict[str, dict[str, np.ndarray]]
                      ) -> dict[str, np.ndarray]:
    """Per-arch T_dental<-carrier from the carrier geometry and an on-teeth scan."""
    return {arch: register_carrier_to_dental(carrier[arch], dental_on_teeth[arch])[0]
            for arch in ("upper", "lower")}


def jaw_motion_to_dental(jaw_frames: list[JawFrame],
                         upper_carrier_to_dental: np.ndarray,
                         lower_carrier_to_dental: np.ndarray) -> list[JawFrame]:
    """Re-express tracked jaw motion in the dental frame using the two static
    carrier->dental registrations. Returns new JawFrames with T_jaw in dental
    coordinates (per-arch carrier poses kept for diagnostics)."""
    inv_upper = invert(upper_carrier_to_dental)
    inv_lower = invert(lower_carrier_to_dental)
    out: list[JawFrame] = []
    for jf in jaw_frames:
        T_cam_upper_dental = jf.upper.T @ inv_upper
        T_cam_lower_dental = jf.lower.T @ inv_lower
        out.append(JawFrame(frame=jf.frame, t_ms=jf.t_ms,
                            T_jaw=invert(T_cam_upper_dental) @ T_cam_lower_dental,
                            upper=jf.upper, lower=jf.lower))
    return out
