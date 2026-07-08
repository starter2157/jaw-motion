import Foundation
import AVFoundation
import Combine
import CoreImage
import UIKit

/// TrueDepth recorder that writes sessions in the exact layout JawTrack expects:
///
///   session_YYYYMMDD_HHmmss/
///     rgb/rgb_000000.jpg      synchronized colour frames (4:3, same FOV as depth)
///     depth/depth_000000.npy  float32 METERS, NaN = invalid, depth resolution
///     intrinsics.json         fx fy cx cy width height — AT THE DEPTH RESOLUTION
///     session.json            per-frame t_ms + device/format notes
///
/// Format contract (see JawTrack/marker_localizer.py):
///  - depth file pattern "depth_{frame:06d}.npy"; rgb readable by iter_frames (sorted jpg).
///  - RGB and depth MUST share aspect ratio/FOV: marker_localizer rescales (u, v)
///    by a plain width/height ratio, so a 16:9 video next to 4:3 depth would skew v.
///    We therefore pick the largest 4:3 video format that supports Float32 depth.
final class CaptureController: NSObject, ObservableObject {

    let session = AVCaptureSession()

    @Published var isRecording = false
    @Published var frameCount = 0
    @Published var skippedFrames = 0
    @Published var megabytesWritten = 0.0
    @Published var status = "starting…"
    @Published var lastSessionName: String?
    @Published var rgbSize = CGSize.zero
    @Published var depthSize = CGSize.zero

    private let videoOutput = AVCaptureVideoDataOutput()
    private let depthOutput = AVCaptureDepthDataOutput()
    private var synchronizer: AVCaptureDataOutputSynchronizer?
    private var device: AVCaptureDevice?

    private let sessionQueue = DispatchQueue(label: "jt.capture.session")
    private let dataQueue = DispatchQueue(label: "jt.capture.data")
    private let ioQueue = DispatchQueue(label: "jt.capture.io")
    private let ciContext = CIContext()

    private var sessionDir: URL?
    private var rgbDir: URL?
    private var depthDir: URL?
    private var startTime: CMTime?
    private var timestampsMs: [Double] = []
    private var wroteIntrinsics = false
    private var pendingWrites = 0
    private let maxPendingWrites = 6   // backpressure: skip frames instead of ballooning memory

    // MARK: - Setup

    func start() {
        AVCaptureDevice.requestAccess(for: .video) { [weak self] granted in
            guard granted else {
                DispatchQueue.main.async { self?.status = "camera permission denied" }
                return
            }
            self?.sessionQueue.async { self?.configureAndRun() }
        }
    }

    private func configureAndRun() {
        guard let device = AVCaptureDevice.default(.builtInTrueDepthCamera,
                                                   for: .video, position: .front) else {
            DispatchQueue.main.async { self.status = "no TrueDepth camera on this device" }
            return
        }
        self.device = device
        session.beginConfiguration()
        session.sessionPreset = .inputPriority   // we set activeFormat ourselves

        do {
            let input = try AVCaptureDeviceInput(device: device)
            guard session.canAddInput(input) else { throw NSError(domain: "jt", code: 1) }
            session.addInput(input)

            // 4:3 video format with Float32 depth, CLOSEST to 1920x1440 (see header
            // comment). Field test 2026-07-02: "largest" picked the 12MP photo format
            // (4032x3024) -> ~690MB for a 5s clip; 1920x1440 is plenty for the
            // extraoral ArUco markers and ~4x lighter.
            let targetWidth = 1920
            try device.lockForConfiguration()
            let candidates = device.formats.filter { f in
                let d = CMVideoFormatDescriptionGetDimensions(f.formatDescription)
                let is43 = abs(Double(d.width) / Double(d.height) - 4.0 / 3.0) < 0.01
                let hasF32Depth = f.supportedDepthDataFormats.contains {
                    CMFormatDescriptionGetMediaSubType($0.formatDescription) == kCVPixelFormatType_DepthFloat32
                }
                return is43 && hasF32Depth
            }
            guard let format = candidates.min(by: {
                let a = CMVideoFormatDescriptionGetDimensions($0.formatDescription)
                let b = CMVideoFormatDescriptionGetDimensions($1.formatDescription)
                return abs(Int(a.width) - targetWidth) < abs(Int(b.width) - targetWidth)
            }) else {
                device.unlockForConfiguration()
                DispatchQueue.main.async { self.status = "no 4:3 format with Float32 depth" }
                return
            }
            device.activeFormat = format
            let depthFormat = format.supportedDepthDataFormats
                .filter { CMFormatDescriptionGetMediaSubType($0.formatDescription) == kCVPixelFormatType_DepthFloat32 }
                .max { a, b in
                    let da = CMVideoFormatDescriptionGetDimensions(a.formatDescription)
                    let db = CMVideoFormatDescriptionGetDimensions(b.formatDescription)
                    return da.width * da.height < db.width * db.height
                }!
            device.activeDepthDataFormat = depthFormat
            device.unlockForConfiguration()

            let vd = CMVideoFormatDescriptionGetDimensions(format.formatDescription)
            let dd = CMVideoFormatDescriptionGetDimensions(depthFormat.formatDescription)
            DispatchQueue.main.async {
                self.rgbSize = CGSize(width: Int(vd.width), height: Int(vd.height))
                self.depthSize = CGSize(width: Int(dd.width), height: Int(dd.height))
            }

            videoOutput.videoSettings = [kCVPixelBufferPixelFormatTypeKey as String:
                                            kCVPixelFormatType_32BGRA]
            videoOutput.alwaysDiscardsLateVideoFrames = true
            guard session.canAddOutput(videoOutput) else { throw NSError(domain: "jt", code: 2) }
            session.addOutput(videoOutput)

            depthOutput.isFilteringEnabled = false   // raw depth; NaN marks invalid (honest holes)
            guard session.canAddOutput(depthOutput) else { throw NSError(domain: "jt", code: 3) }
            session.addOutput(depthOutput)

            let sync = AVCaptureDataOutputSynchronizer(dataOutputs: [videoOutput, depthOutput])
            sync.setDelegate(self, queue: dataQueue)
            synchronizer = sync

            session.commitConfiguration()
            session.startRunning()
            DispatchQueue.main.async {
                self.status = "ready — RGB \(Int(vd.width))x\(Int(vd.height)), depth \(Int(dd.width))x\(Int(dd.height))"
            }
        } catch {
            session.commitConfiguration()
            DispatchQueue.main.async { self.status = "setup failed: \(error.localizedDescription)" }
        }
    }

    // MARK: - Recording

    func startRecording() {
        guard !isRecording else { return }
        let stamp = Self.timestampFormatter.string(from: Date())
        let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        let dir = docs.appendingPathComponent("session_\(stamp)")
        let rgb = dir.appendingPathComponent("rgb")
        let depth = dir.appendingPathComponent("depth")
        do {
            try FileManager.default.createDirectory(at: rgb, withIntermediateDirectories: true)
            try FileManager.default.createDirectory(at: depth, withIntermediateDirectories: true)
        } catch {
            status = "cannot create session dir: \(error.localizedDescription)"
            return
        }
        lockFocusAndExposure()   // clinic protocol: lock exposure/focus during the clip

        dataQueue.async { [self] in
            sessionDir = dir; rgbDir = rgb; depthDir = depth
            startTime = nil; timestampsMs = []; wroteIntrinsics = false; pendingWrites = 0
            DispatchQueue.main.async {
                self.frameCount = 0; self.skippedFrames = 0; self.megabytesWritten = 0
                self.isRecording = true
                self.status = "recording…"
            }
        }
    }

    func stopRecording() {
        guard isRecording else { return }
        dataQueue.async { [self] in
            let dir = sessionDir
            let stamps = timestampsMs
            sessionDir = nil; rgbDir = nil; depthDir = nil
            DispatchQueue.main.async { self.isRecording = false }
            ioQueue.async { [self] in
                if let dir { writeSessionJson(to: dir, timestampsMs: stamps) }
                DispatchQueue.main.async {
                    self.lastSessionName = dir?.lastPathComponent
                    self.status = "saved \(dir?.lastPathComponent ?? "?") (\(stamps.count) frames)"
                }
            }
        }
        unlockFocusAndExposure()
    }

    private func lockFocusAndExposure() {
        guard let device, (try? device.lockForConfiguration()) != nil else { return }
        if device.isFocusModeSupported(.locked) { device.focusMode = .locked }
        if device.isExposureModeSupported(.locked) { device.exposureMode = .locked }
        device.unlockForConfiguration()
    }

    private func unlockFocusAndExposure() {
        guard let device, (try? device.lockForConfiguration()) != nil else { return }
        if device.isFocusModeSupported(.continuousAutoFocus) { device.focusMode = .continuousAutoFocus }
        if device.isExposureModeSupported(.continuousAutoExposure) { device.exposureMode = .continuousAutoExposure }
        device.unlockForConfiguration()
    }

    // MARK: - Per-frame writing

    private func handle(video sample: CMSampleBuffer, depth depthData: AVDepthData) {
        guard isRecording, let rgbDir, let depthDir else { return }
        if pendingWrites >= maxPendingWrites {   // IO can't keep up: drop the PAIR
            DispatchQueue.main.async { self.skippedFrames += 1 }
            return
        }

        let pts = CMSampleBufferGetPresentationTimeStamp(sample)
        if startTime == nil { startTime = pts }
        let tMs = (pts - startTime!).seconds * 1000.0

        // depth: convert (disparity or float16) -> Float32 meters
        let depth32 = depthData.depthDataType == kCVPixelFormatType_DepthFloat32
            ? depthData : depthData.converting(toDepthDataType: kCVPixelFormatType_DepthFloat32)

        if !wroteIntrinsics, let dir = sessionDir,
           let calib = depth32.cameraCalibrationData {
            writeIntrinsics(calib, depthMap: depth32.depthDataMap, to: dir)
            wroteIntrinsics = true
        }

        guard let pixelBuffer = CMSampleBufferGetImageBuffer(sample) else { return }
        let index = timestampsMs.count
        timestampsMs.append(tMs)

        let ci = CIImage(cvPixelBuffer: pixelBuffer)
        pendingWrites += 1
        ioQueue.async { [self] in
            var bytes = 0
            let depthURL = depthDir.appendingPathComponent(String(format: "depth_%06d.npy", index))
            if let n = try? NpyWriter.write(pixelBuffer: depth32.depthDataMap, to: depthURL) { bytes += n }

            let rgbURL = rgbDir.appendingPathComponent(String(format: "rgb_%06d.jpg", index))
            let space = CGColorSpace(name: CGColorSpace.sRGB)!
            if let jpeg = ciContext.jpegRepresentation(of: ci, colorSpace: space,
                                                       options: [kCGImageDestinationLossyCompressionQuality
                                                                 as CIImageRepresentationOption: 0.85]) {
                try? jpeg.write(to: rgbURL)
                bytes += jpeg.count
            }
            dataQueue.async { self.pendingWrites -= 1 }
            DispatchQueue.main.async {
                self.frameCount = index + 1
                self.megabytesWritten += Double(bytes) / 1_048_576.0
            }
        }
    }

    private func writeIntrinsics(_ calib: AVCameraCalibrationData, depthMap: CVPixelBuffer, to dir: URL) {
        // intrinsicMatrix is defined at intrinsicMatrixReferenceDimensions;
        // the pipeline wants it AT THE DEPTH RESOLUTION -> scale by depth/reference.
        let m = calib.intrinsicMatrix
        let ref = calib.intrinsicMatrixReferenceDimensions
        let dw = CVPixelBufferGetWidth(depthMap)
        let dh = CVPixelBufferGetHeight(depthMap)
        let sx = Double(dw) / Double(ref.width)
        let sy = Double(dh) / Double(ref.height)
        let payload: [String: Any] = [
            "fx": Double(m.columns.0.x) * sx,
            "fy": Double(m.columns.1.y) * sy,
            "cx": Double(m.columns.2.x) * sx,
            "cy": Double(m.columns.2.y) * sy,
            "width": dw,
            "height": dh,
        ]
        if let data = try? JSONSerialization.data(withJSONObject: payload,
                                                  options: [.prettyPrinted, .sortedKeys]) {
            try? data.write(to: dir.appendingPathComponent("intrinsics.json"))
        }
    }

    private func writeSessionJson(to dir: URL, timestampsMs: [Double]) {
        let payload: [String: Any] = [
            "t_ms": timestampsMs,
            "n_frames": timestampsMs.count,
            "rgb_size": [Int(rgbSize.width), Int(rgbSize.height)],
            "depth_size": [Int(depthSize.width), Int(depthSize.height)],
            "depth_units": "meters",
            "depth_invalid": "NaN or 0",
            "orientation": "sensor-native (landscape); rgb and depth share orientation",
            "device": UIDevice.current.model + " " + UIDevice.current.systemVersion,
            "depth_filtering": false,
        ]
        if let data = try? JSONSerialization.data(withJSONObject: payload,
                                                  options: [.prettyPrinted, .sortedKeys]) {
            try? data.write(to: dir.appendingPathComponent("session.json"))
        }
    }

    private static let timestampFormatter: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "yyyyMMdd_HHmmss"
        return f
    }()
}

extension CaptureController: AVCaptureDataOutputSynchronizerDelegate {
    func dataOutputSynchronizer(_ synchronizer: AVCaptureDataOutputSynchronizer,
                                didOutput collection: AVCaptureSynchronizedDataCollection) {
        guard
            let videoData = collection.synchronizedData(for: videoOutput)
                as? AVCaptureSynchronizedSampleBufferData, !videoData.sampleBufferWasDropped,
            let depthData = collection.synchronizedData(for: depthOutput)
                as? AVCaptureSynchronizedDepthData, !depthData.depthDataWasDropped
        else { return }
        handle(video: videoData.sampleBuffer, depth: depthData.depthData)
    }
}
