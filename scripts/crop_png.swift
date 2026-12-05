// crop_png.swift — crop a PNG to (x, y, w, h); usage: swift crop_png.swift IN OUT X Y W H
import Foundation
import CoreGraphics
import ImageIO

let args = CommandLine.arguments
guard args.count == 7, let x = Int(args[3]), let y = Int(args[4]),
      let w = Int(args[5]), let h = Int(args[6]) else {
    print("usage: crop_png.swift IN OUT X Y W H"); exit(1)
}
let url = URL(fileURLWithPath: args[1])
guard let src = CGImageSourceCreateWithURL(url as CFURL, nil),
      let img = CGImageSourceCreateImageAtIndex(src, 0, nil) else {
    print("cannot read"); exit(1)
}
guard let cropped = img.cropping(to: CGRect(x: x, y: y, width: w, height: h)) else {
    print("crop failed"); exit(1)
}
let out = URL(fileURLWithPath: args[2])
guard let dest = CGImageDestinationCreateWithURL(out as CFURL, "public.png" as CFString, 1, nil) else {
    print("cannot write"); exit(1)
}
CGImageDestinationAddImage(dest, cropped, nil)
CGImageDestinationFinalize(dest)
print("cropped \(w)x\(h) at \(x),\(y)")
