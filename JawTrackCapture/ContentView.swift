import SwiftUI
import AVFoundation

struct ContentView: View {
    @StateObject private var capture = CaptureController()

    var body: some View {
        VStack(spacing: 12) {
            CameraPreview(session: capture.session)
                .aspectRatio(3 / 4, contentMode: .fit)
                .clipShape(RoundedRectangle(cornerRadius: 12))
                .overlay(alignment: .topLeading) {
                    Text(capture.status)
                        .font(.caption.monospaced())
                        .padding(6)
                        .background(.black.opacity(0.55))
                        .foregroundStyle(.white)
                        .clipShape(RoundedRectangle(cornerRadius: 6))
                        .padding(8)
                }

            HStack(spacing: 24) {
                stat("frames", "\(capture.frameCount)")
                stat("skipped", "\(capture.skippedFrames)")
                stat("written", String(format: "%.0f MB", capture.megabytesWritten))
            }

            Button {
                capture.isRecording ? capture.stopRecording() : capture.startRecording()
            } label: {
                Text(capture.isRecording ? "STOP" : "REC")
                    .font(.title2.bold())
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 14)
                    .background(capture.isRecording ? .red : .green, in: RoundedRectangle(cornerRadius: 12))
                    .foregroundStyle(.white)
            }
            .padding(.horizontal)

            if let name = capture.lastSessionName {
                Text("last: \(name)\nPull files via the Files app or Finder (On My iPhone > JawTrackCapture)")
                    .font(.caption)
                    .multilineTextAlignment(.center)
                    .foregroundStyle(.secondary)
            }
            Spacer(minLength: 0)
        }
        .padding()
        .onAppear { capture.start() }
    }

    private func stat(_ label: String, _ value: String) -> some View {
        VStack {
            Text(value).font(.headline.monospacedDigit())
            Text(label).font(.caption2).foregroundStyle(.secondary)
        }
    }
}

/// Thin wrapper so SwiftUI can show the AVCaptureSession preview.
struct CameraPreview: UIViewRepresentable {
    let session: AVCaptureSession

    final class PreviewView: UIView {
        override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }
        var previewLayer: AVCaptureVideoPreviewLayer { layer as! AVCaptureVideoPreviewLayer }
    }

    func makeUIView(context: Context) -> PreviewView {
        let view = PreviewView()
        view.previewLayer.session = session
        view.previewLayer.videoGravity = .resizeAspect
        return view
    }

    func updateUIView(_ uiView: PreviewView, context: Context) {}
}
