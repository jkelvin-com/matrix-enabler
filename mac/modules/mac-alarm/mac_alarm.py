#!/usr/bin/python3
"""One-time alarm: the Mac rings and calls you aloud until you answer.

  mac_alarm.py set <ISO time | HH:MM | 8am> [--level wake|attention|warning] [--label TEXT] [--volume 1-100]
  mac_alarm.py now [--level ...] [--label TEXT] [--volume 1-100]     rings at once, level warning
  mac_alarm.py event <time of the event> --label "Your event" [--wake-before 120] [--attention-before 60]
  mac_alarm.py list | cancel <alarm or event id | all> | stop (you are awake) | test --silent

Each alarm is one LaunchAgent (local.matrix-enabler.alarm.<id>) that runs `_ring <id>` and removes itself afterwards.
launchd starts it again if it crashes or is killed; volume.json then still holds YOUR volume.
An event is a wake alarm 2 h before and an attention alarm 1 h before. Stopping the wake alarm does not prove that you
stayed awake, so the attention alarm rings too, unless the command in the setting `awake` finds a sign of you.
It plays straight to the built-in speakers. The default output device is never changed.
Settings, all optional, in mac-alarm/settings.json in the Hermes folder:
  notify      a Hermes delivery target such as "telegram": also send a message when it rings (uses `hermes send`)
  voice       a command as a list, called with <text file> <output.mp3>, instead of the Mac's own voice
  awake       a command as a list, called with an epoch time, that prints a JSON list [[epoch, what you did], ...]
              since then: a sign that you are up keeps the second alarm of an event silent
  not_a_call  more bundle ids that use the microphone without being a call, for example a screen sharing app
MAC_ALARM_DRY=<folder> swaps sound, volume, messages, dialog and launchd for files in that folder.
"""
import argparse
import array
import ctypes
import datetime as dt
import fcntl
import json
import math
import os
import plistlib
import re
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import wave

HERMES = os.environ.get("HERMES_HOME") or os.path.expanduser("~/.hermes")
DRY = os.environ.get("MAC_ALARM_DRY")
HOME = DRY or os.path.join(HERMES, "mac-alarm")
AGENTS = os.path.join(DRY, "agents") if DRY else os.path.expanduser("~/Library/LaunchAgents")
PREFIX = "local.matrix-enabler.alarm-dry." if DRY else "local.matrix-enabler.alarm."
VOLUME, STOP, LOCK, STATUS = (os.path.join(HOME, n) for n in ("volume.json", "stop.json", "ring.lock", "ringing.json"))
TONE = os.path.join(HOME, "tone.wav")
T = {
    "limit": 900,          # seconds of ringing before giving up
    "late": 1800,          # the Mac was off or asleep: still ring when at most this late
    "hold_talk": 600,      # longest wait for a talk with Hermes before the first ring
    "pause_talk": 45,      # longest pause for a talk once it is ringing
    "hold_call": 10800,    # longest wait for a live call, then only a message
    "quiet": 5,            # seconds without talk that count as a quiet moment
    "call_quiet": 20,      # the same after a live call
    "gap": 3.5,            # pause between two rounds
    "poll": 1.0,
    "settle": 300,         # a sign this soon after stopping the wake alarm does not show you stayed awake
    "ask": 30,             # while an attention alarm waits for a talk or call: look again for signs of you this often
}
if DRY:
    T.update(json.loads(os.environ.get("MAC_ALARM_TUNE", "{}")))


def log(*words):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + "[%d] " % os.getpid() + " ".join(map(str, words))
    try:
        with open(os.path.join(HOME, "alarm.log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def setting(name, default):
    value = (load(os.path.join(HOME, "settings.json")) or {}).get(name)
    return value if isinstance(value, type(default)) else default


def save(path, data):
    tmp = "%s.%d.%d.tmp" % (path, os.getpid(), threading.get_ident())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def remove(path):
    try:
        os.unlink(path)
    except OSError:
        pass


# ── CoreAudio, read and set through ctypes (opens no stream, needs no permission) ──
class _Address(ctypes.Structure):
    _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]


_libs = {}


def _lib(name):
    if name not in _libs:
        _libs[name] = ctypes.CDLL("/System/Library/Frameworks/%s.framework/%s" % (name, name))
    return _libs[name]


def _where(selector, scope):
    return _Address(int.from_bytes(selector, "big"), int.from_bytes(scope, "big"), 0)


def ca_get(obj, selector, size=4, scope=b"glob"):
    where, buf, length = _where(selector, scope), ctypes.create_string_buffer(size), ctypes.c_uint32(size)
    status = _lib("CoreAudio").AudioObjectGetPropertyData(ctypes.c_uint32(obj), ctypes.byref(where), ctypes.c_uint32(0),
                                                          None, ctypes.byref(length), buf)
    return None if status else buf.raw[:length.value]


def ca_set(obj, selector, raw, scope=b"outp"):
    where = _where(selector, scope)
    return _lib("CoreAudio").AudioObjectSetPropertyData(ctypes.c_uint32(obj), ctypes.byref(where), ctypes.c_uint32(0),
                                                        None, ctypes.c_uint32(len(raw)), ctypes.create_string_buffer(raw, len(raw)))


def ca_int(obj, selector, scope=b"glob"):
    raw = ca_get(obj, selector, 4, scope)
    return struct.unpack("<I", raw)[0] if raw and len(raw) == 4 else None


def ca_ids(selector):
    raw = ca_get(1, selector, 8192)
    return struct.unpack("<%dI" % (len(raw) // 4), raw) if raw else ()


def ca_text(obj, selector):
    raw = ca_get(obj, selector, 8)
    ref = struct.unpack("<Q", raw)[0] if raw and len(raw) == 8 else 0
    if not ref:
        return ""
    cf, buf = _lib("CoreFoundation"), ctypes.create_string_buffer(1024)
    cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    ok = cf.CFStringGetCString(ref, buf, 1024, 0x08000100)
    cf.CFRelease(ref)
    return buf.value.decode("utf-8", "replace") if ok else ""


def speakers():
    """(device id, uid) of the built-in speakers, (None, None) when there are none."""
    for dev in ca_ids(b"dev#"):
        uid = ca_text(dev, b"uid ")
        if uid == "BuiltInSpeakerDevice":
            return dev, uid
    return None, None


# ── who is talking ──
# Not calls: Siri, screen recording and screen sharing that capture the Mac's sound.
NOT_A_CALL = ("com.remio.", "com.apple.")
# ... except these Apple ones.
APPLE_CALLS = ("com.apple.avconferenced", "com.apple.FaceTime", "com.apple.WebKit", "com.apple.Safari",
               "com.apple.TelephonyUtilities")
# A talk with an assistant: wait for it, but not for ever.
ASSISTANTS = ("com.nousresearch.", "com.anthropic.", "com.openai.")


def sort_out(procs, table, cli_pids):
    """procs: [(pid, bundle, mic, sound)]. table: {pid: (ppid, command)}. cli_pids: terminal Hermes sessions.
    Returns (other app holding the mic or None, assistant holding it or None, Hermes mic open, Hermes playing)."""
    call = assistant = None
    mic = playing = False
    for pid, bundle, has_mic, has_sound in procs:
        line, p = [], pid
        while p in table and p > 1 and len(line) < 12:
            line.append(p)
            p = table[p][0]
        command = table.get(pid, (0, ""))[1]
        program = command.split(" ")[0]
        helper = program.endswith("/vpmic")
        if any(p in cli_pids for p in line) or helper or "/.hermes/" in program or HERMES + "/" in program:
            mic = mic or has_mic
            # vpmic always holds an output too (echo cancelling), that is not a reply being played
            playing = playing or (has_sound and not helper and any(p in cli_pids for p in line))
        elif not has_mic:
            continue
        elif bundle.startswith(ASSISTANTS):
            assistant = bundle
        elif bundle.startswith(APPLE_CALLS) or not bundle.startswith(NOT_A_CALL + tuple(setting("not_a_call", []))):
            call = bundle or command[:60] or "pid %d" % pid
    return call, assistant, mic, playing


def told_talk(state, now):
    """Talk, as the voice-state plugin of a terminal session tells it. An open mic nobody talks into is not a talk."""
    if not state.get("mode"):
        return None
    if state.get("speaking"):
        return "you are speaking to Hermes"
    if state.get("playing"):
        return "Hermes is speaking"
    if state.get("processing") or state.get("agent"):
        # A long silent job started by voice is not a talk.
        if now - state.get("voice_at", 0) < 120:
            return "Hermes is answering"
    return None


_MARK = re.compile(r"^(\S+ [\d:]+),\d+ .*?(Voice recording started|Voice recording stopped|Voice recording cancelled|WAV written)")


def guessed_talk(tail, mic, playing, now):
    """The same for a session without that plugin, from CoreAudio and the end of agent.log."""
    if playing:
        return "Hermes is speaking"
    last = None
    for line in tail.splitlines():
        m = _MARK.match(line)
        if m:
            last = (time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")), m.group(2))
    if last and last[1].endswith("cancelled"):
        return None
    if last and last[1] != "Voice recording started" and now - last[0] < 120:
        return "Hermes is answering"
    if mic and last and last[1] == "Voice recording started" and now - last[0] < 60:
        return "the microphone was just opened"
    return None


class Mac:
    """The real machine."""

    def busy(self):
        """('call', who), ('talk', what) or None. Reads only."""
        try:
            procs = []
            for obj in ca_ids(b"prs#"):
                mic, sound = ca_int(obj, b"piri"), ca_int(obj, b"piro")
                if mic or sound:
                    procs.append((ca_int(obj, b"ppid") or 0, ca_text(obj, b"pbid"), bool(mic), bool(sound)))
            now, cli = time.time(), set()
            for e in (load(HERMES + "/runtime/active_sessions.json") or {}).get("entries", []):
                if e.get("surface") == "cli":
                    cli.add(e.get("pid"))
            states = []
            folder = HERMES + "/state/voice"
            for name in os.listdir(folder) if os.path.isdir(folder) else ():
                s = load(os.path.join(folder, name)) if name.endswith(".json") else None
                if s and now - s.get("t", 0) < 15:
                    states.append(s)
            table = {}
            if procs:
                for row in subprocess.run(["/bin/ps", "-axo", "pid=,ppid=,command="], stdout=subprocess.PIPE, timeout=5,
                                          ).stdout.decode("utf-8", "replace").splitlines():
                    f = row.split(None, 2)
                    table[int(f[0])] = (int(f[1]), f[2] if len(f) > 2 else "")
            call, assistant, mic, playing = sort_out(procs, table, cli)
            if call:
                return "call", call
            for s in states:
                talk = told_talk(s, now)
                if talk:
                    return "talk", talk
            if cli - {s.get("pid") for s in states}:
                with open(HERMES + "/logs/agent.log", "rb") as f:
                    f.seek(max(0, os.fstat(f.fileno()).st_size - 200000))
                    talk = guessed_talk(f.read().decode("utf-8", "replace"), mic, playing, now)
                if talk:
                    return "talk", talk
            if assistant:
                return "talk", assistant
        except Exception as e:                                   # an alarm that rings beats one that fell silent
            log("busy check failed:", repr(e))
        return None

    def get_volume(self):
        dev = speakers()[0]
        raw = ca_get(dev, b"volm", 4, b"outp") if dev else None
        if not raw:
            return None
        return round(struct.unpack("<f", raw)[0], 4), ca_int(dev, b"mute", b"outp") or 0

    def set_volume(self, level=None, mute=None):
        dev = speakers()[0]
        if dev and level is not None:
            ca_set(dev, b"volm", struct.pack("<f", level))
        if dev and mute is not None:
            ca_set(dev, b"mute", struct.pack("<I", mute))

    def default_output(self):
        dev = ca_int(1, b"dOut")
        return ca_text(dev, b"uid ") if dev else ""

    PLAYER = """ObjC.import('AppKit');
function run(argv) {
  const s = $.NSSound.alloc.initWithContentsOfFileByReference(argv[0], true);
  if (s.isNil()) throw new Error('cannot read the clip');
  if (argv[1]) s.playbackDeviceIdentifier = argv[1];
  if (!s.play) throw new Error('cannot play');
  while (s.isPlaying) $.NSRunLoop.currentRunLoop.runUntilDate($.NSDate.dateWithTimeIntervalSinceNow(0.05));
}"""

    def players(self, path, text):
        """Commands to try in turn."""
        uid = speakers()[1]
        if path:
            yield ["/usr/bin/osascript", "-l", "JavaScript", "-e", self.PLAYER, path, uid or ""]
            yield ["/usr/bin/afplay", path]
        if text:
            dev = speakers()[0]
            yield ["/usr/bin/say"] + (["-a", str(dev)] if dev else []) + [text]

    def play(self, path, text, abort):
        """Play one clip to its end. Returns the reason when it was cut short."""
        for command in self.players(path, text):
            begun = time.time()
            proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            try:
                while proc.poll() is None:
                    why = abort()
                    if why:
                        return why
                    if time.time() - begun > 40:
                        break
                    time.sleep(0.1)
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
            if proc.returncode == 0 and time.time() - begun > 0.4:
                return None
            log("player failed:", command[0], proc.returncode, proc.stderr.read()[-200:])
        return None

    # An NSAlert, because "display dialog" has no Space key. Space or a click = awake, prints "false".
    DIALOG = ["-l", "JavaScript", "-e", """ObjC.import('AppKit');
function run(argv) {
  const app = $.NSApplication.sharedApplication;
  app.setActivationPolicy(0);                 // regular: only then can it get the keyboard
  const box = $.NSAlert.alloc.init;
  box.messageText = 'Alarm';
  box.informativeText = argv[0];
  const ok = box.addButtonWithTitle('I am awake (Space)');
  ok.keyEquivalent = ' ';
  box.window.level = 25;
  box.window.collectionBehavior = 1 | 256;
  app.activateIgnoringOtherApps(true);
  return box.runModal == 1000 ? 'false' : 'true';
}"""]

    def dialog(self, text):
        box = subprocess.Popen(["/usr/bin/osascript"] + self.DIALOG + [text], stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        # macOS keeps a background program's window without the keyboard, so hand it over for the Space key.
        subprocess.Popen(["/usr/bin/osascript", "-e", "delay 2", "-e", 'tell application "System Events" to set frontmost of '
                          "(first process whose unix id is %d) to true" % box.pid],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return box

    def tapped(self, proc):
        return proc.poll() == 0 and proc.stdout.read().strip() == b"false"

    def keep_awake(self):
        return subprocess.Popen(["/usr/bin/caffeinate", "-dimsu", "-w", str(os.getpid())])

    def message(self, text):
        target = setting("notify", "")
        if not target:
            return
        for _ in range(3):
            try:
                if subprocess.run(["hermes", "send", "--quiet", "--to", target, text], stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=40).returncode == 0:
                    return log("message sent:", text)
            except (OSError, subprocess.SubprocessError):
                pass
            time.sleep(3)
        log("message FAILED:", text)

    def speak_to_file(self, text, out):
        """The voice from the settings. True when a usable clip was made."""
        command = [os.path.expanduser(x) for x in setting("voice", [])]
        if not command:
            return False
        fd, src = tempfile.mkstemp(suffix=".txt")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            subprocess.run(command + [src, out], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=75)
            info = subprocess.run(["/usr/bin/afinfo", out], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10)
            m = re.search(rb"estimated duration: ([\d.]+)", info.stdout)
            return bool(m and float(m.group(1)) > 1)
        except (OSError, subprocess.SubprocessError):
            return False
        finally:
            remove(src)

    def say_to_file(self, text, out):
        try:
            return subprocess.run(["/usr/bin/say", "-o", out, text], timeout=30).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def signs(self, after):
        """What you did since then, as [[epoch, source], ...], asked from your own command. Raises when it fails."""
        command = [os.path.expanduser(x) for x in setting("awake", [])]
        if not command:
            return []
        p = subprocess.run(command + [repr(after)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=40)
        if p.returncode:
            raise RuntimeError(p.stderr.decode("utf-8", "replace").strip()[-200:])
        return json.loads(p.stdout.decode())

    def launchctl(self, *args):
        p = subprocess.run(["/bin/launchctl"] + list(args), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return p.returncode, p.stdout.decode("utf-8", "replace")


class Dry(Mac):
    """Stands in for the machine: world.json holds the room, events.log what would have happened."""

    def note(self, *words):
        with open(os.path.join(DRY, "events.log"), "a", encoding="utf-8") as f:
            f.write("%.2f %s\n" % (time.time(), " ".join(map(str, words))))

    def world(self, **change):
        # The volume lives in its own file, so a test and the ringer never overwrite each other.
        path = os.path.join(DRY, "world.json")
        w = load(path) or {}
        if change:
            w.update(change)
            save(path, w)
        return w

    def busy(self):
        b = self.world().get("busy")
        return tuple(b) if b else None

    def get_volume(self):
        v = load(os.path.join(DRY, "speaker.json")) or {"v": 0.3, "m": 0}
        return v["v"], v["m"]

    def set_volume(self, level=None, mute=None):
        v, m = self.get_volume()
        save(os.path.join(DRY, "speaker.json"), {"v": v if level is None else level, "m": m if mute is None else mute})
        self.note("volume", level, mute)

    def default_output(self):
        return "AirPods"

    def play(self, path, text, abort):
        v, m = self.get_volume()
        self.note("play", os.path.basename(path) if path else "say", "at", v, "mute", m)
        end = time.time() + self.world().get("clip", 0.3)
        while time.time() < end:
            why = abort()
            if why:
                return why
            time.sleep(0.02)
        return None

    def dialog(self, text):
        self.note("dialog", text)
        return subprocess.Popen(["/bin/sleep", "60"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)

    def tapped(self, proc):
        return bool(self.world().get("tapped"))

    def keep_awake(self):
        return None

    def message(self, text):
        self.note("message", text)

    def signs(self, after):
        self.note("signs")
        if self.world().get("signs") == "broken":
            raise RuntimeError("broken")
        return [s for s in self.world().get("signs", []) if s[0] > after]

    def speak_to_file(self, text, out):
        if not self.world().get("voice", True):
            return False
        with open(out, "w") as f:
            f.write(text)
        return True

    say_to_file = speak_to_file

    def launchctl(self, *args):
        if os.environ.get("MAC_ALARM_REAL_LAUNCHD"):
            return Mac.launchctl(self, *args)
        self.note("launchctl", *args)
        return 0, ""


mac = Dry() if DRY else Mac()


# ── alarms on disk: <id>.json is written once by set, <id>.run.json by the ringer only ──
def alarm_path(aid, ext=".json"):
    return os.path.join(HOME, "alarms", aid + ext)


def epoch(alarm):
    return time.mktime(time.strptime(alarm["due"], "%Y-%m-%dT%H:%M:%S"))


def alarms():
    found = []
    folder = os.path.join(HOME, "alarms")
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
        if name.endswith(".json") and not name.endswith(".run.json"):
            a = load(os.path.join(folder, name))
            if a:
                a["at"] = epoch(a)
                found.append(a)
    return sorted(found, key=lambda a: a["at"])


# ── events: events/<id>.json links the two alarms. "since" = when you stopped the wake alarm, or when the event
#    was set if it has none. Without "since" nothing can show that you are up, so the attention alarm rings. ──
def event_path(eid):
    return os.path.join(HOME, "events", eid + ".json")


def event_time(alarm):
    return epoch({"due": alarm["event"]["at"]})


def note_stop(t):
    """Something was stopped at t: remember it for every event whose wake alarm had started by then."""
    folder = os.path.join(HOME, "events")
    for name in os.listdir(folder) if os.path.isdir(folder) else ():
        e = load(os.path.join(folder, name)) if name.endswith(".json") else None
        if e and e.get("wake_at") and e["wake_at"] <= t and not e.get("since"):
            e["since"] = t
            save(os.path.join(folder, name), e)


NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve".split()


def away(minutes):
    """The lead time in words, to the nearest 5 minutes from 10 up."""
    minutes = int(round(minutes))
    if minutes >= 10:
        minutes = int(5 * round(minutes / 5.0))
    if minutes < -5:
        return "has already started"
    if minutes < 2:
        return "is starting now"
    hours, rest = divmod(minutes, 60)
    words = []
    if hours:
        words.append("%s hour%s" % (NUMBERS[hours] if hours <= 12 else hours, "" if hours == 1 else "s"))
    if rest:
        words.append("%d minutes" % rest)
    return "is %s away" % " and ".join(words)


def point(alarm, now=None):
    """The main point: what the alarm is about."""
    e = alarm.get("event")
    if not e:
        return alarm["label"]
    if alarm["kind"] == "wake":
        return "%s at %s" % (e["label"], e["at"][11:16])
    return "%s %s" % (e["label"], away((event_time(alarm) - (now or epoch(alarm))) / 60.0))


def parse_time(text, now=None):
    now = now or dt.datetime.now()
    m = re.match(r"^(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?$", text.strip().lower())
    if m:
        h, minute = int(m.group(1)), int(m.group(2) or 0)
        if m.group(3):
            if not 1 <= h <= 12:
                raise ValueError("not a time: " + text)
            h = h % 12 + (12 if m.group(3) == "pm" else 0)
        elif m.group(2) is None:
            raise ValueError("write HH:MM or 8am: " + text)
        due = now.replace(hour=h, minute=minute, second=0, microsecond=0)
        return due if due > now else due + dt.timedelta(days=1)
    if not re.search(r"\d[T ]\d", text):
        raise ValueError("give the time too, not only the date: " + text)
    due = dt.datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    if due.tzinfo:
        due = due.astimezone().replace(tzinfo=None)
    if due <= now:
        raise ValueError("that time has passed: " + text)
    return due.replace(microsecond=0)


LEVELS = {"wake": "Wake up", "attention": "Attention", "warning": "Warning"}


def spoken(alarm, now=None):
    """The level word twice, then the main point, all said twice."""
    label = alarm["label"] if alarm["kind"] == "wake" else point(alarm, now)
    label = label.strip().rstrip(".")
    word = LEVELS.get(alarm["kind"], "Warning")
    points = ["%s, %s" % (word, word.lower())]
    if alarm["kind"] == "wake":
        points.append("It's " + time.strftime("%I:%M %p", time.localtime(epoch(alarm))).lstrip("0"))
    if label or alarm["kind"] != "wake":
        points.append(label or "Please check your Mac")
    text = ". ".join(points) + "."
    return text + " " + text


def make_tone():
    """A low bell, struck three times, 6.4 s. Put your own tone.wav in the folder to change it."""
    if os.path.exists(TONE):
        return
    rate, out = 44100, array.array("h")
    wave_at = [sum(loud * math.sin(2 * math.pi * freq * i / rate) for freq, loud in ((196, 1), (392, 0.42), (588, 0.19)))
               for i in range(rate)]                      # whole hertz, so one second repeats without a seam
    for strike in (2.0, 2.0, 2.4):
        for i in range(int(rate * strike)):
            at = i / rate
            out.append(int(20000 * min(1.0, at / 0.03) * math.exp(-at / 0.76) * wave_at[i % rate]))
    if sys.byteorder == "big":
        out.byteswap()
    tmp = "%s.%d.tmp" % (TONE, os.getpid())
    with wave.open(tmp, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(out.tobytes())
    os.replace(tmp, TONE)


def make_clip(alarm, maker, ext):
    """Made under another name first, so the ringer never picks up half a clip."""
    final = alarm_path(alarm["id"], ext)
    tmp = alarm_path(alarm["id"], ".part" + ext)
    good = maker(spoken(alarm), tmp)
    if good and os.path.exists(alarm_path(alarm["id"])):
        os.replace(tmp, final)
    else:
        remove(tmp)
    return good


def clip(aid):
    for ext in (".mp3", ".aiff"):
        if os.path.exists(alarm_path(aid, ext)):
            return alarm_path(aid, ext)
    return None


# ── launchd ──
def plist_path(aid):
    return os.path.join(AGENTS, PREFIX + aid + ".plist")


def domain():
    return "gui/%d" % os.getuid()


def schedule(alarm):
    due = dt.datetime.fromtimestamp(epoch(alarm))
    # The minute itself and two more tries, in case the first start was lost.
    times = [due + dt.timedelta(minutes=n) for n in (0, 1, 3)]
    job = {
        "Label": PREFIX + alarm["id"],
        "ProgramArguments": ["/usr/bin/python3", os.path.abspath(__file__), "_ring", alarm["id"]],
        "RunAtLoad": True,                                # a login after the time has passed; `now`
        "StartCalendarInterval": [{"Month": t.month, "Day": t.day, "Hour": t.hour, "Minute": t.minute} for t in times],
        "KeepAlive": {"SuccessfulExit": False},           # crashed or killed: start again
        "ThrottleInterval": 5,
        "ProcessType": "Interactive",
        "LimitLoadToSessionType": "Aqua",
        "StandardOutPath": os.path.join(HOME, "launchd.log"),
        "StandardErrorPath": os.path.join(HOME, "launchd.log"),
    }
    # launchd knows neither where hermes is nor which Hermes folder is used.
    job["EnvironmentVariables"] = {k: v for k, v in os.environ.items()
                                   if k in ("PATH", "HERMES_HOME") or (DRY and k.startswith("MAC_ALARM_"))}
    os.makedirs(AGENTS, exist_ok=True)
    with open(plist_path(alarm["id"]), "wb") as f:
        plistlib.dump(job, f)
    code, said = mac.launchctl("bootstrap", domain(), plist_path(alarm["id"]))
    return code == 0 or armed(alarm["id"]), said.strip()


def armed(aid):
    return mac.launchctl("print", "%s/%s%s" % (domain(), PREFIX, aid))[0] == 0


def forget(aid):
    """Everything on disk. The launchd job itself goes with unload()."""
    event = (load(alarm_path(aid)) or {}).get("event")
    for ext in (".json", ".run.json", ".mp3", ".aiff", ".part.mp3", ".part.aiff"):
        remove(alarm_path(aid, ext))
    remove(plist_path(aid))
    if event and not any((a.get("event") or {}).get("id") == event["id"] for a in alarms()):
        remove(event_path(event["id"]))


def unload(aid):
    mac.launchctl("bootout", "%s/%s%s" % (domain(), PREFIX, aid))


# ── one ringer at a time ──
def take_lock():
    f = open(LOCK, "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


# ── volume: loud only while a clip plays ──
def same(a, b):
    return abs(a - b) < 0.03


def go_loud(level):
    go_back()                                             # the loud value is never taken for yours
    now = mac.get_volume()
    if now is None:
        return
    snap = {"v": now[0], "m": now[1], "loud": level, "default": mac.default_output()}
    save(VOLUME, snap)                                    # before the change, so a crash can still undo it
    mac.set_volume(level, 0)
    got = mac.get_volume()
    if got and got[0] != level and same(got[0], level):
        snap["loud"] = got[0]
        save(VOLUME, snap)


def go_back():
    """The old volume back. What you changed yourself meanwhile stays."""
    snap = load(VOLUME)
    if snap is None:
        return
    now = mac.get_volume()
    if now is None:
        return
    if same(now[0], snap["loud"]):
        mac.set_volume(mute=snap["m"] or now[1])          # mute first, so nothing blares in between
        mac.set_volume(level=snap["v"])
    else:
        log("volume changed by someone else, kept:", now)
    remove(VOLUME)


def recover():
    """Undo what a dead ringer left. Does nothing while one is alive."""
    lock = take_lock()
    if lock:
        if os.path.exists(VOLUME):
            log("restoring the volume of a ringer that died")
            go_back()
        remove(STATUS)
        lock.close()


# ── ringing ──
class Killed(BaseException):
    pass


def on_signal(number, frame):
    ignore_signals()
    raise Killed(number)


def ignore_signals():
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, signal.SIG_IGN)


class Ringer:
    def __init__(self, own):
        self.own, self.messages = own, []
        self.box = self.box_ids = self.awake = None
        self.checked, self.was_busy = 0, None
        self.asked = {}

    def tell(self, text):
        t = threading.Thread(target=mac.message, args=(text,), daemon=True)
        t.start()
        self.messages.append(t)

    def state(self, alarm, **change):
        path = alarm_path(alarm["id"], ".run.json")
        s = load(path) or {"rung": 0}
        if change:
            s.update(change)
            save(path, s)
        return s

    def finish(self, alarm, why):
        log("finished", alarm["id"], why)
        forget(alarm["id"])
        if alarm["id"] != self.own:
            unload(alarm["id"])

    def stopped(self):
        """When you last answered, by the button or the stop command."""
        if self.box and mac.tapped(self.box):
            save(STOP, {"t": time.time(), "by": "button"})
            note_stop(time.time())
            self.box = None
        return (load(STOP) or {}).get("t", 0)

    def up(self, alarm):
        """What shows that you are up since the wake alarm of this event, None when nothing does."""
        e, now = load(event_path(alarm["event"]["id"])), time.time()
        after = e["since"] + T["settle"] if e and e.get("since") else None
        if after is None or after >= now or now - self.asked.get(alarm["id"], 0) < T["ask"]:
            return None
        self.asked[alarm["id"]] = now
        try:
            signs = mac.signs(after)
        except Exception as e:                            # not known: ring
            log("signs could not be read:", repr(e))
            return None
        return "%s at %s" % (signs[-1][1], time.strftime("%H:%M", time.localtime(signs[-1][0]))) if signs else None

    def due(self):
        """Alarms to ring now. Settles the stopped and the missed ones, and the attention alarm when you are up."""
        stopped, now, out = self.stopped(), time.time(), []
        ready = [a for a in alarms() if a["at"] <= now]
        late_wake = {a["event"]["id"] for a in ready if a.get("event") and a["kind"] != "wake"}
        for a in ready:
            if a["at"] <= stopped:
                self.finish(a, "stopped")
                continue
            if a.get("event") and a["kind"] == "wake" and a["event"]["id"] in late_wake:
                self.finish(a, "its attention alarm takes over")
                continue
            if a.get("event") and a["kind"] != "wake" and not self.state(a).get("told"):
                why = self.up(a)
                if why:
                    self.finish(a, "silent, you are up: " + why)
                    continue
            s = self.state(a)
            seen = max(a["at"], s.get("beat", 0))
            if now - seen > T["late"]:
                self.finish(a, "missed")
                self.tell("Alarm: the Mac was off or asleep at %s, so it did not ring%s" % (a["due"][11:16], self.what(a)))
                continue
            out.append(a)
        return out

    @staticmethod
    def what(a):
        return ": " + point(a) if point(a) else ""

    def abort(self):
        """Asked about ten times a second while a clip plays."""
        now = time.time()
        if self.stopped() >= self.now_ringing["at"] or not os.path.exists(alarm_path(self.now_ringing["id"])):
            return "answered"
        if now - self.checked > 0.5:
            self.checked = now
            self.was_busy = mac.busy()
        if self.was_busy and self.was_busy[0] == "call":
            return "call"
        return None

    def show(self, due):
        ids = [a["id"] for a in due]
        if ids != self.box_ids:
            self.hide()
            text = "\n".join(LEVELS.get(a["kind"], "Warning") + self.what(a) for a in due)
            self.box, self.box_ids = mac.dialog(text + "\n\nPress Space or the button when you are awake."), ids

    def hide(self):
        if self.box and self.box.poll() is None:
            self.box.kill()
            self.box.wait()
        self.box = self.box_ids = None

    def burst(self, alarm):
        self.now_ringing, self.checked = alarm, 0
        voice, now = clip(alarm["id"]), time.time()
        if alarm.get("event") and alarm["kind"] != "wake" and now - alarm["at"] > 420:
            voice = None                                  # rings late: the clip's lead time is wrong, the Mac says the real one
        for path, text in ((TONE, None), (voice, spoken(alarm, None if voice else now))):
            if self.abort():
                return
            go_loud(alarm["volume"] / 100.0)
            try:
                why = mac.play(path, text, self.abort)
            finally:
                go_back()
            if why:
                return

    def wait(self, seconds):
        end = time.time() + seconds
        while time.time() < end and not self.abort():
            time.sleep(0.1)

    def run(self):
        last_call = last_talk = talk_since = 0
        turn = 0
        while True:
            due = self.due()
            if not due:
                return
            now, busy = time.time(), mac.busy()
            ringing = any(self.state(a).get("rung") for a in due)
            if busy and busy[0] == "call":
                last_call, last_talk, talk_since = now, 0, 0
                self.hide()
            elif busy:
                last_talk = now
                talk_since = talk_since or now
            longest = T["pause_talk"] if ringing else T["hold_talk"]
            blocked = last_call and now - last_call < T["call_quiet"]
            if not blocked and last_talk and now - last_talk < T["quiet"]:
                blocked = now - talk_since < longest
            save(STATUS, {"pid": os.getpid(), "ids": [a["id"] for a in due], "state": "waiting" if blocked else "ringing",
                          "why": busy and busy[1]})
            if blocked:
                for a in due:
                    s = self.state(a, beat=now)
                    if not s.get("held") and busy:
                        self.state(a, held=now)
                        log("waiting:", a["id"], busy)
                        self.tell("Alarm%s. You are %s, so the Mac stays quiet until you are done"
                                  % (self.what(a) or " is due", "on a call" if busy[0] == "call" else "talking"))
                    if now - a["at"] > T["hold_call"]:
                        self.finish(a, "a call all the time")
                        self.tell("Alarm: your call did not end, so the Mac never rang%s" % self.what(a))
                time.sleep(T["poll"])
                continue
            talk_since = last_talk = last_call = 0
            self.awake = self.awake or mac.keep_awake()
            self.show(due)
            for a in due:
                if not self.state(a).get("told"):
                    self.state(a, told=now, beat=now)
                    log("ringing:", a["id"], point(a))
                    self.tell("Alarm, %s%s. Your Mac is ringing, press Space there to stop it"
                              % (LEVELS.get(a["kind"], "Warning").lower(), self.what(a)))
            alarm = due[turn % len(due)]
            turn += 1
            self.burst(alarm)
            self.wait(T["gap"])
            spent = time.time() - now
            for a in due:
                if not os.path.exists(alarm_path(a["id"])):
                    continue
                s = self.state(a)
                s = self.state(a, rung=s["rung"] + spent, beat=time.time())
                if s["rung"] >= T["limit"] and self.stopped() < a["at"]:
                    self.finish(a, "no answer")
                    self.tell("Alarm: the Mac rang for %d minutes, no answer%s" % (round(T["limit"] / 60.0), self.what(a)))


def ring(own):
    """What launchd runs. 0 = done or not yet due, anything else makes launchd start it again."""
    alarm = load(alarm_path(own))
    if not alarm:                                         # cancelled, or another ringer dealt with it
        recover()
        remove(plist_path(own))
        unload(own)
        return 0
    wait = epoch(alarm) - time.time()
    if wait > 90:                                         # RunAtLoad on the day before
        recover()
        return 0
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, on_signal)
    lock, ringer, code = None, Ringer(own), 1
    try:
        time.sleep(max(0, wait))
        while not lock:                                   # another alarm is ringing: it takes this one along
            if not os.path.exists(alarm_path(own)):
                code = 0
                break
            lock = take_lock()
            if not lock:
                time.sleep(0.5)
        if lock:
            tries = (load(alarm_path(own, ".run.json")) or {}).get("tries", 0) + 1
            ringer.state(alarm, tries=tries)
            if tries > 20:
                ringer.finish(alarm, "kept crashing")
                ringer.tell("Alarm: it keeps crashing, so it stopped%s" % ringer.what(alarm))
            else:
                go_back()                                 # a ringer before this one was killed
                make_tone()
                ringer.run()
            code = 0
    except Killed as e:
        log("killed by signal", e.args[0])
    except Exception as e:
        log("crashed:", repr(e))
    finally:
        ignore_signals()
        if lock:
            go_back()
            remove(STATUS)
            lock.close()
        ringer.hide()
        if ringer.awake:
            ringer.awake.terminate()
    if code == 0:
        for t in ringer.messages:
            t.join(75)
        if not os.path.exists(alarm_path(own)):
            remove(plist_path(own))
            unload(own)                                   # ends this process too
    return code


# ── commands ──
def describe(a):
    left = int(a["at"] - time.time())
    when = time.strftime("%a %d %b %H:%M", time.localtime(a["at"]))
    wait = "in %dh %02dm" % (left // 3600, left % 3600 // 60) if left > 0 else "due"
    event = "  [event %s%s]" % (a["event"]["id"], "" if a["kind"] == "wake" else ", unless you are up") if a.get("event") else ""
    return "%s  %s (%s)  %s%s%s" % (a["id"], when, wait, a["kind"], ": " + point(a) if point(a) else "", event)


def arm(due, kind, label, volume, event=None):
    """Save one alarm and hand it to launchd. None when launchd refused it."""
    alarm = {"id": uuid.uuid4().hex[:4], "due": due.strftime("%Y-%m-%dT%H:%M:%S"), "kind": kind,
             "label": " ".join((label or "").split()), "volume": volume}
    if event:
        alarm["event"] = event
    make_tone()
    save(alarm_path(alarm["id"]), alarm)
    ok, said = schedule(alarm)                            # first, so a slow voice never costs you the alarm
    if not ok:
        forget(alarm["id"])
        print("NOT SET, launchd refused: " + said)
        return None
    log("set", alarm)
    alarm["at"] = epoch(alarm)
    return alarm


def voice(alarm):
    spare = make_clip(alarm, mac.say_to_file, ".aiff")
    own = make_clip(alarm, mac.speak_to_file, ".mp3")
    return "your own, the clip is ready" if own else "the Mac's own" if spare else "no clip, the Mac will speak live"


def add(due, kind, label, volume):
    recover()
    alarm = arm(due, kind, label, volume)
    if not alarm:
        return 1
    print("SET " + describe(alarm), flush=True)
    print("Voice: " + voice(alarm))
    return 0


def add_event(start, label, wake_before, attention_before, volume):
    """A wake alarm and an attention alarm. What no longer fits is left out and said."""
    recover()
    label = " ".join((label or "").split()).rstrip(".") or "Your event"
    now, at = dt.datetime.now(), start.strftime("%Y-%m-%dT%H:%M:%S")
    for a in alarms():
        if a.get("event") and (a["event"]["at"], a["event"]["label"]) == (at, label):
            print("ALREADY SET event %s  %s" % (a["event"]["id"], point(a)))
            return 0
    before = lambda minutes: start - dt.timedelta(minutes=minutes)
    soon = now + dt.timedelta(minutes=5)
    lead = attention_before
    if before(lead) < soon:                               # too near for that: the next useful moment
        lead = next((m for m in (45, 30, 15, 10) if m < attention_before and before(m) >= soon), None)
        if lead is None:
            print("NOT SET, the event is too near for an alarm: %s %s" % (label, away((start - now).total_seconds() / 60)))
            return 1
    wakes = before(wake_before) >= now + dt.timedelta(minutes=1)
    event = {"id": "e" + uuid.uuid4().hex[:4], "label": label, "at": at}
    save(event_path(event["id"]), dict(event, wake_at=before(wake_before).timestamp() if wakes else None,
                                       since=None if wakes else time.time()))
    made = []
    for due, kind in ([(before(wake_before), "wake")] if wakes else []) + [(before(lead), "attention")]:
        alarm = arm(due, kind, "", volume, event)
        if not alarm:                                     # never half an event
            for a in made:
                forget(a["id"])
                unload(a["id"])
            remove(event_path(event["id"]))
            return 1
        made.append(alarm)
    print("SET event %s  %s, %s" % (event["id"], label, start.strftime("%a %d %b %H:%M")))
    if not wakes:
        print("No wake alarm: the event is less than %d minutes away" % wake_before)
    if lead != attention_before:
        print("Attention %d minutes before instead of %d" % (lead, attention_before))
    for a in made:
        print("SET " + describe(a), flush=True)
    for a in made:
        print("Voice %s: %s" % (a["id"], voice(a)))
    return 0


def stop():
    now = time.time()
    due = [a for a in alarms() if a["at"] <= now]
    save(STOP, {"t": now, "by": "stop"})
    note_stop(now)
    while time.time() < now + 6:                          # the ringer sees it within a second and restores the volume
        lock = take_lock()
        if lock:
            lock.close()
            break
        time.sleep(0.1)
    recover()
    for a in due:                                         # no ringer was alive for these
        if os.path.exists(alarm_path(a["id"])):
            forget(a["id"])
            unload(a["id"])
    print("STOPPED, old volume is back" if due else "Nothing was ringing")
    if os.path.exists(VOLUME):
        print("WARNING: the volume was not restored yet")
        return 1
    for a in alarms():
        print("Still set: " + describe(a))
    return 0


def cancel(aid):
    if aid == "all":
        for a in alarms():
            cancel(a["id"])
        return 0
    parts = [a["id"] for a in alarms() if (a.get("event") or {}).get("id") == aid]
    if parts or os.path.exists(event_path(aid)):
        for part in parts:
            cancel(part)
        remove(event_path(aid))
        print("CANCELLED event " + aid)
        return 0
    if not os.path.exists(alarm_path(aid)) and not os.path.exists(plist_path(aid)):
        print("No alarm " + aid)
        return 1
    forget(aid)
    end = time.time() + 6
    while aid in (load(STATUS) or {}).get("ids", []) and time.time() < end:
        time.sleep(0.1)
    unload(aid)
    recover()
    print("CANCELLED " + aid)
    return 0


def show_list():
    recover()
    found, status = alarms(), load(STATUS) or {}
    for a in found:
        print(describe(a) + ("  " + status["state"].upper() if a["id"] in status.get("ids", []) else
                             "" if armed(a["id"]) else "  NOT ARMED, set it again"))
    if not found:
        print("No alarms")
    return 0


def silent_test():
    """Rehearses whole alarms against stand-ins. No sound, no volume change, no message, nothing scheduled."""
    here = os.path.abspath(__file__)
    folder = tempfile.mkdtemp(prefix="mac-alarm-test-")
    env = dict(os.environ, MAC_ALARM_DRY=folder, MAC_ALARM_TUNE=json.dumps(
        {"limit": 3, "gap": 0.2, "quiet": 0.3, "call_quiet": 0.3, "hold_talk": 1, "pause_talk": 0.5, "poll": 0.1}))
    env.pop("MAC_ALARM_REAL_LAUNCHD", None)
    bad = 0

    def check(name, good):
        nonlocal bad
        bad += not good
        print(("ok    " if good else "FAIL  ") + name)

    def run(*a):
        return subprocess.run(["/usr/bin/python3", here] + list(a), env=env, stdout=subprocess.PIPE).stdout.decode()

    def speaker():
        return load(os.path.join(folder, "speaker.json"))
    before = Mac().get_volume(), Mac().default_output()
    try:
        save(os.path.join(folder, "speaker.json"), {"v": 0.0, "m": 1})
        aid = run("now", "--label", "test").split()[1]
        p = subprocess.Popen(["/usr/bin/python3", here, "_ring", aid], env=env)
        time.sleep(1.5)
        loud = speaker()
        run("stop")
        check("rings and ends on stop", p.wait(10) == 0)
        with open(os.path.join(folder, "events.log")) as f:
            events = f.read()
        check("loud and unmuted while a clip plays", "play tone.wav at 1.0 mute 0" in events and ".mp3 at 1.0 mute 0" in events)
        check("old volume and mute are back", speaker() == {"v": 0.0, "m": 1} and loud is not None)
        aid = run("now").split()[1]
        check("gives up after the limit", subprocess.run(["/usr/bin/python3", here, "_ring", aid], env=env, timeout=30).returncode == 0
              and "no answer" in open(os.path.join(folder, "events.log")).read())
        start = dt.datetime.now() + dt.timedelta(hours=8)
        eid = run("event", start.isoformat(), "--label", "Your event").split()[2]
        both = run("list")
        check("an event sets wake and attention", "wake: Your event at" in both and "attention: Your event is one hour away" in both)
        for up in (False, True):                          # two hours later: the wake alarm was stopped 50 minutes ago
            pair = {a["kind"]: a for a in (load(os.path.join(folder, "alarms", n)) for n in os.listdir(os.path.join(folder, "alarms"))
                                           if n.endswith(".json") and not n.endswith(".run.json"))}
            at = dt.datetime.now().replace(microsecond=0)
            pair["attention"]["due"] = at.isoformat()
            pair["attention"]["event"]["at"] = (at + dt.timedelta(hours=1)).isoformat()
            save(os.path.join(folder, "alarms", pair["attention"]["id"] + ".json"), pair["attention"])
            if "wake" in pair:
                run("cancel", pair["wake"]["id"])
            save(os.path.join(folder, "events", eid + ".json"), {"id": eid, "wake_at": time.time() - 3600, "since": time.time() - 3000})
            save(os.path.join(folder, "world.json"), {"signs": [[time.time() - (600 if up else 2990), "test"]]})
            p = subprocess.Popen(["/usr/bin/python3", here, "_ring", pair["attention"]["id"]], env=env)
            time.sleep(1.5)
            rung = open(os.path.join(folder, "events.log")).read().count(pair["attention"]["id"] + ".mp3")
            run("stop")
            check("attention " + ("stays silent when you are up" if up else "rings when you only stopped the wake alarm"),
                  p.wait(10) == 0 and bool(rung) != up)
            if not up:
                eid = run("event", start.isoformat(), "--label", "Your event").split()[2]
        check("nothing left", not os.listdir(os.path.join(folder, "events")) and run("list").strip() == "No alarms" and not os.listdir(os.path.join(folder, "agents")))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    dev, uid = speakers()
    check("built-in speakers found (%s)" % uid, dev is not None)
    check("real volume, mute and output device untouched %s" % (before,), before == (Mac().get_volume(), Mac().default_output()))
    print("info  right now the Mac is: %s" % (Mac().busy() or "quiet",))
    return 1 if bad else 0


def main():
    p = argparse.ArgumentParser(description="One-time Mac alarm that calls you until you answer.")
    sub = p.add_subparsers(dest="cmd")
    sub.required = True
    percent = lambda s: min(100, max(1, int(s)))
    for name in ("set", "now"):
        c = sub.add_parser(name)
        if name == "set":
            c.add_argument("time")
        c.add_argument("--label", default="")
        c.add_argument("--level", choices=sorted(LEVELS), default="wake" if name == "set" else "warning")
        c.add_argument("--volume", type=percent, default=100, help="1 to 100, default 100")
    minutes = lambda s: int(s) if 1 <= int(s) <= 1440 else p.error("minutes must be 1 to 1440")
    c = sub.add_parser("event", help="a wake alarm before an event and an attention alarm closer to it")
    c.add_argument("time", help="when the event starts")
    c.add_argument("--label", default="", help="spoken as '<label> is one hour away'")
    c.add_argument("--wake-before", type=minutes, default=120, help="minutes, default 120")
    c.add_argument("--attention-before", type=minutes, default=60, help="minutes, default 60")
    c.add_argument("--volume", type=percent, default=100, help="1 to 100, default 100")
    sub.add_parser("list")
    sub.add_parser("cancel").add_argument("id", type=lambda s: s if s == "all" else re.sub(r"[^0-9a-f]", "", s))
    sub.add_parser("stop")
    sub.add_parser("test").add_argument("--silent", action="store_true", required=True)
    sub.add_parser("_ring").add_argument("id")
    a = p.parse_args()
    for folder in ("alarms", "events"):
        os.makedirs(os.path.join(HOME, folder), exist_ok=True)
    if a.cmd == "event" and a.attention_before >= a.wake_before:
        p.error("--attention-before must be less than --wake-before")
    if a.cmd in ("set", "event"):
        try:
            due = parse_time(a.time)
        except ValueError as e:
            p.error(str(e))
        if a.cmd == "event":
            return add_event(due, a.label, a.wake_before, a.attention_before, a.volume)
        return add(due, a.level, a.label, a.volume)
    if a.cmd == "now":
        # The next full second, so a stop given just before never counts for this alarm.
        return add(dt.datetime.now().replace(microsecond=0) + dt.timedelta(seconds=1), a.level, a.label, a.volume)
    return {"list": show_list, "stop": stop, "test": silent_test, "cancel": lambda: cancel(a.id),
            "_ring": lambda: ring(a.id)}[a.cmd]()


if __name__ == "__main__":
    sys.exit(main())
