"""Has the user stopped talking? Asks the speech detector Hermes already ships (Silero, inside hermes-asr),
so steady noise of any loudness is not speech. No audio I/O here: it can be tested offline."""
from __future__ import annotations

import json
import subprocess
import threading
import time
from collections import deque

import numpy as np

RATE = 16000
CONTEXT_S = 6.0
LEAD = np.zeros(RATE // 2, np.int16)     # the detector needs a moment of quiet before the first word
TICK_WAITING, TICK_TALKING = 0.5, 0.3


class Resampler:
    """Streaming low-pass and resample of int16 mono to 16 kHz."""

    def __init__(self, rate: int) -> None:
        self.step = rate / RATE
        cut = 0.46 * min(1.0, RATE / rate)
        n = np.arange(-48, 49)
        taps = 2 * cut * np.sinc(2 * cut * n) * np.hamming(97)
        self.taps, self.tail, self.pos = taps / taps.sum(), np.zeros(96), 0.0
        self.last = 0.0

    def __call__(self, x):
        buf = np.concatenate([self.tail, x.astype(np.float64)])
        y = np.concatenate([[self.last], np.convolve(buf, self.taps, "valid")])
        self.tail, self.last = buf[-96:], y[-1]
        at = np.arange(self.pos, len(y) - 1 - 1e-9, self.step)
        self.pos = (at[-1] + self.step if len(at) else self.pos) - (len(y) - 1)
        return np.clip(np.interp(at, np.arange(len(y)), y), -32768, 32767).astype(np.int16)


class Detector:
    def __init__(self, engine, lid, vad, env=None) -> None:
        self.cmd = [str(engine), "detect", "--lid", str(lid), "--vad", str(vad), "--candidates", "en",
                    "--threads", "1"]
        self.env = env

    def __call__(self, pcm) -> float:
        """Seconds of speech in 16 kHz int16 samples."""
        done = subprocess.run(self.cmd, input=np.concatenate([LEAD, pcm]).tobytes(), capture_output=True,
                              timeout=3, check=True, env=self.env)
        return float(json.loads(done.stdout)["speech"])


class Watch:
    """push() audio blocks; ``spoken`` turns True once speech is heard, ``done`` once it has been over for
    ``hold`` seconds, ``failed`` when the detector cannot answer (the caller goes back to stock)."""

    def __init__(self, detect, rate: int, hold: float, spoken: bool = False) -> None:
        self.detect, self.hold, self.spoken = detect, max(0.6, float(hold)), spoken
        self.done = self.failed = self.closed = False
        self.error = ""
        self._in: deque = deque()
        self._resample = Resampler(rate)
        self._pcm = np.zeros(0, np.int16)
        self._clear = self._errors = 0

    def push(self, block) -> None:
        self._in.append(block)

    def check(self) -> None:
        """One look at the audio so far."""
        fresh = []
        while self._in:
            fresh.append(self._in.popleft().reshape(-1))
        if fresh:
            keep = int((CONTEXT_S + self.hold) * RATE)
            self._pcm = np.concatenate([self._pcm, self._resample(np.concatenate(fresh))])[-keep:]
        window = int(self.hold * RATE)
        if len(self._pcm) < RATE // 2:
            return
        talking = self.detect(self._pcm[-window:]) > 0
        if talking:
            self.spoken, self._clear = True, 0
        elif self.spoken and len(self._pcm) >= window:
            # A short window can miss a soft word; the detector is surer when it has heard what came before.
            # Speech in the last `hold` seconds = speech with them minus speech without them.
            if len(self._pcm) > window and self.detect(self._pcm) - self.detect(self._pcm[:-window]) > 0.02:
                self._clear = 0
            else:
                self._clear += 1
                self.done = self._clear >= 2

    def run(self) -> None:
        while not (self.closed or self.done or self.failed):
            began = time.monotonic()
            try:
                self.check()
                self._errors = 0
            except Exception as exc:
                self._errors += 1
                self.error, self.failed = str(exc)[:200], self._errors >= 3
            time.sleep(max(0.05, (TICK_TALKING if self.spoken else TICK_WAITING) - (time.monotonic() - began)))

    def start(self) -> "Watch":
        threading.Thread(target=self.run, daemon=True, name="voice-endpoint").start()
        return self
