"""Offline tests for auto-handoff: stand-ins only, no gateway, no model, no microphone, no sound.
Needs Hermes: HERMES_SRC=<hermes-agent folder> <the Python of Hermes> tests/handoff_test.py"""
import importlib.util
import json
import os
import queue
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path

if not os.environ.get("HERMES_SRC"):
    print("skipped, HERMES_SRC is not set")
    sys.exit(0)
sys.path.insert(0, os.environ["HERMES_SRC"])
os.environ["HERMES_HOME"] = tempfile.mkdtemp()
HERE = Path(__file__).resolve().parents[1] / "modules" / "auto-handoff" / "auto-handoff"
spec = importlib.util.spec_from_file_location("auto_handoff", HERE / "__init__.py")
ah = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ah)

BODY = "# road-voice\n## Topic\n" + "text " * 80
printed = []
sys.modules["cli"] = types.SimpleNamespace(_DIM="", _RST="", _cprint=printed.append)


class Meter:
    def __init__(self, used, window=1_000_000):
        self.used, self.window, self.source, self.wait = used, window, "provider_usage", False

    def context_snapshot(self):
        return types.SimpleNamespace(prompt_tokens=self.used, context_window=self.window, source=self.source,
                                     awaiting_real_usage=self.wait)


class Store:
    def __init__(self, cli):
        self.cli, self.titles, self.attached = cli, {"old": "hermes-voice-handoff"}, []
        self.connection = self
        self.subagents, self.processes, self.fail = [], {}, False
        self.pending, self.queued_inputs, self.adopted, self.admitted_turn = [], {}, {}, None

    def state(self, sid):
        return self

    def call(self, method, session_id, timeout=None):
        if self.fail:
            raise RuntimeError("gateway gone")
        if method == "subagent.list":
            return {"subagents": self.subagents}
        return {"processes": self.processes.get(session_id, [])}

    def get_session_title(self, sid):
        return self.titles.get(sid)

    def get_session_by_title(self, title):
        return title if title in self.titles.values() else None

    def attach(self, sid):
        self.attached.append(sid)


class Cli:
    def __init__(self, used=460_000):
        self.agent = types.SimpleNamespace(context_compressor=Meter(used))
        self._session_db = Store(self)
        self._gateway_session_open, self.session_id = True, "old"
        self._pending_input, self._interrupt_queue = queue.Queue(), queue.Queue()
        self._agent_running = self._should_exit = self._last_turn_interrupted = False
        self._voice_mode = self._voice_tts = self._voice_continuous = self._voice_recording = True
        self._voice_processing = False
        self._voice_barge_capture, self._voice_tts_done = threading.Event(), threading.Event()
        self._voice_tts_done.set()
        self._voice_recorder = types.SimpleNamespace(_has_spoken=False, _speech_start=0.0)
        self._app = types.SimpleNamespace(current_buffer=types.SimpleNamespace(text=""))
        self._last_turn_result = None
        self.conversation_history = [{"role": "user", "content": "所以我们继续？"}, {"role": "assistant", "content": "好的。"}]
        self.turns, self.spoken, self.restarts, self.during = [], [], 0, None
        self.writes, self.new_fails, self.active = True, False, set()

    def _gateway_queue_store(self):
        return self._session_db

    def _voice_realtime_session_alive(self):
        return False

    def _manager(self, name):
        return types.SimpleNamespace(is_active=lambda: name in self.active)

    def _get_goal_manager(self):
        return self._manager("goal")

    def _get_loop_manager(self):
        return self._manager("loop")

    def _get_heartbeat_manager(self):
        return self._manager("heartbeat")

    def _pending_input_items(self):
        return list(self._pending_input.queue)

    def _voice_speak_response_async(self, text):
        self.spoken.append(text)

    def _voice_restart_recording_async(self):
        self.restarts += 1

    def _tui_process_one_input(self, prompt):
        self.turns.append((self.session_id, str(prompt), type(prompt).__name__))
        self._last_turn_result = {"final_response": "ok"}
        path = next((w for w in str(prompt).split() if w.endswith(".md") and "/handoffs/" in w), None)
        if self.during:
            self.during(self, len(self.turns))
        if self.writes and path and self.session_id == "old":
            Path(path).write_text(BODY, encoding="utf-8")

    def new_session(self, silent=False, title=None):
        if self.new_fails:
            raise RuntimeError("no gateway")
        self.session_id, self.title, self.conversation_history = "new", title, []
        self.agent.context_compressor.used = 0


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.home = Path(self.dir.name)
        ah._home = lambda: self.home
        self.settings = {"auto": True}
        ah._get = lambda key, default: self.settings.get(key, default)
        self.now = 1000.0
        ah.time = types.SimpleNamespace(monotonic=lambda: self.now, time=time.time, strftime=time.strftime,
                                        sleep=lambda s: setattr(self, "now", self.now + s))
        mode = types.SimpleNamespace(is_audio_output_active=lambda: self.sound)
        self.sound = False
        sys.modules["speech.voice.mode"] = mode
        sys.modules.setdefault("speech", types.ModuleType("speech"))
        voice = sys.modules.setdefault("speech.voice", types.ModuleType("speech.voice"))
        voice.mode = mode
        printed.clear()

    def tearDown(self):
        self.dir.cleanup()

    def run_for(self, cli, seconds=30):
        for _ in range(int(seconds * 2)):
            self.now += 0.5
            ah._tick(cli)

    def files(self):
        return sorted((self.home / "handoffs").glob("*.md"))


class Trigger(Base):
    def test_whole_change(self):
        cli = Cli()
        self.run_for(cli, 60)
        self.assertEqual([t[0] for t in cli.turns], ["old", "new"])
        self.assertEqual({t[2] for t in cli.turns}, {"AutomaticPrompt"})
        self.assertEqual(cli.title, "hermes-voice-2")
        text = self.files()[0].read_text()
        self.assertIn("所以我们继续？", text)
        self.assertIn(str(self.files()[0]), cli.turns[1][1])
        self.assertTrue(cli._voice_mode and cli._voice_continuous and cli._voice_tts)
        self.assertEqual((cli.restarts, cli.spoken), (0, []))
        self.assertEqual(self.files()[0].stat().st_mode & 0o777, 0o600)

    def test_closed_mic_stays_closed(self):
        cli = Cli()
        cli._voice_continuous = cli._voice_recording = False
        self.run_for(cli)
        self.assertEqual(cli.session_id, "new")
        self.assertFalse(cli._voice_continuous)
        self.assertEqual(cli.restarts, 0)

    def test_below_percent_off_and_estimates(self):
        for change in (lambda c: setattr(c.agent.context_compressor, "used", 449_000),
                       lambda c: setattr(c.agent.context_compressor, "source", "local_estimate"),
                       lambda c: setattr(c.agent.context_compressor, "wait", True),
                       lambda c: setattr(c, "agent", None),
                       lambda c: setattr(c, "_gateway_session_open", False),
                       lambda c: self.settings.clear()):                  # off unless it was switched on
            cli = Cli()
            change(cli)
            self.run_for(cli)
            self.assertEqual(cli.turns, [])

    def test_waits_for_each_busy_reason(self):
        cases = {
            "running": lambda c: setattr(c, "_agent_running", True),
            "queued": lambda c: c._pending_input.put("x"),
            "transcribing": lambda c: setattr(c, "_voice_processing", True),
            "barge": lambda c: c._voice_barge_capture.set(),
            "tts": lambda c: c._voice_tts_done.clear(),
            "sound": lambda c: setattr(self, "sound", True),
            "talking": lambda c: setattr(c._voice_recorder, "_has_spoken", True),
            "starting to talk": lambda c: setattr(c._voice_recorder, "_speech_start", 5.0),
            "push to talk": lambda c: setattr(c, "_voice_continuous", False),
            "typing": lambda c: setattr(c._app.current_buffer, "text", "hal"),
            "approval": lambda c: setattr(c, "_approval_state", {"x": 1}),
            "goal": lambda c: c.active.add("goal"),
            "loop": lambda c: c.active.add("loop"),
            "gateway turn": lambda c: c._session_db.pending.append({"status": "queued"}),
            "subagent": lambda c: c._session_db.subagents.append({"subagent_id": "sa"}),
            "command": lambda c: c._session_db.processes.update(old=[{"session_id": "p", "status": "running"}]),
            "gateway gone": lambda c: setattr(c._session_db, "fail", True),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.sound = False
                cli = Cli()
                change(cli)
                try:
                    self.run_for(cli)
                except RuntimeError:
                    self.assertEqual(name, "gateway gone")   # the wrapper logs it and rests 30 s
                self.assertEqual(cli.turns, [])

    def test_silent_open_mic_and_finished_helpers_do_not_hold(self):
        cli = Cli()
        cli._session_db.processes["old"] = [{"session_id": "p", "status": "exited"}]
        self.run_for(cli)
        self.assertEqual(cli.session_id, "new")

    def test_server_without_notice_does_not_hold(self):
        (self.home / "processes.json").write_text(json.dumps([{"session_id": "p", "notify_on_complete": False}]))
        cli = Cli()
        cli._session_db.processes["old"] = [{"session_id": "p", "status": "running"}]
        self.run_for(cli)
        self.assertEqual(cli.session_id, "new")

    def test_spacing_and_once(self):
        ah._ledger(last=time.time(), done="older")
        cli = Cli()
        self.run_for(cli)
        self.assertEqual(cli.turns, [])
        ah._ledger(last=time.time() - 601, done="old")
        self.run_for(cli)
        self.assertEqual(cli.turns, [])                     # this conversation had its change

    def test_new_session_over_the_mark_waits_ten_minutes(self):
        cli = Cli()
        self.run_for(cli)
        cli.agent.context_compressor.used = 470_000
        cli.conversation_history = [{"role": "user", "content": "x"}]
        self.run_for(cli, 60)
        self.assertEqual(len(cli.turns), 2)


class Late(Base):
    def test_noise_and_typing_do_not_hold_at_48(self):
        cli = Cli(485_000)
        cli._voice_recorder._speech_start = 3.0
        cli._app.current_buffer.text = "half"
        self.run_for(cli)
        self.assertEqual(cli.session_id, "new")
        self.assertEqual(cli._app.current_buffer.text, "half")

    def test_subagent_and_watcher_always_hold(self):
        cli = Cli(495_000)
        cli._session_db.subagents.append({"subagent_id": "sa"})
        self.run_for(cli, 60)
        self.assertEqual(cli.turns, [])
        (self.home / "processes.json").write_text(json.dumps([{"session_id": "p", "watch_patterns": ["x"]}]))
        cli = Cli(495_000)
        cli._session_db.processes["old"] = [{"session_id": "p", "status": "running"}]
        self.run_for(cli, 60)
        self.assertEqual(cli.turns, [])

    def test_command_is_passed_on(self):
        cli = Cli(485_000)
        row = {"session_id": "p", "status": "running", "command": "sleep 9"}
        cli._session_db.processes["old"] = [row]
        self.run_for(cli)
        self.assertEqual(cli.session_id, "new")
        self.assertIn("- p: sleep 9", self.files()[0].read_text())
        self.assertTrue(cli._pending_input.empty())
        row.update(status="exited", exit_code=3, output_tail="the end")
        self.run_for(cli)
        note = cli._pending_input.get_nowait()
        self.assertEqual(type(note).__name__, "AutomaticPrompt")
        self.assertIn("exit code 3", note)
        self.assertIn("the end", note)
        self.run_for(cli)
        self.assertTrue(cli._pending_input.empty())


class Failures(Base):
    def test_no_file_retries_once_then_stays(self):
        cli = Cli()
        cli.writes = False
        self.run_for(cli, 120)
        self.assertEqual([t[0] for t in cli.turns], ["old", "old"])
        self.assertEqual(cli.session_id, "old")
        self.assertEqual(cli.spoken, [ah._STAY["zh"]])

    def test_second_try_works(self):
        cli = Cli()
        cli.writes = False
        cli.during = lambda c, n: setattr(c, "writes", n == 2)
        self.run_for(cli)
        self.assertEqual([t[0] for t in cli.turns], ["old", "old", "new"])

    def test_ctrl_c_stops_it(self):
        cli = Cli()
        cli.during = lambda c, n: setattr(c, "_last_turn_interrupted", True)
        self.run_for(cli, 60)
        self.assertEqual((len(cli.turns), cli.session_id), (1, "old"))

    def test_new_session_fails(self):
        cli = Cli()
        cli.new_fails = True
        self.run_for(cli, 60)
        self.assertEqual((cli.session_id, cli._session_db.attached, len(cli.turns)), ("old", ["old"], 1))
        self.assertEqual(len(cli.spoken), 1)

    def test_helper_started_during_the_handoff(self):
        cli = Cli()
        cli.during = lambda c, n: c._session_db.subagents.append({"subagent_id": "sa"}) if n == 1 else None
        self.run_for(cli, 20)
        self.assertEqual((cli.session_id, len(cli.turns)), ("old", 1))
        cli._session_db.subagents.clear()
        self.run_for(cli, 20)
        self.assertEqual(cli.session_id, "new")

    def test_rounds_end(self):
        cli = Cli()

        def during(c, n):
            c._session_db.subagents[:] = [1]
        cli.during = during
        for _ in range(8):
            self.run_for(cli, 20)
            cli._session_db.subagents.clear()
        self.assertEqual((cli.session_id, len(cli.turns)), ("old", ah.ROUNDS))

    def test_failed_turn_reopens_the_mic(self):
        cli = Cli()

        def during(c, n):
            c._last_turn_result, c._voice_continuous = {"failed": True}, False
        cli.during = during
        self.run_for(cli)
        self.assertTrue(cli._voice_continuous)
        self.assertGreaterEqual(cli.restarts, 1)


class Speech(Base):
    def test_what_is_said_goes_to_the_new_conversation(self):
        from hermes_cli.gateway_agent import GatewayAgent
        stock = GatewayAgent.interrupt, GatewayAgent.steer
        calls = []
        cli = Cli()
        agent = object.__new__(GatewayAgent)
        agent.__dict__["context_compressor"] = cli.agent.context_compressor
        cli.agent = agent

        def _on_trigger():
            cli.agent.interrupt()

        def during(c, n):
            _on_trigger()                                  # stock would end the turn here
            c._pending_input.put(f"said {n}")
            calls.append(c.agent.steer(f"steered {n}"))
        cli.during = during
        self.run_for(cli)
        self.assertEqual(cli.session_id, "new")
        self.assertEqual([str(x) for x in cli._pending_input.queue], ["said 1", "steered 1", "said 2", "steered 2"])
        self.assertEqual(calls, [True, True])
        self.assertEqual((GatewayAgent.interrupt, GatewayAgent.steer), stock)

    def test_typed_goes_to_the_queue_only_while_active(self):
        seen = []
        enter = ah._wrap_enter(lambda self, text, images, payload, mode=None: seen.append(text))
        put = ah._wrap_queue(lambda self, text: seen.append(text))
        cli = Cli()
        enter(cli, "a", [], "a")
        put(cli, "b")
        ah._state(cli).active = True
        enter(cli, "c", [], "c")
        put(cli, "d")
        self.assertEqual((seen, [str(x) for x in cli._pending_input.queue]), (["a", "b"], ["c", "d"]))


class Command(Base):
    def test_manual_any_percent(self):
        cli = Cli(20_000)
        stock = []
        run = ah._wrap_slash(lambda self, text: stock.append(text))
        run(cli, "/handoff-now status")
        self.assertIn("2.0%", printed[-1])
        self.run_for(cli)
        self.assertEqual(cli.turns, [])
        run(cli, "/handoff-now")
        self.run_for(cli)
        self.assertEqual((cli.session_id, stock), ("new", []))
        self.settings.clear()                             # by hand it works when it may not move by itself
        cli = Cli(20_000)
        run(cli, "/handoff-now")
        self.run_for(cli)
        self.assertEqual(cli.session_id, "new")
        run(cli, "/handoff telegram")
        self.assertEqual(stock, ["/handoff telegram"])

    def test_cancel(self):
        cli = Cli()
        ah._command(cli, ["cancel"])
        self.run_for(cli)
        self.assertEqual(cli.turns, [])


class Titles(Base):
    def test_names(self):
        for old, taken, want in (("voice-fix", [], "voice-fix-2"), ("voice-fix-2", [], "voice-fix-3"),
                                 ("voice-fix-2", ["voice-fix-3"], "voice-fix-4"), ("a-b-c", [], "a-b-2"),
                                 ("voice", [], "voice-2"), (None, [], "road-voice"),
                                 (None, ["road-voice"], "road-voice-2"), ("语音", [], "road-voice")):
            cli = Cli()
            cli._session_db.titles = {"old": old, **{str(i): t for i, t in enumerate(taken)}}
            path = self.home / "x.md"
            path.write_text(BODY)
            self.assertEqual(ah._title(cli, "old", path), want)


class Install(unittest.TestCase):
    def test_real_source_matches_and_a_changed_one_is_refused(self):
        import hermes_cli.gateway_agent as agent
        from hermes_cli.cli_loops_mixin import CLILoopsMixin
        from hermes_cli.cli_session_mixin import CLISessionMixin
        from hermes_cli.cli_tui_mixin import CLITuiMixin
        from hermes_cli.cli_tui_runtime_mixin import CLITuiRuntimeMixin
        from hermes_cli.cli_voice_mixin import CLIVoiceMixin

        class Changed:
            def new_session(self):
                pass
        parts = [CLITuiRuntimeMixin, CLITuiMixin, CLILoopsMixin, CLISessionMixin, CLIVoiceMixin, agent]
        stock = CLITuiRuntimeMixin._tui_idle_tick
        with self.assertRaises(RuntimeError):
            ah.install(*parts[:3], Changed, *parts[4:])
        self.assertIs(CLITuiRuntimeMixin._tui_idle_tick, stock)
        ah.install(*parts)
        self.assertIsNot(CLITuiRuntimeMixin._tui_idle_tick, stock)
        wrapped = CLITuiRuntimeMixin._tui_idle_tick
        ah.install(*parts)
        self.assertIs(CLITuiRuntimeMixin._tui_idle_tick, wrapped)


if __name__ == "__main__":
    unittest.main()
