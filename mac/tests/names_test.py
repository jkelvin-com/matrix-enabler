"""Offline test for subagent-names. Needs Hermes, like handoff_test.py."""
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

if not os.environ.get("HERMES_SRC"):
    print("skipped, HERMES_SRC is not set")
    sys.exit(0)
sys.path.insert(0, os.environ["HERMES_SRC"])
HOME = Path(tempfile.mkdtemp())
os.environ["HERMES_HOME"] = str(HOME)
PLUGIN = Path(__file__).resolve().parents[1] / "modules" / "subagent-names" / "subagent-names" / "__init__.py"
spec = importlib.util.spec_from_file_location("subagent_names", PLUGIN)
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)
from agent import title_generator  # noqa: E402
from hermes_state import SessionDB  # noqa: E402


class Names(unittest.TestCase):
    def test_names(self):
        plugin.register(None)
        db = SessionDB(HOME / "state.db")
        for n, (goal, model, effort, want) in enumerate((
                ("CONTEXT:\nx\n\nTASK:\nfix-login-page: Find out why", "claude-opus-5-6", "medium", "fix-login-page-opus56med"),
                ("CONTEXT:\nx\n\nTASK:\nFind the root cause, in the plugin", "claude-opus-5-6", "high", "find-root-cause-opus56high"),
                ("a-b-c-d-e-f-g-h-i-j-k: long", "someone/some-model-70b:free", "low", "a-b-c-d-e-f-g-h-somemodel70blow"))):
            db.create_session(str(n), "subagent", model=model,
                              model_config={"reasoning_config": {"enabled": True, "effort": effort}})
            title_generator.apply_subagent_title(db, str(n), goal)
            self.assertEqual(db.get_session(str(n))["title"], want)

    def test_row_in_the_dock(self):
        seen = []
        child = type("Child", (), {"model": "claude-opus-5-6", "reasoning_config": {"effort": "high"}})
        plugin._wrap_row(seen.append)({"agent": child, "goal": "fix-login-page: Find out why", "goal_preview": "x"})
        self.assertEqual(seen[0]["goal"], "fix-login-page-opus56high: Find out why")
        plugin._wrap_row(seen.append)({"agent": None, "goal": None})      # a surprise: the stock row
        self.assertEqual(seen[1]["goal"], None)


if __name__ == "__main__":
    unittest.main()
