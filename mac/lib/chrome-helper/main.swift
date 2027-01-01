// Matrix Enabler Chrome helper. Each job is off unless its flag is given:
//   --close-bar   closes the "Chrome is being controlled by automated test software" bar
//   --allow       clicks Allow on the "Allow remote debugging?" box
//   --check       looks once for both, presses nothing, prints what it found and the cost
import Cocoa

let args = Set(CommandLine.arguments.dropFirst())
let closeBar = args.contains("--close-bar"), allow = args.contains("--allow"), check = args.contains("--check")
guard args.isSubset(of: ["--close-bar", "--allow", "--check"]), closeBar || allow || check else {
    print("usage: matrix-enabler-chrome [--close-bar] [--allow] | --check"); exit(2)
}

func log(_ s: String) {
    let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd HH:mm:ss"
    print("\(f.string(from: Date())) \(s)"); fflush(stdout)
}

struct Element: Node {
    let ax: AXUIElement
    func copy(_ name: String) -> AnyObject? {
        var v: CFTypeRef?
        return AXUIElementCopyAttributeValue(ax, name as CFString, &v) == .success ? v : nil
    }
    func info() -> Info {
        let names = ["AXRole", "AXSubrole", "AXTitle", "AXValue", "AXDescription", "AXChildren"]
        var out: CFArray?
        guard AXUIElementCopyMultipleAttributeValues(ax, names as CFArray, AXCopyMultipleAttributeOptions(), &out) == .success,
              let a = out as? [AnyObject], a.count == names.count else { return Info() }
        func s(_ n: Int) -> String { a[n] as? String ?? "" }
        return Info(role: s(0), subrole: s(1), title: s(2), value: s(3), desc: s(4),
                    children: (a[5] as? [AXUIElement] ?? []).map { Element(ax: $0) })
    }
    var frame: CGRect? {
        guard let p = copy("AXPosition"), let z = copy("AXSize"),
              CFGetTypeID(p) == AXValueGetTypeID(), CFGetTypeID(z) == AXValueGetTypeID() else { return nil }
        var at = CGPoint.zero, size = CGSize.zero
        AXValueGetValue(p as! AXValue, .cgPoint, &at); AXValueGetValue(z as! AXValue, .cgSize, &size)
        return CGRect(origin: at, size: size)
    }
}

func chromeWindows(_ pid: pid_t) -> [Node] {
    (Element(ax: AXUIElementCreateApplication(pid)).copy("AXWindows") as? [AXUIElement] ?? []).map { Element(ax: $0) }
}

// Chrome windows on a desktop that is showing now. Needs no permission, because no titles are read.
struct Shown: Equatable { let id: Int; let pid: pid_t; let frame: CGRect }
func shown() -> [Shown] {
    let pids = Set(NSRunningApplication.runningApplications(withBundleIdentifier: "com.google.Chrome").map { $0.processIdentifier })
    if pids.isEmpty { return [] }
    let raw = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []
    return raw.compactMap { w in
        guard let pid = w[kCGWindowOwnerPID as String] as? pid_t, pids.contains(pid), w[kCGWindowLayer as String] as? Int == 0,
              let d = w[kCGWindowBounds as String] as? NSDictionary, let r = CGRect(dictionaryRepresentation: d) else { return nil }
        return Shown(id: w[kCGWindowNumber as String] as? Int ?? 0, pid: pid, frame: r)
    }
}

// True only when a click at p would land on this very box.
func lands(_ p: CGPoint, in box: AXUIElement) -> Bool {
    var hit: AXUIElement?
    guard AXUIElementCopyElementAtPosition(AXUIElementCreateSystemWide(), Float(p.x), Float(p.y), &hit) == .success else { return false }
    var depth = 0
    while let e = hit, depth < 20 {
        if CFEqual(e, box) { return true }
        guard let up = Element(ax: e).copy("AXParent"), CFGetTypeID(up) == AXUIElementGetTypeID() else { return false }
        hit = (up as! AXUIElement); depth += 1
    }
    return false
}

// Chrome ignores an Accessibility press on Allow, so this is a real click, and then the pointer goes back.
func click(_ p: CGPoint) {
    let src = CGEventSource(stateID: .hidSystemState), before = CGEvent(source: nil)?.location ?? p
    func post(_ t: CGEventType, _ at: CGPoint) {
        CGEvent(mouseEventSource: src, mouseType: t, mouseCursorPosition: at, mouseButton: .left)?.post(tap: .cghidEventTap)
    }
    post(.mouseMoved, p); usleep(300_000)
    post(.leftMouseDown, p); usleep(90_000)
    post(.leftMouseUp, p); usleep(300_000)
    post(.mouseMoved, before)
}

func screens() -> [CGRect] {
    var ids = [CGDirectDisplayID](repeating: 0, count: 16), n: UInt32 = 0
    guard CGGetActiveDisplayList(16, &ids, &n) == .success else { return [] }
    return ids.prefix(Int(n)).map { CGDisplayBounds($0) }
}

// The box and its Allow button, with the positions they have right now.
struct Target {
    let box: AXUIElement, frame: CGRect, point: CGPoint
    func ready(_ all: [Shown], _ pid: pid_t) -> Bool {
        settled(frame, screens()) && all.contains { $0.pid == pid && $0.frame.insetBy(dx: -2, dy: -2).contains(frame) }
    }
}
func target(_ pid: pid_t) -> Target? {
    guard let m = allowBox(chromeWindows(pid)), let box = m.box as? Element, let button = m.allow as? Element,
          let bf = box.frame, let f = button.frame, f.width > 0, f.height > 0, bf.contains(f) else { return nil }
    return Target(box: box.ax, frame: bf, point: CGPoint(x: f.midX, y: f.midY))
}

func forward(_ app: NSRunningApplication?, wait: useconds_t = 0) {
    app?.activate(options: [.activateIgnoringOtherApps]); usleep(wait)
}

// Bring Chrome to the centre: first ask macOS, and if the box is still parked, click the top edge of Chrome's largest window.
func centre(_ pid: pid_t) {
    forward(NSRunningApplication(processIdentifier: pid), wait: 900_000)
    let all = shown()
    guard let t = target(pid), !t.ready(all, pid),
          let p = topEdge(all.filter { $0.pid == pid }.map { $0.frame }, box: t.frame, screens()) else { return }
    var hit: AXUIElement?, owner: pid_t = 0
    guard AXUIElementCopyElementAtPosition(AXUIElementCreateSystemWide(), Float(p.x), Float(p.y), &hit) == .success,
          let e = hit, AXUIElementGetPid(e, &owner) == .success, owner == pid else { return }   // another app is on top there
    click(p); usleep(700_000)
}

// Returns true if a box is showing. tries: how often this box was handled already.
func clickAllow(_ all: [Shown], tries: Int) -> Bool {
    for pid in Set(all.map { $0.pid }) {
        guard var t = target(pid) else { continue }
        var back: NSRunningApplication?
        // Parked at the side, covered, or the last click did not clear it: centre Chrome, then read the position again.
        if tries > 0 || !t.ready(all, pid) || !lands(t.point, in: t.box) {
            back = NSWorkspace.shared.frontmostApplication
            log("bringing Chrome to the centre")
            centre(pid)
            guard let again = target(pid) else { forward(back); return true }
            t = again
        }
        if lands(t.point, in: t.box) { click(t.point); log("clicked Allow") } else { log("Allow box is covered, not clicked") }
        forward(back)
        return true
    }
    return false
}

func closeBars(_ all: [Shown]) -> Int {
    var pressed = 0
    for pid in Set(all.map { $0.pid }) {
        for case let b as Element in barCloseButtons(chromeWindows(pid))
        where AXUIElementPerformAction(b.ax, kAXPressAction as CFString) == .success { pressed += 1 }
    }
    if pressed > 0 { log("closed the automation bar (\(pressed))") }
    return pressed
}

AXUIElementSetMessagingTimeout(AXUIElementCreateSystemWide(), 1)   // a hung Chrome must not hang this

if check {
    guard AXIsProcessTrusted() else { print("no Accessibility permission"); exit(1) }
    func cpu() -> Double {
        var u = rusage(); getrusage(RUSAGE_SELF, &u)
        return Double(u.ru_utime.tv_sec + u.ru_stime.tv_sec) * 1000 + Double(u.ru_utime.tv_usec + u.ru_stime.tv_usec) / 1000
    }
    let pids = Set(shown().map { $0.pid })
    _ = pids.map { barCloseButtons(chromeWindows($0)).count }   // warm up
    func cost(_ name: String, _ work: () -> Int) {
        let c = cpu(), t = Date(), n = work()
        print(String(format: "%@: %d found, %.1f ms CPU, %.0f ms elapsed", name, n, cpu() - c, Date().timeIntervalSince(t) * 1000))
    }
    cost("window list") { shown().count }
    cost("automation bar") { pids.map { barCloseButtons(chromeWindows($0)).count }.reduce(0, +) }
    cost("Allow box") { pids.filter { allowBox(chromeWindows($0)) != nil }.count }
    exit(0)
}

log("started, close-bar=\(closeBar) allow=\(allow) accessibility=\(AXIsProcessTrusted())")
if !AXIsProcessTrusted() {
    // macOS shows its own prompt and adds this helper to the Accessibility list.
    _ = AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary)
    while !AXIsProcessTrusted() { sleep(5) }
    log("Accessibility permission given")
}

var last: [Shown] = [], boxUntil = Date.distantPast, nextBox = Date.distantPast, nextBar = Date.distantPast
var boxTries = 0, barTries = 0
while true {
    autoreleasepool {
        let all = shown(), now = Date()
        // A new box is a new window, so look closely for 4 s after any change, else every 5 s.
        if all != last { last = all; boxUntil = now.addingTimeInterval(4) }
        if allow && now >= nextBox {
            nextBox = now.addingTimeInterval(now < boxUntil ? 0.9 : 4.9)
            if clickAllow(all, tries: boxTries) {
                boxTries += 1; boxUntil = Date().addingTimeInterval(30); nextBar = .distantPast
                if boxTries > 5 { nextBox = Date().addingTimeInterval(30) }   // will not clear: do not keep taking the mouse
            } else { boxTries = 0 }
        }
        if closeBar && now >= nextBar {
            nextBar = Date().addingTimeInterval(allow && Date() < boxUntil && boxTries > 0 ? 0.9 : 4.9)
            barTries = closeBars(all) > 0 ? barTries + 1 : 0
            if barTries > 5 { nextBar = Date().addingTimeInterval(60) }
        }
    }
    RunLoop.current.run(until: Date())
    sleep(allow ? 1 : 5)
}
