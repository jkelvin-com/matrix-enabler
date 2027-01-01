// passwords-coded: fills Apple's 6-digit "Verification Code" into the iCloud Passwords extension pop-up in Google Chrome.
// WARNING: while this runs, anything that can open that pop-up in Chrome gets past Apple's code check.
// Acts only when BOTH are showing: Apple's own helper window (exact system path) and the iCloud Passwords pop-up (checked by OCR).
// The code is never logged, saved or copied to the clipboard. `--check` reports only and types nothing.
// `--reader-test` only tries the text reader on a drawn sample, and needs no permission.
// Wakes on Accessibility events from Apple's helper; a 9 s check is the backup.
import Cocoa
import Vision
import ScreenCaptureKit

// proc_pidpath reports the Preboot form of the cryptex path (checked on macOS 27.3)
let helperPath = "/System/Volumes/Preboot/Cryptexes/App/System/Library/CoreServices/PasswordManagerBrowserExtensionHelper.app/Contents/MacOS/PasswordManagerBrowserExtensionHelper"
let chromePrefix = "/Applications/Google Chrome.app/", chromeOwner = "Google Chrome"
func log(_ s: String) { let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd HH:mm:ss"; print("\(f.string(from: Date())) \(s)"); fflush(stdout) }
var pathBuf = [CChar](repeating: 0, count: 4096)
func exe(_ pid: pid_t) -> String { proc_pidpath(pid, &pathBuf, 4096) > 0 ? String(cString: pathBuf) : "" }

struct Win { let id: CGWindowID; let pid: pid_t; let owner: String; let title: String; let b: CGRect }
func windows() -> [Win] {
    let raw = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []
    return raw.compactMap { w in
        guard let d = w[kCGWindowBounds as String] as? NSDictionary, let r = CGRect(dictionaryRepresentation: d) else { return nil }
        return Win(id: CGWindowID(w[kCGWindowNumber as String] as? Int ?? 0), pid: pid_t(w[kCGWindowOwnerPID as String] as? Int ?? 0),
                   owner: w[kCGWindowOwnerName as String] as? String ?? "", title: w[kCGWindowName as String] as? String ?? "", b: r)
    }
}
func attr(_ e: AXUIElement, _ n: String) -> AnyObject? { var v: AnyObject?; return AXUIElementCopyAttributeValue(e, n as CFString, &v) == .success ? v : nil }
func all(_ e: AXUIElement, _ depth: Int = 0) -> [AXUIElement] { depth > 5 ? [] : [e] + ((attr(e, "AXChildren") as? [AXUIElement]) ?? []).flatMap { all($0, depth + 1) } }

func readCode(_ pid: pid_t) -> String? {
    let found = all(AXUIElementCreateApplication(pid)).compactMap { e -> String? in
        guard attr(e, "AXRole") as? String == "AXStaticText", let v = attr(e, "AXValue") as? String else { return nil }
        let d = v.filter { !$0.isWhitespace }
        return d.count == 6 && d.allSatisfy { $0.isASCII && $0.isNumber } ? d : nil
    }
    return Set(found).count == 1 ? found[0] : nil
}
// The pop-up's web content is not in the AX tree, so read its picture: it must name iCloud Passwords and ask for the code.
// ScreenCaptureKit takes that one window only, in memory, so the code window is never in the picture.
final class Shot: @unchecked Sendable { var img: CGImage? }
func picture(_ id: CGWindowID) -> CGImage? {
    let shot = Shot(), done = DispatchSemaphore(value: 0)
    Task.detached {
        defer { done.signal() }
        guard let c = try? await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true),
              let w = c.windows.first(where: { $0.windowID == id }),
              let d = c.displays.first(where: { $0.frame.contains(CGPoint(x: w.frame.midX, y: w.frame.midY)) }) else { return }
        let cfg = SCStreamConfiguration()
        cfg.width = Int(w.frame.width * 2); cfg.height = Int(w.frame.height * 2); cfg.showsCursor = false; cfg.sourceRect = w.frame.offsetBy(dx: -d.frame.minX, dy: -d.frame.minY)
        shot.img = try? await SCScreenshotManager.captureImage(contentFilter: SCContentFilter(display: d, including: [w]), configuration: cfg)
    }
    return done.wait(timeout: .now() + 2) == .success ? shot.img : nil
}
// Fast OCR runs on the CPU and needs no model. The accurate one broke in a copy that had run for hours:
// 33 s to load its model, then an engine error on every read, both hidden by `try?`. It is only the second choice, on the CPU.
func read(_ img: CGImage, _ level: VNRequestTextRecognitionLevel) throws -> String {
    let r = VNRecognizeTextRequest(); r.recognitionLevel = level; r.usesLanguageCorrection = false; r.recognitionLanguages = ["en-US"]
    for (stage, devices) in try r.supportedComputeStageDevices { if let cpu = devices.first(where: { if case .cpu = $0 { return true }; return false }) { r.setComputeDevice(cpu, for: stage) } }
    try VNImageRequestHandler(cgImage: img).perform([r])
    // l, 1, | and i look alike, so do 0 and o
    return String((r.results ?? []).compactMap { $0.topCandidates(1).first?.string }.joined().lowercased().compactMap { "l1|!".contains($0) ? "i" : $0 == "0" ? "o" : $0.isLetter ? $0 : nil })
}
enum Look { case asks, other, failed(String) }
func look(_ img: CGImage) -> Look {
    var err: String?, seen = false
    for level in [VNRequestTextRecognitionLevel.fast, .accurate] {
        do {
            let t = try read(img, level); seen = seen || !t.isEmpty
            if t.contains("icioudpasswords") && (t.contains("verificationcode") || t.contains("enabiepasswordautofiii")) { return .asks }
            if t.contains("icioudpasswords") { return .other }
        } catch { err = "text reader error \((error as NSError).code)" }
    }
    return seen ? .other : .failed(err ?? "no text read in the pop-up")
}
enum Pop { case asks(Win), none(String), failed(String) }
func popup(_ ws: [Win]) -> Pop {
    let untitled = ws.filter { $0.owner == chromeOwner && $0.title.isEmpty && exe($0.pid).hasPrefix(chromePrefix) }
    let fits = untitled.filter { (340...460).contains($0.b.width) && (140...280).contains($0.b.height) }
    guard !fits.isEmpty else { return .none("no pop-up of the right size, untitled Chrome windows: " + (untitled.map { "\(Int($0.b.width))x\(Int($0.b.height))" }.joined(separator: " "))) }
    var bad: String?
    for w in fits {
        guard let img = picture(w.id) else { bad = "could not capture the pop-up"; continue }
        switch look(img) { case .asks: return .asks(w); case .failed(let e): bad = e; case .other: break }
    }
    return bad.map { .failed($0) } ?? .none("the pop-up does not ask for the code")
}
func ms(_ n: UInt32) { usleep(n * 1000) }
func click(_ p: CGPoint, slow: Bool) {
    let src = CGEventSource(stateID: .hidSystemState), orig = CGEvent(source: nil)!.location
    func post(_ t: CGEventType, _ at: CGPoint) { CGEvent(mouseEventSource: src, mouseType: t, mouseCursorPosition: at, mouseButton: .left)?.post(tap: .cghidEventTap) }
    post(.mouseMoved, p); ms(slow ? 150 : 40); post(.leftMouseDown, p); ms(slow ? 70 : 30); post(.leftMouseUp, p); ms(slow ? 200 : 50); post(.mouseMoved, orig)
}
let keys: [Character: CGKeyCode] = ["0": 29, "1": 18, "2": 19, "3": 20, "4": 21, "5": 23, "6": 22, "7": 26, "8": 28, "9": 25]
func front(_ pid: pid_t) { AXUIElementSetAttributeValue(AXUIElementCreateApplication(pid), "AXFrontmost" as CFString, kCFBooleanTrue) }
func frontPid() -> pid_t { RunLoop.current.run(until: Date()); return NSWorkspace.shared.frontmostApplication?.processIdentifier ?? 0 }

_ = NSApplication.shared; NSApp.setActivationPolicy(.prohibited)
AXUIElementSetMessagingTimeout(AXUIElementCreateSystemWide(), 1)
func helper(_ ws: [Win]) -> Win? { ws.first { $0.title == "Verification Code" && exe($0.pid) == helperPath } }
// straight from the kernel: asking NSRunningApplication for each pid cost most of the idle CPU
func helperPids() -> [pid_t] {
    var p = [pid_t](repeating: 0, count: 8192)
    let n = proc_listallpids(&p, Int32(p.count * MemoryLayout<pid_t>.size))
    return p.prefix(Int(max(n, 0))).filter { $0 > 0 && exe($0) == helperPath }
}

// Events: the helper's Accessibility notices wake the loop. They cost nothing while idle.
var poked = false, hotUntil = Date.distantPast
func poke() { poked = true; CFRunLoopStop(CFRunLoopGetMain()) }   // the stop is needed: a list change alone does not end the wait
var observers: [pid_t: AXObserver] = [:], firstSeen: [pid_t: Date] = [:]
var scanAt = Date.distantPast   // next full look through the processes: at once after a launch notice, else every 90 s
func attach() -> Bool {   // true while a fresh helper is not ready to be watched yet
    guard Date() >= scanAt else { return false }
    scanAt = Date() + 90
    let pids = helperPids()
    for (p, o) in observers where !pids.contains(p) { CFRunLoopRemoveSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(o), .defaultMode); observers[p] = nil }
    firstSeen = firstSeen.filter { pids.contains($0.key) }
    var waiting = false
    for p in pids where observers[p] == nil {
        if firstSeen[p] == nil { firstSeen[p] = Date() }
        var o: AXObserver?
        guard AXObserverCreate(p, { _, _, n, _ in
            hotUntil = Date() + 2; poke() }, &o) == .success, let o else { continue }
        let app = AXUIElementCreateApplication(p)
        let ok = [kAXWindowCreatedNotification, kAXFocusedWindowChangedNotification, kAXMainWindowChangedNotification, kAXApplicationShownNotification]
            .map { AXObserverAddNotification(o, app, $0 as CFString, nil) == .success }
        if ok[0] { CFRunLoopAddSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(o), .defaultMode); observers[p] = o; hotUntil = Date() + 2 }
        else if Date().timeIntervalSince(firstSeen[p]!) < 10 { waiting = true; scanAt = .distantPast }
    }
    return waiting
}

/// Reads a drawn sample: proves the text reader works without the real pop-up, and warms it up so the first real read is quick.
func readerWorks() -> Bool {
    let img = NSImage(size: NSSize(width: 390, height: 188), flipped: false) { r in
        NSColor.white.setFill(); r.fill()
        ("iCloud Passwords\n\nEnter the verification code to\nenable Password AutoFill." as NSString).draw(in: r.insetBy(dx: 20, dy: 20), withAttributes: [.font: NSFont.systemFont(ofSize: 13)]); return true
    }.cgImage(forProposedRect: nil, context: nil, hints: nil)!
    if case .asks = look(img) { return true }; return false
}
if CommandLine.arguments.contains("--reader-test") { let ok = readerWorks(); print("textReader=\(ok)"); exit(ok ? 0 : 1) }
if CommandLine.arguments.contains("--check") {
    let ws = windows(), h = helper(ws)
    let t0 = Date(); let reader = readerWorks(), took = Int(Date().timeIntervalSince(t0) * 1000)
    var pop = false; if case .asks = popup(ws) { pop = true }
    _ = attach()
    let big = ws.filter { $0.owner == chromeOwner }.max { $0.b.width * $0.b.height < $1.b.width * $1.b.height }
    let t1 = Date(); _ = readerWorks(); let warm = Int(Date().timeIntervalSince(t1) * 1000)
    print("accessibility=\(AXIsProcessTrusted()) codeWindow=\(h != nil) codeReadable=\(h.flatMap { readCode($0.pid) } != nil) popup=\(pop) textReader=\(reader) (\(took) ms, then \(warm) ms) helpers=\(helperPids().count) watched=\(observers.count) capture=\(big.map { picture($0.id) != nil ? "true" : "false" } ?? "no Chrome window showing")"); exit(0)
}
setvbuf(stdout, nil, _IOLBF, 0)
log("started, accessibility=\(AXIsProcessTrusted()) screenRecording=\(CGPreflightScreenCaptureAccess()) textReader=\(readerWorks())")
if !AXIsProcessTrusted() || !CGPreflightScreenCaptureAccess() {
    // Ask once. macOS adds this program to both lists; the switches are the user's to turn on.
    let asked = URL(fileURLWithPath: CommandLine.arguments[0]).deletingLastPathComponent().appendingPathComponent("asked").path
    if !FileManager.default.fileExists(atPath: asked) {
        FileManager.default.createFile(atPath: asked, contents: nil)
        _ = AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary)
        _ = CGRequestScreenCaptureAccess()
    }
    log("waiting for the Accessibility and Screen Recording permissions")
    sleep(30); exit(0)   // started again by launchd, because a new permission is only seen by a new process
}
var tries: [CGWindowID: Int] = [:]   // per code window, 2 at most
var said: Set<String> = [], since: [CGWindowID: Date] = [:]
func why(_ h: Win, _ reason: String) { if said.insert("\(h.id) \(reason)").inserted { log("waiting: \(reason)") } }   // once per reason per window, never the digits

/// One look; returns how long to wait for the next one.
func step() -> TimeInterval {
    let waiting = attach()
    let ws = windows()
    guard let h = helper(ws) else { tries = [:]; said = []; since = [:]; return hotUntil > Date() ? 0.05 : waiting ? 0.25 : 9 }
    if since[h.id] == nil { since[h.id] = Date() }
    let open = Date().timeIntervalSince(since[h.id]!)
    let next: TimeInterval = open < 30 ? 0.1 : open < 300 ? 1 : 9
    guard tries[h.id, default: 0] < 2 else { why(h, "2 tries used"); return next }
    guard let code = readCode(h.pid) else { if open > 1 { why(h, "code not readable") }; return next }
    let pop: Win
    switch popup(ws) {
    case .asks(let w): pop = w
    case .none(let r), .failed(let r): if open > 1 { why(h, r) }; return next
    }
    // keys are being typed right now: wait for a quiet second
    guard CGEventSource.secondsSinceLastEventType(.combinedSessionState, eventType: .keyDown) > 1 else { why(h, "keys pressed in the last second"); return next }
    let box = CGPoint(x: pop.b.minX + 105, y: pop.b.minY + 97)   // first of the six boxes
    // looked up fresh, right before the click: both windows still there, pop-up not moved, code window not lying over the box
    func clear() -> Bool { let now = windows(); return now.contains { $0.id == h.id } && now.contains { $0.id == pop.id && $0.b == pop.b } && now.first { ($0.id == pop.id || $0.id == h.id) && $0.b.contains(box) }?.id == pop.id }
    guard clear() else { why(h, "pop-up moved, closed or covered by the code window"); return next }
    tries[h.id, default: 0] += 1
    let n = tries[h.id]!, slow = n > 1, back = NSWorkspace.shared.frontmostApplication   // the second try goes at the old, slower pace
    if frontPid() != pop.pid {
        front(pop.pid)
        let end = Date() + 1; while frontPid() != pop.pid, Date() < end { ms(20) }
        ms(slow ? 400 : 100)
    }
    // give the front app back on every way out
    defer { if let b = back, b.processIdentifier != pop.pid, b.processIdentifier != h.pid { front(b.processIdentifier) } }
    guard frontPid() == pop.pid, clear() else { log("stopped before the click: pop-up closed or Chrome not in front, try \(n)"); return next }
    click(box, slow: slow)
    ms(slow ? 300 : 80)
    for c in code {
        guard windows().contains(where: { $0.id == pop.id }), frontPid() == pop.pid else { log("stopped: pop-up closed or lost the front, try \(n)"); return next }
        let src = CGEventSource(stateID: .hidSystemState)
        for down in [true, false] { let e = CGEvent(keyboardEventSource: src, virtualKey: keys[c]!, keyDown: down); e?.flags = []; e?.post(tap: .cghidEventTap); ms(slow ? 30 : 12) }
        ms(slow ? 60 : 25)
    }
    let secs = String(format: "%.1f", Date().timeIntervalSince(since[h.id]!))
    // the sixth digit submits by itself; two looks in a row without the question mean it was taken
    var gone = 0, last = "pop-up still asks"
    let end = Date() + 3
    while gone < 2, Date() < end {
        ms(250)
        switch popup(windows()) { case .asks: gone = 0; last = "pop-up still asks"; case .failed(let r): gone = 0; last = "not confirmed, \(r)"; case .none: gone += 1 }
    }
    guard gone == 2 else { log("filled in \(secs) s, \(last), try \(n)"); return next }
    log("filled the code in \(secs) s, accepted, try \(n)")
    if helper(windows()) != nil, let done = all(AXUIElementCreateApplication(h.pid)).first(where: { attr($0, "AXRole") as? String == "AXButton" && attr($0, "AXTitle") as? String == "Done" }) {
        AXUIElementPerformAction(done, kAXPressAction as CFString)
    }
    return next
}
// a helper that starts later is noticed here (launch notices skip background apps, this list does not)
let launches = NSWorkspace.shared.observe(\.runningApplications, options: [.new]) { _, c in
    // only Apple's helper matters, not every process that comes and goes
    guard c.kind == .insertion, (c.newValue ?? []).contains(where: { exe($0.processIdentifier) == helperPath }) else { return }
    scanAt = .distantPast; poke()
}
RunLoop.main.add(Port(), forMode: .default)   // keeps the loop asleep, not spinning
while true {
    poked = false
    let until = Date() + autoreleasepool { step() }
    while !poked, Date() < until { autoreleasepool { _ = RunLoop.main.run(mode: .default, before: until) } }
}
