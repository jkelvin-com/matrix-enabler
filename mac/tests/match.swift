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

// Geometry: a 1710 x 1112 screen with a second one on its left.
let main1 = CGRect(x: 0, y: 0, width: 1710, height: 1112), left = CGRect(x: -1920, y: 0, width: 1920, height: 1080)
let centred = CGRect(x: 604, y: 345, width: 448, height: 240), parked = CGRect(x: -224, y: 30, width: 448, height: 240)
let thumb = CGRect(x: 20, y: 200, width: 120, height: 64), page = CGRect(x: 200, y: 40, width: 1200, height: 900)
expect("centred box is settled", settled(centred, [main1]))
expect("half off screen is parked", !settled(parked, [main1]))
expect("across two screens is parked", !settled(parked, [main1, left]))
expect("second screen is settled", settled(centred.offsetBy(dx: -1500, dy: 0), [main1, left]))
expect("thumbnail is parked", !settled(thumb, [main1]))
expect("no screen, not settled", !settled(centred, []))
expect("top edge of the largest window", topEdge([thumb, parked, centred, page], box: parked, [main1]) == CGPoint(x: 800, y: 44))
expect("never the box itself", topEdge([centred], box: centred, [main1]) == nil)
expect("no settled window, no click", topEdge([thumb, parked], box: parked, [main1]) == nil)
exit(bad == 0 ? 0 : 1)
