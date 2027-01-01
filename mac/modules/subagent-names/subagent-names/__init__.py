"""Short names for helper (subagent) sessions: kebab-case, at most 9 words, model and effort last.

Stock titles them "Subagent: CONTEXT: #50". If the goal starts with a kebab name ("fix-login-page: ..."),
that is used, else the goal's first words. The same name leads the row in the CLI dock. Any surprise leaves stock.
"""
import functools
import inspect
import json
import logging
import re

log = logging.getLogger(__name__)
_MARK = "_subagent_names_stock"
_SKIP = set("a an the and or of for to in on at by with from his her its this that so as is are be it one only new "
            "please make do all then into".split())
_EFFORT = {"medium": "med", "minimal": "min", "extra high": "xhigh"}


def tail_of(model, reasoning) -> str:
    model = str(model or "").split("/")[-1].split(":")[0].lower().removeprefix("claude-")
    model = re.sub(r"-(?=\d{1,2}(\D|$))", "", model)          # opus-5-6 -> opus56
    model = re.sub(r"[^a-z0-9]+", "", model)
    reasoning = reasoning if isinstance(reasoning, dict) else {}
    effort = "off" if reasoning.get("enabled") is False else str(reasoning.get("effort") or "").lower()
    return model + _EFFORT.get(effort, effort) if model else ""


def suffix(row) -> str:
    conf = row.get("model_config") or {}
    if isinstance(conf, str):
        conf = json.loads(conf)
    return tail_of(row.get("model"), conf.get("reasoning_config"))


def name(text: str, tail: str) -> str:
    goal = text.rsplit("\n\nTASK:\n", 1)[-1].strip()
    given = re.match(r"([a-z0-9]+(?:-[a-z0-9]+)+)(?=[:\s]|$)", goal)
    if given:
        words = given[1].split("-")
    else:
        words = [w for w in re.findall(r"[a-z0-9]+", goal.split("\n")[0].lower()) if w not in _SKIP][:3]
    room = 9 - len([x for x in tail.split("-") if x])
    return "-".join(words[:room] + ([tail] if tail else [])) if words else ""


def _wrap(stock, persist):
    @functools.wraps(stock)
    def apply_subagent_title(session_db, session_id, goal, *, persistence=None):
        try:
            title = name(goal, suffix(dict(session_db.get_session(session_id) or {})))
            if title:
                return persist(session_db, session_id, title, source="derived", persistence=persistence)
        except Exception as exc:
            log.warning("subagent name failed, stock title used: %s", exc)
        return stock(session_db, session_id, goal, persistence=persistence)
    setattr(apply_subagent_title, _MARK, stock)
    return apply_subagent_title


def _wrap_row(stock):
    @functools.wraps(stock)
    def _register_subagent(record, *args, **kwargs):
        try:
            child, goal = record.get("agent"), str(record.get("goal") or "")
            label = name(goal, tail_of(getattr(child, "model", None), getattr(child, "reasoning_config", None)))
            if label:
                rest = re.sub(r"^[a-z0-9]+(?:-[a-z0-9]+)+:\s*", "", goal)
                record = {**record, "goal": label + ": " + rest, "goal_preview": label + ": " + str(record.get("goal_preview") or rest)}
        except Exception as exc:
            log.warning("subagent row name failed, stock row used: %s", exc)
        return stock(record, *args, **kwargs)
    setattr(_register_subagent, _MARK, stock)
    return _register_subagent


def register(ctx):
    try:
        from agent.subagents import child_run as cr
        stock = getattr(cr._register_subagent, _MARK, cr._register_subagent)
        cr._register_subagent = _wrap_row(stock)
    except Exception as exc:
        log.warning("subagent row names off: %s", exc)
    try:
        from agent import title_generator as tg
        tg.apply_subagent_title = getattr(tg.apply_subagent_title, _MARK, tg.apply_subagent_title)   # plugin reload
        if list(inspect.signature(tg.apply_subagent_title).parameters) != ["session_db", "session_id", "goal", "persistence"]:
            raise RuntimeError("apply_subagent_title changed")
        tg.apply_subagent_title = _wrap(tg.apply_subagent_title, tg._persist_session_title)
        log.info("subagent names on")
    except Exception as exc:
        log.warning("subagent names off: %s", exc)
