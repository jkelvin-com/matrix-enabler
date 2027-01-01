"""Hermes plugin voice-state (classic terminal CLI voice only).

Says in ~/.hermes/state/voice/<pid>.json whether a voice talk is going on. Nothing else exposes that outside the
process, and the alarm (scripts/mac_alarm.py) must not ring into a talk. A thread only reads the session's own flags twice a
second; nothing in Hermes is wrapped or changed. The file is written on a change and every 5 s, and is gone when
voice is off. A reader should ignore a file whose "t" is older than 15 s.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time

log = logging.getLogger("voice-state")


def read(cli, playing: bool) -> dict:
    """What the session is doing. "speaking" is the user, "playing" is Hermes."""
    flag = lambda name: bool(getattr(cli, name, False))
    live = getattr(cli, "_voice_rt_session", None)
    capture = getattr(cli, "_voice_barge_capture", None)
    speaking = (flag("_voice_recording") and bool(getattr(getattr(cli, "_voice_recorder", None), "_has_spoken", False))
                or bool(getattr(live, "speaking", False)) or bool(capture is not None and capture.is_set()))
    return {"mode": flag("_voice_mode"), "recording": flag("_voice_recording"), "speaking": speaking,
            "processing": flag("_voice_processing"), "agent": flag("_agent_running"), "playing": bool(playing)}


def watch(get_cli, is_playing, path, stop, step: float = 0.5) -> None:
    end, last, wrote, voice_at, errors = time.monotonic() + 120, None, 0.0, 0.0, 0
    while get_cli() is None:                      # not the terminal CLI: nothing to do
        if time.monotonic() > end or stop.wait(step):
            return
    try:
        while not stop.wait(step):
            try:
                now, state = time.time(), read(get_cli(), is_playing())
                if not state["mode"]:
                    if last is not None:
                        path.unlink(missing_ok=True)
                        last = None
                    continue
                if state["speaking"] or state["playing"]:
                    voice_at = now
                if state != last or now - wrote >= 5:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    tmp = path.with_suffix(".tmp")
                    tmp.write_text(json.dumps({**state, "pid": os.getpid(), "t": now, "voice_at": voice_at}))
                    os.replace(tmp, path)
                    last, wrote = state, now
                errors = 0
            except Exception as exc:
                errors += 1
                if errors >= 20:
                    log.warning("stopped: %s", exc)
                    return
    finally:
        path.unlink(missing_ok=True)


def register(ctx) -> None:
    if sys.platform != "darwin":
        return
    try:
        import atexit

        from hermes_constants import get_hermes_home
        from speech.voice.mode import is_audio_output_active
        manager, stop = ctx._manager, threading.Event()
        path = get_hermes_home() / "state" / "voice" / f"{os.getpid()}.json"
        threading.Thread(target=watch, args=(lambda: getattr(manager, "_cli_ref", None), is_audio_output_active, path, stop),
                         name="voice-state", daemon=True).start()
        atexit.register(lambda: (stop.set(), path.unlink(missing_ok=True)))
    except Exception as exc:
        log.warning("not installed: %s", exc)
