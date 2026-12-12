import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers

struct Sprite {
    let id: String
    let revision: Int
    let width: Int
    let height: Int
    let crop: CGRect
}

// Crop boxes are in the source PNG's top-left pixel coordinates. Each leaves
// one source pixel around the bounds where alpha exceeds eight on a 0–255 scale.
let sprites = [
    Sprite(id: "reading-footstool", revision: 2, width: 60, height: 44,
           crop: CGRect(x: 346, y: 370, width: 756, height: 391)),
    Sprite(id: "desk-timer", revision: 2, width: 32, height: 28,
           crop: CGRect(x: 333, y: 251, width: 673, height: 765)),
    Sprite(id: "wall-map", revision: 1, width: 48, height: 40,
           crop: CGRect(x: 266, y: 253, width: 843, height: 652)),
]

let directory = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
guard CommandLine.arguments.count == 2 else {
    fatalError("Usage: swift export-sprites.swift <output-directory>")
}
let exportDirectory = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
try FileManager.default.createDirectory(at: exportDirectory, withIntermediateDirectories: true)

for sprite in sprites {
    let source = directory.appendingPathComponent("source/\(sprite.id)-v\(sprite.revision).png")
    let output = exportDirectory.appendingPathComponent("\(sprite.id).png")
    guard let file = CGImageSourceCreateWithURL(source as CFURL, nil),
          let image = CGImageSourceCreateImageAtIndex(file, 0, nil),
          let crop = image.cropping(to: sprite.crop),
          let colors = CGColorSpace(name: CGColorSpace.sRGB),
          let canvas = CGContext(data: nil, width: sprite.width, height: sprite.height,
                                 bitsPerComponent: 8, bytesPerRow: 0, space: colors,
                                 bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else {
        fatalError("Could not load or allocate the sprite for \(sprite.id)")
    }

    // Preserve proportions from the high-resolution source. The renderer aligns
    // the bottom center of the resulting transparent canvas to the prop anchor.
    let ratio = min(Double(sprite.width) / Double(crop.width),
                    Double(sprite.height) / Double(crop.height))
    let width = (Double(crop.width) * ratio).rounded()
    let height = (Double(crop.height) * ratio).rounded()
    let left = floor((Double(sprite.width) - width) / 2)
    canvas.interpolationQuality = .high
    canvas.draw(crop, in: CGRect(x: left, y: 0, width: width, height: height))

    guard let exported = canvas.makeImage(),
          let destination = CGImageDestinationCreateWithURL(output as CFURL, UTType.png.identifier as CFString, 1, nil) else {
        fatalError("Could not prepare the output for \(sprite.id)")
    }
    CGImageDestinationAddImage(destination, exported, nil)
    guard CGImageDestinationFinalize(destination) else {
        fatalError("Could not write \(output.path)")
    }
    print("\(sprite.id) \(sprite.width)×\(sprite.height) PNG")
}
