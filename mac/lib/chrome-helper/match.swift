// Decides which two things in Chrome may be pressed. Everything else is ignored.
// Texts are copied from Chrome's own language files: English, Simplified Chinese, Traditional Chinese.

import CoreGraphics

struct Info {
    var role = "", subrole = "", title = "", value = "", desc = ""
    var children: [Node] = []
}
protocol Node { func info() -> Info }

let barTexts: Set<String> = ["Chrome is being controlled by automated test software", "自动测试软件正在控制 Chrome", "Chrome 目前受到自動測試軟體控制"]
let closeNames: Set<String> = ["Close", "关闭", "關閉"]
let boxTitles: Set<String> = ["Allow remote debugging?", "要允许远程调试吗？", "允許遠端偵錯嗎？"]
let allowNames: Set<String> = ["Allow", "允许", "允許"]
let cancelNames: Set<String> = ["Cancel", "取消"]

// Texts and buttons in one bar or box. Only plain groups are entered, so web pages are never read.
func contents(_ top: Info) -> (texts: [String], buttons: [(node: Node, names: [String])]) {
    var texts: [String] = [], buttons: [(node: Node, names: [String])] = []
    var queue = top.children, seen = 0
    while !queue.isEmpty && seen < 60 {
        let node = queue.removeFirst(), i = node.info()
        seen += 1
        switch i.role {
        case "AXStaticText", "AXHeading": texts += [i.value, i.title, i.desc]
        case "AXButton": buttons.append((node, [i.title, i.desc]))
        case "AXGroup": queue += i.children
        default: break
        }
    }
    return (texts, buttons)
}

func only(_ buttons: [(node: Node, names: [String])], _ names: Set<String>) -> Node? {
    let hits = buttons.filter { !names.isDisjoint(with: $0.names) }
    return hits.count == 1 ? hits[0].node : nil
}

// The X of each automation bar. The "started debugging this browser" bar has other text and never matches.
func barCloseButtons(_ windows: [Node]) -> [Node] {
    var found: [Node] = []
    for w in windows {
        var level = w.info().children, depth = 0
        while !level.isEmpty && depth < 8 {
            var next: [Node] = []
            for node in level {
                let i = node.info()
                guard i.role == "AXGroup" else { continue }
                if i.subrole != "AXApplicationAlertDialog" { next += i.children; continue }
                let c = contents(i)
                if !barTexts.isDisjoint(with: c.texts), let b = only(c.buttons, closeNames) { found.append(b) }
            }
            level = next; depth += 1
        }
    }
    return found
}

// The remote debugging box: a window or sheet with that exact title, one Allow and one Cancel.
func allowBox(_ windows: [Node]) -> (box: Node, allow: Node)? {
    for w in windows {
        let i = w.info()
        var tops: [(node: Node, info: Info)] = [(w, i)]
        for c in i.children { let ci = c.info(); if ci.role == "AXSheet" { tops.append((c, ci)) } }
        for t in tops where t.info.title.isEmpty || boxTitles.contains(t.info.title) {
            let c = contents(t.info)
            if boxTitles.contains(t.info.title) || !boxTitles.isDisjoint(with: c.texts),
               let allow = only(c.buttons, allowNames), only(c.buttons, cancelNames) != nil { return (t.node, allow) }
        }
    }
    return nil
}

// Stage Manager can park the box at the side, partly off the screen, where clicks do nothing.
// It is settled when one screen holds all of it at a real size, not as a small thumbnail.
func settled(_ box: CGRect, _ screens: [CGRect]) -> Bool {
    box.width >= 300 && screens.contains { $0.contains(box) }
}

// Where to click to bring Chrome to the centre: the top edge of its largest settled window, above any page.
func topEdge(_ windows: [CGRect], box: CGRect, _ screens: [CGRect]) -> CGPoint? {
    windows.filter { settled($0, screens) && !box.insetBy(dx: -2, dy: -2).contains($0) }
        .max { $0.width * $0.height < $1.width * $1.height }
        .map { CGPoint(x: $0.midX, y: $0.minY + 4) }
}
