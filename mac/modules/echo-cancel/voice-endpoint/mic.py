"""Which microphone is the default right now, and capture through Apple's voice processing (vpmic helper)."""
from __future__ import annotations

import atexit
import ctypes
import os
import queue
import select
import subprocess
import threading
import time
from pathlib import Path

HELPER = Path(__file__).with_name("vpmic")


class _Address(ctypes.Structure):
    _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]


_core = None


def _ask(selector: bytes, size: int) -> bytes:
    global _core
    if _core is None:
        _core = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
    where = _Address(int.from_bytes(selector, "big"), int.from_bytes(b"glob", "big"), 0)
    found, length = ctypes.create_string_buffer(size), ctypes.c_uint32(size)
    status = _core.AudioObjectGetPropertyData(ctypes.c_uint32(1), ctypes.byref(where), ctypes.c_uint32(0), None,
                                              ctypes.byref(length), found)
    if status:
        raise OSError(f"CoreAudio status {status}")
    return found.raw[:length.value]


def default_input() -> int:
    """CoreAudio's id of the current default input; 0 when there is none."""
    return int.from_bytes(_ask(b"dIn ", 4), "little")


def devices() -> tuple:
    """(default input, all device ids). Only reads; opens nothing."""
    return default_input(), _ask(b"dev#", 4096)


class Refused(RuntimeError):
    """This microphone cannot be used this way at all (no permission, voice processing refused)."""


class Closed(RuntimeError):
    """Voice was switched off while the microphone was starting."""


class Isolated:
    """One vpmic process for the whole voice session. It idles with the microphone released and is told to
    go and pause, so a take does not pay for a process start. Started means audio blocks arrive, NOT that they
    hold sound: voice isolation sends pure zeros while nobody speaks."""
    WARM, COLD = 1.5, 4.0     # seconds to wait for the first block: idle process, new process
    LINGER = 3.0              # the next take or the talk-over listener usually follows at once
    STALL, MUTE = 2.0, 20.0   # no blocks at all; a new process that only ever sent zeros

    def __init__(self, command=None) -> None:
        self.command = command or [str(HELPER)]
        self.lock = threading.RLock()
        self.proc = self.user = self.timer = self.device = None
        self.running = self.heard = False
        self.gen = self.epoch = self.rate = 0
        self.live = threading.Event()
        self.notes: list = []
        atexit.register(self.close)

    # ── process ──
    def _alive(self) -> bool:
        proc = self.proc
        return proc is not None and proc.poll() is None

    def _spawn(self) -> None:
        self.running, self.heard, self.notes, self.live = False, False, [], threading.Event()
        self.proc = proc = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=subprocess.PIPE, bufsize=0)
        threading.Thread(target=self._listen_notes, args=(proc,), daemon=True).start()
        threading.Thread(target=self._read, args=(proc,), daemon=True).start()

    def _kill(self) -> None:
        proc, self.proc, self.running = self.proc, None, False
        if proc is None:
            return
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(0.5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(1)

    def _say(self, line: str) -> None:
        self.proc.stdin.write((line + "\n").encode())

    def _listen_notes(self, proc) -> None:
        for raw in proc.stderr:
            line = raw.decode(errors="replace").strip()
            if proc is not self.proc:
                continue
            if line.startswith("live "):
                if line.split()[1] == str(self.gen):
                    self.live.set()
            elif line:
                self.notes = [*self.notes, line][-4:]

    def _read(self, proc) -> None:
        import numpy as np
        fd, held, user, last, since = proc.stdout.fileno(), b"", None, 0.0, 0.0
        why = "voice processing ended"
        while True:
            ready = select.select([fd], [], [], 0.25)[0]
            now = time.monotonic()
            if self.user is not user:                     # a new take: drop what is left of the old one
                user, held, last, since = self.user, held[len(held) // 2 * 2:], now, now
            if ready:
                data = os.read(fd, 65536)
                if not data:
                    break
                last, held = now, held + data
                size = int(self.rate * 0.03) * 2
                while user is not None and size and len(held) >= size:
                    block, held = np.frombuffer(held[:size], np.int16).reshape(-1, 1), held[size:]
                    self.heard = self.heard or bool(block.any())
                    try:
                        user.on_block(block)
                    except Exception:                     # a bad take must not end the microphone
                        pass
                if user is None:
                    held = held[len(held) // 2 * 2:]
            if user is None or not user.started or proc is not self.proc:
                continue
            if now - last > self.STALL:
                why = "voice processing sent no audio"
                break
            if user.mute_ends and not self.heard and now - since > self.MUTE:
                why = "voice processing sent only silence"
                break
        with self.lock:
            mine = proc is self.proc
            victim = self.user if mine else None
            if mine:
                self.user = None
                self._kill()
        if victim is not None and victim.started and not victim.closing:
            victim.on_death(why)

    # ── use ──
    def warm(self) -> None:
        """Have the process ready. Does not open the microphone."""
        with self.lock:
            if not self._alive():
                self._spawn()

    def _go(self, rate: int, timeout: float, epoch: int) -> bool:
        self.gen += 1
        self.live.clear()
        self.rate, self.running = rate, True
        try:
            self._say(f"go {self.gen} {rate}")
        except OSError:
            pass
        end = time.monotonic() + timeout
        while time.monotonic() < end and epoch == self.epoch and self._alive():
            if self.live.wait(0.02):
                return True
        return False

    def acquire(self, user: "Take", rate: int, device) -> None:
        end = time.monotonic() + 1.0
        while self.user is not None and time.monotonic() < end:      # a talk-over listener that is just ending
            time.sleep(0.02)
        epoch = self.epoch
        with self.lock:
            if self.user is not None:
                raise RuntimeError("the isolated microphone is in use")
            if self.timer is not None:
                self.timer.cancel()
            if self.device is not None and device != self.device:
                self._kill()
            self.device = device
            self.user = user
            try:
                if self._alive() and self.running and self.rate == rate and self.live.is_set():
                    user.started = True
                    return
                for cold in ((False, True) if self._alive() else (True,)):
                    if cold:
                        self._kill()
                        if epoch != self.epoch:
                            raise Closed("voice was switched off")
                        self._spawn()
                    if self._go(rate, self.COLD if cold else self.WARM, epoch):
                        user.started = True
                        return
                    if epoch != self.epoch:
                        raise Closed("voice was switched off")
                code = self.proc.poll() if self.proc else None
                text = "; ".join(self.notes) or "no audio from voice processing"
                raise (Refused if code in (3, 4) else RuntimeError)(text)
            except BaseException:
                self.user = None
                self._kill()
                raise

    def release(self, user: "Take") -> None:
        with self.lock:
            if self.user is not user:
                return
            self.user = None
            if self.timer is not None:
                self.timer.cancel()
            self.timer = threading.Timer(self.LINGER, self._pause)
            self.timer.daemon = True
            self.timer.start()

    def _pause(self) -> None:
        with self.lock:
            if self.user is None and self.running and self._alive():
                self.running = False
                try:
                    self._say("pause")
                except OSError:
                    pass

    def close(self) -> None:
        """Voice off or session end: the process goes, and the microphone with it."""
        self.epoch += 1                                   # first, so a start in progress gives up
        with self.lock:
            if self.timer is not None:
                self.timer.cancel()
            user, self.user = self.user, None
            if user is not None:
                user.closing = True
            self._kill()


class Take:
    """One recording. Stands in for a started sd.InputStream."""
    mute_ends = True

    def __init__(self, mic: Isolated, on_block, on_death) -> None:
        self.mic, self.on_block, self.on_death = mic, on_block, on_death
        self.started = self.closing = False

    def open(self, rate: int, device) -> "Take":
        self.mic.acquire(self, rate, device)
        return self

    @property
    def active(self) -> bool:
        return self.started and not self.closing and self.mic.user is self

    def stop(self) -> None:
        self.closing = True
        self.mic.release(self)

    close = stop


class Reader(Take):
    """The same microphone with InputStream's blocking read(), for the talk-over listener."""
    mute_ends = False

    def __init__(self, mic: Isolated) -> None:
        self.blocks: queue.Queue = queue.Queue()
        super().__init__(mic, self.blocks.put, self.blocks.put)
        self.rest, self.device, self.looked = None, None, 0.0

    def open(self, rate: int, device) -> "Reader":
        self.device = device
        return super().open(rate, device)

    def __enter__(self) -> "Reader":
        return self

    def __exit__(self, *exc) -> None:
        self.stop()

    def read(self, n: int):
        import numpy as np
        if time.monotonic() - self.looked > 0.5:
            self.looked = time.monotonic()
            if default_input() not in (0, self.device):
                raise RuntimeError("the default microphone changed")
        got = [] if self.rest is None else [self.rest]
        while sum(map(len, got)) < n:
            try:
                block = self.blocks.get(timeout=0.3)
            except queue.Empty:
                if self.active:
                    continue
                raise RuntimeError("the isolated microphone was closed") from None
            if isinstance(block, str):
                raise RuntimeError(block)
            got.append(block)
        data = np.concatenate(got)
        self.rest = data[n:]
        return data[:n], False
