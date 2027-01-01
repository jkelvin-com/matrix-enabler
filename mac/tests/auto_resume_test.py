#!/usr/bin/env python3
"""Tests for modules/auto-resume with made-up records in a throwaway folder. Nothing real is read or run."""
import datetime as dt
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "modules", "auto-resume", "auto_resume.py")
LIMIT = "HTTP 429: This request would exceed your account's rate limit. Please try again later."
BRIEF = "Build the report for the garden club. " * 8
DB = """
CREATE TABLE sessions (id TEXT PRIMARY KEY, source TEXT, created_source TEXT, parent_session_id TEXT, started_at REAL,
  ended_at REAL, last_activity_at REAL, title TEXT, archived INTEGER DEFAULT 0);
CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, content TEXT, tool_calls TEXT,
  timestamp REAL, display_kind TEXT, display_metadata TEXT, active INTEGER DEFAULT 1);
CREATE TABLE resumable_subagents (subagent_id TEXT PRIMARY KEY, state TEXT, owner_pid INTEGER, record_json TEXT,
  created_at REAL, updated_at REAL);
"""


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class Case(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home)
        os.makedirs(self.home + "/bin")
        shutil.copy(HERE + "/fake-hermes", self.home + "/bin/hermes")
        self.db = sqlite3.connect(self.home + "/state.db", isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.executescript(DB)
        self.now = time.time()
        self.usage(5, 20)

    # Made-up records -----------------------------------------------------------------------------
    def usage(self, *percents, cooldown=None, reset=3600):
        iso = dt.datetime.fromtimestamp(self.now + reset, dt.timezone.utc).isoformat()
        pairs = [percents[i:i + 2] for i in range(0, len(percents), 2)]
        data = [{"usage": {"five_hour": {"utilization": a, "resets_at": iso},
                           "seven_day": {"utilization": b, "resets_at": iso}}} for a, b in pairs]
        if cooldown:
            data[0]["cooldown_until"] = self.now + cooldown
        with open(self.home + "/usage.json", "w") as f:
            json.dump(data, f)

    def message(self, sid, role, content, at, calls=None, kind=None, meta=None):
        self.db.execute("INSERT INTO messages (session_id, role, content, tool_calls, timestamp, display_kind, "
                        "display_metadata) VALUES (?,?,?,?,?,?,?)",
                        (sid, role, content, json.dumps(calls) if calls else None, at, kind, json.dumps(meta) if meta else None))

    def session(self, sid="s1", source="oneshot", created=None, ago=3600, task=BRIEF, code="rate_limit", error=LIMIT,
                title=None, calls=None, end_after=5):
        at = self.now - ago
        self.db.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,0)",
                        (sid, source, created or source, None, at - 600, at + end_after, at, title or "title " + sid))
        self.message(sid, "user", task, at - 600)
        self.message(sid, "assistant", "Half of it is written.", at - 300, calls)
        if code:
            self.message(sid, "assistant", "Your request was not processed.", at, None, "failed_turn",
                         {"error": error, "error_surface": {"code": code, "provider": "anthropic"}})

    def subagent(self, sid="sa1", state="resumable", ago=3600, pid=None, goal="Paint the fence green and tidy the shed", **more):
        rec = dict({"goal": goal, "context": "Use the small brush.", "session_id": "c-" + sid, "delegation_id": "deleg_" + sid,
                    "task_index": 0, "owners": ["parent"], "stopped_at": self.now - ago, "failure_reason": "rate_limit"}, **more)
        self.db.execute("INSERT INTO resumable_subagents VALUES (?,?,?,?,?,?)",
                        (sid, state, pid, json.dumps(rec), self.now - ago - 600, self.now - ago))

    def cron(self, **more):
        job = dict({"id": "c1", "name": "weekly letter", "prompt": BRIEF, "state": "scheduled", "enabled": True,
                    "schedule": {"kind": "cron"}, "last_status": "error", "last_error": "RuntimeError: " + LIMIT,
                    "last_run_at": self.iso(-3600), "next_run_at": self.iso(86400), "deliver": "telegram:1",
                    "skills": ["letters"]}, **more)
        self.put(self.jobs() + [job])

    def iso(self, delta):
        return dt.datetime.fromtimestamp(self.now + delta).astimezone().isoformat()

    def jobs(self):
        path = self.home + "/cron/jobs.json"
        return read(path)["jobs"] if os.path.exists(path) else []

    def put(self, jobs):
        os.makedirs(self.home + "/cron", exist_ok=True)
        with open(self.home + "/cron/jobs.json", "w") as f:
            json.dump({"jobs": jobs}, f)

    # Running it ----------------------------------------------------------------------------------
    def run_it(self, *args, **env):
        done = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, env=dict(
            os.environ, HERMES_HOME=self.home, PATH=self.home + "/bin:" + os.environ["PATH"],
            AUTO_RESUME_USAGE_FILE=self.home + "/usage.json", **env))
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def booked(self):
        return [j for j in self.jobs() if j["name"].startswith("auto-resume: ")]

    def brief(self, n=-1):
        with open(self.booked()[n]["prompt"].split("Read ")[1].split(" and follow")[0]) as f:
            return f.read()

    def state(self, **change):
        path = self.home + "/auto-resume/state.json"
        data = read(path)
        for item in data["jobs"].values():
            item.update(change)
        data.pop("ask_again", None) if change else None
        with open(path, "w") as f:
            json.dump(data, f)
        return data

    def finish(self, status, error=None):
        jobs = self.jobs()
        for j in jobs:
            if j["name"].startswith("auto-resume: "):
                j.update(last_status=status, last_error=error, last_run_at=self.iso(-1200))
        self.put(jobs)

    def assertNothing(self):
        self.assertEqual(self.run_it(), "")
        self.assertEqual(self.booked(), [])

    # What gets continued -------------------------------------------------------------------------
    def test_quiet_when_nothing_is_wrong(self):
        self.session(code=None)
        self.assertNothing()
        self.assertFalse(os.path.exists(self.home + "/auto-resume/state.json"))

    def test_session_is_continued_once(self):
        self.session()
        self.assertEqual(self.run_it(), "Usage renewed, continuing 1 job: title s1.")
        self.assertEqual(self.run_it(), "")
        job, = self.booked()
        self.assertEqual(job["deliver"], "local")
        self.assertFalse({"model", "provider", "reasoning_effort"} & set(job))
        self.assertGreater(dt.datetime.fromisoformat(job["when"]).timestamp(), self.now + 60)
        self.assertIn(BRIEF.strip(), self.brief())
        self.assertIn("Never redo finished work", self.brief())

    def test_subagent(self):
        self.subagent()
        self.assertIn("Paint the fence", self.run_it())
        self.assertIn("Use the small brush.", self.brief())

    def test_subagent_evidence_from_its_live_log(self):
        self.subagent(failure_reason=None)
        folder = self.home + "/cache/delegation/live/deleg_sa1"
        os.makedirs(folder)
        with open(folder + "/task-0.log", "w") as f:
            f.write("07:00:00 result   | terminal ok\n07:01:00 final    | status=failed duration=9s error: %s\n"
                    "07:01:00 final    | end status=failed\n" % LIMIT)
        self.assertNothing()  # the last line alone says nothing about a limit
        with open(folder + "/task-0.log", "a") as f:
            f.write("07:01:01 final    | status=failed %s\n" % LIMIT)
        self.assertIn("continuing 1", self.run_it())

    def test_subagent_whose_program_died_while_waiting(self):
        self.subagent(state="running", pid=99999999, failure_reason=None)
        os.makedirs(self.home + "/logs")
        with open(self.home + "/logs/agent.log", "w") as f:
            f.write("x WARNING [c-sa1] agent.conversation_loop: Retrying API call in 600.0s error=Error code: 429 - x\n")
        self.assertIn("continuing 1", self.run_it())

    def test_cron_run_keeps_delivery_and_skills(self):
        self.cron()
        self.assertIn("weekly letter", self.run_it())
        job, = self.booked()
        self.assertEqual((job["deliver"], job["skill"]), ("telegram:1", "letters"))

    def test_file_launched_terminal_job(self):
        self.session(source="local", created="cli", task=BRIEF * 3)
        self.assertIn("continuing 1", self.run_it())

    # What is left alone --------------------------------------------------------------------------
    def test_chats(self):
        for i, (source, created) in enumerate([("telegram", "telegram"), ("local", "desktop"), ("desktop", "desktop")]):
            self.session("s%d" % i, source, created, task=BRIEF * 3)
        self.session("open", "local", "cli", task=BRIEF * 3, end_after=900)
        self.session("short", "local", "cli", task="hello")
        self.session("quick", task="are you there?")
        self.assertNothing()

    def test_other_errors_and_finished_after_the_error(self):
        self.session("auth", code="auth", error="HTTP 401: expired")
        self.session("fine")
        self.message("fine", "assistant", "All done.", self.now - 60)
        self.assertNothing()

    def test_words_about_limits_are_not_evidence(self):
        self.session(code=None)
        self.message("s1", "assistant", "The API said HTTP 429 rate limit, so I waited. Done.", self.now - 900)
        self.assertNothing()

    def test_old_and_fresh_failures(self):
        self.session("old", ago=25 * 3600)
        self.subagent("old", ago=25 * 3600)
        self.session("fresh", ago=60)
        self.assertNothing()

    def test_stopped_and_running_subagents(self):
        for state in ("stopped", "completed", "superseded", "claimed", "expired"):
            self.subagent(state, state)
        self.subagent("live", "running", pid=os.getpid())
        self.subagent("native", auto_promised=True)
        self.assertNothing()

    def test_restarted_by_its_parent(self):
        self.subagent("a")
        self.subagent("b", "completed", ago=60, failure_reason=None)
        self.assertNothing()

    def test_restarted_session(self):
        self.session("a", title="shed plan")
        self.session("b", title="shed plan #2", ago=30, code=None, task="other words")
        self.db.execute("UPDATE sessions SET started_at=? WHERE id='b'", (self.now - 60,))
        self.assertNothing()

    def test_cron_paused_ok_soon_or_script_only(self):
        self.cron(id="1", state="paused", enabled=False)
        self.cron(id="2", last_status="ok", last_error=None)
        self.cron(id="3", next_run_at=self.iso(600))
        self.cron(id="4", no_agent=True)
        self.cron(id="5", enabled=False)
        self.cron(id="6", last_error="RuntimeError: disk full")
        self.assertNothing()

    def test_covered_by_a_handoff_or_a_booked_job(self):
        self.subagent("a")
        os.makedirs(self.home + "/handoffs")
        with open(self.home + "/handoffs/later.md", "w") as f:
            f.write("finish deleg_a at ten")
        self.session("s-booked")
        self.put([{"id": "x", "name": "later", "prompt": "continue s-booked", "state": "scheduled"}])
        self.assertNothing()

    def test_covered_under_the_id_it_had_before(self):
        self.subagent("new")
        os.makedirs(self.home + "/cache/delegation/live/deleg_old")
        with open(self.home + "/cache/delegation/live/deleg_old/manifest.json", "w") as f:
            json.dump({"tasks": [{"goal": "Paint the fence green and tidy the shed"}]}, f)
        self.put([{"id": "x", "name": "later", "prompt": "finish deleg_old", "state": "scheduled"}])
        self.assertNothing()

    def test_skip_file(self):
        self.session(title="Pay the bills")
        os.makedirs(self.home + "/auto-resume")
        with open(self.home + "/auto-resume/skip.txt", "w") as f:
            f.write("pay the\n")
        self.assertNothing()

    def test_child_of_a_continued_parent(self):
        self.session("p")
        self.subagent(owners=["p"])
        self.assertIn("continuing 1 job: title p.", self.run_it())

    # The window ----------------------------------------------------------------------------------
    def test_waits_for_the_window(self):
        self.session()
        for percents in ((100, 20), (5, 100), (100, 20, 5, 99)):
            self.usage(*percents)
            self.assertNothing()
            self.state(state="waiting")
        self.usage(5, 20, cooldown=1800)
        self.assertNothing()
        self.usage(5, 20)
        self.assertNothing()  # does not ask again before the reset it was told
        self.state(state="waiting")
        self.assertIn("continuing 1", self.run_it())

    def test_one_of_two_accounts_is_enough(self):
        self.session()
        self.usage(100, 100, 3, 40)
        self.assertIn("continuing 1", self.run_it())

    def test_unknown_usage_means_wait(self):
        self.session()
        with open(self.home + "/usage.json", "w") as f:
            f.write("[{}]")
        self.assertNothing()

    def test_a_window_that_never_opens_is_reported_once(self):
        self.session()
        self.usage(100, 100)
        self.assertNothing()
        self.state(first_failed=self.now - 25 * 3600)
        self.assertEqual(self.run_it(), "Gave up on: title s1 (no room within 24 hours).")
        self.assertEqual(self.run_it(), "")

    # Tries and endings ---------------------------------------------------------------------------
    def test_three_tries_then_gives_up_once(self):
        self.session()
        for n in (1, 2, 3):
            self.assertIn("continuing 1", self.run_it())
            self.assertEqual(len(self.booked()), n)
            self.finish("error", LIMIT)
        self.assertEqual(self.run_it(), "Gave up on: title s1 (3 tries).")
        self.assertEqual(self.run_it(), "")
        self.assertEqual(len(self.booked()), 3)

    def test_second_try_knows_what_the_first_one_sent(self):
        self.session()
        self.run_it()
        self.session("try1", "cron", ago=1500, task="Read the brief", title="auto-resume: title s1 (try 1) - Jan 01", code=None,
                     calls=[{"function": {"name": "terminal", "arguments": '{"command": "git push origin main"}'}}])
        self.finish("error", LIMIT)
        self.run_it()
        self.assertIn("git push origin main", self.brief())

    def test_done_other_failure_and_removed(self):
        self.session()
        self.run_it()
        self.finish("ok")
        self.assertEqual(self.run_it(), "")
        self.assertEqual([j["state"] for j in self.state()["jobs"].values()], ["done"])
        self.state(state="booked")
        self.finish("error", "RuntimeError: disk full")
        self.assertIn("another reason", self.run_it())
        self.state(state="booked")
        self.put([])
        self.assertEqual(self.run_it(), "")
        self.assertEqual(self.run_it(), "")
        self.assertEqual(self.booked(), [])

    def test_crash_between_plan_and_booking(self):
        self.session()
        self.run_it()
        self.state(job=None)
        self.assertEqual(self.run_it(), "")  # finds the job by its name
        self.assertEqual(len(self.booked()), 1)

    def test_scheduler_refuses(self):
        self.session()
        self.assertEqual(self.run_it(FAKE_HERMES_FAIL="1"), "")
        self.assertEqual(self.run_it(), "")  # waits a little first
        self.state(retry_after=0)
        self.assertIn("continuing 1", self.run_it())

    def test_three_at_a_time(self):
        for i in range(5):
            self.session("s%d" % i, task=BRIEF + str(i))
        self.assertIn("continuing 3 jobs", self.run_it())
        self.assertEqual(self.run_it(), "")
        self.finish("ok")
        self.assertIn("continuing 2 jobs", self.run_it())
        self.assertEqual(len({j["when"] for j in self.booked()[:3]}), 3)

    def test_two_checks_at_once(self):
        self.session()
        env = dict(os.environ, HERMES_HOME=self.home, PATH=self.home + "/bin:" + os.environ["PATH"],
                   AUTO_RESUME_USAGE_FILE=self.home + "/usage.json")
        for p in [subprocess.Popen([sys.executable, SCRIPT], env=env, stdout=subprocess.DEVNULL) for _ in range(6)]:
            p.wait()
        self.assertEqual(len(self.booked()), 1)

    # Safety --------------------------------------------------------------------------------------
    def test_outside_calls_are_listed_without_secrets(self):
        secret = "sk-ant-" + "a1B2" * 12
        self.session(calls=[
            {"function": {"name": "terminal", "arguments": json.dumps(
                {"command": "curl -X POST -H 'Authorization: Bearer %s' https://example.com/pay" % secret})}},
            {"function": {"name": "mcp__mail__send_message", "arguments": '{"to": "Ann"}'}},
            {"function": {"name": "read_file", "arguments": '{"path": "notes.md"}'}}])
        self.run_it()
        text = self.brief()
        self.assertIn("https://example.com/pay", text)
        self.assertIn("mcp__mail__send_message", text)
        self.assertNotIn(secret, text)
        self.assertNotIn("notes.md", text)
        self.assertIn("Never repeat anything that left this computer", text)
        path = self.booked()[0]["prompt"].split("Read ")[1].split(" and follow")[0]
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_dry_run_changes_nothing(self):
        self.session()
        out = self.run_it("--dry-run")
        self.assertIn("would continue: title s1", out)
        self.assertIn("an account has room", out)
        self.assertFalse(os.path.exists(self.home + "/auto-resume"))
        self.assertEqual(self.jobs(), [])


if __name__ == "__main__":
    unittest.main()
