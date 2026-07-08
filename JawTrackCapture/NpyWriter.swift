import Foundation
import CoreVideo

/// Writes a float32 2-D array as a NumPy .npy (v1.0) file — the exact format
/// JawTrack's marker_localizer / depth_cloud expect for per-frame depth maps:
/// little-endian float32, C-order, shape (H, W), values in METERS, NaN = invalid.
enum NpyWriter {

    /// Encode raw float32 samples (row-major, length == width*height) into .npy bytes.
    static func encode(_ samples: [Float], width: Int, height: Int) -> Data {
        var header = "{'descr': '<f4', 'fortran_order': False, 'shape': (\(height), \(width)), }"
        // magic(6) + version(2) + headerLen(2) + header + '\n' must be a multiple of 64
        let unpadded = 10 + header.count + 1
        let pad = (64 - unpadded % 64) % 64
        header += String(repeating: " ", count: pad) + "\n"

        var data = Data([0x93])
        data.append("NUMPY".data(using: .ascii)!)
        data.append(contentsOf: [1, 0])
        var headerLen = UInt16(header.count).littleEndian
        withUnsafeBytes(of: &headerLen) { data.append(contentsOf: $0) }
        data.append(header.data(using: .ascii)!)
        samples.withUnsafeBufferPointer { data.append(Data(buffer: $0)) }  // arm64 is little-endian
        return data
    }

    /// Extract a DepthFloat32 CVPixelBuffer into a contiguous row-major array.
    static func samples(from pixelBuffer: CVPixelBuffer) -> (samples: [Float], width: Int, height: Int)? {
        guard CVPixelBufferGetPixelFormatType(pixelBuffer) == kCVPixelFormatType_DepthFloat32 else { return nil }
        CVPixelBufferLockBaseAddress(pixelBuffer, .readOnly)
        defer { CVPixelBufferUnlockBaseAddress(pixelBuffer, .readOnly) }

        let width = CVPixelBufferGetWidth(pixelBuffer)
        let height = CVPixelBufferGetHeight(pixelBuffer)
        let rowBytes = CVPixelBufferGetBytesPerRow(pixelBuffer)
        guard let base = CVPixelBufferGetBaseAddress(pixelBuffer) else { return nil }

        var out = [Float](repeating: 0, count: width * height)
        out.withUnsafeMutableBufferPointer { dst in
            for row in 0..<height {
                let src = base.advanced(by: row * rowBytes).assumingMemoryBound(to: Float.self)
                dst.baseAddress!.advanced(by: row * width).update(from: src, count: width)
            }
        }
        return (out, width, height)
    }

    static func write(pixelBuffer: CVPixelBuffer, to url: URL) throws -> Int {
        guard let (samples, w, h) = samples(from: pixelBuffer) else {
            throw NSError(domain: "NpyWriter", code: 1,
                          userInfo: [NSLocalizedDescriptionKey: "depth buffer is not DepthFloat32"])
        }
        let data = encode(samples, width: w, height: h)
        try data.write(to: url)
        return data.count
    }
}
