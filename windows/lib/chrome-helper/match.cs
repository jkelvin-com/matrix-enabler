// Decides which two things in Chrome may be pressed. Everything else is ignored.
// Texts are copied from Chrome's own language files: English, Simplified Chinese, Traditional Chinese.
// Only C# 5, because Windows PowerShell 5.1 compiles this.
using System;
using System.Collections.Generic;

namespace MatrixEnabler {
    public interface INode {
        string Kind { get; }        // UI Automation control type, such as "Button"
        string Name { get; }
        IList<INode> Kids { get; }  // must give the same objects every time
    }

    public sealed class Hit {
        public INode Box, Button;
    }

    public static class Match {
        static readonly string[] BarTexts = {
            "Chrome is being controlled by automated test software",
            "\u81ea\u52a8\u6d4b\u8bd5\u8f6f\u4ef6\u6b63\u5728\u63a7\u5236 Chrome",
            "Chrome \u76ee\u524d\u53d7\u5230\u81ea\u52d5\u6e2c\u8a66\u8edf\u9ad4\u63a7\u5236" };
        static readonly string[] CloseNames = { "Close", "\u5173\u95ed", "\u95dc\u9589" };
        static readonly string[] BoxTitles = {
            "Allow remote debugging?",
            "\u8981\u5141\u8bb8\u8fdc\u7a0b\u8c03\u8bd5\u5417\uff1f",
            "\u5141\u8a31\u9060\u7aef\u5075\u932f\u55ce\uff1f" };
        static readonly string[] AllowNames = { "Allow", "\u5141\u8bb8", "\u5141\u8a31" };
        static readonly string[] CancelNames = { "Cancel", "\u53d6\u6d88" };

        static bool Has(string[] set, string s) { return Array.IndexOf(set, s) >= 0; }
        static bool Group(string kind) { return kind == "Pane" || kind == "Group" || kind == "Custom" || kind == "Window"; }

        // Buttons in one bar or box. Null if a web page, tab strip or toolbar is inside: then it is not a bar or a box.
        static List<INode> Buttons(INode top) {
            List<INode> found = new List<INode>();
            Queue<INode> queue = new Queue<INode>(top.Kids);
            for (int seen = 0; queue.Count > 0; seen++) {
                if (seen == 60) return null;
                INode n = queue.Dequeue();
                if (n.Kind == "Document" || n.Kind == "Tab" || n.Kind == "ToolBar") return null;
                if (n.Kind == "Button") found.Add(n);
                else if (Group(n.Kind)) foreach (INode k in n.Kids) queue.Enqueue(k);
            }
            return found;
        }

        static INode Only(List<INode> buttons, string[] names) {
            INode hit = null;
            foreach (INode b in buttons) {
                if (!Has(names, b.Name)) continue;
                if (hit != null) return null;
                hit = b;
            }
            return hit;
        }

        // The X of an automation bar. The "started debugging this browser" bar has other text and never matches.
        static Hit Bar(INode container) {
            List<INode> b = Buttons(container);
            if (b == null || Only(b, CancelNames) != null) return null;
            INode x = Only(b, CloseNames);
            return x == null ? null : new Hit { Box = container, Button = x };
        }

        // The remote debugging box: one Allow and one Cancel.
        static Hit Box(INode container) {
            List<INode> b = Buttons(container);
            if (b == null || Only(b, CancelNames) == null) return null;
            INode a = Only(b, AllowNames);
            return a == null ? null : new Hit { Box = container, Button = a };
        }

        static void Add(List<Hit> list, Hit hit) {
            foreach (Hit h in list) if (ReferenceEquals(h.Button, hit.Button)) return;
            list.Add(hit);
        }

        // Looks through one Chrome window. Only plain groups are entered, so web pages are never read.
        public static void Scan(INode window, List<Hit> bars, List<Hit> boxes) {
            int budget = 500;
            Walk(window, new List<INode>(), bars, boxes, ref budget);
        }

        static void Walk(INode n, List<INode> above, List<Hit> bars, List<Hit> boxes, ref int budget) {
            if (budget-- <= 0 || above.Count > 14) return;
            bool group = Group(n.Kind);
            if (group || n.Kind == "Text") {
                if (Has(BarTexts, n.Name) && above.Count > 0) {
                    // Start at the text or its named group and go up at most three steps, never as far as the window.
                    for (int i = 0; i < 4 && above.Count - i > 0; i++) {
                        INode at = i == 0 ? n : above[above.Count - i];
                        Hit h = Bar(at);
                        if (h != null) { Add(bars, h); break; }
                    }
                }
                if (Has(BoxTitles, n.Name)) {
                    for (int i = 0; i < 4 && above.Count - i >= 0; i++) {
                        INode at = i == 0 ? n : above[above.Count - i];
                        // Anything with another title, such as a normal browser window, is not the box.
                        if (at.Name.Length > 0 && !Has(BoxTitles, at.Name)) break;
                        Hit h = Box(at);
                        if (h != null) { Add(boxes, h); break; }
                    }
                }
            }
            if (!group) return;
            above.Add(n);
            foreach (INode k in n.Kids) Walk(k, above, bars, boxes, ref budget);
            above.RemoveAt(above.Count - 1);
        }
    }
}
