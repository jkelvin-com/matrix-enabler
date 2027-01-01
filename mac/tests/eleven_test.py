"""Offline tests for eleven-voice: a stand-in for ElevenLabs on this Mac, no account, no sound."""
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

S = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "modules", "eleven-voice", "eleven_voice.py")
FFMPEG = shutil.which("ffmpeg") or next((p for p in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg") if os.path.exists(p)), None)
LONG = "".join("这是第%d个句子，用来试一试长的回复会不会分开来做。" % n for n in range(12))


class Eleven(unittest.TestCase):
    def setUp(self):
        self.asked, self.status, test = [], 200, self
        self.clip = b"\xff\xfb" + b"x" * 2000

        class Answer(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                test.asked.append((self.path, self.headers["xi-api-key"], json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(test.status)
                self.end_headers()
                self.wfile.write(test.clip if test.status == 200 else b"no")

            def log_message(self, *_):
                pass
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answer)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.home = tempfile.mkdtemp()
        with open(self.home + "/.env", "w") as f:
            f.write("OTHER=1\nMATRIX_ELEVEN_KEY='k-1'\n")

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.home)

    def settings(self, **k):
        os.makedirs(self.home + "/eleven-voice", exist_ok=True)
        with open(self.home + "/eleven-voice/settings.json", "w") as f:
            json.dump(k, f)

    def speak(self, text):
        with open(self.home + "/in.txt", "w", encoding="utf-8") as f:
            f.write(text)
        env = {k: v for k, v in os.environ.items() if k != "MATRIX_ELEVEN_KEY"}
        env.update(HERMES_HOME=self.home, MATRIX_ELEVEN_API="http://127.0.0.1:%d" % self.server.server_port)
        out = self.home + "/out.mp3"
        done = subprocess.run([sys.executable, S, self.home + "/in.txt", out], env=env, stderr=subprocess.PIPE)
        if not os.path.exists(out):
            return done.returncode, None
        with open(out, "rb") as f:
            return done.returncode, f.read()

    def loudness(self, data):
        with open(self.home + "/l.mp3", "wb") as f:
            f.write(data)
        text = subprocess.run([FFMPEG, "-i", self.home + "/l.mp3", "-af", "volumedetect", "-f", "null", "-"], stderr=subprocess.PIPE).stderr.decode()
        return [float(text.split(name + ": ")[1].split(" ")[0]) for name in ("mean_volume", "max_volume")]

    def test_short_text_is_one_request(self):
        self.settings(voice="v9")
        self.assertEqual(self.speak("Hello there."), (0, self.clip))
        (path, key, body), = self.asked
        self.assertEqual((path.split("?")[0], key, body["text"], body["model_id"]),
                         ("/v1/text-to-speech/v9", "k-1", "Hello there.", "eleven_multilingual_v2"))
        self.speak("And more.")
        self.assertEqual(self.asked[1][2]["previous_text"], "Hello there.")

    def test_long_chinese_is_split_by_sentence(self):
        code, data = self.speak(LONG)
        texts = sorted((a[2]["text"] for a in self.asked), key=LONG.index)
        self.assertEqual((code, len(data)), (0, len(self.clip) * len(texts)))
        self.assertEqual("".join(texts), LONG)            # nothing lost, nothing twice
        self.assertGreater(len(texts), 2)
        self.assertTrue(all(len(t) <= 80 and t.endswith("。") for t in texts))
        self.assertEqual({a[2]["model_id"] for a in self.asked}, {"eleven_v4"})

    def test_long_english_is_not_split(self):
        self.speak("This is a sentence. " * 20)
        self.assertEqual(len(self.asked), 1)

    @unittest.skipUnless(FFMPEG, "ffmpeg is not installed")
    def test_louder(self):
        quiet = self.home + "/q.mp3"
        subprocess.run([FFMPEG, "-loglevel", "error", "-f", "lavfi", "-i", "sine=300:duration=2", "-af", "volume=-18dB", "-b:a", "128k", quiet], check=True)
        with open(quiet, "rb") as f:
            self.clip = f.read()
        normal = self.loudness(self.speak("Hello.")[1])
        self.settings(louder_db=12)
        self.assertAlmostEqual(self.loudness(self.speak("Hello.")[1])[0] - normal[0], 12, delta=1)
        self.settings(louder_db=99)                       # held at 24 and limited: loud, not broken
        mean, peak = self.loudness(self.speak("Hello.")[1])
        self.assertGreater(mean - normal[0], 15)
        self.assertLessEqual(peak, 0.1)

    @unittest.skipUnless(FFMPEG, "ffmpeg is not installed")
    def test_the_mac_voice_takes_over(self):
        self.status = 401
        code, data = self.speak("Hello there.")
        self.assertEqual((code, len(self.asked)), (0, 1))     # a refused key is not tried again
        self.assertGreater(len(data), 2000)
        self.status = 500
        self.assertEqual(self.speak("Hello there.")[0], 0)
        self.assertEqual(len(self.asked), 4)
        os.remove(self.home + "/.env")
        self.assertEqual(self.speak("Hello there.")[0], 0)
        self.assertEqual(len(self.asked), 4)                  # without a key nothing is sent


if __name__ == "__main__":
    unittest.main(warnings="ignore")
