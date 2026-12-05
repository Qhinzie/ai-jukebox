// OCR text extractor for secret_sweep.py — macOS Vision framework.
// Usage: swift ocr_text.swift <image1> [image2 ...]
// Prints "<path>\t<recognized-line>" per recognized text line.
import Foundation
import Vision
import AppKit

for path in CommandLine.arguments.dropFirst() {
    guard let img = NSImage(contentsOfFile: path),
          let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
        print("\(path)\t<unreadable>")
        continue
    }
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = false
    let handler = VNImageRequestHandler(cgImage: cg, options: [:])
    do {
        try handler.perform([request])
        let lines = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }
        for line in lines {
            print("\(path)\t\(line)")
        }
    } catch {
        print("\(path)\t<ocr-error>")
    }
}
