"""Echo rejection for talk-over: numpy only, no audio I/O, so it can be tested offline.

The clip being spoken is known exactly. For each clip: find where it starts in the mic signal
(cross-correlation), subtract it with an adaptive room filter (partitioned frequency-domain Kalman
filter, which tolerates both people talking at once), then ask whether what is left is louder than
the echo that filter normally leaves behind. Everything runs at 16 kHz.
"""
from __future__ import annotations

from collections import deque

import numpy as np

RATE = 16000
HOP = 240                 # 15 ms; a 30 ms listener block is two hops
NFFT = 2 * HOP
PARTS = 16                # 240 ms of room
HIST = RATE * 6           # mic history kept for alignment and replay
MAX_START = int(1.2 * RATE)   # longest believable delay from "play" to sound at the mic
LEAD = 48                 # start the filter 3 ms before the found delay
SURE = 2                  # agreeing looks before a delay is trusted
RATIO = 0.35              # leftover speech must reach this share of the echo's own loudness
EDGES_HZ = (200, 500, 900, 1400, 2000, 2800, 3800, 5500)


class Decimator:
    """Streaming low-pass and resample from the mic rate to 16 kHz."""

    def __init__(self, rate: int) -> None:
        self.rate, self.step = rate, rate / RATE
        cut = min(0.46 * RATE, 0.46 * rate) / rate
        n = np.arange(-32, 33)
        taps = 2 * cut * np.sinc(2 * cut * n) * np.hamming(65)
        self.taps = taps / taps.sum()
        self.tail = np.zeros(64)
        self.pos = 0.0
        self.last = 0.0

    def __call__(self, x: np.ndarray) -> np.ndarray:
        if self.rate == RATE:
            return x
        buf = np.concatenate([self.tail, x])
        y = np.convolve(buf, self.taps, "valid")
        self.tail = buf[-64:]
        y = np.concatenate([[self.last], y])        # y[0] is the previous block's last sample
        at = np.arange(self.pos, len(y) - 1 - 1e-9, self.step)
        self.pos = (at[-1] + self.step if len(at) else self.pos) - (len(y) - 1)
        self.last = y[-1]
        return np.interp(at, np.arange(len(y)), y)


def _shift(x: np.ndarray, frac: float) -> np.ndarray:
    """Delay by a fraction of a sample."""
    n = np.arange(-16, 17)
    return np.convolve(x, np.sinc(n - frac) * np.hamming(33), "same")


class Clip:
    def __init__(self, start: int) -> None:
        self.start = start        # mic sample index when playback was asked for
        self.pcm = None           # float64 @16k, once decoded
        self.delay = None         # samples from start to sound at the mic
        self.end = None           # mic sample index when the player returned
        self.next_try = 0
        self.sure = 0             # how many later looks agreed with the delay
        self.gave_up = False
        self.lag = None           # where the raw microphone last showed the clip, to notice a slip
        self.next_lag = 0


class EchoGuard:
    def __init__(self) -> None:
        self.n = 0                                 # mic samples consumed
        self.mic = np.zeros(HIST)                  # last HIST samples, newest at the end
        self.out = np.zeros(HIST)                  # echo-reduced copy
        self.clips: list[Clip] = []
        f = NFFT // 2 + 1
        self.W = np.zeros((PARTS, f), complex)
        self.P = np.ones((PARTS, f)) * 1.0
        self.X = np.zeros((PARTS, f), complex)
        self.psi = np.ones(f) * 1e5
        freqs = np.fft.rfftfreq(NFFT, 1 / RATE)
        self.bands = [np.flatnonzero((freqs >= a) & (freqs < b)) for a, b in zip(EDGES_HZ, EDGES_HZ[1:])]
        nb = len(self.bands)
        self.leak = np.full(nb, 0.5)
        self.noise = np.full(nb, 1e3)
        self.tail = np.zeros(nb)                   # predicted-echo power with a room-like decay
        self.trained = self.learned = 0            # hops adapted: since last re-lock / ever
        self.scale = 2.0 / NFFT ** 2 * 2           # |rfft|^2 -> mean square of one hop
        self.recalled = False
        self.near_rms: deque = deque(maxlen=400)   # (rms of non-echo speech, echo rms) per hop
        self.done = 0                              # mic samples already filtered

    # ── mic side ──
    def push(self, x: np.ndarray) -> None:
        """Add mic samples (length must be a multiple of HOP) and process what can be processed."""
        k = len(x)
        self.mic = np.concatenate([self.mic[k:], x])
        self.out = np.concatenate([self.out[k:], x])
        self.n += k
        for c in self.clips:
            if c.pcm is None or c.gave_up or self.n < c.next_try or c.end is not None:
                continue
            if c.delay is None or c.sure < 3 or self._poor():
                self._align(c)
        c = self.clips[-1] if self.clips else None
        if c is not None and c.sure >= SURE and c.end is None and self.n >= c.next_lag:
            c.next_lag = self.n + RATE // 2
            look = self._look(self.mic)
            if c.lag is None and look.likeness(c.pcm, c.start) > 0.4:
                c.lag = look.lag
        while self.done + HOP <= self.n:
            self._hop(self.done)
            self.done += HOP
        self.clips = [c for c in self.clips if c.end is None or self.n - c.end < RATE]

    def _get(self, a: int, b: int, buf: np.ndarray) -> np.ndarray:
        """Samples [a, b) in mic time from a history buffer; zeros outside it."""
        i, j = a - self.n + HIST, b - self.n + HIST
        if i >= 0 and j <= HIST:
            return buf[i:j]
        r = np.zeros(b - a)
        lo, hi = max(i, 0), min(j, HIST)
        if hi > lo:
            r[lo - i:hi - i] = buf[lo:hi]
        return r

    def _ref(self, a: int, b: int) -> np.ndarray:
        """What the speaker was playing over [a, b), as timed at the mic."""
        r = np.zeros(b - a)
        for c in self.clips:
            if c.delay is None:
                continue
            i = a - (c.start + c.delay - LEAD)
            lo, hi = max(0, -i), min(b - a, len(c.pcm) - i)
            if hi > lo:
                r[lo:hi] += c.pcm[lo + i:hi + i]
        return r

    def _poor(self) -> bool:
        """The filter is removing little: maybe the clip was placed wrongly, so look again."""
        last = list(self.near_rms)[-30:]
        return sum(n for n, _ in last) > 0.7 * sum(e for _, e in last)

    @property
    def known(self) -> bool:
        return self.learned > 100 and (self.recalled or float(np.median(self.leak)) < 0.2)

    # ── alignment ──
    def _align(self, c: Clip) -> None:
        c.next_try = self.n + int(0.09 * RATE)
        a = max(c.start, self.n - HIST + HOP)
        m = self._get(a, self.n, self.mic)
        if a != c.start:                                              # its beginning is no longer in memory
            c.gave_up = c.delay is None
            return
        if len(m) < int(0.24 * RATE):
            return
        ref = c.pcm[: len(m)]
        size = 1 << int(np.ceil(np.log2(len(m) + len(ref) + PARTS * HOP)))
        f = np.fft.rfftfreq(size, 1 / RATE)
        band = (f > 250) & (f < 5000)
        M, R = np.fft.rfft(m, size) * band, np.fft.rfft(ref, size) * band
        far_enough = min(MAX_START, len(m) - int(0.2 * RATE))
        loud = lambda k: float(np.mean(np.fft.irfft(M, size)[k:len(m)] ** 2)) > 6 * float(self.noise.sum()) + 900
        if self.known:
            # The room is already learned: match against the clip as this room colours it.
            h = np.fft.irfft(self.W, NFFT, axis=1)[:, :HOP].reshape(-1)
            Q = R * np.fft.rfft(h, size)
            g = np.fft.irfft(M * np.conj(Q), size)[:far_enough]
            k = int(np.argmax(g))
            q = np.fft.irfft(Q, size)[: len(m) - k]
            like = g[k] / (np.sqrt(float(q @ q) * float((np.fft.irfft(M, size)[k:len(m)] ** 2).sum())) + 1e-9)
            if like > 0.6 and 0 < k < len(g) - 1 and loud(k):
                l, mid, r = g[k - 1], g[k], g[k + 1]
                self._place(c, k + LEAD, 0.5 * (l - r) / (l - 2 * mid + r - 1e-9), True)
                return
            if self.n - c.start < int(0.7 * RATE):
                return                                                # give the exact match a chance first
        cross = M * np.conj(R)
        mag = np.abs(cross)
        # Partial whitening: sharp peak without lifting empty bands.
        g = np.abs(np.fft.irfft(cross / (mag ** 0.7 + 1e-3 * mag.max() ** 0.7 + 1e-9), size))[:far_enough]
        k = int(np.argmax(g))
        peak = g[k]
        far = np.concatenate([g[: max(0, k - 160)], g[k + 800:]])     # ignore the room's own reflections
        if len(far) and peak > 1.6 * far.max() and peak > 9 * np.sqrt(np.mean(far ** 2)) and loud(k):
            # Earliest strong arrival, so the filter only has to look forward.
            near = g[max(0, k - 80): k + 1]
            k = max(0, k - 80) + int(np.flatnonzero(near > 0.6 * peak)[0])
            self.P[:] = np.maximum(self.P, 1.0)
            self.leak[:] = np.maximum(self.leak, 0.5)
            self.recalled = False
            self.trained = 0
            self._place(c, k, 0.0, False)
        elif c.delay is None and self.n - c.start > int(2.5 * RATE):
            c.gave_up = True                                          # inaudible (headphones) or unknown

    def _place(self, c: Clip, k: int, frac: float, exact: bool) -> None:
        c.next_try = self.n + int((0.09 if c.sure < 3 else 0.5) * RATE)
        if c.delay is not None and abs(k - c.delay) <= (1 if exact else 8):
            c.sure += 1                                               # same place: the lock was right
            return
        c.sure = 0
        if abs(frac) > 0.02:
            c.pcm = _shift(c.pcm, frac)
        c.delay = k
        self._replay(c.start + k - LEAD)

    def _replay(self, since: int) -> None:
        """Re-run the filter over audio that arrived before the clip was located."""
        since = max(since, self.n - HIST + NFFT, 0)
        back = max(0, (self.done - since + HOP - 1) // HOP)
        self.done -= back * HOP
        for _ in range(min(back, len(self.near_rms))):
            self.near_rms.pop()
        for p in range(PARTS):      # rebuild reference history at the new point
            e = self.done - p * HOP
            self.X[p] = np.fft.rfft(self._ref(e - NFFT, e))

    # ── adaptive filter ──
    def _hop(self, a: int) -> None:
        b = a + HOP
        y = self._get(a, b, self.mic)
        x = self._ref(b - NFFT, b)
        self.X = np.roll(self.X, 1, axis=0)
        self.X[0] = np.fft.rfft(x)
        X, active = self.X, bool(np.any(x)) or bool(np.any(np.abs(self.X[:, 5:60]) > 1.0))
        if active:
            yh = np.fft.irfft((self.W * X).sum(0), NFFT)[HOP:]
            e = y - yh
            E = np.fft.rfft(np.concatenate([np.zeros(HOP), e]))
            E2 = np.abs(E) ** 2
            self.psi = 0.7 * self.psi + 0.3 * E2
            X2 = np.abs(X) ** 2
            mu = self.P / (0.5 * (self.P * X2).sum(0) + self.psi + 1e-3)
            g = np.fft.irfft(mu * np.conj(X) * E, NFFT, axis=1)
            g[:, HOP:] = 0
            self.W += np.fft.rfft(g, axis=1)
            A = 0.9995
            self.P = A * A * (1 - 0.5 * mu * X2) * self.P + (1 - A * A) * np.abs(self.W) ** 2 + 1e-9
            # A posteriori error: uses what this hop just taught the filter.
            Yh = (self.W * X).sum(0)
            yh2 = np.fft.irfft(Yh, NFFT)[HOP:]
            e2 = y - yh2
            if e2 @ e2 < e @ e:
                e, yh = e2, yh2
        else:
            e, yh = y, np.zeros(HOP)
        win = np.concatenate([np.zeros(HOP), e])
        Eb = self._band(np.abs(np.fft.rfft(win)) ** 2)
        Yb = self._band(np.abs(np.fft.rfft(np.concatenate([np.zeros(HOP), yh]))) ** 2) if active else np.zeros(len(self.bands))
        Ys = self.tail = np.maximum(Yb, 0.82 * self.tail)
        if active:
            self.trained += 1
            self.learned += 1
            loud = Ys > 20 * self.noise
            r = np.clip(Eb / (Ys + 1e-9), 1e-4, 1.0)
            up = 0.02 if self.trained > 40 else 0.1
            step = np.where(r < self.leak, 0.08, up * np.minimum(1, self.leak / r))
            self.leak = np.where(loud, self.leak + step * (r - self.leak), self.leak)
        else:
            self.noise = np.where(Eb < self.noise, 0.7 * self.noise + 0.3 * Eb, self.noise * 1.004 + 0.1)
        extra = np.maximum(0.0, Eb - 3.0 * self.leak * Ys - 3.0 * self.noise)
        self.near_rms.append((float(np.sqrt(extra.sum())), float(np.sqrt(Ys.sum()))))
        i = a - self.n + HIST
        if i >= 0:
            self.out[i:i + HOP] = e

    def _band(self, p: np.ndarray) -> np.ndarray:
        return np.array([p[ix].sum() for ix in self.bands]) * self.scale

    def remember(self) -> dict:
        return {"W": self.W.copy(), "P": self.P.copy(), "leak": self.leak.copy(), "learned": self.learned,
                "trained": self.trained}

    def recall(self, room: dict) -> None:
        for key, value in room.items():
            setattr(self, key, value.copy() if hasattr(value, "copy") else value)
        # The laptop may have moved since: keep the shape, but stay ready to relearn it.
        self.P = np.maximum(self.P, 0.1)
        self.trained = 0
        self.leak = np.maximum(self.leak, 0.3)    # trusted again only once it is seen working
        self.recalled = True

    # ── verdict ──
    def state(self) -> str:
        """'clear' no clip, 'locating' clip not found yet, 'locked' echo removed, 'lost' not found."""
        live = [c for c in self.clips if c.end is None or self.n - c.end < int(0.35 * RATE)]
        if not live:
            return "clear"
        if live[-1].sure >= SURE:
            return "locked"
        late = live[-1].delay is None and self.n - live[-1].start > int(2.7 * RATE)
        return "lost" if late or live[-1].gave_up else "locating"

    def talking(self, floor: float, hops: int = 22, need: float = 0.7) -> bool:
        """True when most of the last 330 ms holds speech that is not the clip."""
        if len(self.near_rms) < hops + 26:
            return False
        near, echo = np.array(list(self.near_rms)[-(hops + 26):]).T
        recent = np.array([echo[i:i + 27].max() for i in range(hops)])    # loudest echo of the last 0.4 s
        # Ask for more while the room is still being learned (first seconds of the first reply).
        ratio = max(RATIO, min(1.1 - self.trained / 200, 2.0 * float(np.sqrt(np.median(self.leak)))))
        bar = np.maximum(max(260.0, 1.5 * floor), np.maximum(ratio * echo[26:], 0.5 * ratio * recent))
        return int((near[26:] > bar).sum()) >= need * hops

    def leftover(self) -> float:
        """How much what is left after the subtraction still resembles a clip (see EchoCheck)."""
        look = self._look(self.out)
        return max([look.likeness(c.pcm, c.start) for c in self.clips if c.pcm is not None] or [0.0])

    def _look(self, buf: np.ndarray) -> "EchoCheck":
        look = EchoCheck()
        look.n, look.heard = self.n, buf[-look.LOOK:]
        return look

    def _slipped(self) -> bool:
        """Lost audio (a skipped cycle under load) moves the clip against the microphone, and a subtraction at
        the old place leaves everything. Find it again at its new place and start judging afresh."""
        c = self.clips[-1] if self.clips else None
        if c is None or c.delay is None or c.lag is None:
            return False
        look = self._look(self.mic)
        look.heard = look.heard.copy()
        look.heard[:-RATE // 4] = 0                       # only what came after the slip
        like, moved = look.likeness(c.pcm, c.start), look.lag - c.lag
        if like < 0.2 or not 6 < abs(moved) < RATE // 4:
            return False
        c.delay, c.lag = c.delay + moved, look.lag
        self._replay(self.n - RATE // 4)
        self.near_rms.clear()
        return True

    def person(self, floor: float) -> bool:
        """talking(), after ruling out a clip that slipped and leftovers that are still the clip."""
        return self.talking(floor) and not self._slipped() and self.leftover() <= SAME


    def cleaned(self, seconds: float) -> np.ndarray:
        return self.out[-int(seconds * RATE):]


SAME, SURELY = 0.34, 0.36  # likeness above these: the clip and not a person; certainly the clip
LOOKS = 3                  # loud blocks in a row that must agree on a person
VOICED = 0.5               # Hermes voice isolation: a frame this periodic has a pitch


def voiced(x: np.ndarray, bar: float = 0.0) -> bool:
    """Hermes voice isolation: does *x* (about 0.6 s at 16 kHz) hold a voice? Water, tyres and wind have no pitch; an engine,
    horn or siren has one, but neither its tone colour nor its pitch moves the way speech does. Frames well under *bar* do not count:
    that is the spoken reply leaking between two splashes."""
    size, n = 2048, 640                                   # 40 ms frames, every 20 ms
    win, f = np.hanning(n), np.fft.rfftfreq(size, 1 / RATE)
    frames = np.lib.stride_tricks.sliding_window_view(x, n)[::n // 2]
    P = np.abs(np.fft.rfft(frames * win, size)) ** 2
    r = np.fft.irfft(P * ((f > 200) & (f < 3500)), size)[:, :230]       # above the rumble
    r /= (r[:, :1] + 1e-9) * np.fft.irfft(np.abs(np.fft.rfft(win, size)) ** 2, size)[:230] * (1 / (win @ win))
    lag = 40 + r[:, 40:229].argmax(1)                     # 400 to 70 Hz
    peak = r[np.arange(len(r)), lag] * (np.sqrt(np.mean(frames ** 2, axis=1)) >= 0.7 * bar)
    step = np.abs(np.log(lag[1:] / lag[:-1]))
    pair = (np.minimum(peak[1:], peak[:-1]) > VOICED) & (step < 0.12)   # the pitch carries on
    on = np.append(pair, False) | np.append(False, pair)
    if on.sum() < 6 or np.median((r[:, 10:36].max(1) - peak)[on]) > -0.1:      # too little, or higher than a voice
        return False
    edges = (200, 400, 700, 1100, 1700, 2500, 3500)
    tone = 10 * np.log10(np.array([P[:, (f >= a) & (f < b)].sum(1) for a, b in zip(edges, edges[1:])]) + 1e-3)
    moves = np.sqrt(np.mean(np.var((tone - tone.mean(0))[:, on], axis=1)))     # dB, loudness taken out
    return bool(moves > 2.0 and step[pair].mean() > 0.004)


class EchoCheck:
    """Is what the (already cleaned) microphone hears the clip being played? No filter and no lock to keep:
    each look compares the last LOOK seconds with the clip at every believable delay."""
    LOOK = int(0.6 * RATE)

    def __init__(self) -> None:
        self.n = self.lag = 0                             # lag: the delay of the best match
        self.heard = np.zeros(self.LOOK)

    def push(self, x: np.ndarray) -> None:
        self.n += len(x)
        self.heard = np.concatenate([self.heard, x])[-self.LOOK:]

    def likeness(self, pcm: np.ndarray, start: int) -> float:
        """Highest normalised correlation (0..1) with the clip that began at mic sample *start*."""
        size, span = 1 << 15, self.LOOK + MAX_START
        a = self.n - span - start                         # clip position of the oldest sample of interest
        ref = np.zeros(span)
        lo, hi = max(0, -a), min(span, len(pcm) - a)
        if hi <= lo:
            return 0.0
        ref[lo:hi] = pcm[lo + a:hi + a]
        f = np.fft.rfftfreq(size, 1 / RATE)
        tilt = np.where((f > 250) & (f < 5000), np.minimum(f, 3000) / 1000, 0)   # flatten speech: sharper match
        M, R = np.fft.rfft(self.heard, size) * tilt, np.fft.rfft(ref, size) * tilt
        m, r = np.fft.irfft(M, size)[:self.LOOK], np.fft.irfft(R, size)[:span]
        g = np.abs(np.fft.irfft(np.fft.rfft(r, size) * np.conj(np.fft.rfft(m, size)), size))[:MAX_START]
        power = np.concatenate([[0.0], np.cumsum(r * r)])
        local = (power[self.LOOK:] - power[:-self.LOOK])[:MAX_START]
        ok = local > 0.05 * local.max() + 1.0
        if not ok.any():
            return 0.0
        fit = np.where(ok, g / np.sqrt(local * float(m @ m) + 1e-9), 0.0)
        at = int(np.argmax(fit))
        self.lag = MAX_START - at                         # the newest sample of interest has delay 0
        return float(fit[at])
