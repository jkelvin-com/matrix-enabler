"""The real CLIVoiceMixin, _tui_after_turn, AudioRecorder and both voice plugins, on a fake room.
Nothing here opens a microphone, plays sound, calls a network or reads config.yaml."""
import importlib, importlib.util, json, logging, os, queue, sys, tempfile, threading, time, types, wave
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); PLUGINS = os.path.join(HERE, "..", "..", "modules", "echo-cancel")
sys.path[:0] = [HERE, os.environ["HERMES_SRC"]]
import room
TMP = tempfile.mkdtemp(); os.environ["HERMES_HOME"] = TMP; ROOM = TMP + "/room"
LOG = []
class Keep(logging.Handler):
    def emit(s, r): LOG.append((time.time() - T0[0], r.name, r.getMessage()))
T0 = [time.time()]
for n in ("voice-echo-guard", "voice-endpoint", "speech.voice.mode"):
    logging.getLogger(n).setLevel(logging.INFO); logging.getLogger(n).addHandler(Keep()); logging.getLogger(n).propagate = False
SAID = []
cli = types.ModuleType("cli")
cli._ACCENT = cli._DIM = cli._RST = cli._BOLD = ""; cli._cprint = lambda x="": SAID.append(x); cli.logger = logging.getLogger("fakecli")
class _V:
    def __init__(s, t): s.text = t
cli._VoiceInputMessage = _V; sys.modules["cli"] = cli
import hermes_cli.config as cfg
CFG = {"voice": {"barge_in": True, "beep_enabled": False, "silence_duration": 1.8, "silence_threshold": 200,
                 "barge_in_threshold_multiplier": 2.4, "voice_chat_mode": "chained"}}
cfg.load_config = lambda *a, **k: CFG
from hermes_cli import cli_voice_mixin as vm, cli_tui_runtime_mixin as rm
from speech.voice import mode

# ── devices ──
OPEN = {"now": set(), "both": 0}
class InputStream:                                    # the stock microphone hears the reply too
    def __init__(s, samplerate=48000, callback=None, blocksize=0, **k):
        s.rate, s.cb, s.on, s.at = int(samplerate), callback, False, time.time()
    active = property(lambda s: s.on)
    def _next(s, n):
        s.at += n / s.rate; time.sleep(max(0, s.at - time.time()))
        return room.signal(ROOM, s.at - n / s.rate, n, s.rate, True).reshape(-1, 1)
    def start(s):
        s.on, s.at = True, time.time()
        if s.cb: threading.Thread(target=s._run, daemon=True).start()
    def _run(s):
        while s.on: s.cb(s._next(int(s.rate * .03)), 0, None, None)
    def read(s, n): return s._next(n), False
    def stop(s): s.on = False
    close = stop
    def __enter__(s): s.start(); return s
    def __exit__(s, *a): s.stop()
fake_sd = types.SimpleNamespace(InputStream=InputStream, stop=lambda: None, query_devices=lambda *a: {"name": "fake", "default_samplerate": 48000})
mode._import_audio = lambda: (fake_sd, np)
mode._input_device = lambda: None
mode._default_input_samplerate = lambda *a: 48000
mode._recordings_dir = lambda: TMP
REQ = {"delay": 0.0}
def reqs(**k): time.sleep(REQ["delay"]); return {"audio_available": True, "stt_available": True, "available": True, "details": ""}
mode.check_voice_requirements = reqs
mode.create_audio_recorder = lambda: mode.AudioRecorder()
mode._new_recording_path = lambda ext: tempfile.mktemp(suffix="." + ext, dir=TMP)
class Proc:
    def __init__(s): s.end = threading.Event()
    def poll(s): return 0 if s.end.is_set() else None
    def terminate(s): s.end.set()
def play(path):
    """path = "<id>:<seconds>"; writes the spoken reply into the room while it lasts."""
    tag, secs = path.split(":"); p = Proc(); mode._set_active_playback(p); a = time.time()
    while time.time() < a + float(secs) and not p.end.is_set():
        b = time.time(); room.add(ROOM, b, b + .05, int(tag)); time.sleep(.045)
    return True
mode._play_audio_file_impl = play
WORDS, STT = {}, {"delay": 1.0, "takes": []}
def transcribe(path, model=None, *, hands_free=False):
    with wave.open(path) as w: x = np.abs(np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(int))
    tags, count = np.unique(x[x > 1900], return_counts=True)
    order = [int(t) for t, c in zip(tags, count) if c > 4000 and int(t) in WORDS]
    order.sort(key=lambda t: int(np.argmax(x == t)))
    time.sleep(STT["delay"]); text = " ".join(WORDS[t] for t in order); STT["takes"].append(text)
    return {"success": True, "transcript": text}
mode.transcribe_recording = transcribe

# ── plugins ──
def plug(path, name):
    s = importlib.util.spec_from_file_location(name, path + "/__init__.py", submodule_search_locations=[path])
    m = importlib.util.module_from_spec(s); sys.modules[name] = m; s.loader.exec_module(m); return m
SET = {"wait_minutes": 9}
def load(isolation=True):
    ctx = types.SimpleNamespace(get_config=lambda k, d: SET.get(k, d))
    veg, ve = plug(PLUGINS + "/voice-echo-guard", "veg"), plug(PLUGINS + "/voice-endpoint", "ve")
    from ve import mic, endpoint_core
    mic.HELPER = "/nonexistent"; mic.default_input = lambda: 1; mic.devices = lambda: (1, b"x")
    ve._detector = lambda: (lambda pcm: float((np.abs(pcm) > 1500).sum()) / 16000)
    ve._iso["mic"] = mic.Isolated([sys.executable, HERE + "/fake_vpmic.py", ROOM])
    SET["voice_isolation"] = isolation
    # The user of this room is one flat tone, which Hermes voice isolation ignores, as it should. Its pitch test has its own
    # tests in voice_test.py, with spoken words. Here every loud sound is a voice, as for the speech detector above.
    importlib.import_module("veg.echo_core").voiced = lambda x, bar=0.0: float(np.abs(x).max()) > 1500
    def nope(*a): raise RuntimeError("no afconvert in tests")
    veg._decode = nope
    veg.register(ctx); ve.register(ctx)
    return veg

# ── the session ──
none = lambda self, *a, **k: None
class CLI(vm.CLIVoiceMixin):
    _tui_after_turn = rm.CLITuiRuntimeMixin._tui_after_turn
    for _n in ("_sync_program_status _sync_program_resume _pet_react_turn_end _turn_summary_emit _recover_terminal_after_interrupt "
               "_drain_interrupt_queue_to_pending_input _maybe_continue_goal_after_turn _maybe_complete_loop_tick_after_turn "
               "_drain_process_notifications _voice_realtime_stop _tts_lease_async _agent_status_print").split(): locals()[_n] = none
    _voice_realtime_config_enabled = _voice_realtime_session_alive = lambda s: False
    _voice_record_key_label = lambda s: "Ctrl+B"
    def __init__(s):
        s._voice_lock = threading.Lock(); s._voice_mode = s._voice_tts = s._voice_continuous = True
        s._voice_recording = s._voice_processing = s._voice_rt_failed = s._agent_running = s._last_turn_interrupted = False
        s._voice_recorder = s._voice_tts_stop = s._voice_barge_phase = s.agent = None
        s._voice_tts_done = threading.Event(); s._voice_tts_done.set(); s._voice_barge_capture = threading.Event()
        s._voice_live_text = s._voice_last_tts_text = ""; s._pending_input = queue.Queue(); s._attached_images = []
        s._pending_tool_info = {}; s._app = types.SimpleNamespace(invalidate=lambda: None); s._should_exit = False
        s.turns, s.plan, s.stop, s.spoken = [], [], False, []
        threading.Thread(target=s.loop, daemon=True).start()
        threading.Thread(target=s.watch, daemon=True).start()
    def watch(s):
        s.overlap = s.during = 0.0                    # seconds with two listeners; recorder on while the reply plays
        while not s.stop:
            rec = s._voice_recorder; on = s._voice_recording and rec is not None and rec._recording
            fd = getattr(s, "_voice_fd_active", None)
            s.overlap += .02 * bool(on and fd is not None and fd.is_set())
            s.during += .02 * bool(on and mode.is_audio_output_active()); time.sleep(.02)
    def loop(s):
        while not s.stop:
            try: item = s._pending_input.get(timeout=.1)
            except queue.Empty: continue
            text = getattr(item, "text", item); s.turns.append(str(getattr(text, "text", text)))
            s._agent_running = True
            try: s.chat(*(s.plan.pop(0) if s.plan else (.3, .2, 1.0)))
            finally: s._tui_after_turn()
    def chat(s, think, synth, speak, fail=False):
        """As cli_chat_turn_mixin: arm the listener, think, then wait for the spoken reply (streaming TTS join)."""
        if s._voice_mode and s._voice_continuous:
            s._voice_last_tts_text = ""; threading.Thread(target=s._voice_full_duplex_listener, daemon=True).start()
        cut, halt = threading.Event(), threading.Event(); s._voice_tts_stop = cut
        s.agent = types.SimpleNamespace(interrupt=halt.set); tag = 2000 + len(s.turns); WORDS[tag] = f"REPLY{len(s.turns)}"
        def tts():
            s._voice_tts_done.clear(); s._voice_last_tts_text = WORDS[tag]    # stock fills this from the reply
            try:
                halt.wait(think); time.sleep(synth)   # the command provider cannot be interrupted
                if fail: return
                if not cut.is_set(): s.spoken.append(WORDS[tag]); mode.play_audio_file(f"{tag}:{speak}")
            finally: s._voice_tts_done.set()
        t = threading.Thread(target=tts, daemon=True); t.start(); halt.wait(think); t.join(120); time.sleep(.15)
    listening = property(lambda s: bool(s._voice_recording and s._voice_recorder is not None and s._voice_recorder._recording))
def say(words, secs=1.0, after=0.0):
    tag = 3000 + 10 * len([t for t in WORDS if t >= 3000]); WORDS[tag] = words
    a = time.time() + after; room.add(ROOM, a, a + secs, tag); return a + secs
def until(what, secs):
    end = time.time() + secs
    while time.time() < end:
        if what(): return True
        time.sleep(.02)
    return False
def ctrl_b(s):
    """The key handler's start branch (cli_tui_mixin._start_recording)."""
    if not s._voice_tts_done.is_set(): s._voice_tts_stop.set(); mode.stop_playback(); s._voice_tts_done.set()
    s._voice_continuous = True
    def _start_recording(): s._voice_start_recording()
    threading.Thread(target=_start_recording, daemon=True).start()
