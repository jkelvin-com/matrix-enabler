#!/usr/bin/python3
"""Speech for Hermes from ElevenLabs: eleven_voice.py <text file> <output.mp3>

A Hermes command provider (tts.providers.matrix-eleven). Your key is MATRIX_ELEVEN_KEY in Hermes' .env.
Settings, read for every clip, in eleven-voice/settings.json in the Hermes folder:
  voice           ElevenLabs voice id
  louder_db       how much louder, in dB: 0 is normal, 12 is 4 times, 24 is the most (needs ffmpeg)
  max_pace        English clips faster than this many characters a second are slowed down, 0 is off (needs ffmpeg)
  model, model_zh the models for other languages and for Chinese
Long Chinese text is made in pieces of whole sentences, three at a time, because the model is slow with long text.
When ElevenLabs does not answer, the Mac's own voice speaks (needs ffmpeg).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERMES = os.environ.get("HERMES_HOME") or os.path.expanduser("~/.hermes")
HOME = os.path.join(HERMES, "eleven-voice")
API = os.environ.get("MATRIX_ELEVEN_API", "https://api.elevenlabs.io")      # the tests point this at a stand-in
DEFAULTS = {"voice": "pNInz6obpgDQGcFmaJgB", "louder_db": 0, "max_pace": 0,
            "model": "eleven_multilingual_v2", "model_zh": "eleven_v4"}
MAX_DB = 24
LONG, PIECE = 90, 80         # Chinese longer than this is split; a piece gets no longer than this, if sentences allow


def log(text):
    try:
        with open(os.path.join(HOME, "voice.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except OSError:
        pass


def settings():
    found = dict(DEFAULTS)
    try:
        with open(os.path.join(HOME, "settings.json"), encoding="utf-8") as f:
            found.update(json.load(f))
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        log("settings.json not used: %s" % e)
    return found


def api_key():
    key = os.environ.get("MATRIX_ELEVEN_KEY")
    if not key:
        try:
            with open(os.path.join(HERMES, ".env"), encoding="utf-8") as f:
                key = next((line.split("=", 1)[1].strip().strip("\"'") for line in f if line.startswith("MATRIX_ELEVEN_KEY=")), "")
        except OSError:
            pass
    return key


def is_chinese(text):
    return any("\u4e00" <= c <= "\u9fff" for c in text)


def pieces(text):
    """Whole sentences, put together up to PIECE characters."""
    parts = [""]
    for bit in re.findall(r"[^\u3002\uff01\uff1f!?\n]+[\u3002\uff01\uff1f!?\n]*", text):
        if parts[-1] and len(parts[-1]) + len(bit) > PIECE:
            parts.append("")
        parts[-1] += bit
    return [p for p in parts if p.strip()]


def request(text, conf, key):
    model = conf["model_zh"] if is_chinese(text) else conf["model"]
    # One clip per sentence is common: a fixed seed and high stability keep the tone the same from clip to clip.
    body = {"text": text, "model_id": model, "seed": 369}
    if model == "eleven_multilingual_v2":
        body["voice_settings"] = {"stability": 0.75, "similarity_boost": 0.75, "style": 0, "use_speaker_boost": True}
        last = os.path.join(HOME, "last.txt")
        try:                                              # the sentence just spoken, so this one carries on from it
            if time.time() - os.path.getmtime(last) < 30:
                with open(last, encoding="utf-8") as f:
                    body["previous_text"] = f.read()[-400:]
        except OSError:
            pass
    elif model == "eleven_v4":
        body["voice_settings"] = {"stability": 0.75, "similarity_boost": 0.9, "use_speaker_boost": True}

    def one(part, timeout):
        r = urllib.request.Request("%s/v1/text-to-speech/%s?output_format=mp3_44100_128" % (API, conf["voice"]),
                                   json.dumps(dict(body, text=part)).encode(),
                                   {"xi-api-key": key, "Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=timeout) as answer:
            return answer.read()
    if not is_chinese(text) or len(text) <= LONG:
        return one(text, 12)
    with ThreadPoolExecutor(3) as pool:
        return b"".join(pool.map(lambda part: one(part, 20), pieces(text)))


def ffmpeg(*args):
    program = shutil.which("ffmpeg") or next(
        (p for p in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg") if os.path.exists(p)), None)
    if not program:
        raise OSError("ffmpeg is not installed")
    subprocess.run([program, "-y", "-loglevel", "error"] + list(args), check=True, timeout=10, stdin=subprocess.DEVNULL)


def change(out, sound_filter):
    tmp = out + ".tmp.mp3"
    ffmpeg("-i", out, "-af", sound_filter, "-ar", "44100", "-b:a", "128k", tmp)
    os.replace(tmp, out)


def finish(out, text, conf):
    """Pace, then loudness. A failure keeps the clip as it was."""
    try:
        pace = len(text.strip()) / (os.path.getsize(out) * 8 / 128000.0)
        if conf["max_pace"] and not is_chinese(text) and pace > conf["max_pace"]:
            change(out, "atempo=%.3f" % max(0.8, conf["max_pace"] / pace))
    except (OSError, subprocess.SubprocessError, TypeError) as e:
        log("pace not changed: %s" % e)
    try:
        db = min(float(conf["louder_db"]), MAX_DB)
        if db > 0:                                        # the limiter keeps the loud parts from breaking up
            change(out, "volume=%gdB,alimiter=limit=0.97:level=false" % db)
    except (OSError, subprocess.SubprocessError, TypeError, ValueError) as e:
        log("not made louder: %s" % e)


def mac_voice(text, out):
    fd, clip = tempfile.mkstemp(suffix=".aiff")
    os.close(fd)
    fd, words = tempfile.mkstemp(suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        subprocess.run(["/usr/bin/say", "-o", clip, "-f", words], check=True, timeout=60, stdin=subprocess.DEVNULL)
        ffmpeg("-i", clip, "-ar", "44100", "-b:a", "128k", out)
    finally:
        os.unlink(clip)
        os.unlink(words)


def main(source, out):
    os.makedirs(HOME, exist_ok=True)
    with open(source, encoding="utf-8") as f:
        text = f.read()
    conf, key = settings(), api_key()
    for attempt in (1, 2, 3) if key else ():
        try:
            data = request(text, conf, key)
            if len(data) < 500:
                raise ValueError("the clip is empty")
            with open(out, "wb") as f:
                f.write(data)
            finish(out, text, conf)
            with open(os.path.join(HOME, "last.txt"), "w", encoding="utf-8") as f:
                f.write(text)
            log("ok, try %d, %d characters" % (attempt, len(text)))
            return 0
        except Exception as e:
            log("try %d failed: %s" % (attempt, e))
            if getattr(e, "code", 0) in (400, 401, 403):
                break
            time.sleep(0.4 * attempt)
    log("no ElevenLabs clip%s, using the Mac voice" % ("" if key else ", MATRIX_ELEVEN_KEY is not set"))
    try:
        mac_voice(text, out)
        return 0
    except (OSError, subprocess.SubprocessError) as e:
        sys.exit("no clip: %s. See %s" % (e, os.path.join(HOME, "voice.log")))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1], sys.argv[2]))
