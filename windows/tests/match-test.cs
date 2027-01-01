// Checks the matching rules of lib/chrome-helper/match.cs on made-up windows.
using System.Collections.Generic;
using MatrixEnabler;

public sealed class Fake : INode {
    readonly string kind, name; readonly List<INode> kids;
    public Fake(string k, string n, params INode[] c) { kind = k; name = n; kids = new List<INode>(c); }
    public string Kind { get { return kind; } }
    public string Name { get { return name; } }
    public IList<INode> Kids { get { return kids; } }
}

public static class MatchTest {
    const string Bar = "Chrome is being controlled by automated test software", Title = "Allow remote debugging?";
    static readonly Fake X = B("Close"), Yes = B("Allow"), No = B("Cancel");
    static readonly List<string> bad = new List<string>();
    static Fake B(string n) { return new Fake("Button", n); }
    static Fake T(string n) { return new Fake("Text", n); }
    static Fake P(params INode[] c) { return new Fake("Pane", "", c); }
    static Fake Named(string n, params INode[] c) { return new Fake("Pane", n, c); }
    // A browser window: its own X in the title bar, tabs, a toolbar, then bars, then the page.
    static Fake Browser(params INode[] c) {
        List<INode> k = new List<INode> { new Fake("Tab", "", B("Close")), new Fake("ToolBar", "", B("Reload")) };
        k.AddRange(c);
        k.Add(new Fake("Document", "Page", T(Bar), T(Title), B("Allow"), B("Cancel"), B("Close")));
        return new Fake("Window", "Page - Google Chrome", new Fake("TitleBar", "", B("Close")), P(k.ToArray()));
    }
    static void Expect(string what, Fake window, Fake bar, Fake box) {
        List<Hit> bars = new List<Hit>(), boxes = new List<Hit>();
        Match.Scan(window, bars, boxes);
        bool ok = bars.Count == (bar == null ? 0 : 1) && boxes.Count == (box == null ? 0 : 1)
            && (bar == null || ReferenceEquals(bars[0].Button, bar)) && (box == null || ReferenceEquals(boxes[0].Button, box));
        if (!ok) bad.Add(what);
    }
    public static string[] Run() {
        Expect("plain window", Browser(), null, null);
        Expect("bar: only its X", Browser(P(P(T(Bar), B("Turn off in settings"), X))), X, null);
        Expect("bar: named group", Browser(P(Named(Bar, T(Bar), X))), X, null);
        Expect("bar: text one group deeper", Browser(P(P(P(T(Bar)), X))), X, null);
        Expect("bar: Simplified Chinese", Browser(P(P(T("\u81ea\u52a8\u6d4b\u8bd5\u8f6f\u4ef6\u6b63\u5728\u63a7\u5236 Chrome"), new Fake("Button", "\u5173\u95ed")))) , null, null, 1);
        Expect("debugging bar left alone", Browser(P(P(T("\"Tool\" started debugging this browser"), No, X))), null, null);
        Expect("bar with Cancel left alone", Browser(P(P(T(Bar), No, X))), null, null);
        Expect("longer text left alone", Browser(P(P(T(Bar + "."), X))), null, null);
        Expect("two X left alone", Browser(P(P(T(Bar), X, B("Close")))), null, null);
        Expect("text without an X", Browser(P(P(T(Bar)))), null, null);
        Expect("box: own window", new Fake("Window", Title, new Fake("TitleBar", "", B("Close")), P(T(Title), No, Yes)), null, Yes);
        Expect("box: title as text", new Fake("Window", "", P(P(T(Title)), P(No, Yes))), null, Yes);
        Expect("box: inside the browser window", Browser(Named(Title, P(No, Yes))), null, Yes);
        Expect("camera prompt left alone", new Fake("Window", "", P(T("example.com wants to use your camera"), No, Yes)), null, null);
        Expect("other title left alone", new Fake("Window", "Let DevTools edit files?", T(Title), No, Yes), null, null);
        Expect("page with that title left alone", new Fake("Window", Title, P(new Fake("Document", Title, No, Yes))), null, null);
        Expect("no Cancel left alone", new Fake("Window", Title, P(Yes)), null, null);
        Expect("two Allow left alone", new Fake("Window", Title, P(No, Yes, B("Allow"))), null, null);
        Expect("bar and box together", Browser(P(P(T(Bar), X)), Named(Title, No, Yes)), X, Yes);
        return bad.ToArray();
    }
    static void Expect(string what, Fake window, Fake a, Fake b, int bars) {
        List<Hit> x = new List<Hit>(), y = new List<Hit>();
        Match.Scan(window, x, y);
        if (x.Count != bars || y.Count != 0) bad.Add(what);
    }
}
