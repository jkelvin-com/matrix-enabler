"""Runs every scenario, a few at a time: HERMES_SRC=<hermes-agent folder> <the Python of Hermes> run.py [stockmic] [times]
The real voice code of Hermes and both plugins in a made-up room. No microphone, no sound, no network."""
import ast, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
if not os.environ.get("HERMES_SRC"): print("skipped, HERMES_SRC is not set"); sys.exit(0)
here = os.path.dirname(os.path.abspath(__file__))
with open(here + "/scenarios.py") as f: src = f.read()
names = [n.name for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name not in ("check", "begin", "back")]
extra = [a for a in sys.argv[1:] if a == "stockmic"]; times = next((int(a) for a in sys.argv[1:] if a.isdigit()), 1)
def one(n): return subprocess.run([sys.executable, "-W", "ignore", here + "/scenarios.py", n, *extra], capture_output=True, text=True, timeout=240)
with ThreadPoolExecutor(4) as ex: out = list(ex.map(one, names * times))
for r in out: print((r.stdout or r.stderr[-600:]).strip())
good = sum(r.returncode == 0 for r in out)
print(good, "of", len(out), "scenarios pass"); sys.exit(good != len(out))
