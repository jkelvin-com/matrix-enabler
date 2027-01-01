"""The fake room: a file of (start, end, id) rows in wall time. Ids 3000+ are the user, 2000+ the spoken reply.
Each id is a square wave of exactly that height, so the fake speech-to-text can read who is in a recording."""
import json, os, time
import numpy as np
def add(path, a, b, tag):
    with open(path, "a") as f: f.write(json.dumps([a, b, tag]) + "\n")
def rows(path):
    if not os.path.exists(path): return []
    return [json.loads(x) for x in open(path).read().split("\n") if x.endswith("]")]
def signal(path, t0, n, rate, reply):
    t, out = t0 + np.arange(n) / rate, np.zeros(n)
    for a, b, tag in rows(path):
        if tag >= 3000 or reply: out = np.where((t >= a) & (t < b) & (np.abs(out) < tag), tag, out)
    return (out * np.where((np.arange(n) // 60) % 2, 1, -1)).astype(np.int16)
