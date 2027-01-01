#!/usr/bin/env python3
"""Continue Hermes jobs that a usage limit stopped, once the limit has renewed.

Runs as a Hermes cron script without a model, so a quiet check costs no tokens. It looks for
background sessions, subagents and scheduled runs whose LAST event is a usage limit error, waits
until an account has room again, then books one new run per job with a note to check what is
already done. Prints one line when it continued or gave up on something, otherwise nothing.

  auto_resume.py                 one check (what the cron runs)
  auto_resume.py --dry-run       show what it would do, change nothing
  auto_resume.py --dry-run --hours 240   the same, looking further back
  auto_resume.py --status        list the jobs it knows

To leave a job alone, put its id or a part of its name on a line in <HERMES_HOME>/auto-resume/skip.txt
"""
import argparse
import datetime as dt
import fcntl
import glob
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time

HOME = os.environ.get("HERMES_HOME") or os.path.expanduser("~/.hermes")
WORK = os.path.join(HOME, "auto-resume")
STATE = os.path.join(WORK, "state.json")
PREFIX = "auto-resume: "

MAX_TRIES = 3            # per job, then it gives up
MAX_ACTIVE = 3           # continued jobs waiting or running at the same time
SETTLE = 9 * 60          # leave a fresh failure alone first: a parent or a person may handle it
SOON = 99 * 60           # a repeating job that runs again within this time needs no help
HOURS = 24               # older failures are ignored
FIVE_HOUR_MAX = 90.0     # percent used; above this the window counts as not renewed
WEEK_MAX = 96.0
MIN_TASK = 120           # shorter one-shot requests are quick questions, not jobs

LIMIT = re.compile(r"HTTP 429|\b429\b|rate.?limit|usage limit|quota", re.I)
LIMIT_CODES = ("rate_limit", "upstream_rate_limit")
OUTSIDE = re.compile(
    r"\bgit\b[^\n;|&]*\bpush\b|\bgh (?:release|pr|issue|repo)\b|\b(?:deploy|publish|himalaya|sendmail)\b"
    r"|curl[^\n]*(?:-X ?(?:POST|PUT|PATCH|DELETE)|--data|\s-d\s|\s-F\s)|\w*(?:_ping|send_?\w*)\.(?:sh|py)\b"
    r"|osascript[^\n]*\bsend\b", re.I)
OUTSIDE_TOOL = re.compile(r"send|post|publish|deploy|upload|reply|tweet|pay|purchase|order|transfer|submit", re.I)
SECRET = re.compile(
    r"(?i)(bearer\s+|(?:token|secret|password|passwd|api[_-]?key)[\"']?\s*[=:]\s*[\"']?)[^\s\"',]+"
    r"|\b(?:sk|ghp|gho|xox[a-z]|pat)[-_][\w-]{8,}|\b\d{8,}:[\w-]{30,}|\b[A-Za-z0-9_-]{40,}\b")


def clean(text, limit):
    """One line, no secrets, shortened."""
    text = SECRET.sub(lambda m: (m.group(1) or "") + "[hidden]", " ".join(str(text or "").split()))
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def epoch(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.timestamp()


def alive(pid):
    try:
        os.kill(int(pid), 0)
    except PermissionError:
        return True
    except (OSError, TypeError, ValueError):
        return False
    return True


def tail(path, size):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - size))
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


def same_goal(a, b):
    a, b = " ".join(str(a).lower().split()), " ".join(str(b).lower().split())
    if not a or not b:
        return False
    if a == b:
        return True
    x, y = set(re.findall(r"\w{3,}", a)), set(re.findall(r"\w{3,}", b))
    return len(x) >= 5 and len(y) >= 5 and len(x & y) / len(x | y) >= 0.6


class Finder:
    """Reads Hermes's own records. Never writes to them."""

    def __init__(self, now, hours):
        self.now, self.since = now, now - hours * 3600
        self.jobs = load(os.path.join(HOME, "cron", "jobs.json"), {}).get("jobs", [])
        self.db = None
        path = os.path.join(HOME, "state.db")
        if os.path.exists(path):
            self.db = sqlite3.connect("file:%s?mode=ro" % path.replace("?", "%3f").replace("#", "%23"),
                                      uri=True, timeout=9)
            self.db.row_factory = sqlite3.Row
        self._log = None

    def rows(self, sql, *args):
        return self.db.execute(sql, args).fetchall() if self.db else []

    def last_message(self, sid):
        got = self.rows("SELECT * FROM messages WHERE session_id=? AND active=1 ORDER BY id DESC LIMIT 1", sid)
        return got[0] if got else None

    def limit_message(self, msg):
        """(True, reset time or None) when this message is a turn that a usage limit ended."""
        if msg is None or msg["display_kind"] != "failed_turn":
            return False, None
        try:
            meta = json.loads(msg["display_metadata"] or "{}")
        except ValueError:
            return False, None
        surface = meta.get("error_surface") or {}
        code = surface.get("code")
        error = str(meta.get("error") or "")
        hit = (code in LIMIT_CODES or "cooling down after a rate limit" in error
               or (code in (None, "unknown") and bool(LIMIT.search(error))))
        return hit, epoch(surface.get("resets_at"))

    def log_says_limit(self, sid):
        """The last thing the log knows about this session is a usage limit error."""
        if self._log is None:
            logs = os.path.join(HOME, "logs")
            self._log = (tail(os.path.join(logs, "agent.log.1"), 3 << 20)
                         + tail(os.path.join(logs, "agent.log"), 6 << 20)).splitlines()
        for line in reversed(self._log):
            if "[%s] agent.conversation_loop:" % sid in line:
                return "API call" in line and bool(re.search(r"HTTP 429|RateLimitError|code: 429", line))
        return False

    def first_request(self, sid):
        got = self.rows("SELECT content FROM messages WHERE session_id=? AND role='user' ORDER BY id LIMIT 1", sid)
        return (got[0]["content"] or "") if got else ""

    def sessions(self):
        """Background one-shot sessions. Chats with a person are left out."""
        for s in self.rows("SELECT * FROM sessions WHERE COALESCE(last_activity_at, started_at) > ? "
                           "AND source NOT IN ('cron','subagent') AND archived=0 AND ended_at IS NOT NULL", self.since):
            msg = self.last_message(s["id"])
            hit, resets = self.limit_message(msg)
            if not hit or msg["timestamp"] < self.since:
                continue
            task = self.first_request(s["id"])
            if s["created_source"] == "oneshot":
                job = len(task) >= MIN_TASK
            else:
                # `hermes chat --query-file X --oneshot --source cli` is stored like a terminal chat:
                # one long request, and the program ended right after the failure.
                people = self.rows("SELECT COUNT(*) n FROM messages WHERE session_id=? AND role='user'", s["id"])[0]["n"]
                job = (s["created_source"] == "cli" and people == 1 and len(task) >= 5 * MIN_TASK
                       and s["ended_at"] - msg["timestamp"] < 90)
            if not job:
                continue
            title = re.sub(r" #\d+$", "", s["title"] or "")
            again = self.rows("SELECT id, title, parent_session_id FROM sessions WHERE started_at > ? AND id != ? "
                              "AND source != 'subagent'", msg["timestamp"], s["id"])
            if any(r["parent_session_id"] == s["id"] or (title and re.sub(r" #\d+$", "", r["title"] or "") == title)
                   or self.first_request(r["id"]) == task for r in again):
                continue
            yield {"key": "session:" + s["id"], "label": clean(s["title"] or task, 60), "failed_at": msg["timestamp"],
                   "resets_at": resets, "task": task, "session": s["id"], "ids": [s["id"]]}

    def subagents(self):
        if not self.rows("SELECT 1 FROM sqlite_master WHERE name='resumable_subagents'"):
            return
        found, everyone = [], []
        for r in self.rows("SELECT * FROM resumable_subagents WHERE updated_at > ?", self.since):
            try:
                rec = json.loads(r["record_json"])
            except ValueError:
                continue
            everyone.append((r, rec))
            orphan = r["state"] == "running" and r["owner_pid"] and not alive(r["owner_pid"])
            if r["state"] != "resumable" and not orphan:
                continue  # running, completed, stopped by a person, or replaced by its parent
            if rec.get("auto_promised") and not rec.get("auto_off"):
                continue  # Hermes's own delegation.auto_resume will do it
            sid, unit = rec.get("session_id") or "", str(rec.get("delegation_id") or "")
            log = os.path.join(HOME, "cache", "delegation", "live", os.path.basename(unit),
                               "task-%s.log" % (rec.get("task_index") or 0))
            reason, resets = rec.get("failure_reason"), epoch(rec.get("failure_resets_at"))
            if reason:
                hit = reason in LIMIT_CODES or (reason == "billing" and resets is not None)
            else:
                hit, resets = self.limit_message(self.last_message(sid))
                if not hit:
                    ends = [x for x in tail(log, 6000).splitlines() if re.match(r"[\d:]+ final ", x)]
                    failed = [x for x in ends if re.search(r"status=(?:failed|error)", x)]
                    hit = bool(failed and LIMIT.search(failed[-1])) or self.log_says_limit(sid)
            if hit:
                found.append((r, rec, sid, unit, log if os.path.exists(log) else "", resets))
        for r, rec, sid, unit, log, resets in found:
            failed_at = epoch(rec.get("stopped_at")) or r["updated_at"]
            if failed_at < self.since:
                continue
            goal = rec.get("goal") or ""
            if any(o["subagent_id"] != r["subagent_id"] and o["created_at"] > r["created_at"]
                   and same_goal(goal, other.get("goal")) for o, other in everyone):
                continue  # started again by its parent or by a person
            owner = (rec.get("owners") or [None])[0]
            task = "GOAL:\n%s\n\nCONTEXT:\n%s" % (goal, rec.get("context") or "")
            yield {"key": "subagent:" + r["subagent_id"], "label": clean(goal, 60), "goal": goal, "failed_at": failed_at,
                   "resets_at": resets, "task": task, "session": sid, "log": log, "cwd": rec.get("cwd"),
                   "owner": owner, "ids": [x for x in (r["subagent_id"], sid, unit) if x]}

    def crons(self):
        for j in self.jobs:
            if str(j.get("name") or "").startswith(PREFIX) or j.get("no_agent"):
                continue
            ran = epoch(j.get("last_run_at"))
            if not ran or ran < self.since or j.get("last_status") in (None, "ok") or j.get("state") == "paused":
                continue
            error = str(j.get("last_error") or (j.get("last_failure") or {}).get("detail") or "")
            if not LIMIT.search(error) or j.get("quota_hold_until"):
                continue
            nxt = epoch(j.get("next_run_at")) if j.get("enabled") else None
            if nxt and nxt - self.now < SOON:
                continue
            repeating = (j.get("schedule") or {}).get("kind") != "once"
            if repeating and not j.get("enabled"):
                continue  # switched off by a person
            name = j.get("name") or j["id"]
            sess = self.rows("SELECT id FROM sessions WHERE source='cron' AND ended_at BETWEEN ? AND ? "
                             "AND substr(title,1,?)=? ORDER BY ended_at DESC LIMIT 1", ran - 180, ran + 60, len(name), name)
            sid = sess[0]["id"] if sess else ""
            task = self.first_request(sid) if sid else ""
            if not task:
                task = j.get("prompt") or ""
                source = j.get("script") or j.get("monitor_script")
                if source:
                    task += "\n\n(This job normally starts with the output of the script %s in %s. Run it first.)" % (
                        source, os.path.join(HOME, "scripts"))
            skills = j.get("skills") or ([j["skill"]] if j.get("skill") else [])
            yield {"key": "cron:%s:%d" % (j["id"], ran), "label": clean(name, 60), "failed_at": ran, "resets_at": None,
                   "task": task, "session": sid, "ids": [x for x in (sid, "" if repeating else j["id"]) if x],
                   "deliver": self.target(j), "skills": skills, "workdir": j.get("workdir")}

    @staticmethod
    def target(job):
        deliver = job.get("deliver") or "local"
        if deliver != "origin":
            return deliver
        origin = job.get("origin") or {}
        if origin.get("platform") in (None, "local", "cli", "desktop") or not origin.get("chat_id"):
            return "local"
        return "%s:%s" % (origin["platform"], origin["chat_id"])

    def find(self):
        found = list(self.sessions()) + list(self.subagents()) + list(self.crons())
        dead = {f["session"] for f in found if f["session"]}
        texts = [str(j.get("prompt") or "") for j in self.jobs if not str(j.get("name") or "").startswith(PREFIX)]
        for path in glob.glob(os.path.join(HOME, "handoffs", "*.md")):
            if os.path.getmtime(path) > self.since - 86400:
                texts.append(tail(path, 1 << 18))
        covered = []  # a continued helper gets a new id, so compare the goals behind the ids in those notes too
        for unit in {u for t in texts for u in re.findall(r"\bdeleg_\w+", t)}:
            manifest = load(os.path.join(HOME, "cache", "delegation", "live", unit, "manifest.json"), {})
            covered += [t.get("goal") or "" for t in manifest.get("tasks") or []]
        skip = [x.strip().lower() for x in tail(os.path.join(WORK, "skip.txt"), 1 << 16).splitlines()
                if x.strip() and not x.startswith("#")]
        for f in found:
            if f.get("owner") in dead:
                continue  # its parent job is continued, and that covers it
            if any(i in t for i in f["ids"] for t in texts):
                continue  # a booked job or a handoff note already names it
            if f.get("goal") and any(same_goal(f["goal"], g) for g in covered):
                continue
            if any(x in (f["key"] + " " + f["label"]).lower() for x in skip):
                continue
            yield f

    def history(self, sid):
        """(calls that may have reached the outside world, last progress lines) of a stopped session."""
        outside, notes = [], []
        for m in self.rows("SELECT content, tool_calls, display_kind FROM messages WHERE session_id=? "
                           "AND role='assistant' ORDER BY id", sid):
            if m["content"] and m["content"].strip() and m["display_kind"] != "failed_turn":
                notes.append(clean(m["content"], 600))
            try:
                calls = json.loads(m["tool_calls"] or "[]")
            except ValueError:
                calls = []
            for call in calls if isinstance(calls, list) else []:
                fn = (call.get("function") or call) if isinstance(call, dict) else {}
                name, args = str(fn.get("name") or ""), fn.get("arguments") or ""
                args = args if isinstance(args, str) else json.dumps(args)
                hit = OUTSIDE.search(args)
                if hit or OUTSIDE_TOOL.search(name):
                    start = max(0, hit.start() - 60) if hit else 0
                    outside.append("%s: %s" % (name, clean(args[start:start + 400], 220)))
        return outside[-24:], notes[-3:]


def usage_room(finder, wanted):
    """(True, None) when an account can work now, else (False, next time worth asking).

    Only called while a stopped job is waiting, so quiet checks stay off the network."""
    now = finder.now
    later = now + 27 * 60
    fake = os.environ.get("AUTO_RESUME_USAGE_FILE")  # tests
    source = os.path.join(HOME, "hermes-agent")
    if not fake:
        sys.path.insert(0, source)
    model, provider = "", "anthropic"
    if fake:
        accounts = load(fake, [])
    else:
        try:
            from hermes_cli.config import load_config
            conf = load_config().get("model") or {}
            if isinstance(conf, dict):
                model, provider = str(conf.get("default") or ""), str(conf.get("provider") or "")
        except Exception as exc:
            return False, "Hermes settings could not be read (%s)" % type(exc).__name__
        if provider != "anthropic":
            # No usage page to ask: trust the reset time in the error, or wait one full window.
            ready = [f for f in wanted if now > (f["resets_at"] or f["failed_at"] + 5 * 3600) + 180]
            return (True, None) if len(ready) == len(wanted) else (False, later)
        accounts = read_accounts(now)
    times = []
    for a in accounts:
        if a.get("cooldown_until") and a["cooldown_until"] > now:
            times.append(a["cooldown_until"])
            continue
        usage = a.get("usage")
        if not usage:
            continue
        full = []
        for key, window in usage.items():
            if not isinstance(window, dict) or window.get("utilization") is None:
                continue
            family = key[len("seven_day_"):] if key.startswith("seven_day_") else ""
            if key != "five_hour" and key != "seven_day" and not (family and family in model.lower()):
                continue
            top = FIVE_HOUR_MAX if key == "five_hour" else WEEK_MAX
            if (window["utilization"] >= top or window.get("locked_reason")) and (epoch(window.get("resets_at")) or now + 1) > now:
                full.append(epoch(window.get("resets_at")) or later)
        if not full:
            return True, None
        times.append(max(full))
    return False, max(now + 60, min(times) + 180) if times else later


def read_accounts(now):
    """Usage of every Claude account Hermes holds. Tokens stay inside this function."""
    out = []
    try:
        from agent import account_usage as usage
        entries = usage._load_anthropic_pool().entries()
    except Exception:
        return out
    for entry in entries:
        item = {}
        reset = epoch(getattr(entry, "last_error_reset_at", None))
        if getattr(entry, "last_status", None) == "exhausted" and reset and reset > now:
            item["cooldown_until"] = reset
        else:
            token = entry.runtime_api_key
            for turn in (1, 2):
                try:
                    item["usage"] = usage._get_anthropic_usage_payload(token)
                except Exception as exc:
                    if turn == 1 and getattr(getattr(exc, "response", None), "status_code", None) == 401:
                        token = usage._refresh_anthropic_usage_token(token)
                        if token:
                            continue
                break
        out.append(item)
    return out


BRIEF = """# Continue a job that a usage limit stopped

Job: {label}
Stopped: {when} (usage limit). This is try {n} of {most}.

## Before anything else

1. Find out what is already done: read the notes below, the files the job names, git log, and any draft or live page it made. Never redo finished work.
2. If the job is already finished, was called off, or another session or scheduled job is working on it now, change nothing and reply only [SILENT].
3. Never repeat anything that left this computer: messages, emails, posts, comments, orders, payments, bookings, uploads, deploys, pushes. If the job's own step is still missing, check at the destination first. If you cannot prove it did not happen, leave it and say so in your report.
4. If a step was tied to a time that has passed, do not do it late. Report it.
5. Do not book another retry. If the limit comes back, just stop. This is handled for you.

Then finish only what is missing, following the original request and all its rules, and report as it asks.

## Calls in the stopped run that may have reached the outside world

Treat every one of these as done.

{outside}

## Last notes of the stopped run

{notes}

Records: {records}

## The original request

{task}
"""


def write_private(path, text):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def hermes():
    return (shutil.which("hermes") or next((p for p in (
        os.path.expanduser("~/.local/bin/hermes"), os.path.join(HOME, "hermes-agent", ".hermes", "bin", "hermes"))
        if os.access(p, os.X_OK)), None))


def book(finder, f, n, delay):
    """Book one run through Hermes's scheduler. It uses whatever model is the default then."""
    runs = [f["session"]] if f["session"] else []
    for k in range(1, n):  # what the earlier tries did counts as done too
        name = "%s%s (try %d)" % (PREFIX, f["label"], k)
        runs += [r["id"] for r in finder.rows("SELECT id FROM sessions WHERE source='cron' AND started_at > ? "
                                             "AND substr(title,1,?)=?", f["failed_at"], len(name), name)]
    outside, notes = [], []
    for sid in runs:
        more = finder.history(sid)
        outside, notes = outside + more[0], notes + more[1]
    records = ["session %s in %s" % (sid, os.path.join(HOME, "state.db")) for sid in runs]
    records += ["log %s" % f["log"]] if f.get("log") else []
    records += ["working folder %s" % f["cwd"]] if f.get("cwd") else []
    slug = re.sub(r"[^\w-]+", "-", f["key"])[-80:].strip("-")
    path = os.path.join(WORK, "briefs", "%s-%d.md" % (slug, n))
    write_private(path, BRIEF.format(
        label=f["label"], when=time.strftime("%Y-%m-%d %H:%M", time.localtime(f["failed_at"])), n=n, most=MAX_TRIES,
        outside="\n".join("- " + x for x in outside) or "- none found, but check anyway",
        notes="\n".join("- " + x for x in notes) or "- none", records="; ".join(records) or "none",
        task=f["task"][:48000]))
    at = dt.datetime.fromtimestamp(finder.now + delay).astimezone().isoformat(timespec="seconds")
    cmd = [hermes() or "hermes", "cron", "create", at,
           "Read %s and follow it. It continues one job that a usage limit stopped." % path,
           "--name", "%s%s (try %d)" % (PREFIX, f["label"], n), "--deliver", f.get("deliver") or "local"]
    for skill in f.get("skills") or []:
        cmd += ["--skill", skill]
    if f.get("workdir") and os.path.isdir(f["workdir"]):
        cmd += ["--workdir", f["workdir"]]
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, type(exc).__name__
    got = re.search(r"Created job: (\w+)", done.stdout)
    return (got.group(1), None) if got else (None, clean(done.stderr or done.stdout, 200))


def follow_up(finder, state, gave_up):
    """Look at the runs booked earlier: done, stopped again, or removed by a person."""
    by_id = {j["id"]: j for j in finder.jobs}
    by_name = {j.get("name"): j for j in finder.jobs}
    active, changed = 0, False
    for item in state["jobs"].values():
        if item["state"] != "booked":
            continue
        job = by_id.get(item.get("job"))
        if job is None and not item.get("job"):
            # The last check ended between writing its plan and saving the job id.
            job = by_name.get("%s%s (try %d)" % (PREFIX, item["label"], item["tries"]))
            if job:
                item["job"], changed = job["id"], True
        new = None
        if job is None:
            new = "stopped" if item.get("job") else "waiting"
        elif job.get("state") == "paused":
            new = "stopped"
        elif job.get("last_run_at") and job.get("last_status") == "ok":
            new = "done"
        elif job.get("last_run_at") and job.get("last_status"):
            error = str(job.get("last_error") or (job.get("last_failure") or {}).get("detail") or "")
            if not LIMIT.search(error):
                new = "gave up"
                gave_up.append("%s (it failed for another reason)" % item["label"])
            else:
                new, item["retry_after"] = "waiting", epoch(job["last_run_at"]) + SETTLE
        elif finder.now - item["booked_at"] > HOURS * 3600:
            new = "gave up"
            gave_up.append("%s (its run never ended)" % item["label"])
        if new:
            item["state"], changed = new, True
        else:
            active += 1
    return active, changed


def check(args):
    now = time.time()
    finder = Finder(now, args.hours)
    state = load(STATE, {"jobs": {}})
    known, resumed, gave_up = state["jobs"], [], []
    active, changed = follow_up(finder, state, gave_up)

    wanted = []
    for f in finder.find():
        item = known.get(f["key"])
        if item and item["state"] != "waiting":
            continue
        if now - f["failed_at"] < SETTLE or (item and now < item.get("retry_after", 0)):
            continue
        wanted.append(f)
    wanted_keys = {f["key"] for f in wanted}
    for key, item in known.items():
        if item["state"] != "waiting":
            continue
        if item["tries"] >= MAX_TRIES:
            item["state"], changed = "gave up", True
            gave_up.append("%s (%d tries)" % (item["label"], item["tries"]))
        elif item["first_failed"] < now - args.hours * 3600:
            item["state"], changed = "gave up", True
            gave_up.append("%s (no room within %d hours)" % (item["label"], args.hours))
        elif key not in wanted_keys and now >= item.get("retry_after", 0) and not args.dry_run:
            item["state"], changed = "handled", True  # finished, continued or cancelled elsewhere
    wanted = [f for f in wanted if known.get(f["key"], {}).get("state", "waiting") == "waiting"]
    wanted.sort(key=lambda f: f["failed_at"])

    if args.dry_run:
        for f in wanted:
            print("would continue: %s [%s] stopped %s" % (
                f["label"], f["key"][:60], time.strftime("%d %b %H:%M", time.localtime(f["failed_at"]))))
        room = usage_room(finder, wanted) if wanted else None
        print("%d stopped job(s) found; %s" % (len(wanted), "usage not checked" if room is None else
              "an account has room" if room[0] else "no confirmed room yet"))
        return

    if wanted and active < MAX_ACTIVE and now >= state.get("ask_again", 0):
        room, again = usage_room(finder, wanted)
        if not room:
            if isinstance(again, str):
                raise RuntimeError(again)
            # Remember who is waiting, so a job that never gets room is reported once.
            for f in wanted:
                known.setdefault(f["key"], {"label": f["label"], "tries": 0, "state": "waiting",
                                            "first_failed": f["failed_at"]})
            state["ask_again"], changed = again, True
        else:
            state.pop("ask_again", None)
            for i, f in enumerate(wanted[: MAX_ACTIVE - active]):
                item = known.setdefault(f["key"], {"label": f["label"], "tries": 0, "first_failed": f["failed_at"]})
                item.update(tries=item["tries"] + 1, state="booked", booked_at=now, job=None)
                save(state)  # counted before it is booked, so a crash can never book it twice
                item["job"], error = book(finder, f, item["tries"], 120 + 180 * i)
                if item["job"]:
                    resumed.append(f["label"])
                else:
                    item.update(state="waiting", retry_after=now + SETTLE, error=error)
                save(state)
            changed = True
    for key in [k for k, v in known.items() if v["first_failed"] < now - 9 * 86400 and v["state"] != "booked"]:
        del known[key]
        changed = True
    if changed:
        save(state)
    line = []
    if resumed:
        line.append("Usage renewed, continuing %d job%s: %s." % (len(resumed), "s"[: len(resumed) > 1], ", ".join(resumed)))
    if gave_up:
        line.append("Gave up on: %s." % ", ".join(gave_up))
    if line:
        print(" ".join(line))


def save(state):
    write_private(STATE, json.dumps(state, indent=1, ensure_ascii=False))


def main():
    p = argparse.ArgumentParser(description="Continue Hermes jobs that a usage limit stopped.")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--hours", type=int, default=HOURS)
    p.add_argument("--status", action="store_true")
    args = p.parse_args()
    if args.hours != HOURS and not args.dry_run:
        p.error("--hours is only for --dry-run")
    if args.status:
        for item in load(STATE, {"jobs": {}})["jobs"].values():
            print("%-8s tries %d  %s" % (item["state"], item["tries"], item["label"]))
        return
    if args.dry_run:
        return check(args)
    os.makedirs(WORK, mode=0o700, exist_ok=True)
    with open(os.path.join(WORK, "lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return  # another check is running
        check(args)


if __name__ == "__main__":
    main()
