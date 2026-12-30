// Piirtää sovelluksen kuvakkeen (1024 px PNG): sovelluksen merkki
// valkoisella pohjalla. Ajetaan skriptistä rakenna.sh.
// Käyttö: ikoni <liikemerkki.png> <kuvake.png>
import Cocoa

guard let merkki = NSImage(contentsOfFile: CommandLine.arguments[1]) else {
    fatalError("Liikemerkkiä ei löydy: \(CommandLine.arguments[1])")
}
let kuva = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 1024, pixelsHigh: 1024, bitsPerSample: 8,
                            samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                            colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: kuva)
NSGraphicsContext.current!.imageInterpolation = .high

NSColor.white.setFill()
NSBezierPath(roundedRect: NSRect(x: 100, y: 100, width: 824, height: 824), xRadius: 186, yRadius: 186).fill()
merkki.draw(in: NSRect(x: 192, y: 192, width: 640, height: 640))

NSGraphicsContext.current!.flushGraphics()
try kuva.representation(using: .png, properties: [:])!
    .write(to: URL(fileURLWithPath: CommandLine.arguments[2]))
