// Watches Google Chrome's windows and presses the two buttons that match.cs allows.
// Only C# 5, because Windows PowerShell 5.1 compiles this.
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Automation;

namespace MatrixEnabler {
    sealed class Element : INode {
        internal readonly AutomationElement El;
        IList<INode> kids;
        internal Element(AutomationElement el) { El = el; }
        public string Kind { get { return El.Cached.ControlType.ProgrammaticName.Replace("ControlType.", ""); } }
        public string Name { get { return El.Cached.Name ?? ""; } }
        public IList<INode> Kids {
            get {
                if (kids != null) return kids;
                kids = new List<INode>();
                // One call per level brings the type and name of every child along.
                using (Want().Activate())
                    foreach (AutomationElement e in El.FindAll(TreeScope.Children, Condition.TrueCondition)) kids.Add(new Element(e));
                return kids;
            }
        }
        static CacheRequest Want() {
            CacheRequest c = new CacheRequest();
            c.Add(AutomationElement.NameProperty);
            c.Add(AutomationElement.ControlTypeProperty);
            c.TreeFilter = Automation.ControlViewCondition;
            return c;
        }
        internal static Element FromWindow(IntPtr h) {
            using (Want().Activate()) return new Element(AutomationElement.FromHandle(h));
        }
    }

    public static class Watch {
        delegate bool EnumProc(IntPtr h, IntPtr p);
        [StructLayout(LayoutKind.Sequential)] struct Rect { public int L, T, R, B; }
        [StructLayout(LayoutKind.Sequential)] struct Point { public int X, Y; }

        [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc f, IntPtr p);
        [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
        [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassNameW(IntPtr h, StringBuilder s, int n);
        [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out Rect r);
        [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
        [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(Point p);
        [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h, uint kind);
        [DllImport("user32.dll")] static extern bool GetCursorPos(out Point p);
        [DllImport("user32.dll")] static extern bool SetCursorPos(int x, int y);
        [DllImport("user32.dll")] static extern void mouse_event(uint flags, uint x, uint y, uint data, UIntPtr extra);
        [DllImport("user32.dll")] static extern IntPtr SetThreadDpiAwarenessContext(IntPtr c);

        static readonly Dictionary<uint, bool> isChrome = new Dictionary<uint, bool>();
        static string logFile;

        static void Log(string s) {
            try {
                if (File.Exists(logFile) && new FileInfo(logFile).Length > 200000) File.Delete(logFile);
                File.AppendAllText(logFile, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " " + s + Environment.NewLine);
            } catch (IOException) { } catch (UnauthorizedAccessException) { }
        }

        // Google Chrome only, not other programs that are built on the same engine.
        static bool IsChrome(uint pid) {
            bool yes;
            if (isChrome.TryGetValue(pid, out yes)) return yes;
            try {
                using (Process p = Process.GetProcessById((int)pid))
                    yes = p.ProcessName == "chrome" && p.MainModule.FileVersionInfo.ProductName == "Google Chrome";
            } catch (ArgumentException) { } catch (InvalidOperationException) { } catch (Win32Exception) { }
            if (isChrome.Count > 200) isChrome.Clear();
            isChrome[pid] = yes;
            return yes;
        }

        static List<IntPtr> Windows(StringBuilder signature) {
            List<IntPtr> found = new List<IntPtr>();
            StringBuilder name = new StringBuilder(64);
            EnumWindows(delegate(IntPtr h, IntPtr unused) {
                uint pid; Rect r;
                if (!IsWindowVisible(h) || IsIconic(h) || GetClassNameW(h, name, 64) == 0) return true;
                if (!name.ToString().StartsWith("Chrome_WidgetWin_", StringComparison.Ordinal)) return true;
                GetWindowThreadProcessId(h, out pid);
                if (!IsChrome(pid) || !GetWindowRect(h, out r)) return true;
                found.Add(h);
                signature.Append(h).Append(' ').Append(r.L).Append(' ').Append(r.T).Append(' ').Append(r.R).Append(' ').Append(r.B).Append(';');
                return true;
            }, IntPtr.Zero);
            return found;
        }

        static void Scan(List<IntPtr> windows, List<Hit> bars, List<Hit> boxes) {
            foreach (IntPtr h in windows) {
                try { Match.Scan(Element.FromWindow(h), bars, boxes); }
                catch (ElementNotAvailableException) { }   // it closed while we looked
                catch (COMException) { }
                catch (TimeoutException) { }
            }
        }

        static bool Press(INode button) {
            try {
                object pattern;
                if (!((Element)button).El.TryGetCurrentPattern(InvokePattern.Pattern, out pattern)) return false;
                ((InvokePattern)pattern).Invoke();
                return true;
            } catch (ElementNotAvailableException) { return false; }
            catch (ElementNotEnabledException) { return false; }
            catch (InvalidOperationException) { return false; }
            catch (COMException) { return false; }
        }

        // A real click, only if it would land on this very box. Then the pointer goes back.
        static bool Click(Hit hit) {
            try {
                AutomationElement box = ((Element)hit.Box).El;
                System.Windows.Rect b = ((Element)hit.Button).El.Current.BoundingRectangle, a = box.Current.BoundingRectangle;
                if (b.IsEmpty || a.IsEmpty || !a.Contains(b)) return false;
                Point p, before;
                p.X = (int)(b.X + b.Width / 2); p.Y = (int)(b.Y + b.Height / 2);
                IntPtr under = GetAncestor(WindowFromPoint(p), 2), mine = IntPtr.Zero;
                for (AutomationElement e = box; e != null && mine == IntPtr.Zero; e = TreeWalker.RawViewWalker.GetParent(e))
                    mine = new IntPtr(e.Current.NativeWindowHandle);
                if (mine == IntPtr.Zero || under != GetAncestor(mine, 2)) return false;
                GetCursorPos(out before);
                SetCursorPos(p.X, p.Y); Thread.Sleep(300);
                mouse_event(2, 0, 0, 0, UIntPtr.Zero); Thread.Sleep(90);
                mouse_event(4, 0, 0, 0, UIntPtr.Zero); Thread.Sleep(300);
                SetCursorPos(before.X, before.Y);
                return true;
            } catch (ElementNotAvailableException) { return false; }
            catch (COMException) { return false; }
        }

        static void Loop(bool closeBar, bool allow, EventWaitHandle stop) {
            // Real pixels on every screen, so a click lands where the button is. Missing before Windows 10 1607.
            try { SetThreadDpiAwarenessContext(new IntPtr(-4)); } catch (EntryPointNotFoundException) { }
            string last = "";
            DateTime closeLook = DateTime.MinValue, next = DateTime.MinValue;
            int boxTries = 0, barTries = 0;
            Log("started, close-bar=" + closeBar + " allow=" + allow);
            while (!stop.WaitOne(1000)) {
                DateTime now = DateTime.UtcNow;
                StringBuilder sig = new StringBuilder();
                List<IntPtr> windows = Windows(sig);
                // A new box is a new window or moves one, so look every second for 4 s after a change, else every 5 s.
                if (sig.ToString() != last) {
                    last = sig.ToString();
                    if (now.AddSeconds(4) > closeLook) closeLook = now.AddSeconds(4);
                    if (boxTries < 6 && barTries < 6) next = now;
                }
                if (windows.Count == 0 || now < next) continue;
                next = now.AddSeconds(now < closeLook ? 0.9 : 4.9);

                List<Hit> bars = new List<Hit>(), boxes = new List<Hit>();
                Scan(windows, bars, boxes);
                if (allow && boxes.Count > 0) {
                    boxTries++;
                    closeLook = now.AddSeconds(30);   // the bar follows soon after
                    // Chrome ignores a press in the first moment. Ask politely twice, then use the mouse.
                    Thread.Sleep(600);
                    if (boxTries <= 2) Log(Press(boxes[0].Button) ? "pressed Allow" : "Allow could not be pressed");
                    else Log(Click(boxes[0]) ? "clicked Allow" : "Allow box is covered, not clicked");
                    if (boxTries > 5) next = now.AddSeconds(30);   // will not clear: do not keep taking the mouse
                } else boxTries = 0;
                if (closeBar && bars.Count > 0) {
                    barTries++;
                    int pressed = 0;
                    foreach (Hit h in bars) if (Press(h.Button)) pressed++;
                    Log("closed the automation bar (" + pressed + " of " + bars.Count + ")");
                    if (barTries > 5) next = now.AddSeconds(60);
                } else barTries = 0;
            }
            Log("stopped");
        }

        static void OnOwnThread(ThreadStart work) {
            Exception bad = null;
            Thread t = new Thread(delegate() { try { work(); } catch (Exception e) { bad = e; } });
            t.SetApartmentState(ApartmentState.MTA);   // UI Automation wants this
            t.Start(); t.Join();
            if (bad != null) throw new InvalidOperationException(bad.ToString());
        }

        public static void Run(bool closeBar, bool allow, string log) {
            logFile = log;
            bool first, made;
            using (EventWaitHandle stop = new EventWaitHandle(false, EventResetMode.ManualReset, @"Local\matrix-enabler-chrome-stop", out made))
            using (Mutex one = new Mutex(false, @"Local\matrix-enabler-chrome", out first)) {
                if (!first) return;   // already running
                OnOwnThread(delegate { Loop(closeBar, allow, stop); });
            }
        }

        public static void Check() {
            OnOwnThread(delegate {
                List<IntPtr> windows = Windows(new StringBuilder());
                List<Hit> bars = new List<Hit>(), boxes = new List<Hit>();
                Scan(windows, bars, boxes);   // warm up
                bars.Clear(); boxes.Clear();
                TimeSpan cpu = Process.GetCurrentProcess().TotalProcessorTime;
                Stopwatch t = Stopwatch.StartNew();
                Scan(windows, bars, boxes);
                Console.WriteLine("Chrome windows: {0}, automation bars: {1}, Allow boxes: {2}, {3:0.0} ms CPU, {4} ms elapsed",
                    windows.Count, bars.Count, boxes.Count, (Process.GetCurrentProcess().TotalProcessorTime - cpu).TotalMilliseconds, t.ElapsedMilliseconds);
            });
        }
    }
}
