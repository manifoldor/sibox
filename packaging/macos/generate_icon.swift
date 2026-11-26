import Cocoa
import Foundation

guard CommandLine.arguments.count >= 2 else {
    fputs("Usage: swift generate_icon.swift <out_png_path>\n", stderr)
    exit(2)
}

let outPath = CommandLine.arguments[1]
let size = 1024

guard let rep = NSBitmapImageRep(
    bitmapDataPlanes: nil,
    pixelsWide: size,
    pixelsHigh: size,
    bitsPerSample: 8,
    samplesPerPixel: 4,
    hasAlpha: true,
    isPlanar: false,
    colorSpaceName: .deviceRGB,
    bytesPerRow: 0,
    bitsPerPixel: 0
) else {
    fputs("Failed to allocate bitmap\n", stderr)
    exit(1)
}

NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)

let rect = NSRect(x: 48, y: 48, width: size - 96, height: size - 96)
let bgPath = NSBezierPath(roundedRect: rect, xRadius: 210, yRadius: 210)
NSColor(calibratedRed: 0.965, green: 0.976, blue: 0.996, alpha: 1.0).setFill()
bgPath.fill()

NSColor(calibratedRed: 0.85, green: 0.885, blue: 0.945, alpha: 1.0).setStroke()
bgPath.lineWidth = 14
bgPath.stroke()

let cx: CGFloat = 512
let cy: CGFloat = 512
let r: CGFloat = 290
let dx = r * cos(CGFloat.pi / 6.0)
let dy = r * sin(CGFloat.pi / 6.0)

let top = NSPoint(x: cx, y: cy + r)
let topRight = NSPoint(x: cx + dx, y: cy + dy)
let botRight = NSPoint(x: cx + dx, y: cy - dy)
let bot = NSPoint(x: cx, y: cy - r)
let botLeft = NSPoint(x: cx - dx, y: cy - dy)
let topLeft = NSPoint(x: cx - dx, y: cy + dy)
let center = NSPoint(x: cx, y: cy)

// Top face tint
let topFace = NSBezierPath()
topFace.move(to: top)
topFace.line(to: topRight)
topFace.line(to: center)
topFace.line(to: topLeft)
topFace.close()
NSColor(calibratedRed: 0.827, green: 0.890, blue: 0.992, alpha: 1.0).setFill()
topFace.fill()

// Left face tint
let leftFace = NSBezierPath()
leftFace.move(to: topLeft)
leftFace.line(to: center)
leftFace.line(to: bot)
leftFace.line(to: botLeft)
leftFace.close()
NSColor(calibratedRed: 0.910, green: 0.941, blue: 0.996, alpha: 1.0).setFill()
leftFace.fill()

// Right face white
let rightFace = NSBezierPath()
rightFace.move(to: center)
rightFace.line(to: topRight)
rightFace.line(to: botRight)
rightFace.line(to: bot)
rightFace.close()
NSColor.white.setFill()
rightFace.fill()

// Outer cube strokes
let hex = NSBezierPath()
hex.move(to: top)
hex.line(to: topRight)
hex.line(to: botRight)
hex.line(to: bot)
hex.line(to: botLeft)
hex.line(to: topLeft)
hex.close()
NSColor(calibratedRed: 0.102, green: 0.451, blue: 0.910, alpha: 1.0).setStroke()
hex.lineWidth = 34
hex.lineJoinStyle = .round
hex.stroke()

// Upper internal struts (Google Blue)
let struts = NSBezierPath()
struts.move(to: top)
struts.line(to: center)
struts.move(to: topRight)
struts.line(to: center)
struts.move(to: topLeft)
struts.line(to: center)
NSColor(calibratedRed: 0.102, green: 0.451, blue: 0.910, alpha: 1.0).setStroke()
struts.lineWidth = 30
struts.lineCapStyle = .round
struts.stroke()

// Lower stem (Google Green)
let stem = NSBezierPath()
stem.move(to: center)
stem.line(to: bot)
NSColor(calibratedRed: 0.075, green: 0.451, blue: 0.200, alpha: 1.0).setStroke()
stem.lineWidth = 34
stem.lineCapStyle = .round
stem.stroke()

// Center node
let dotRect = NSRect(x: cx - 34, y: cy - 34, width: 68, height: 68)
let dot = NSBezierPath(ovalIn: dotRect)
NSColor(calibratedRed: 0.102, green: 0.451, blue: 0.910, alpha: 1.0).setFill()
dot.fill()

NSGraphicsContext.restoreGraphicsState()

guard let pngData = rep.representation(using: .png, properties: [:]) else {
    fputs("Failed to encode PNG\n", stderr)
    exit(1)
}
try pngData.write(to: URL(fileURLWithPath: outPath))
print("Generated icon master PNG -> \(outPath)")
