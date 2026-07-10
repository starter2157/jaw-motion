# JawTrackCapture — iPhone app recording RGB + TrueDepth in the pipeline's exact format

> Updated 2026-07-02 | CP-2026-A4 | closes the app-prep work before going to the clinic (item 1 of this week's plan)
> Answers: *"before the clinic, be sure the app can actually record depth+RGB+intrinsics+timestamp together"*

## What the app records (exactly what the code expects)

```
session_YYYYMMDD_HHmmss/
├── rgb/rgb_000000.jpg …      colour frames (4:3, same FOV as depth) — readable by marker_detector.iter_frames
├── depth/depth_000000.npy …  float32 in meters, NaN = no value — matches pattern depth_{frame:06d}.npy
├── intrinsics.json           fx fy cx cy width height "at depth resolution" — CameraIntrinsics.from_json
└── session.json              t_ms per frame + device/format info
```

Key decisions baked into the app:
- **RGB is always 4:3** (pick the largest 4:3 format that has depth, usually 1920×1440) — because `marker_localizer`
  rescales (u,v) proportionally, so a 16:9 video paired with 4:3 depth would immediately distort the v axis
- **depth is not filtered** (`isFilteringEnabled=false`) — unmeasurable holes stay NaN as they really are, not inpainted
- **auto-lock focus + exposure on record start** (per the clinic protocol) and unlock on stop
- rgb/depth frames are always written as a "pair" with the same number (if one can't be written in time, both are skipped → counted in skipped)

## How to install (once, ~30 min)

1. **Install Xcode** from the App Store (this machine only has Command Line Tools) and let it install components on first launch
2. **Create the project**: Xcode → *Create New Project…* → **iOS App** →
   - Product Name: `JawTrackCapture` | Interface: **SwiftUI** | Language: **Swift**
   - save it anywhere (can be outside the repo; the source files are already in this folder)
3. **Add the files**: delete the `ContentView.swift` + `<ProjectName>App.swift` that Xcode created, then drag the files from this folder into the project:
   `JawTrackCaptureApp.swift`, `ContentView.swift`, `CaptureController.swift`, `NpyWriter.swift`
   (check "Copy items if needed")
4. **Configure the target** (click the project → target → Info):
   - add key `Privacy - Camera Usage Description` = `Record TrueDepth video for JawTrack`
   - add key `Application supports iTunes file sharing` (`UIFileSharingEnabled`) = YES
   - add key `Supports opening documents in place` (`LSSupportsOpeningDocumentsInPlace`) = YES
   - General → Minimum Deployments = **iOS 16.0**
5. **Signing**: Signing & Capabilities → Team = your personal Apple ID (free, valid 7 days per build)
6. **Run on a real device** (an iPhone with Face ID/TrueDepth — **the simulator won't work**, no camera):
   plug in → select the device as the destination → ▶︎ Run → on the device go to
   Settings > General > VPN & Device Management → trust the developer

## Usage + pulling files

1. Open the app → see the preview + format status (e.g. `RGB 1920x1440, depth 640x480`)
2. Tap **REC** → perform the protocol (hold 2-3 s → open-close / protrude / lateral ×3) → **STOP**
3. Pull the session out:
   - **Finder** (Mac): plug in → select the iPhone → Files tab → JawTrackCapture → drag the session out
   - or the **Files** app on the device: On My iPhone → JawTrackCapture → share/AirDrop
4. **Validate it's usable immediately** (important — run it every time before the clinic):
   ```bash
   cd JawTrack
   /opt/miniconda3/envs/dent/bin/python validate_capture.py /path/to/session_YYYYMMDD_HHmmss
   ```
   All checks pass = the format is ready for the pipeline (`run_pipeline.py --frames-dir session/rgb --depth-dir session/depth --intrinsics session/intrinsics.json`)

## ✅ Real status (2026-07-02): Xcode project set up + builds successfully
- the project is at **`../../JawTrackCapture/`** (outside the repo, next to CG-Soup) — the Swift files are copied in and match the source
- Claude verified the build via the CLI: **BUILD SUCCEEDED, 0 warnings from our code** (fixed `import Combine` + explicit self in one pass)
- all 3 plist keys added (camera / file sharing / open-in-place) — confirmed they actually reach the app bundle
  (UIFileSharingEnabled requires an `Info.plist` file beside the .xcodeproj because there's no INFOPLIST_KEY mapping)
- **remaining on the user's side:** open Xcode → plug in the iPhone → ▶︎ Run → trust the developer on the device → capture a test clip → run the validator
- ⚠️ the deployment target is currently **iOS 26.5** (the default of Xcode 26) — if the iPhone isn't updated that far, lower it in
  General → Minimum Deployments (the code only uses iOS 16 APIs, safe to lower)

## Limitations / things to know
- write rate ~40-50 MB/s (depth npy uncompressed ~1.2MB/frame) — a 30 s clip ≈ 1.2-1.5GB, leave room on the device
- if the device can't keep up, the app **skips both frames** (the skipped count rises) — real timestamps are in session.json
- the buffer is in the sensor's native orientation (landscape) — RGB and depth always face the same way, the pipeline is orientation-agnostic
- not yet tested on a real device (written from the AVFoundation spec) — if the first build has errors, copy them to Claude
