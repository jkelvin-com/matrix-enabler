"""python scenarios.py NAME [stockmic] [-v]: one scenario in one process; prints PASS or FAIL."""
import sys
from harness import *
def check(s, **want):
    bad = [f"{k}: got {g!r}, want {w!r}" for k, w in want.items() for g in [getattr(s, k)] if g != w]
    if s.overlap > .1: bad.append(f"two listeners for {s.overlap:.1f}s")
    if s.during > .1: bad.append(f"recorder on during the reply for {s.during:.1f}s")
    return bad
def begin(s): ctrl_b(s); assert until(lambda: s.listening, 5), "mic did not open"
def back(s, secs=6): return [] if until(lambda: s.listening and not s._agent_running, secs) else ["the microphone stayed off"]
def normal(s):
    s.plan = [(.5, .3, 2.0), (.3, .2, 1.0)]; begin(s); say("hello"); bad = [] if until(lambda: s.turns, 8) else ["no turn"]
    bad += back(s, 8); say("again"); until(lambda: len(s.turns) == 2, 8); bad += back(s, 8)
    return bad + check(s, turns=["hello", "again"], spoken=["REPLY1", "REPLY2"])
def incident(s):
    """The user talks while a slow reply is being made, then over the next reply."""
    s.plan = [(.3, 7.0, 2.0), (1.0, .5, 8.0), (.3, .2, 3.0), (.3, .2, 3.0)]
    begin(s); say("first"); until(lambda: s.turns, 8); time.sleep(1.2); say("second")
    until(lambda: mode.is_audio_output_active(), 20); time.sleep(1.5); say("third", 1.5)
    time.sleep(12); return back(s, 10) + check(s, turns=["first", "second", "third"])
def playback(s):
    s.plan = [(.3, .2, 9.0), (.3, .2, 1.5)]; begin(s); say("one"); until(mode.is_audio_output_active, 9); time.sleep(1.5); say("two")
    time.sleep(8); return back(s) + check(s, turns=["one", "two"])
def generation(s):
    s.plan = [(9.0, .2, 2.0), (.3, .2, 1.5)]; begin(s); say("one"); until(lambda: s.turns, 9); time.sleep(1); say("two")
    time.sleep(8); return back(s) + check(s, turns=["one", "two"], spoken=["REPLY2"])
def queued(s):
    """Typed or automatic prompts wait in line behind a running turn."""
    s.plan = [(.5, .2, 2.0)] * 3; s._pending_input.put("a"); s._pending_input.put("b"); s._pending_input.put("c")
    time.sleep(4); until(lambda: len(s.turns) == 3, 15); return back(s, 9) + check(s, turns=["a", "b", "c"])
def typed(s):
    """A typed prompt while hands-free listening is open."""
    s.plan = [(.5, .2, 3.0), (.3, .2, 1.0)]; begin(s); time.sleep(1); s._pending_input.put("typed")
    time.sleep(5); bad = back(s, 6); say("after"); until(lambda: len(s.turns) == 2, 8); return bad + back(s, 9) + check(s, turns=["typed", "after"])
def typed_talking(s):
    """A turn starts while the user is in the middle of a sentence: the sentence is kept, once."""
    s.plan = [(3.5, .2, 2.0), (.3, .2, 1.0)]; begin(s); say("sentence", 2.5); time.sleep(1.5); s._pending_input.put("auto")
    time.sleep(9); return back(s, 9) + check(s, turns=["auto", "sentence"])
def typed_talking_fast(s):
    """The same, and the reply starts to play before that take has ended."""
    s.plan = [(.2, .1, 3.0), (.3, .2, 1.0)]; begin(s); say("sentence", 1.5); time.sleep(1.4); s._pending_input.put("auto")
    time.sleep(9); return back(s, 9) + [b for b in check(s, turns=["auto", "sentence"]) if "during the reply" not in b or s.during > .6]
def tts_fail(s):
    s.plan = [(.3, .5, 0, True), (.3, .2, 1.0)]; begin(s); say("one"); until(lambda: s.turns, 8); bad = back(s, 6)
    say("two"); until(lambda: len(s.turns) == 2, 8); return bad + back(s, 8) + check(s, turns=["one", "two"])
def empty_barge(s):
    """A cough cuts a slow reply: nothing to send, and the user can still talk over the rest of that turn."""
    s.plan = [(.3, 9.0, 2.0), (.3, .2, 1.0)]; begin(s); say("one"); until(lambda: s.turns, 8); time.sleep(1); say("", 1.0); time.sleep(4.5)
    say("two"); time.sleep(10); return back(s, 10) + check(s, turns=["one", "two"])
def empty_take(s):
    begin(s); say("", 1.0); until(lambda: not s.listening, 6); bad = back(s, 5); say("yes"); until(lambda: s.turns, 8)
    return bad + back(s, 8) + check(s, turns=["yes"])
def wait9(s):
    ahead = [0.0]
    clock = types.SimpleNamespace(**{k: getattr(time, k) for k in ("time", "sleep", "strftime", "perf_counter")}, monotonic=lambda: time.monotonic() + ahead[0])
    mode.time = VEG.time = clock; s.plan = [(.3, .2, 1.0)]; begin(s); say("x"); until(lambda: s.turns, 8); bad = back(s, 8)
    for _ in range(4): ahead[0] += 120; time.sleep(.4); bad += [] if s.listening else ["closed early"]
    ahead[0] += 70; until(lambda: not s._voice_continuous, 5); time.sleep(1)
    if s.listening or s._voice_continuous: bad.append("still open after 9 minutes")
    ctrl_b(s); return bad + back(s, 4) + check(s, turns=["x"])
def endless(s):
    """wait_minutes 0: still open after hours, and Ctrl+B still ends it."""
    SET["wait_minutes"] = 0; ahead = [0.0]
    clock = types.SimpleNamespace(**{k: getattr(time, k) for k in ("time", "sleep", "strftime", "perf_counter")}, monotonic=lambda: time.monotonic() + ahead[0])
    mode.time = VEG.time = clock; s.plan = [(.3, .2, 1.0)]; begin(s); bad = []
    for _ in range(6): ahead[0] += 3600; time.sleep(.4); bad += [] if s.listening else ["closed early"]
    say("x"); until(lambda: s.turns, 8); bad += back(s, 8); s._voice_continuous = False; s._voice_stop_and_transcribe(); time.sleep(2)
    return bad + (["still open after it was ended"] if s.listening else []) + check(s, turns=["x"])
def stop_idle(s):
    begin(s); say("stop"); until(lambda: not s._voice_mode, 8); time.sleep(2)
    return check(s, turns=[], _voice_mode=False, listening=False)
def stop_over(s):
    s.plan = [(.3, .2, 8.0)]; begin(s); say("one"); until(mode.is_audio_output_active, 9); time.sleep(1.5); say("stop")
    until(lambda: not s._voice_mode, 8); time.sleep(3); return check(s, turns=["one"], _voice_mode=False, listening=False)
def manual(s):
    """Ctrl+B cuts a reply and records, while the talk-over listener is just ending."""
    s._voice_speak_response = lambda t: (mode.play_audio_file("2000:6"), s._voice_tts_done.set()); s._voice_tts_stop = threading.Event()
    s._voice_speak_response_async("x"); time.sleep(1); t = time.time(); ctrl_b(s)
    bad = [] if until(lambda: s.listening, 3) else ["Ctrl+B did not start"]; print(f"  Ctrl+B to open: {time.time() - t:.2f}s")
    say("manual"); until(lambda: s.turns, 8); return bad + back(s, 8) + [b for b in check(s, turns=["manual"])]
def manual_stop(s):
    """Ctrl+B during a running turn ends hands-free; nothing reopens by itself."""
    s.plan = [(2.0, .2, 1.0)]; begin(s); say("one"); until(lambda: s.turns, 8); s._voice_continuous = False; time.sleep(6)
    bad = ["reopened"] if s.listening else []; ctrl_b(s); return bad + back(s, 4) + check(s, turns=["one"])
def race(s):
    """A turn begins while the recorder is still opening (slow requirements check)."""
    REQ["delay"] = .6; s.plan = [(.5, .2, 3.0), (.3, .2, 1.0)]
    s._voice_restart_recording_async(); time.sleep(.3); s._pending_input.put("auto"); time.sleep(6)
    return back(s, 8) + check(s, turns=["auto"])
def race_speaking(s):
    """The same, and the recorder is open only once the reply is already playing."""
    REQ["delay"] = 1.2; s.plan = [(.3, .1, 3.0), (.3, .2, 1.0)]
    s._voice_restart_recording_async(); time.sleep(.3); s._pending_input.put("auto"); time.sleep(6)
    return back(s, 8) + [b for b in check(s, turns=["auto"]) if "during the reply" not in b or s.during > .8]
def long_reply(s):
    """The reply outlasts stock's 60 s wait (shortened to 1 s here)."""
    w = s._voice_tts_done.wait; s._voice_tts_done.wait = lambda timeout=None: w(min(timeout or 1, 1))
    s._voice_speak_response = lambda t: (mode.play_audio_file("2000:5"), s._voice_tts_done.set())
    s._voice_speak_response_async("x"); s._tui_after_turn(); time.sleep(4); return back(s, 6) + check(s, turns=[])
def forced(s):
    """Both listeners open all the same: the talk-over owns the sentence, the recorder's take goes."""
    s.plan = [(.3, .2, 9.0), (.3, .2, 1.0)]; begin(s); say("one"); until(mode.is_audio_output_active, 9); time.sleep(.5)
    def _start_recording(): s._voice_start_recording()
    threading.Thread(target=_start_recording, daemon=True).start(); time.sleep(1.5); say("two"); time.sleep(9)
    s.overlap = s.during = 0; return back(s, 8) + check(s, turns=["one", "two"])
def broken(s):
    """The guard itself fails: stock listening goes on."""
    def boom(*a): raise ValueError("test")
    if hasattr(VEG, "_busy"): VEG._busy = boom
    return normal(s)
def off(s):
    SET["one_listener"] = False; return normal(s)
def stuck(s):
    """The end-of-speech flag is never set: the microphone still comes back."""
    if hasattr(VEG, "_STUCK_S"): VEG._STUCK_S = 2.0
    s._voice_tts_done.clear(); w = s._voice_tts_done.wait; s._voice_tts_done.wait = lambda timeout=None: w(.1)
    s._tui_after_turn(); return [] if until(lambda: s.listening, 6) else ["the microphone stayed off"]
ALL = [k for k, v in list(globals().items()) if callable(v) and getattr(v, "__code__", None) and v.__module__ == "__main__" and k not in ("check", "begin", "back")]
if __name__ == "__main__":
    name = sys.argv[1]; iso = "stockmic" not in sys.argv; VEG = load(iso); s = CLI()
    try: bad = globals()[name](s)
    except Exception as e: bad = [f"{type(e).__name__}: {e}"]
    print(f"{'FAIL' if bad else 'PASS'} {name}{'' if iso else ' stockmic'} turns={s.turns} {'; '.join(bad)}")
    if "-v" in sys.argv:
        for x in LOG: print("   %6.2f %s: %s" % x)
    sys.stdout.flush(); s.stop = True; sys.modules["ve"]._isolation_off(); os._exit(bool(bad))
