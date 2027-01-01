"""Hermes plugin auto-handoff (classic terminal CLI on its gateway session only).

When the last prompt the provider counted passes ``percent`` of the model's window, and nothing is going on, the
input loop itself runs: a turn that writes ``handoffs/<session>-<time>.md``, a check of that file, Hermes's own
``new_session``, and a first turn that reads the file. All of it happens inside one idle tick, so whatever the user
says or types meanwhile stays in the CLI's queue and is the next message of the new conversation. Voice flags are never
touched by it. Nothing in the Hermes source is edited: functions are wrapped at load, only when they look as
expected, and an error leaves the old conversation running.

Helpers: /new stops running subagents (``gateway.session_viewer_close``), so it always waits for those. Background
commands live on, but their notice goes to the closed conversation; from ``late_percent`` on the change is made
anyway and this plugin passes that notice on itself (``_relay``).
Settings are read live: ``hermes config set plugins.entries.auto-handoff.settings.<key> <value>``.
"""
from __future__ import annotations

import contextlib
import functools
import inspect
import json
import logging
import os
import re
import sys
import time
from pathlib import Path

log = logging.getLogger("auto-handoff")
_MARK = "_auto_handoff_stock"
COMMAND = "/handoff-now"
LOOK_S, LOOK_RPC_S = 1.0, 5.0    # how often the idle loop looks; how often it may ask the gateway
SETTLE_S = 4.0                   # everything quiet this long: a helper's notice has had time to arrive
SPACING_S = 600.0                # never two automatic changes closer than this
ROUNDS = 3                       # a handoff overtaken by new work is written again, at most this often
MIN_CHARS = 200                  # a snapshot shorter than this is no snapshot
LAST_EXCHANGES, MAX_MESSAGE = 4, 6000
_get = lambda key, default: default      # replaced in register()


class _State:
    def __init__(self):
        self.looked = self.asked = 0.0
        self.clear = None        # since when nothing stood in the way
        self.why = None          # the last reason to wait, for the log and /handoff-now status
        self.manual = None       # the conversation /handoff-now was typed in
        self.tried: set = set()  # conversations that had their automatic attempt
        self.rounds: dict = {}
        self.active = False      # the handoff or the first turn is running now
        self.relays: list = []


def _state(self) -> _State:
    st = self.__dict__.get("_auto_handoff")
    if st is None:
        st = self._auto_handoff = _State()
    return st


def _say(text: str) -> None:
    from cli import _DIM, _RST, _cprint
    _cprint(f"  {_DIM}{text}{_RST}")


# ── what is known about the conversation ──
def _connection(self):
    store = self._gateway_queue_store()
    return store.connection if store is not None and getattr(self, "_gateway_session_open", False) else None


def _use(self):
    """``(tokens, window)`` of the last prompt the provider counted, or None."""
    meter = getattr(getattr(self, "agent", None), "context_compressor", None)
    snap = meter.context_snapshot() if meter is not None else None
    if snap is None or snap.awaiting_real_usage or snap.source != "provider_usage":
        return None
    if snap.prompt_tokens <= 0 or snap.context_window <= 0:
        return None
    return snap.prompt_tokens, snap.context_window


def _home() -> Path:
    from hermes_constants import get_hermes_home
    return Path(get_hermes_home())


def _ledger(**change) -> dict:
    """``handoffs/.auto-handoff.json``: when the last change was and which conversations had theirs."""
    path = _home() / "handoffs" / ".auto-handoff.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        data = {"last": float(data["last"]), "done": list(data["done"])}
    except Exception:
        data = {"last": 0.0, "done": []}
    if change:
        data = {"last": change["last"], "done": (data["done"] + [change["done"]])[-200:]}
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, path)
    return data


def _busy(self, late: bool):
    """A reason to wait that this process can see by itself, or None."""
    if self._agent_running or self._should_exit:
        return "a turn is running"
    if not self._pending_input.empty() or not self._interrupt_queue.empty():
        return "a message is waiting"
    if self._voice_processing or self._voice_barge_capture.is_set():
        return "your words are being transcribed"
    if not self._voice_tts_done.is_set():
        return "the reply is being spoken"
    if self._voice_mode:
        from speech.voice.mode import is_audio_output_active
        if is_audio_output_active():
            return "the reply is being spoken"
    if self._voice_realtime_session_alive():
        return "a live voice call is open"
    if self._voice_recording:
        rec = self._voice_recorder
        if not self._voice_continuous or getattr(rec, "_has_spoken", False) \
                or (not late and getattr(rec, "_speech_start", 0.0)):
            return "you are talking"
    for name in ("_clarify_state", "_clarify_freetext", "_approval_state", "_sudo_state", "_secret_state",
                 "_slash_confirm_state", "_model_picker_state", "_command_palette_state", "_command_running"):
        if getattr(self, name, None):
            return "a question is open"
    if any(t.is_alive() for t in list(getattr(self, "_background_tasks", {}).values())):
        return "a /bg task is running"
    lost = getattr(self, "_abandoned_turn", None)
    if lost is not None and lost.thread.is_alive():
        return "an interrupted turn is ending"
    if not late:
        with contextlib.suppress(Exception):
            if self._app.current_buffer.text.strip():
                return "you are typing"
    return None


def _tied(self):
    """Work that belongs to this conversation on the gateway and would not follow, or None."""
    for get, name in ((self._get_goal_manager, "goal"), (self._get_loop_manager, "loop"),
                      (self._get_heartbeat_manager, "heartbeat")):
        manager = get()
        if manager is not None and manager.is_active():
            return f"a /{name} is active"
    state = _connection(self).state(self.session_id)
    if state.queued_inputs or state.adopted or state.admitted_turn \
            or any(isinstance(row, dict) and row.get("status") != "terminal" for row in state.pending or ()):
        return "the gateway has a turn waiting"
    return None


def _helpers(self):
    """``(subagents, {id: command} that will report when done, {id: command} that only watch)``."""
    call, sid = _connection(self).call, self.session_id
    subagents = list((call("subagent.list", session_id=sid, timeout=5) or {}).get("subagents") or [])
    running = {row["session_id"]: str(row.get("command") or "")
               for row in (call("process.list", session_id=sid, timeout=5) or {}).get("processes") or []
               if row.get("status") == "running"}
    if not running:
        return subagents, {}, {}
    try:                                                  # the list does not say who reports; the checkpoint does
        rows = json.loads((_home() / "processes.json").read_text(encoding="utf-8"))
        facts = {row["session_id"]: row for row in rows}
    except Exception:
        facts = {}
    watch = {i: c for i, c in running.items() if (facts.get(i) or {}).get("watch_patterns")}
    notify = {i: c for i, c in running.items()
              if i not in watch and (i not in facts or facts[i].get("notify_on_complete"))}
    return subagents, notify, watch


def _held_by(helpers, late: bool):
    subagents, notify, watch = helpers
    if subagents:
        return "a subagent is running"                    # /new would stop it
    if watch:
        return "a watched background command is running"  # its matches cannot be passed on
    return "a background command is running" if notify and not late else None


# ── the idle loop ──
def _tick(self) -> None:
    st, now = _state(self), time.monotonic()
    if st.active or now - st.looked < LOOK_S:
        return
    st.looked = now
    if st.relays:
        _relay(self, st, now)
    sid, manual = self.session_id, st.manual == self.session_id
    if not manual and (not _get("auto", False) or sid in st.tried):
        return
    used = _use(self)
    percent = 100.0 * used[0] / used[1] if used else 0.0
    if not manual and percent < _get("percent", 45.0):
        return
    if _connection(self) is None:
        return
    late = percent >= _get("late_percent", 48.0)
    why = _busy(self, late)
    if why is None and not manual:
        ledger = _ledger()
        if sid in ledger["done"]:
            st.tried.add(sid)
            return
        if 0 <= time.time() - ledger["last"] < SPACING_S:
            why = "the last change was under 10 minutes ago"
    if why is None:
        if now - st.asked < (LOOK_RPC_S if st.clear is None else LOOK_S):
            return
        st.asked = now
        why = _tied(self) or _held_by(_helpers(self), late)
    if why != st.why:
        log.info("%s at %.1f%%: %s", sid, percent, f"waiting, {why}" if why else "nothing in the way")
        st.why = why
    if why:
        st.clear = None
        return
    st.clear = st.clear or now
    if now - st.clear >= SETTLE_S:
        st.clear = st.manual = None
        _change(self, st, percent)


# ── the change ──
_HANDOFF = """[Automatic handoff, not typed by the user. This conversation has used {percent:.0f}% of its context and moves \
to a fresh session when this turn ends.]
Start no new work and no helpers, and ask nothing. Do this:
1. If a project touched in this conversation keeps its own notes or handoff file, bring that up to date.
2. Write this file: {path}
   First line: "# " and a name for the topic, kebab-case, at most 3 words. Then the sections "## Topic", \
"## Where things stand" (done, half done, next step, paths and ids needed to carry on), "## Open questions to the user", \
"## Running jobs" (every job still open, with its id and log), "## Language the user speaks now". Say plainly when a \
section is empty. Do not copy the last exchanges: the program adds them word for word.
3. Then answer with one very short line to be spoken, in the language the user is speaking, and nothing else."""
_AGAIN = """[Automatic, not typed by the user.] The handoff file is missing, old or nearly empty. Write only this file now, \
with the sections asked for before: {path}
Then answer with one very short line, in the language the user is speaking."""
_FIRST = """[Automatic start after a handoff, not typed by the user.] You carry on the conversation of session {old}, which \
had filled up. Read this file whole: {path}
Then say, in one short line and in the language the user was speaking, that you carry on. Repeat nothing and ask nothing. \
Anything the user said meanwhile comes as the next message."""
_STAY = {"en": "The handoff did not work, so I stay in this conversation.",
         "zh": "交接没有成功，我先留在这个对话。"}


def _text(message) -> str:
    content = message.get("content")
    if isinstance(content, list):
        content = "\n".join(str(p.get("text") or "") for p in content if isinstance(p, dict) and p.get("text"))
    return str(content or "").strip()


def _exchanges(history) -> list:
    """The last exchanges, ``[(who, text)]``, oldest first."""
    found, asked = [], 0
    for message in reversed(history or []):
        role, text = message.get("role"), _text(message)
        if role not in ("user", "assistant") or not text:
            continue
        if role == "user" and (message.get("display_kind") or text.startswith("[Automatic")):
            continue
        found.append(("User" if role == "user" else "You", text))
        asked += role == "user"
        if asked >= LAST_EXCHANGES:
            break
    return found[::-1] if asked else []


def _append(path: Path, old: str, exchanges, notify) -> None:
    lines = ["", "", "---", f"Added by the program. Previous session: {old}", ""]
    if notify:
        lines += ["## Background commands still running", "Their end is announced in the new conversation.", ""]
        lines += [f"- {i}: {' '.join(command.split())}" for i, command in notify.items()] + [""]
    lines += ["## Last exchanges, word for word", ""]
    for who, text in exchanges:
        cut = len(text) - MAX_MESSAGE
        lines += [f"{who}:", text if cut <= 0 else f"{text[:MAX_MESSAGE]}\n[{cut} more characters in the old session]", ""]
    with path.open("a", encoding="utf-8") as out:
        out.write("\n".join(lines))
    path.chmod(0o600)


def _fresh(path: Path, since: float) -> bool:
    try:
        return path.stat().st_mtime >= since - 1 and len(path.read_text(encoding="utf-8").strip()) >= MIN_CHARS
    except (OSError, UnicodeDecodeError):
        return False


def _slug(text) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")


def _title(self, old: str, path: Path):
    """The next name: at most 3 parts, the number counted: voice-fix, voice-fix-2, voice-fix-3."""
    store = self._session_db
    name, n = _slug(store.get_session_title(old)), 2
    if name:
        parts = name.split("-")
        if len(parts) > 1 and re.fullmatch(r"\d{1,2}", parts[-1]):
            n = int(parts.pop()) + 1
    else:
        first = path.read_text(encoding="utf-8").lstrip().splitlines()[0]
        parts = [p for p in _slug(first).split("-") if p] if first.startswith("#") else []
        if not parts:
            return None
        plain = "-".join(parts[:3])
        if not store.get_session_by_title(plain):
            return plain
    for number in range(n, n + 60):
        name = "-".join([*parts[:2], str(number)])
        if not store.get_session_by_title(name):
            return name
    return None


@contextlib.contextmanager
def _undisturbed(self):
    """The voice is still heard during these turns, but it waits for its own turn instead of cutting them."""
    from hermes_cli.cli_loops_mixin import SubmittedPrompt
    from hermes_cli.gateway_agent import GatewayAgent
    interrupt, steer = GatewayAgent.interrupt, GatewayAgent.steer

    @functools.wraps(interrupt)
    def held_interrupt(agent, *a, **k):
        if agent is self.agent and sys._getframe(1).f_code.co_name == "_on_trigger":
            log.info("the user is talking: kept for after this turn")
            return None
        return interrupt(agent, *a, **k)                  # Ctrl+C

    @functools.wraps(steer)
    def held_steer(agent, text, *a, **k):
        if agent is not self.agent:
            return steer(agent, text, *a, **k)
        self._pending_input.put(SubmittedPrompt(text, literal=True))
        return True
    GatewayAgent.interrupt, GatewayAgent.steer = held_interrupt, held_steer
    try:
        yield
    finally:
        GatewayAgent.interrupt, GatewayAgent.steer = interrupt, steer


def _turn(self, text: str) -> None:
    """Run one automatic turn here, on the input loop, with everything a queued one gets."""
    from hermes_cli.cli_loops_mixin import AutomaticPrompt
    hands_free = self._voice_mode and self._voice_continuous
    self._last_turn_result = None
    with _undisturbed(self):
        self._tui_process_one_input(AutomaticPrompt(text))
    result = self._last_turn_result or {}
    if (result.get("failed") or result.get("partial")) and hands_free and self._voice_mode \
            and not self._voice_continuous:
        self._voice_continuous = True                     # stock closes the microphone after a failed turn
        self._voice_restart_recording_async()


def _overtaken(self, late: bool):
    """After the handoff: ``(reason not to go now or None, commands to pass on)``."""
    from hermes_cli.gateway_queue import _is_owner_turn
    until = time.monotonic() + 5
    while (why := _tied(self)) and time.monotonic() < until:
        time.sleep(0.1)                                   # the handoff's own row leaves the list a moment later
    if any(_is_owner_turn(item) for item in self._pending_input_items()):
        why = "the gateway started a turn"
    helpers = _helpers(self)
    return why or _held_by(helpers, late), helpers[1]


def _stay(self, exchanges, why: str) -> None:
    log.warning("no change, the old conversation stays: %s", why)
    said = " ".join(text for who, text in exchanges if who == "User")
    line = _STAY["zh" if re.search(r"[\u4e00-\u9fff]", said) else "en"]
    _say(f"{line} ({why})")
    if self._voice_mode and self._voice_tts:
        self._voice_speak_response_async(line)


def _change(self, st: _State, percent: float) -> None:
    old, exchanges = self.session_id, _exchanges(self.conversation_history)
    if not exchanges:
        _say("Nothing to hand over yet.")
        return
    st.tried.add(old)
    st.active = True
    try:
        late = percent >= _get("late_percent", 48.0)
        folder = _home() / "handoffs"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{old}-{time.strftime('%Y%m%d-%H%M%S')}.md"
        log.info("handoff of %s at %.1f%% into %s", old, percent, path)
        since = time.time()
        for prompt in (_HANDOFF, _AGAIN):
            _turn(self, prompt.format(percent=percent, path=path))
            if self._should_exit:
                return
            if self._last_turn_interrupted:
                _say(f"Handoff stopped. {COMMAND} starts it again.")
                return
            if _fresh(path, since):
                break
            log.warning("snapshot missing, old or too short after the turn")
        else:
            _stay(self, exchanges, "no snapshot file")
            return
        why, notify = _overtaken(self, late)
        if why:
            st.rounds[old] = st.rounds.get(old, 0) + 1
            log.info("handoff overtaken (%s), round %d", why, st.rounds[old])
            if st.rounds[old] < ROUNDS:
                st.tried.discard(old)                     # a new handoff once that is over
            else:
                _stay(self, exchanges, why)
            return
        _append(path, old, exchanges, notify)
        title = None
        with contextlib.suppress(Exception):
            title = _title(self, old, path)
        try:
            self.new_session(silent=True, title=title)
        except Exception as exc:
            log.warning("new session failed: %s", exc)
        if self.session_id == old:
            with contextlib.suppress(Exception):          # /new lets go of the old one first: take it back
                self._session_db.attach(old)
            _stay(self, exchanges, "no new session")
            return
        _ledger(last=time.time(), done=old)
        if _use(self) is not None:                        # the meter did not start again: never act on it
            st.tried.add(self.session_id)
        if notify:
            st.relays.append({"sid": old, "ids": dict(notify), "next": 0.0, "misses": 0})
        log.info("now in %s (%s)", self.session_id, title)
        _say(f"New conversation{f' {title}' if title else ''}. The old one is saved: {path}")
        _turn(self, _FIRST.format(old=old, path=path))
    except Exception as exc:
        log.warning("handoff failed: %s", exc, exc_info=True)
        if self.session_id == old:
            _stay(self, exchanges, "an error, see agent.log")
    finally:
        st.active = False


def _relay(self, st: _State, now: float) -> None:
    """Background commands of the conversation before this one: say here when they end."""
    from hermes_cli.cli_loops_mixin import AutomaticPrompt
    connection = _connection(self)
    if connection is None:
        return
    for relay in list(st.relays):
        if now < relay["next"]:
            continue
        relay["next"] = now + LOOK_RPC_S
        try:
            rows = (connection.call("process.list", session_id=relay["sid"], timeout=5) or {}).get("processes") or []
            relay["misses"] = 0
        except Exception as exc:
            relay["misses"] += 1
            log.debug("old session's commands not read: %s", exc)
            if relay["misses"] < 24:
                continue
            rows = []
        rows = {row["session_id"]: row for row in rows}
        for i, command in list(relay["ids"].items()):
            row = rows.get(i)
            if row is not None and row.get("status") == "running":
                continue
            del relay["ids"][i]
            end = "can no longer be followed; check its result yourself." if row is None else \
                f"ended with exit code {row.get('exit_code')}. End of its output:\n{str(row.get('output_tail') or '')[-4000:]}"
            log.info("passing on the end of %s", i)
            self._pending_input.put(AutomaticPrompt(
                f"[IMPORTANT: Background process {i}, started before the handoff, {end}]\nCommand: {command}"))
        if not relay["ids"]:
            st.relays.remove(relay)


# ── /handoff-now ──
def _command(self, words: list) -> None:
    st, used = _state(self), _use(self)
    share = f"{100 * used[0] / used[1]:.1f}% of {used[1]:,} tokens" if used else "not known yet"
    if words[:1] == ["status"]:
        _say(f"Context: {share}. By itself at {_get('percent', 45.0):g}%: {'on' if _get('auto', False) else 'off'}."
             + (f" Waiting: {st.why}." if st.why else ""))
    elif words[:1] == ["cancel"]:
        st.manual = None
        st.tried.add(self.session_id)
        _say("No handoff in this conversation.")
    elif words:
        _say(f"{COMMAND}, {COMMAND} status or {COMMAND} cancel")
    elif _connection(self) is None:
        _say("This conversation does not run on the gateway, so it cannot be handed over.")
    else:
        st.manual, st.clear, st.asked = self.session_id, None, 0.0
        _say(f"Handoff as soon as it is quiet. Context: {share}.")


# ── load ──
def _wrap_idle(stock):
    @functools.wraps(stock)
    def _tui_idle_tick(self, *a, **k):
        out = stock(self, *a, **k)
        try:
            _tick(self)
        except Exception as exc:
            _state(self).looked = time.monotonic() + 30   # not once a second
            log.warning("not checked: %s", exc)
        return out
    setattr(_tui_idle_tick, _MARK, stock)
    return _tui_idle_tick


def _wrap_slash(stock):
    @functools.wraps(stock)
    def _tui_run_slash_input(self, user_input, *a, **k):
        words = str(user_input).split()
        if words and words[0].lower() == COMMAND:
            try:
                _command(self, [w.lower() for w in words[1:]])
            except Exception as exc:
                log.warning("%s: %s", COMMAND, exc)
            return None
        return stock(self, user_input, *a, **k)
    setattr(_tui_run_slash_input, _MARK, stock)
    return _tui_run_slash_input


def _wrap_enter(stock):
    """Typed while the handoff or the first turn runs: next message, never into that turn."""
    @functools.wraps(stock)
    def _tui_enter_while_busy(self, text, images, payload, *a, **k):
        if _state(self).active:
            self._pending_input.put(payload)
            return None
        return stock(self, text, images, payload, *a, **k)
    setattr(_tui_enter_while_busy, _MARK, stock)
    return _tui_enter_while_busy


def _wrap_queue(stock):
    @functools.wraps(stock)
    def _queue_enqueue(self, text, *a, **k):
        if _state(self).active:                           # the gateway's own queue belongs to the old session
            from hermes_cli.cli_loops_mixin import SubmittedPrompt
            self._pending_input.put(SubmittedPrompt(text, literal=True))
            return None
        return stock(self, text, *a, **k)
    setattr(_queue_enqueue, _MARK, stock)
    return _queue_enqueue


def _needs(where: str, source: str, *names: str) -> None:
    gone = [n for n in names if n not in source]
    if gone:
        raise RuntimeError(f"{where} changed ({', '.join(gone)})")


def install(runtime, tui, loops, session, voice, gateway_agent) -> None:
    if hasattr(runtime._tui_idle_tick, _MARK):
        return
    source = inspect.getsource
    _needs("the input loop", source(runtime._tui_process_loop), "self._pending_input.get(timeout=0.1)",
           "if not self._agent_running:", "self._tui_idle_tick()", "self._tui_process_one_input(user_input)")
    _needs("one input", source(runtime._tui_process_one_input), "AutomaticPrompt", "self.chat(", "self._tui_after_turn(",
           "self._tui_run_slash_input(")
    _needs("busy Enter", source(tui._tui_enter_while_busy), "self._pending_input.put(payload)", "payload, mode")
    _needs("/queue", source(loops._queue_enqueue), "text: str")
    _needs("/new", source(session.new_session), "silent=False, title=None", "end_session(old_session_id, \"new_session\")",
           "self.conversation_history = []", "self.agent.reset_session_state()", "_apply_new_session_title(self, title)")
    if "_voice_" in source(session.new_session):
        raise RuntimeError("/new touches voice now")
    # other voice plugins may have wrapped it: read the original
    _needs("talk-over", source(inspect.unwrap(voice._voice_full_duplex_listener)), "def _on_trigger(",
           "self.agent.interrupt()")
    _needs("the gateway agent", source(gateway_agent._CompressorView), "def context_snapshot(", "awaiting_real_usage=")
    for name in ("interrupt", "steer"):
        getattr(gateway_agent.GatewayAgent, name)
    for where, name, wrap in ((tui, "_tui_enter_while_busy", _wrap_enter), (loops, "_queue_enqueue", _wrap_queue),
                              (runtime, "_tui_run_slash_input", _wrap_slash), (runtime, "_tui_idle_tick", _wrap_idle)):
        setattr(where, name, wrap(getattr(where, name)))


def register(ctx) -> None:
    global _get

    def get(key, default):
        try:
            value = ctx.get_config(key, default)
            if isinstance(default, bool):
                return value.strip().lower() in ("1", "true", "yes", "on") if isinstance(value, str) else bool(value)
            return type(default)(value)
        except Exception:
            return default
    _get = get
    try:
        from hermes_cli import gateway_agent
        from hermes_cli.cli_loops_mixin import CLILoopsMixin
        from hermes_cli.cli_session_mixin import CLISessionMixin
        from hermes_cli.cli_tui_mixin import CLITuiMixin
        from hermes_cli.cli_tui_runtime_mixin import CLITuiRuntimeMixin
        from hermes_cli.cli_voice_mixin import CLIVoiceMixin
        install(CLITuiRuntimeMixin, CLITuiMixin, CLILoopsMixin, CLISessionMixin, CLIVoiceMixin, gateway_agent)
    except Exception as exc:
        log.warning("not installed, conversations stay as in stock: %s", exc)
