"""Offline tests for echo-cancel: made-up sound, a stand-in microphone program, no real audio.
Needs numpy. With Hermes' own Python and HERMES_SRC set, the plugins are also loaded into the real voice code."""
import importlib.util
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:
    print("skipped, this Python has no numpy")
    sys.exit(0)

MOD = Path(__file__).resolve().parent.parent / "modules" / "echo-cancel"


def load(folder, as_name):
    spec = importlib.util.spec_from_file_location(as_name, MOD / folder / "__init__.py",
                                                  submodule_search_locations=[str(MOD / folder)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[as_name] = module
    spec.loader.exec_module(module)
    return module


guard, endpoint = load("voice-echo-guard", "echo_guard_t"), load("voice-endpoint", "endpoint_t")
from echo_guard_t import echo_core as ec  # noqa: E402
from endpoint_t import endpoint_core, mic  # noqa: E402


def voice(seed, seconds, loud=3000):
    """Noise shaped like speech: a few bands, in syllables."""
    rng, n = np.random.default_rng(seed), int(seconds * ec.RATE)
    f = np.fft.rfftfreq(n, 1 / ec.RATE)
    out = np.zeros(n)
    for lo, hi in ((150, 700), (700, 1800), (1800, 3800)):
        band = np.fft.irfft(np.fft.rfft(rng.standard_normal(n)) * ((f > lo) & (f < hi)), n)
        steps = np.repeat(rng.random(int(seconds * 7) + 2) ** 2, ec.RATE // 7 + 1)[:n]
        out += band / band.std() * np.convolve(steps, np.ones(400) / 400, "same")
    return out / out.std() * loud


class Echo(unittest.TestCase):
    def feed(self, mic_sound, clip):
        g = ec.EchoGuard()
        c = ec.Clip(0)
        c.pcm = clip.copy()
        g.clips.append(c)
        hits = 0
        for i in range(0, len(mic_sound) // 480 * 480, 480):
            g.push(mic_sound[i:i + 480])
            hits += g.state() == "locked" and g.person(60.0)
        return g, hits

    def setUp(self):
        self.clip = voice(1, 6)
        room = np.zeros(1500)
        room[[0, 90, 400, 1100]] = 0.5, 0.2, 0.1, 0.05
        heard = np.convolve(np.concatenate([np.zeros(2400), self.clip]), room)[:len(self.clip)]
        self.heard = heard + np.random.default_rng(9).normal(0, 20, len(heard))

    def test_the_reply_alone_does_not_trip(self):
        g, hits = self.feed(self.heard, self.clip)
        self.assertEqual((g.state(), hits), ("locked", 0))

    def test_a_person_over_the_reply_trips(self):
        both = self.heard.copy()
        both[4 * ec.RATE:] += voice(2, 2, 2500)
        self.assertGreater(self.feed(both, self.clip)[1], 0)

    def test_likeness_tells_the_clip_from_a_person(self):
        for sound, same in ((self.heard, True), (voice(3, 6), False)):
            look = ec.EchoCheck()
            look.push(sound[:3 * ec.RATE])
            self.assertEqual(look.likeness(self.clip, 0) > ec.SURELY, same)


class Endpoint(unittest.TestCase):
    def watch(self, detect, spoken=False):
        return endpoint_core.Watch(detect, 16000, 1.8, spoken)

    def test_ends_after_speech_even_in_loud_noise(self):
        # The detector hears speech only where the samples are 9999; the rest is loud "rain".
        w = self.watch(lambda pcm: float((pcm > 9000).sum()) / 16000)
        rain = np.random.default_rng(4).integers(-4000, 4000, 16000).astype(np.int16)
        for _ in range(4):
            w.push(rain); w.check()
        self.assertEqual((w.spoken, w.done), (False, False))
        w.push(np.full(16000, 9999, np.int16)); w.check()
        self.assertTrue(w.spoken)
        w.push(rain); w.check()
        self.assertFalse(w.done)
        for _ in range(3):
            w.push(rain); w.check()
        self.assertTrue(w.done)

    def test_a_broken_detector_hands_over(self):
        def broken(_):
            raise OSError("gone")
        w = self.watch(broken).start()
        w.push(np.zeros(16000, np.int16))
        end = time.monotonic() + 5
        while not w.failed and time.monotonic() < end:
            time.sleep(0.05)
        self.assertTrue(w.failed)

    def test_seconds_before_it_ends(self):
        self.assertEqual([endpoint._hold(x) for x in (3.0, 3, 5, 1.2, None)], [1.8, 1.8, 5.0, 1.2, 1.8])


FAKE = """
import sys, threading, time
on = [0]
def sound():
    while True:
        if on[0]:
            sys.stdout.buffer.write(b"\\x05\\x00" * 480); sys.stdout.buffer.flush()
        time.sleep(0.01)
threading.Thread(target=sound, daemon=True).start()
for line in sys.stdin:
    w = line.split()
    on[0] = w[0] == "go"
    if on[0]: print("live", w[1], file=sys.stderr, flush=True)
"""


class Microphone(unittest.TestCase):
    def test_start_read_reuse_close(self):
        m = mic.Isolated([sys.executable, "-c", FAKE])
        blocks = []
        take = mic.Take(m, blocks.append, self.fail).open(16000, 1)
        time.sleep(0.3)
        take.stop()
        self.assertTrue(blocks and blocks[0].shape == (480, 1) and blocks[0][0, 0] == 5)
        first = m.proc
        again = mic.Take(m, blocks.append, self.fail).open(16000, 1)
        self.assertIs(m.proc, first)
        again.stop()
        m.close()
        self.assertIsNotNone(first.poll())

    def test_without_permission_it_is_refused(self):
        m = mic.Isolated([sys.executable, "-c", "import sys; sys.exit(3)"])
        with self.assertRaises(mic.Refused):
            mic.Take(m, print, print).open(16000, 1)


@unittest.skipUnless(os.environ.get("HERMES_SRC"), "HERMES_SRC is not set")
class RealHermes(unittest.TestCase):
    def test_both_plugins_fit_the_voice_code(self):
        sys.path.insert(0, os.environ["HERMES_SRC"])
        os.environ["HERMES_HOME"] = tempfile.mkdtemp()
        from hermes_cli.cli_voice_mixin import CLIVoiceMixin
        from speech.voice import mode

        class Ctx:
            def get_config(self, key, default):
                return default
        with self.assertNoLogs("voice-endpoint", "WARNING"), self.assertNoLogs("voice-echo-guard", "WARNING"):
            endpoint.register(Ctx())
            guard.register(Ctx())
        self.assertTrue(getattr(mode.AudioRecorder, endpoint._MARK))
        self.assertTrue(hasattr(mode.full_duplex_listen, guard._MARK))
        self.assertTrue(hasattr(mode.AudioRecorder._on_audio_block, guard._MARK))
        self.assertTrue(hasattr(CLIVoiceMixin, "_voice_arm_guard"))


if __name__ == "__main__":
    unittest.main()
