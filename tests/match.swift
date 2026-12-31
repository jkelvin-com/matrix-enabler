// Checks the matching rules on made-up windows. Built by tests/run.sh with lib/chrome-helper/match.swift.
import Foundation

final class Fake: Node {
    var i: Info
    init(_ role: String, _ text: String, sub: String, _ kids: [Fake]) {
        i = Info(role: role, subrole: sub, children: kids)
        if role == "AXStaticText" { i.value = text } else { i.title = text }
    }
    convenience init(_ role: String, _ text: String, _ kids: [Fake] = []) { self.init(role, text, sub: "", kids) }
    convenience init(_ role: String, _ kids: [Fake]) { self.init(role, "", sub: "", kids) }
    convenience init(_ role: String, sub: String, _ kids: [Fake]) { self.init(role, "", sub: sub, kids) }
    func info() -> Info { i }
}
func button(_ s: String) -> Fake { Fake("AXButton", s) }
func text(_ s: String) -> Fake { Fake("AXStaticText", s) }
func group(_ k: [Fake]) -> Fake { Fake("AXGroup", k) }
func bar(_ k: [Fake]) -> Fake { Fake("AXWindow", "Page", [group([Fake("AXGroup", sub: "AXApplicationAlertDialog", k)])]) }
func box(_ t: String, _ k: [Fake]) -> Fake { Fake("AXWindow", t, [group(k)]) }

var bad = 0
func expect(_ name: String, _ good: Bool) { if !good { bad += 1; print("FAIL match: \(name)") } }

let x = button("Close"), yes = button("Allow"), no = button("Cancel")
let title = "Allow remote debugging?", controlled = "Chrome is being controlled by automated test software"

let hit = barCloseButtons([bar([text(controlled), button("Turn off in settings"), x])])
expect("bar: only its X", hit.count == 1 && hit[0] as? Fake === x)
for t in barTexts { expect("bar text", barCloseButtons([bar([text(t), x])]).count == 1) }
expect("debugging bar left alone", barCloseButtons([bar([text("\"Tool\" started debugging this browser"), no, x])]).isEmpty)
expect("longer text left alone", barCloseButtons([bar([text(controlled + "."), x])]).isEmpty)
expect("two X buttons left alone", barCloseButtons([bar([text(controlled), x, button("Close")])]).isEmpty)
expect("text in a page left alone", barCloseButtons([Fake("AXWindow", "", [Fake("AXWebArea", [
    Fake("AXGroup", sub: "AXApplicationAlertDialog", [text(controlled), x])])])]).isEmpty)

expect("box: only Allow", allowBox([box(title, [no, yes])])?.allow as? Fake === yes)
expect("box: title as text", allowBox([box("", [text(title), no, yes])])?.allow as? Fake === yes)
expect("box: as a sheet", allowBox([Fake("AXWindow", "Page", [Fake("AXSheet", title, [no, yes])])])?.allow as? Fake === yes)
expect("camera prompt left alone", allowBox([box("", [text("example.com wants to use your camera"), no, yes])]) == nil)
expect("other title left alone", allowBox([box("Let DevTools edit files?", [text(title), no, yes])]) == nil)
expect("popup page with that title left alone", allowBox([Fake("AXWindow", title, [Fake("AXWebArea", [no, yes])])]) == nil)
expect("no Cancel left alone", allowBox([box(title, [yes])]) == nil)
expect("two Allow buttons left alone", allowBox([box(title, [no, yes, button("Allow")])]) == nil)
expect("bar is not a box", allowBox([bar([text(controlled), x])]) == nil)
exit(bad == 0 ? 0 : 1)
