// Puts text in this console's own input queue, waits until the program has read it, then presses Enter.
// Text and Enter must not arrive together: Hermes' prompt would take that for a paste and not send it.
// Only C# 5, because Windows PowerShell 5.1 compiles this.
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Threading;

namespace MatrixEnabler {
    public sealed class Typeahead {
        const ushort KeyEvent = 1;

        [StructLayout(LayoutKind.Explicit, CharSet = CharSet.Unicode)]
        struct InputRecord {
            [FieldOffset(0)] public ushort EventType;
            [FieldOffset(4)] public int KeyDown;
            [FieldOffset(8)] public ushort RepeatCount;
            [FieldOffset(10)] public ushort VirtualKey;
            [FieldOffset(12)] public ushort ScanCode;
            [FieldOffset(14)] public char Char;
            [FieldOffset(16)] public uint ControlKeys;
        }

        [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
        static extern IntPtr CreateFileW(string name, uint access, uint share, IntPtr security, uint create, uint flags, IntPtr template);
        [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
        static extern bool WriteConsoleInputW(IntPtr console, InputRecord[] records, uint count, out uint written);
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern bool GetNumberOfConsoleInputEvents(IntPtr console, out uint count);
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern bool FlushConsoleInputBuffer(IntPtr console);
        [DllImport("kernel32.dll")]
        static extern bool CloseHandle(IntPtr handle);

        readonly IntPtr console;
        readonly ManualResetEvent stop = new ManualResetEvent(false);
        Thread thread;
        volatile bool done;

        Typeahead() {
            console = CreateFileW("CONIN$", 0xC0000000, 3, IntPtr.Zero, 3, 0, IntPtr.Zero);
            if (console == new IntPtr(-1)) throw new Win32Exception();
        }

        void Write(string text) {
            InputRecord[] r = new InputRecord[text.Length * 2];
            for (int i = 0; i < r.Length; i++) {
                r[i].EventType = KeyEvent;
                r[i].KeyDown = i % 2 == 0 ? 1 : 0;
                r[i].RepeatCount = 1;
                r[i].Char = text[i / 2];
                if (text[i / 2] == '\r') { r[i].VirtualKey = 0x0D; r[i].ScanCode = 0x1C; }
            }
            uint written;
            if (!WriteConsoleInputW(console, r, (uint)r.Length, out written)) throw new Win32Exception();
        }

        void WaitAndPressEnter() {
            // Give up after a minute: then the text just waits in the prompt.
            for (int i = 0; i < 600 && !stop.WaitOne(100); i++) {
                uint left;
                if (!GetNumberOfConsoleInputEvents(console, out left)) return;
                if (left > 0) continue;
                if (stop.WaitOne(300)) return;
                try { Write("\r"); done = true; } catch (Win32Exception) { }
                return;
            }
        }

        public static Typeahead Start(string text) {
            Typeahead t = new Typeahead();
            t.Write(text);
            t.thread = new Thread(t.WaitAndPressEnter);
            t.thread.IsBackground = true;
            t.thread.Start();
            return t;
        }

        // Call when the program has ended. Text nobody read is dropped, so the shell does not run it.
        public void Stop() {
            stop.Set();
            thread.Join();
            if (!done) FlushConsoleInputBuffer(console);
            CloseHandle(console);
        }
    }
}
