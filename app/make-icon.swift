// 画图标：一页正文，一段黄色底色，一条线连到右边的蓝色批注。
import AppKit
let out = CommandLine.arguments[1], n = 1024
let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: n, pixelsHigh: n, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
let ctx = NSGraphicsContext(bitmapImageRep: rep)!; NSGraphicsContext.current = ctx; let g = ctx.cgContext
func box(_ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ h: CGFloat, _ r: CGFloat, _ c: (CGFloat, CGFloat, CGFloat)) { g.addPath(CGPath(roundedRect: CGRect(x: x, y: y, width: w, height: h), cornerWidth: r, cornerHeight: r, transform: nil)); g.setFillColor(CGColor(red: c.0, green: c.1, blue: c.2, alpha: 1)); g.fillPath() }
g.saveGState(); g.setShadow(offset: CGSize(width: 0, height: -10), blur: 24, color: CGColor(gray: 0, alpha: 0.3)); box(100, 100, 824, 824, 185, (0.97, 0.97, 0.98)); g.restoreGState()
let ink: (CGFloat, CGFloat, CGFloat) = (0.76, 0.78, 0.82)
for (i, w) in [360, 300, 360, 220].enumerated() where i != 1 { box(196, 700 - CGFloat(i) * 128, CGFloat(w), 44, 22, ink) }
box(184, 550, 312, 84, 16, (1.0, 0.83, 0.25)); box(204, 572, 270, 40, 20, (0.35, 0.33, 0.28))
g.setStrokeColor(CGColor(red: 0, green: 0.48, blue: 1, alpha: 1)); g.setLineWidth(16); g.setLineCap(.round); g.setLineJoin(.round)
g.move(to: CGPoint(x: 500, y: 558)); g.addLine(to: CGPoint(x: 588, y: 558)); g.addLine(to: CGPoint(x: 636, y: 520)); g.strokePath()
box(628, 330, 212, 260, 36, (0, 0.48, 1)); for (y, w) in [(510, 140), (444, 140), (378, 88)] { box(664, CGFloat(y), CGFloat(w), 28, 14, (1, 1, 1)) }
ctx.flushGraphics(); try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: out))
