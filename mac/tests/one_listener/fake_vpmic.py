"""Stands in for vpmic: same stdin/stdout/stderr protocol, sound from room.py, the spoken reply removed. No audio device."""
import os, select, sys, time
import numpy as np
from room import signal
path, gen, rate, at = sys.argv[1], None, 48000, 0.0
while True:
    wait = max(0.0, at - time.time()) if gen else None
    if select.select([0], [], [], wait)[0]:
        data = os.read(0, 4096)
        if not data: sys.exit()
        for line in data.decode().split("\n"):
            if line.startswith("go"):
                _, gen, r = line.split(); rate, at, told = int(r), time.time() + 0.03, False
            elif line == "pause": gen = None
        continue
    if gen:
        n = int(rate * 0.03)
        os.write(1, signal(path, at - 0.03, n, rate, reply=False).tobytes()); at += 0.03
        if not told: sys.stderr.write(f"live {gen}\n"); sys.stderr.flush(); told = True
