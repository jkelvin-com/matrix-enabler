"""Hermes plugin voice-echo-guard (classic terminal CLI voice only).

echo_guard: replaces ``speech.voice.mode.full_duplex_listen`` for the CLI's talk-over listener with one
that subtracts the clip being played (see echo_core.py). long_wait: silent, uninterrupted listening for
``wait_minutes`` (0: no limit) instead of three 15 s takes. hermes_voice_isolation (on; its first name road_mode still
works): only a sound with a moving pitch counts as talking over, so water, tyres and wind do not cut the reply. It is
neither Apple's Voice Isolation microphone mode nor voice_isolation of the voice-endpoint plugin. one_listener: the normal recorder and the
talk-over listener never hold the microphone together. Nothing in the Hermes source is edited: functions are
wrapped at load, only when they look as expected, and any error hands over to the stock code.
Settings are read live: ``hermes config set plugins.entries.voice-echo-guard.settings.<key> <value>``.
"""
from __future__ import annotations

import functools
import inspect
import logging
import subprocess
import sys
import threading
import time
from collections import deque

log = logging.getLogger("voice-echo-guard")
_MARK = "_voice_echo_guard"
ISOLATED_BAR = 350.0     # voice isolation leaves near zero between words, and lifts soft speech
VOICE_MS, VOICE_ROLL_MS = 600, 600   # hermes_voice_isolation: the stretch looked at, and extra audio from before it
VOICE_SHARE = 0.45       # of that stretch must be loud: words have gaps, and the pitch test does the rest
LEAK = 1.3               # when the reply still leaks through, a person must be this much louder than it
_CLI = "hermes_cli.cli_voice_mixin"
_get = lambda key, default: default      # replaced in register()


def _voices_only() -> bool:
    """Hermes voice isolation: on, unless it is false under its name or under its first name, road_mode."""
    return bool(_get("hermes_voice_isolation", True) and _get("road_mode", True))


_lock = threading.Lock()
_clips: deque = deque(maxlen=8)          # recent playbacks: {t0, t1, pcm}
_room: dict = {}                         # what was learned about the room, kept between replies


# ── echo guard ──
def _decode(path: str):
    """The clip as float64 mono 16 kHz, through macOS's own afconvert."""
    import os
    import tempfile
    import wave

    import numpy as np
    fd, out = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        subprocess.run(["/usr/bin/afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", path, out],
                       check=True, timeout=10, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
        with wave.open(out, "rb") as w:
            return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64)
    finally:
        os.unlink(out)


def _wrap_play(stock):
    @functools.wraps(stock)
    def play_audio_file(file_path, *a, **k):
        clip = None
        try:
            if _get("echo_guard", True):
                clip = {"t0": time.monotonic(), "t1": None, "pcm": None}

                def load():
                    try:
                        clip["pcm"] = _decode(file_path)
                    except Exception as exc:
                        clip["bad"] = True
                        log.debug("clip not decoded: %s", exc)
                threading.Thread(target=load, daemon=True).start()
                with _lock:
                    _clips.append(clip)
        except Exception as exc:
            log.debug("clip not tracked: %s", exc)
        try:
            return stock(file_path, *a, **k)
        finally:
            if clip is not None:
                clip["t1"] = time.monotonic()
    setattr(play_audio_file, _MARK, stock)
    return play_audio_file


class _Failed(Exception):
    pass


def _listen(mode, should_stop, is_playing, on_trigger, multiplier, sustained_ms, calibration_ms, grace_ms,
            pre_roll_ms, endpoint_silence_ms, max_utterance_ms):
    """Same contract as the stock listener. Raises _Failed only before on_trigger was called."""
    from . import echo_core as ec
    sd, np = mode._import_audio()
    voices = _voices_only()
    if voices:
        pre_roll_ms += VOICE_ROLL_MS
    device = mode._input_device()
    rate = mode._default_input_samplerate(sd, device)
    block = int(rate * 0.03)
    # The multiplier is a bleed workaround; with the bleed removed, more than stock's own default only
    # makes the user shout.
    mult = min(float(multiplier or mode.DEFAULT_BARGE_MULTIPLIER), mode.DEFAULT_BARGE_MULTIPLIER)
    stock = mode._BargeDetector(np, mult=mult, calib_blocks=max(1, calibration_ms // 30),
                                trip_blocks=max(1, sustained_ms // 30), grace_blocks=max(0, grace_ms // 30))
    guard, dec = ec.EchoGuard(), ec.Decimator(rate)
    if _room:
        guard.recall(_room)
    ambient: deque = deque(maxlen=100)
    pre_roll: deque = deque(maxlen=max(1, pre_roll_ms // 30))
    tracked: list = []
    rest = np.zeros(0)
    armed = time.monotonic()
    fired = False
    try:
        with sd.InputStream(device=device, samplerate=rate, channels=1, dtype="int16", blocksize=block) as stream:
            while not should_stop():
                data, overflowed = stream.read(block)
                now = time.monotonic()
                pre_roll.append(data.copy())
                with _lock:
                    fresh = [c for c in _clips if c.get("owner") is not guard
                             and (c["t1"] is None or c["t1"] > armed)]
                for c in fresh:
                    c["owner"] = guard
                    clip = ec.Clip(guard.n - int(max(0.0, now - c["t0"]) * ec.RATE))
                    tracked.append((c, clip))
                    guard.clips.append(clip)
                for c, clip in tracked:
                    if clip.pcm is None and c["pcm"] is not None:
                        clip.pcm = c["pcm"]
                    clip.gave_up = clip.gave_up or bool(c.get("bad"))
                    if clip.end is None and c["t1"] is not None:
                        clip.end = guard.n
                    if overflowed:                       # lost samples: find the clip again
                        clip.sure = 0
                tracked = [t for t in tracked if t[1].end is None or guard.n - t[1].end < 2 * ec.RATE]
                rest = np.concatenate([rest, dec(data[:, 0].astype(np.float64))])
                k = len(rest) // ec.HOP * ec.HOP
                guard.push(rest[:k])
                rest = rest[k:]

                state = guard.state()
                playing = state != "clear" or (bool(is_playing()) if is_playing is not None else False)
                level = mode._rms(np, data)
                if state == "clear" and not playing:
                    ambient.append(level)
                floor = float(np.percentile(list(ambient), 50)) if ambient else mode.SILENCE_RMS_THRESHOLD
                talking = guard.person(floor)
                phase = stock.feed(level, playing)
                if state == "locked":
                    phase = "playback" if talking else None
                elif state == "locating":
                    phase = None                         # under a second; resolves to locked or lost
                if phase is None or (voices and not ec.voiced(guard.out[-ec.EchoCheck.LOOK:])):
                    continue
                log.info("talk-over: state=%s phase=%s level=%.0f floor=%.0f", state, phase, level, floor)
                fired = True
                if on_trigger:
                    try:
                        on_trigger(phase)
                    except Exception as exc:
                        log.debug("trigger callback failed: %s", exc)
                if state == "locked":                    # keep the reply's words out of the transcript
                    with_echo = [x for x in pre_roll]
                    try:
                        n = sum(len(x) for x in with_echo)
                        c16 = guard.cleaned(n / rate)
                        up = np.interp(np.arange(n) * ec.RATE / rate, np.arange(len(c16)), c16)
                        pre_roll = deque([np.clip(up, -32768, 32767).astype(np.int16).reshape(-1, 1)])
                    except Exception:
                        pre_roll = deque(with_echo)
                return mode._capture_until_quiet(
                    stream, np, block, pre_roll, endpoint_blocks=max(1, endpoint_silence_ms // 30),
                    max_blocks=max(1, max_utterance_ms // 30), sample_rate=rate)
    except Exception as exc:
        if fired:
            log.warning("capture after talk-over failed: %s", exc)
            return None
        raise _Failed(str(exc)) from exc
    finally:
        if float(np.median(guard.leak)) < 0.1 and guard.learned > 100:
            _room.update(guard.remember())
    return None


def _listen_isolated(mode, stream, rate, should_stop, is_playing, on_trigger, sustained_ms, grace_ms, pre_roll_ms,
                     endpoint_silence_ms, max_utterance_ms):
    """Talk-over on the microphone that macOS already cleaned (echo cancellation + voice isolation, from the
    voice-endpoint plugin). What is left is silence or a voice, so a low bar is enough; before it cuts the
    reply, that voice is compared with the clip being played. Raises _Failed only before on_trigger."""
    from . import echo_core as ec
    _, np = mode._import_audio()
    voices, noise, share = _voices_only(), False, 0.8
    if voices:
        sustained_ms, pre_roll_ms, share = max(sustained_ms, VOICE_MS), pre_roll_ms + VOICE_ROLL_MS, VOICE_SHARE
    block = int(rate * 0.03)
    need = max(1, sustained_ms // 30)
    check, dec = ec.EchoCheck(), ec.Decimator(rate)
    pre_roll: deque = deque(maxlen=max(1, pre_roll_ms // 30))
    ambient, above = deque(maxlen=100), deque(maxlen=need)
    armed, mine, rest = time.monotonic(), {}, np.zeros(0)
    grace, was_playing, quiet, told, fired, person = 0, False, 10 ** 6, None, False, 0
    leaks: deque = deque(maxlen=60)                       # how loud the reply still gets through, if it does
    try:
        with stream:
            while not should_stop():
                data, _ = stream.read(block)
                now = time.monotonic()
                pre_roll.append(data.copy())
                rest = np.concatenate([rest, dec(data[:, 0].astype(np.float64))])
                check.push(rest)
                rest = rest[:0]
                with _lock:
                    clips = [c for c in _clips if c["t1"] is None or c["t1"] > max(armed, now - 1.5)]
                for c in clips:
                    mine.setdefault(id(c), check.n - int((now - c["t0"]) * ec.RATE))
                playing = bool(clips) or (bool(is_playing()) if is_playing is not None else False)
                if playing and not was_playing and quiet > 33:
                    grace = max(0, grace_ms // 30)        # the canceller settles when sound starts
                was_playing, quiet = playing, 0 if playing else quiet + 1
                level = mode._rms(np, data)
                floor = float(np.percentile(list(ambient), 50)) if ambient else 0.0
                bar = min(max(ISOLATED_BAR, 3.0 * floor), mode.PLAYBACK_MIN_TRIGGER)
                if not playing and level < bar:
                    ambient.append(level)
                grace -= 1
                if playing and len(leaks) >= 3:
                    bar = max(bar, LEAK * float(np.percentile(list(leaks), 80)))
                above.append(level >= bar and grace < 0)
                if sum(above) < share * need:
                    person, noise = 0, False
                    continue
                if not above[-1]:
                    continue
                if voices and not ec.voiced(check.heard, bar):
                    if not noise:
                        noise = True
                        log.info("noise, no voice in it yet: level=%.0f bar=%.0f", level, bar)
                    continue
                if any(c["pcm"] is None and not c.get("bad") for c in clips):
                    continue                              # decoded within a moment
                like = max([check.likeness(c["pcm"], mine[id(c)]) for c in clips if c["pcm"] is not None] or [0.0])
                if like > ec.SURELY:
                    leaks.append(level)
                person = 0 if like > ec.SAME else person + 1
                if clips and person < ec.LOOKS:
                    if person:
                        continue
                    if told is not clips[-1]:
                        told = clips[-1]
                        log.info("the reply's own voice ignored: likeness=%.2f level=%.0f", like, level)
                    continue
                phase = "playback" if playing else "generation"
                log.info("talk-over: isolated phase=%s level=%.0f bar=%.0f likeness=%.2f", phase, level, bar, like)
                fired = True
                if on_trigger:
                    try:
                        on_trigger(phase)
                    except Exception as exc:
                        log.debug("trigger callback failed: %s", exc)
                return mode._capture_until_quiet(
                    stream, np, block, pre_roll, endpoint_blocks=max(1, endpoint_silence_ms // 30),
                    max_blocks=max(1, max_utterance_ms // 30), sample_rate=rate)
    except Exception as exc:
        if fired:
            log.warning("capture after talk-over failed: %s", exc)
            return None
        raise _Failed(str(exc)) from exc
    return None


def _try_isolated(mode, a):
    """(True, result) when the isolated microphone carried the whole turn."""
    for _ in range(3):                                    # again after a microphone change
        opener = getattr(mode, "_endpoint_reader", None)
        if opener is None or a["should_stop"]():
            break
        sd, _np = mode._import_audio()
        rate = mode._default_input_samplerate(sd, mode._input_device())
        stream = opener(rate)
        if stream is None:
            break
        try:
            return True, _listen_isolated(mode, stream, rate, a["should_stop"], a["is_playing"], a["on_trigger"],
                                          a["sustained_ms"], a["grace_ms"], a["pre_roll_ms"],
                                          a["endpoint_silence_ms"], a["max_utterance_ms"])
        except _Failed as exc:
            log.warning("isolated talk-over microphone: %s", exc)
    return bool(a["should_stop"]()), None


def _wrap_listen(mode, stock):
    signature = inspect.signature(stock)

    @functools.wraps(stock)
    def full_duplex_listen(*a, **k):
        try:
            args = signature.bind(*a, **k)
            args.apply_defaults()
            stop = args.arguments["should_stop"]
            ours = getattr(stop, "__module__", "") == _CLI and _get("echo_guard", True)
            cli, told = getattr(_here, "cli", None), args.arguments["on_trigger"]
            if cli is not None and told is not None:
                def on_trigger(phase):
                    told(phase)
                    if cli._voice_recording:              # the user is heard here: the recorder's copy goes
                        threading.Thread(target=_drop_take, args=(cli, "the talk-over has this sentence"),
                                         daemon=True).start()
                args.arguments["on_trigger"] = on_trigger
                a, k = (), dict(args.arguments)
        except Exception:
            ours = False
        if ours:
            try:
                done, wav = _try_isolated(mode, args.arguments)
                if done:
                    return wav
            except Exception as exc:
                log.warning("isolated talk-over failed: %s", exc)
            try:
                return _listen(mode, **args.arguments)
            except Exception as exc:
                log.warning("echo guard failed, using the stock listener: %s", exc)
        return stock(*a, **k)
    setattr(full_duplex_listen, _MARK, stock)
    return full_duplex_listen


# ── long wait ──
_KEEP_S = 1.5        # audio kept from before speech starts
_SLIDE_S = 6.0       # how often silent audio is thrown away


def _wrap_block(stock):
    @functools.wraps(stock)
    def _on_audio_block(self, np, indata):
        try:
            until = getattr(self, "_guard_until", None)
            if until is not None and self._on_silence_stop is not None and self._live is None and not self._has_spoken:
                now = time.monotonic()
                if now >= until:
                    if self._speech_start == 0.0:
                        self._guard_until, self._guard_expired = None, True
                        self._fire_silence_callback()
                        return None
                else:
                    self._max_wait = float("inf")
                    if self._speech_start == 0.0 and now - self._start_time > _SLIDE_S:
                        need, keep = int(_KEEP_S * self._sample_rate), []
                        while self._frames and need > 0:
                            keep.append(self._frames.pop())
                            need -= len(keep[-1])
                        self._frames = keep[::-1]
                        self._start_time, self._peak_rms = now - _KEEP_S, 0
        except Exception as exc:
            self._guard_until, self._max_wait = None, 15.0
            log.warning("long wait off for this take: %s", exc)
        return stock(self, np, indata)
    setattr(_on_audio_block, _MARK, stock)
    return _on_audio_block


def _wrap_start(stock):
    @functools.wraps(stock)
    def _voice_start_recording(self, *a, **k):
        try:
            rec = getattr(self, "_voice_recorder", None)
            if not getattr(self, "_guard_empty", False):
                self._guard_idle = time.monotonic()
            if rec is not None:
                self._voice_arm_guard(rec)
        except Exception as exc:
            log.warning("long wait not armed: %s", exc)
        out = stock(self, *a, **k)
        try:                                              # the first take creates its recorder in stock()
            if rec is None and getattr(self, "_voice_recorder", None) is not None:
                self._voice_arm_guard(self._voice_recorder)
        except Exception as exc:
            log.warning("long wait not armed: %s", exc)
        return out
    setattr(_voice_start_recording, _MARK, stock)
    return _voice_start_recording


def _arm(self, rec) -> None:
    rec._guard_expired, rec._max_wait, rec._guard_until = False, 15.0, None
    minutes = float(_get("wait_minutes", 9) or 0) or float("inf")     # 0: until the user ends it
    if _get("long_wait", True) and minutes > 0.75 and getattr(self, "_voice_continuous", False):
        rec._guard_until = self._guard_idle + minutes * 60


def _wrap_stop(stock):
    @functools.wraps(stock)
    def _voice_stop_and_transcribe(self, *a, **k):
        mine = False
        try:
            rec = getattr(self, "_voice_recorder", None)
            if getattr(self, "_voice_recording", False) and getattr(self, "_guard_idle", None) and rec is not None:
                if getattr(rec, "_guard_expired", False):
                    rec._peak_rms = 0                     # silence: stock drops it before any upload
                    self._no_speech_count, mine = 2, True  # and this empty take is the last one
                    self._guard_empty = False
                elif getattr(rec, "_guard_until", None) is not None:
                    self._no_speech_count, mine = 0, True  # noise takes do not use up the wait
                    self._guard_empty = True              # stock restarts the mic before it returns
        except Exception as exc:
            log.warning("long wait bookkeeping failed: %s", exc)
        out = stock(self, *a, **k)
        try:
            if mine and (self._no_speech_count == 0 or not self._voice_continuous):
                self._guard_empty = False                 # a turn was sent, or listening ended
        except Exception:
            pass
        return out
    setattr(_voice_stop_and_transcribe, _MARK, stock)
    return _voice_stop_and_transcribe


# ── one listener ──
# Stock reopens the recorder after a turn when no talk-over capture is running (_tui_after_turn). That mark is
# gone once the sentence is queued, which can be long before the turn ends, so the recorder opened inside the next
# turn, next to its talk-over listener: one sentence became two messages, and the spoken reply came back as the user's.
_AUTO = "_restart_recording"     # the name of both stock functions that reopen the recorder by themselves
_STUCK_S = 180.0                 # blocked this long with no turn and no sound: a flag got lost, open anyway
_SETTLE_S = 0.3                  # quiet this long after a wait (stock's own pause after a reply)
_VERDICT_S = 1.5                 # a sound in the open take: time to find out whether it is speech
_here = threading.local()        # .cli: the session whose talk-over listener runs in this thread


def _opening(self, step: int) -> None:
    with _lock:
        self._guard_opening = getattr(self, "_guard_opening", 0) + step


def _speaking(self) -> bool:
    from speech.voice.mode import is_audio_output_active
    return not self._voice_tts_done.is_set() or is_audio_output_active()


def _busy(self):
    """Why the recorder must stay closed now, or None."""
    fd = getattr(self, "_voice_fd_active", None)
    for why, yes in (("a turn is running", self._agent_running), ("the reply is being spoken", _speaking(self)),
                     ("talk-over is listening", self._voice_barge_capture.is_set() or (fd is not None and fd.is_set())),
                     ("a take is being transcribed", self._voice_processing),
                     ("a message is waiting", not self._pending_input.empty())):
        if yes:
            return why
    return None


def _wait_free(self) -> bool:
    """Hold an automatic reopen until the microphone is free. True: open now (counted in _guard_opening).
    False: no longer wanted, or another reopen is already waiting."""
    with _lock:
        if getattr(self, "_guard_waiting", False):
            self._guard_again = True
            return False
        self._guard_waiting, self._guard_again = True, False
    told = free = stuck = alone = None
    armed = 0.0                                           # when a listener was started from here; None: it does not run
    try:
        while True:
            now = time.monotonic()
            wanted = (self._voice_mode and self._voice_continuous and not self._voice_recording
                      and not getattr(self, "_should_exit", False))
            if not wanted:
                with _lock:
                    if not self._guard_again:
                        self._guard_waiting = False
                        return False
                    self._guard_again = False
                continue
            _opening(self, 1)                             # before the look: a turn that starts now will see it
            go = False
            try:
                why = _busy(self)
                if why is None:
                    free = free or now
                    go = told is None or now - free >= _SETTLE_S
                else:
                    free = None
                    if told is None:
                        told = why
                        log.info("recorder held back: %s", why)
                    if self._agent_running:
                        self._guard_empty = False         # the long wait starts again after a turn
                    from speech.voice.mode import is_audio_output_active
                    stuck = None if self._agent_running or is_audio_output_active() else stuck or now
                    if stuck is not None and now - stuck > _STUCK_S:
                        log.warning("recorder opened although %s, for %.0fs already", why, now - stuck)
                        go = True
                if go:
                    return True
            finally:
                if not go:
                    _opening(self, -1)
            fd = getattr(self, "_voice_fd_active", None)
            if why is None or (fd is not None and fd.is_set()) or not self._pending_input.empty() \
                    or not (self._agent_running or _speaking(self)):
                if armed and alone is None and now - armed > 1.0:
                    armed = 0.0                           # it ran; after it, another may be needed
                alone = None
            else:                                         # the turn goes on and nobody listens (an empty talk-over)
                alone = alone or now
                if armed == 0.0 and now - alone > 0.5:
                    armed = now
                    threading.Thread(target=self._voice_full_duplex_listener, daemon=True).start()
            time.sleep(0.05)
    finally:
        self._guard_waiting = False


def _drop_take(self, why: str) -> bool:
    """Throw the open take away; the recorder comes back by itself when the microphone is free."""
    with self._voice_lock:
        rec = self._voice_recorder
        if not self._voice_recording or rec is None:
            return False
        self._voice_recording = False
    log.info("open take dropped: %s", why)
    self._guard_empty = False
    try:
        rec.cancel()
    finally:
        if self._voice_mode and self._voice_continuous:
            self._voice_restart_recording_async()
    return True


def _clear_take(self) -> bool:
    """Before the talk-over listener opens: end the recorder's turn on the microphone. A take in which nobody
    spoke is dropped, a sentence is heard to its end. False: the turn was over first."""
    from speech.voice.mode import is_audio_output_active
    began = time.monotonic()
    while getattr(self, "_guard_opening", 0) and time.monotonic() - began < 10:
        time.sleep(0.02)                                  # cancelling a recorder that is still opening leaves it open
    began, closing, user = time.monotonic(), False, False
    while self._voice_recording:
        if not (self._voice_mode and self._voice_continuous):
            return False
        rec = self._voice_recorder
        if not getattr(rec, "_has_spoken", False):
            sound = getattr(rec, "_peak_rms", 0) >= getattr(rec, "_silence_threshold", 200)
            if not sound or is_audio_output_active() or time.monotonic() - began > _VERDICT_S:
                _drop_take(self, "a turn started")
                break
        elif not closing:
            playing = is_audio_output_active()
            # speech first heard while the reply plays is the reply, unless this is the isolated microphone
            user = user or not playing or getattr(getattr(rec, "_stream", None), "on_death", None) is not None
            if not user:
                _drop_take(self, "it heard the spoken reply")
                break
            if playing:                                   # what was said so far counts, the reply does not
                closing = True
                threading.Thread(target=self._voice_stop_and_transcribe, kwargs={"hands_free": True},
                                 daemon=True).start()
            elif not self._agent_running and not _speaking(self):
                return False
        time.sleep(0.03)
    return True


def _wrap_open(stock):
    @functools.wraps(stock)
    def _voice_start_recording(self, *a, **k):
        try:
            auto = sys._getframe(1).f_code.co_name == _AUTO and _get("one_listener", True) \
                and not (self._voice_realtime_config_enabled() and not self._voice_rt_failed)
            go = _wait_free(self) if auto else None       # Ctrl+B and the wake word never wait
        except Exception as exc:
            log.warning("recorder not held back: %s", exc)
            go = None
        if go is False:
            return None
        if go is None:
            _opening(self, 1)
        try:
            return stock(self, *a, **k)
        finally:
            _opening(self, -1)
    setattr(_voice_start_recording, _MARK, stock)
    return _voice_start_recording


def _wrap_close(stock):
    @functools.wraps(stock)
    def _voice_stop_and_transcribe(self, *a, **k):
        try:
            if _get("one_listener", True) and self._voice_barge_capture.is_set() \
                    and _drop_take(self, "the talk-over has this sentence"):
                return None
        except Exception as exc:
            log.warning("take not checked against the talk-over: %s", exc)
        return stock(self, *a, **k)
    setattr(_voice_stop_and_transcribe, _MARK, stock)
    return _voice_stop_and_transcribe


def _wrap_duplex(stock):
    @functools.wraps(stock)
    def _voice_full_duplex_listener(self, *a, **k):
        try:
            if _get("one_listener", True) and not self._voice_realtime_session_alive():
                if not _clear_take(self):
                    return None
                _here.cli = self
        except Exception as exc:
            log.warning("recorder not checked before talk-over: %s", exc)
        try:
            return stock(self, *a, **k)
        finally:
            _here.cli = None
    setattr(_voice_full_duplex_listener, _MARK, stock)
    return _voice_full_duplex_listener


# ── load ──
def _needs(where: str, source: str, *names: str) -> None:
    gone = [n for n in names if n not in source]
    if gone:
        raise RuntimeError(f"{where} changed ({', '.join(gone)})")


def install_echo(mode) -> None:
    if hasattr(mode.full_duplex_listen, _MARK):
        return
    want = ["should_stop", "is_playing", "on_trigger", "multiplier", "sustained_ms", "calibration_ms", "grace_ms",
            "pre_roll_ms", "endpoint_silence_ms", "max_utterance_ms"]
    if list(inspect.signature(mode.full_duplex_listen).parameters) != want:
        raise RuntimeError("full_duplex_listen changed")
    for name in ("_import_audio", "_input_device", "_default_input_samplerate", "_BargeDetector", "_rms",
                 "_capture_until_quiet", "DEFAULT_BARGE_MULTIPLIER", "SILENCE_RMS_THRESHOLD"):
        getattr(mode, name)
    from . import echo_core  # noqa: F401  fail now, not mid-reply
    mode.play_audio_file = _wrap_play(mode.play_audio_file)
    mode.full_duplex_listen = _wrap_listen(mode, mode.full_duplex_listen)


def install_wait(mode, cli_mixin) -> None:
    rec = mode.AudioRecorder
    if hasattr(rec._on_audio_block, _MARK):
        return
    _needs("AudioRecorder", inspect.getsource(rec), "_max_wait", "_speech_start", "_has_spoken", "_start_time",
           "_peak_rms", "_frames", "_sample_rate", "_live", "_on_silence_stop", "_fire_silence_callback",
           "self._peak_rms < self._silence_threshold")
    _needs("voice stop", inspect.getsource(cli_mixin._voice_stop_and_transcribe), "self._no_speech_count >= 3",
           "self._no_speech_count = 0", "_voice_continuous", "_voice_recorder", "_voice_recording")
    start, stop = _wrap_start(cli_mixin._voice_start_recording), _wrap_stop(cli_mixin._voice_stop_and_transcribe)
    rec._on_audio_block = _wrap_block(rec._on_audio_block)
    cli_mixin._voice_arm_guard = _arm
    cli_mixin._voice_start_recording, cli_mixin._voice_stop_and_transcribe = start, stop


def install_one(cli_mixin, tui_mixin) -> None:
    if hasattr(cli_mixin._voice_full_duplex_listener, _MARK):
        return
    _needs("recorder restart after a turn", inspect.getsource(tui_mixin._tui_after_turn), f"def {_AUTO}()",
           "self._voice_start_recording()", "self._voice_barge_capture.is_set()")
    _needs("recorder restart", inspect.getsource(cli_mixin._voice_restart_recording_async), f"def {_AUTO}()",
           "self._voice_start_recording()")
    _needs("talk-over", inspect.getsource(cli_mixin._voice_full_duplex_listener), "self._voice_fd_active", "fd_active.set()",
           "fd_active.clear()", "full_duplex_listen(", "self._voice_barge_capture.set()", "_voice_tts_done")
    _needs("voice stop", inspect.getsource(cli_mixin._voice_stop_and_transcribe), "if not self._voice_recording:",
           "self._voice_processing = True", "self._pending_input.put(", "hands_free")
    new = {"_voice_start_recording": _wrap_open, "_voice_stop_and_transcribe": _wrap_close,
           "_voice_full_duplex_listener": _wrap_duplex}
    new = {name: wrap(getattr(cli_mixin, name)) for name, wrap in new.items()}
    for name, fn in new.items():
        setattr(cli_mixin, name, fn)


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
    from hermes_cli.cli_tui_runtime_mixin import CLITuiRuntimeMixin
    from hermes_cli.cli_voice_mixin import CLIVoiceMixin
    from speech.voice import mode
    for name, install in (("echo_guard", lambda: install_echo(mode)),
                          ("long_wait", lambda: install_wait(mode, CLIVoiceMixin)),
                          ("one_listener", lambda: install_one(CLIVoiceMixin, CLITuiRuntimeMixin))):
        try:
            install()
        except Exception as exc:
            log.warning("%s not installed, stock voice stays: %s", name, exc)
