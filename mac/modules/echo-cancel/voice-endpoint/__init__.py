"""Hermes plugin voice-endpoint (classic terminal CLI voice only).

Stock ends a recording when the room is quieter than voice.silence_threshold, so steady noise above it (rain)
keeps the recording open. adaptive_stop asks the local speech detector instead (endpoint_core.py).
follow_input restarts PortAudio when the default microphone changed. voice_isolation records through Apple
voice processing (vpmic.swift), the only capture path macOS mic modes apply to. Nothing in the Hermes source is
edited; any error hands over to the stock code.
Settings: ``hermes config set plugins.entries.voice-endpoint.settings.<key> <value>``.
"""
from __future__ import annotations

import functools
import inspect
import logging
import sys
import threading
import time
import weakref

log = logging.getLogger("voice-endpoint")
_MARK = "_voice_endpoint"
_CLI = "hermes_cli.cli_voice_mixin"
_get = lambda key, default: default      # replaced in register()
_seen = {"input": None, "rec": None}   # the devices PortAudio knows; the recorder in use
_iso = {"mic": None, "refused": None, "fails": 0, "until": 0.0}   # the isolated microphone and how it has been doing


def _detector():
    from speech.transcription import tinyasr
    from terminal_backends.local import hermes_subprocess_env

    from .endpoint_core import Detector
    engine, models = tinyasr.engine_path(), tinyasr.models_dir()
    if engine is None or not tinyasr.ensure_models(tinyasr._LID, tinyasr._VAD, download=False):
        raise RuntimeError("the speech detector is not on this machine yet")
    return Detector(engine, models / tinyasr._LID, models / tinyasr._VAD,
                    hermes_subprocess_env(inherit_credentials=False))


def _watch(rate, hold, spoken=False):
    from .endpoint_core import Watch
    return Watch(_detector(), rate, hold, spoken)


# ── when to stop ──
STOCK_HOLD = 3.0         # Hermes' own default for voice.silence_duration


def _hold(configured) -> float:
    """Seconds without speech that end a recording. Somebody who changed voice.silence_duration keeps it."""
    try:
        return float(configured) if float(configured) != STOCK_HOLD else float(_get("stop_seconds", 1.8))
    except (TypeError, ValueError):
        return 1.8


def _wrap_start(stock):
    @functools.wraps(stock)
    def start(self, on_silence_stop=None):
        if self._recording:
            return stock(self, on_silence_stop)
        self._endpoint = self._endpoint_take = None
        ours = getattr(on_silence_stop, "__module__", "") == _CLI
        self._endpoint_cli = ours
        self._endpoint_wanted = ours and _get("adaptive_stop", True)
        return stock(self, on_silence_stop)
    return start


def _arm(self) -> None:
    """Called once the stream is open (the rate is known) and before the first block is kept."""
    if not getattr(self, "_endpoint_wanted", False):
        return
    self._endpoint_wanted = False
    try:
        self._endpoint = _watch(self._sample_rate, _hold(self._silence_duration)).start()
    except Exception as exc:
        log.warning("stock silence check for this take: %s", exc)


def _wrap_track(stock):
    @functools.wraps(stock)
    def _track_speech(self, rms, now):
        watch = getattr(self, "_endpoint", None)
        if watch is not None and watch.failed:
            log.warning("detector failed, stock silence check for this take: %s", watch.error)
            watch = self._endpoint = None
        if watch is None:
            return stock(self, rms, now)
        watch.push(self._frames[-1])
        if watch.spoken and not self._has_spoken:
            self._has_spoken, self._speech_start = True, now
    return _track_speech


def _wrap_should(stock):
    @functools.wraps(stock)
    def _should_auto_stop(self, rms, now):
        watch = getattr(self, "_endpoint", None)
        if watch is None:
            return stock(self, rms, now)
        if watch.done:
            log.info("Speech ended (%.1fs without speech), auto-stopping", watch.hold)
            return True
        return stock(self, float("inf"), now)             # leaves only the no-speech wait and the hard cap
    return _should_auto_stop


def _finish(self) -> None:
    watch, self._endpoint, self._endpoint_take = getattr(self, "_endpoint", None), None, None
    if watch is not None:
        watch.closed = True
        if watch.spoken:                                  # soft speech is not "too quiet"
            self._peak_rms = max(self._peak_rms, self._silence_threshold)
    stream = self._stream
    if getattr(stream, "on_death", None) is not None:     # a Take lives for one recording
        self._stream = None
        stream.close()


def _wrap_end(stock):
    @functools.wraps(stock)
    def end(self, *a, **k):
        try:
            _finish(self)
        except Exception as exc:
            log.warning("end of take: %s", exc)
        return stock(self, *a, **k)
    return end


def _wrap_capture(mode, stock):
    """The sentence after a talk-over: stock waits for RMS < 200, which rain never gives."""
    @functools.wraps(stock)
    def _capture_until_quiet(stream, np, block, pre_roll, *, endpoint_blocks, max_blocks, sample_rate):
        watch = None
        try:
            if _get("adaptive_stop", True):
                watch = _watch(sample_rate, endpoint_blocks * 0.03, spoken=True)
                for x in pre_roll:
                    watch.push(x)
                watch.start()
        except Exception as exc:
            log.warning("stock silence check after this talk-over: %s", exc)
            watch = None
        if watch is None:
            return stock(stream, np, block, pre_roll, endpoint_blocks=endpoint_blocks, max_blocks=max_blocks,
                         sample_rate=sample_rate)
        frames, quiet = list(pre_roll), 0
        try:
            for _ in range(max_blocks):
                data, _ = stream.read(block)
                frames.append(data.copy())
                watch.push(frames[-1])
                quiet = quiet + 1 if mode._rms(np, data) < mode.SILENCE_RMS_THRESHOLD else 0
                if watch.done or (watch.failed and quiet >= endpoint_blocks):
                    break
        finally:
            watch.closed = True
        return mode.AudioRecorder._write_wav(np.concatenate(frames, axis=0), sample_rate=sample_rate)
    return _capture_until_quiet


# ── which microphone ──
def _bounded(work, seconds: float) -> bool:
    """CoreAudio calls can hang; never wait for them without end."""
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(seconds)
    return not thread.is_alive()


_switch = threading.Lock()
_listening = [0]                          # talk-over listeners with an open stream


def _busy() -> bool:
    """Somebody else in this process is reading a microphone; restarting PortAudio would pull it away."""
    if _listening[0]:
        return True
    listener = sys.modules.get("speech.wake_word.listener")
    return bool(listener is not None and listener.is_listening())


def _follow(mode, rec, device) -> bool:
    """PortAudio lists devices once, when it starts. Restart it when the default microphone changed (or, with
    voice.input_device set, when the list did). True when it was restarted."""
    from .mic import devices
    now = devices()
    before = _seen["input"]
    if before is None:
        _seen["input"] = now
        return False
    if not now[0] or now == before or (now[0] == before[0] and device is None):
        return False
    with _switch:
        for _ in range(20):                               # a listener that is just ending
            if not _busy():
                break
            time.sleep(0.05)
        else:
            log.info("microphone changed while another listener is open; checked again next time")
            return False
        sd, _ = mode._import_audio()
        old = None
        if rec is not None:
            old, rec._stream = rec._stream, None

        def reopen():
            if old is not None:
                for call in (old.stop, old.close):
                    try:
                        call()
                    except Exception:
                        pass
            sd._terminate()
            sd._initialize()
        if not _bounded(reopen, 5):
            raise RuntimeError("PortAudio did not restart in time")
        _seen["input"] = now
    log.info("microphone list changed, now using %s", sd.query_devices(device, "input").get("name"))
    return True


def _wrap_listen(mode, stock):
    @functools.wraps(stock)
    def full_duplex_listen(*a, **k):
        try:
            rec = _seen["rec"]() if _seen["rec"] else None
            stop = a[0] if a else k.get("should_stop")
            if getattr(stop, "__module__", "") == _CLI and _get("follow_input", True) \
                    and not (rec is not None and rec._recording):
                _follow(mode, rec, mode._input_device())
        except Exception as exc:
            log.warning("default microphone not checked: %s", exc)
        _listening[0] += 1
        try:
            return stock(*a, **k)
        finally:
            _listening[0] -= 1
    return full_duplex_listen


def _isolated(rate: int, take):
    """Open *take* on the isolated microphone. None when it is off or resting after failures."""
    from .mic import Closed, Isolated, Refused, default_input
    if not _get("voice_isolation", True):
        return None
    device = default_input()
    if _iso["refused"] == device or time.monotonic() < _iso["until"]:
        return None
    mic = _iso["mic"] = _iso["mic"] or Isolated()
    try:
        stream = take(mic).open(rate, device)
    except Exception as exc:
        if isinstance(exc, Closed):
            return None
        if isinstance(exc, Refused):
            _iso["refused"] = device                      # not tried again until the microphone changes
        _iso["fails"] += 1
        if _iso["fails"] >= 2:                            # each failed start costs seconds: rest, then try again
            _iso["until"] = time.monotonic() + 120
        log.warning("voice processing not available, stock microphone this time: %s", exc)
        return None
    _iso["fails"] = 0
    return stream


def _isolation_off() -> None:
    if _iso["mic"] is not None:
        _iso["mic"].close()


def _open_voice(self, mode, stock) -> bool:
    from .mic import Take
    if self._device is not None or not _get("voice_isolation", True):
        return False
    _, np = mode._import_audio()

    def block(data):
        if self._recording:
            self._on_audio_block(np, data)

    def died(why):
        log.warning("%s mid-take", why)
        _reopen(self, mode, stock, stream)
    if self._stream is not None:
        self._close_stream_with_timeout()                 # two inputs on one device disturb each other
    began = time.monotonic()
    stream = _isolated(self._sample_rate, lambda mic: Take(mic, block, died))
    if stream is None:
        return False
    self._stream, self._stream_device = stream, self._device
    log.info("recording through Apple voice processing (%s), ready in %.2fs", "; ".join(stream.mic.notes),
             time.monotonic() - began)
    return True


_moving = threading.Lock()


def _reopen(self, mode, stock, lost=None) -> None:
    """Carry an open recording over to another stream; what was already said stays in self._frames.
    *lost*: the isolated stream that ended by itself. Without it: the default microphone changed."""
    from .mic import default_input
    with _moving:
        now = default_input()
        moved = bool(now) and now != self._endpoint_device
        if not self._recording or (self._stream is not lost if lost is not None else not moved):
            return
        began = time.monotonic()
        if getattr(self._stream, "on_death", None) is not None:
            self._stream.close()
            self._stream = None
        try:
            if not (moved and _open_voice(self, mode, stock)) and self._recording:
                _isolation_off()
                if moved:
                    _follow(mode, self, self._device)
                if self._stream is not None:
                    self._close_stream_with_timeout()
                try:
                    stock(self)
                except RuntimeError:                      # the new microphone cannot do this take's rate
                    _change_rate(self, mode)
                    stock(self)
        except Exception as exc:
            log.error("no microphone for the rest of this take: %s", exc)
        self._endpoint_device = now
        if not self._recording and getattr(self._stream, "on_death", None) is not None:
            self._stream.close()                          # the take ended meanwhile
            self._stream = None
        log.info("take continues on the %s microphone after %.2fs", "new" if moved else "stock",
                 time.monotonic() - began)


def _change_rate(self, mode) -> None:
    sd, np = mode._import_audio()
    old, new = self._sample_rate, mode._default_input_samplerate(sd, self._device)
    if new == old:
        return
    with self._lock:
        if self._frames:
            said = np.concatenate(self._frames)[:, 0]
            at = np.arange(int(len(said) * new / old)) * old / new
            self._frames = [np.interp(at, np.arange(len(said)), said).astype(np.int16).reshape(-1, 1)]
        self._sample_rate = new
    watch = self._endpoint
    if watch is not None:
        watch.closed = True
        self._endpoint = _watch(new, _hold(self._silence_duration), spoken=watch.spoken).start()


def _follow_take(self, mode, stock) -> None:
    """Notice a new default microphone while a recording is open."""
    from .mic import default_input
    self._endpoint_device = default_input()
    if self._device is not None or not _get("follow_input", True):
        return
    take = self._endpoint_take = object()

    def watch():
        while True:
            time.sleep(0.25)
            if self._endpoint_take is not take:
                return
            try:
                now = default_input()
                if self._recording and now and now != self._endpoint_device:
                    _reopen(self, mode, stock)
            except Exception as exc:
                log.warning("microphone change not followed: %s", exc)
                return
    threading.Thread(target=watch, daemon=True).start()


def _wrap_reader(mode):
    def open_reader(rate):
        """For voice-echo-guard: the isolated microphone as a blocking stream, or None."""
        from .mic import Reader
        if mode._input_device() is not None:
            return None
        rec = _seen["rec"]() if _seen["rec"] else None
        if rec is not None and rec._stream is not None and not rec._recording:
            rec._close_stream_with_timeout()              # an idle stock stream from a fallback take
        return _isolated(rate, Reader)
    return open_reader


def _wrap_release(stock):
    """Recorder shutdown (/voice off, session end) and voice off: let go of the microphone."""
    @functools.wraps(stock)
    def release(self, *a, **k):
        try:
            return stock(self, *a, **k)
        finally:
            _isolation_off()
    return release


def _wrap_enable(stock):
    @functools.wraps(stock)
    def _enable_voice_mode(self, *a, **k):
        out = stock(self, *a, **k)
        try:
            if getattr(self, "_voice_mode", False) and _get("voice_isolation", True):
                from .mic import Isolated
                _iso["mic"] = _iso["mic"] or Isolated()
                threading.Thread(target=_iso["mic"].warm, daemon=True).start()
        except Exception as exc:
            log.warning("voice processing not prepared: %s", exc)
        return out
    return _enable_voice_mode


def _wrap_ensure(mode, stock):
    @functools.wraps(stock)
    def _ensure_stream(self):
        if getattr(self, "_endpoint_cli", False):
            try:
                _follow_take(self, mode, stock)
            except Exception as exc:
                log.warning("default microphone not watched: %s", exc)
            try:
                if _get("follow_input", True):
                    _seen["rec"] = weakref.ref(self)
                    if _follow(mode, self, self._device):
                        self._sample_rate = mode._default_input_samplerate(mode._import_audio()[0], self._device)
            except Exception as exc:
                log.warning("default microphone not checked: %s", exc)
            try:
                if _open_voice(self, mode, stock):
                    return _arm(self)
            except Exception as exc:
                log.warning("voice processing failed, stock microphone: %s", exc)
            _isolation_off()                              # an idle helper still reshapes the device
        stock(self)
        _arm(self)
    return _ensure_stream


# ── load ──
def install(mode) -> None:
    rec = mode.AudioRecorder
    if hasattr(rec, _MARK):
        return
    source = inspect.getsource(rec)
    gone = [n for n in ("self._track_speech(rms, now)", "self._should_auto_stop(rms, now)",
                        "self._peak_rms < self._silence_threshold", "self._frames.append(indata.copy())",
                        "self._has_spoken and rms <= self._silence_threshold", "self._ensure_stream()",
                        "self._stream_device != self._device", "def _close_stream_with_timeout") if n not in source]
    want = ["stream", "np", "block", "pre_roll", "endpoint_blocks", "max_blocks", "sample_rate"]
    if gone or list(inspect.signature(mode._capture_until_quiet).parameters) != want:
        raise RuntimeError(f"AudioRecorder changed ({', '.join(gone) or '_capture_until_quiet'})")
    from . import endpoint_core, mic  # noqa: F401  fail now, not mid-take
    try:
        _seen["input"] = mic.devices()
    except Exception as exc:
        log.warning("default microphone unknown: %s", exc)
    new = {"start": _wrap_start, "_track_speech": _wrap_track, "_should_auto_stop": _wrap_should,
           "_stop_capture": _wrap_end, "_discard": _wrap_end, "shutdown": _wrap_release, "_ensure_stream": functools.partial(_wrap_ensure, mode)}
    new = {name: wrap(getattr(rec, name)) for name, wrap in new.items()}
    for name, fn in new.items():
        setattr(rec, name, fn)
    mode.full_duplex_listen = _wrap_listen(mode, mode.full_duplex_listen)
    mode._capture_until_quiet = _wrap_capture(mode, mode._capture_until_quiet)
    mode._endpoint_reader = _wrap_reader(mode)
    setattr(rec, _MARK, True)


def install_switch(cli_mixin) -> None:
    """Start the helper process with /voice on, end it with /voice off."""
    cli_mixin._enable_voice_mode = _wrap_enable(cli_mixin._enable_voice_mode)
    cli_mixin._disable_voice_mode = _wrap_release(cli_mixin._disable_voice_mode)


def register(ctx) -> None:
    global _get
    if sys.platform != "darwin":
        return

    def get(key, default):
        try:
            value = ctx.get_config(key, default)
        except Exception:
            return default
        if isinstance(default, bool) and isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return value
    _get = get
    from speech.voice import mode
    try:
        install(mode)
        from hermes_cli.cli_voice_mixin import CLIVoiceMixin
        install_switch(CLIVoiceMixin)
    except Exception as exc:
        log.warning("not installed, stock voice stays: %s", exc)
