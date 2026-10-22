"""Focused checks for the gui leaves: manage gui explorer --database parses and dispatches to the explorer
window's registry entry with the spawn patched so no window opens, manage gui monitor --reprose still reaches
the reprose monitor, manage gui monitor --model parses and dispatches to the model monitor window, the reprose
monitor logs beneath the project runtime folder and the other windows beneath the engine-wide one, the answer
and the startup refusal show the log and a campaign root tool-root-relative and never absolutely, an explorer
call without its flag is refused as no interface flag, a campaign root beside --model is refused as an argument
conflict naming --reprose before anything is resolved or launched, a flag the other verb owns or a campaign root on
the explorer is refused as undeclared before any dispatch, and the leaf contract carries the flags, effect, and
example the document renders."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.paths import PROJECT_RUNTIME_ROOT, RUNTIME_ROOT, TOOL_ROOT
from kaizen_components.reprose_engine import campaign_layout
from kaizen_components.savmi import contract
from kaizen_components.manage import gui_service
from kaizen_components.manage import service as manage_service
from kaizen_components.savmi import parser
from kaizen_components.savmi.catalogue import effect_text, example_text

EXPLORER_MODULE = "kaizen_components.database_explorer.explorer_commands"
MONITOR_MODULE = "kaizen_components.reprose_engine.monitor.monitor_commands"
MODEL_MODULE = "kaizen_components.model_monitor_window"
CHILD_PID = 4242


def dispatch(argv: list[str]) -> tuple[dict, list]:
    """Parse argv and dispatch it with the spawn patched; answer the result and the spawn calls."""
    invocation = parser.parse(argv)
    child = SimpleNamespace(pid=CHILD_PID, poll=lambda: None)
    with patch.object(gui_service, '_spawn', return_value=child) as spawn, \
            patch.object(gui_service, '_STARTUP_GRACE_SECONDS', 0):
        result = manage_service.execute(invocation.leaf, invocation.options)
    return result, spawn.call_args_list


class GuiLeafChecks(unittest.TestCase):
    def test_explorer_database_parses_and_dispatches_to_its_window(self):
        invocation = parser.parse(["manage", "gui", "explorer", "--database"])
        self.assertEqual((invocation.leaf.family, invocation.leaf.area, invocation.leaf.verb),
                         ("manage", "gui", "explorer"))
        self.assertEqual(invocation.options, {"--database": True})
        result, calls = dispatch(["manage", "gui", "explorer", "--database"])
        self.assertEqual(len(calls), 1)
        argv, log_path = calls[0].args
        self.assertEqual(argv, [gui_service._interpreter(), "-m", EXPLORER_MODULE])
        self.assertEqual(log_path.parent, RUNTIME_ROOT / "database_explorer")
        self.assertTrue(log_path.name.startswith("database-explorer-") and log_path.name.endswith(".log"),
                        log_path.name)
        log = f"runtime/database_explorer/{log_path.name}"
        self.assertEqual({key: result[key] for key in ("status", "interface", "campaign_root", "pid", "log", "message")},
                         {"status": "OK", "interface": "database", "campaign_root": None, "pid": CHILD_PID, "log": log,
                          "message": f"database window running detached as pid {CHILD_PID}; output in {log}"})

    def test_monitor_reprose_still_reaches_the_reprose_monitor(self):
        result, calls = dispatch(["manage", "gui", "monitor", "--reprose"])
        argv, log_path = calls[0].args
        self.assertEqual(argv, [gui_service._interpreter(), "-m", MONITOR_MODULE])
        self.assertEqual(log_path.parent, PROJECT_RUNTIME_ROOT / "reprose")
        self.assertTrue(log_path.name.startswith("reprose-monitor-"), log_path.name)
        self.assertEqual((result["interface"], result["pid"]), ("reprose", CHILD_PID))

    def test_monitor_model_parses_and_dispatches_to_the_model_monitor_window(self):
        invocation = parser.parse(["manage", "gui", "monitor", "--model"])
        self.assertEqual(invocation.options, {"--model": True})
        self.assertIsNotNone(find_spec(MODEL_MODULE))
        result, calls = dispatch(["manage", "gui", "monitor", "--model"])
        self.assertEqual(len(calls), 1)
        argv, log_path = calls[0].args
        self.assertEqual(argv, [gui_service._interpreter(), "-m", MODEL_MODULE])
        self.assertEqual(log_path.parent, RUNTIME_ROOT / "model_monitor")
        self.assertTrue(log_path.name.startswith("model-monitor-") and log_path.name.endswith(".log"),
                        log_path.name)
        log = f"runtime/model_monitor/{log_path.name}"
        self.assertEqual({key: result[key] for key in ("status", "interface", "campaign_root", "pid", "log", "message")},
                         {"status": "OK", "interface": "model", "campaign_root": None, "pid": CHILD_PID, "log": log,
                          "message": f"model window running detached as pid {CHILD_PID}; output in {log}"})

    def test_a_campaign_window_answers_and_refuses_with_its_paths_shown(self):
        """Started with a campaign root, the answer and the startup refusal show the campaign root and the log
        tool-root-relative, as the campaign refusals do, and never absolutely."""
        temporary = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"], prefix="gui-leaves-")
        self.addCleanup(temporary.cleanup)
        work = Path(temporary.name).resolve() / "work"
        root = work / "202609291200_alpha_beta_gamma"
        root.mkdir(parents=True)
        shown = root.relative_to(TOOL_ROOT).as_posix()
        invocation = parser.parse(["manage", "gui", "monitor", "--reprose", "--campaign-root", str(root)])
        for status in (None, 3):
            child = SimpleNamespace(pid=CHILD_PID, poll=lambda status=status: status)
            with self.subTest(status=status), patch.object(campaign_layout, "WORK_ROOT", work), \
                    patch.object(campaign_layout, "CAMPAIGNS_ROOT", work.with_name("campaigns")), \
                    patch.object(gui_service, '_spawn', return_value=child) as spawn, \
                    patch.object(gui_service, '_STARTUP_GRACE_SECONDS', 0):
                try:
                    answer = manage_service.execute(invocation.leaf, invocation.options)
                except KaizenDenied as denied:
                    answer = denied.fields
                argv, log_path = spawn.call_args.args
                log = f"{shown}/process/{log_path.name}"
                self.assertEqual((argv[-2:], log_path.parent), (["--campaign-root", str(root)], root / "process"))
                expected = {"status": "OK", "campaign_root": shown, "log": log,
                            "message": f"reprose window running detached as pid {CHILD_PID}; output in {log}"}
                if status is not None:
                    expected = {"exit_status": status, "campaign_root": shown, "log": log,
                                "message": f"the reprose window exited with status {status} during startup; its "
                                           f"output is in {log}"}
                self.assertEqual({key: answer[key] for key in expected}, expected)
                for spelling in (str(TOOL_ROOT), TOOL_ROOT.as_posix(), json.dumps(str(TOOL_ROOT))[1:-1]):
                    self.assertNotIn(spelling, json.dumps(answer))

    def test_explorer_without_its_flag_is_refused_before_any_spawn(self):
        invocation = parser.parse(["manage", "gui", "explorer"])
        with patch.object(gui_service, '_spawn') as spawn, self.assertRaises(KaizenDenied) as denied:
            manage_service.execute(invocation.leaf, invocation.options)
        self.assertEqual(denied.exception.code, "DENIED_INTERFACE_SELECTION")
        self.assertEqual(denied.exception.fields["required_action"], "pass exactly one of --database")
        self.assertEqual(spawn.call_count, 0)

    def test_a_campaign_root_beside_the_model_window_is_refused_before_any_launch(self):
        """The model window's parser declares no campaign root, so the leaf refuses one given beside --model before it
        resolves the value or launches anything, and names --reprose, the window that reads it."""
        invocation = parser.parse(["manage", "gui", "monitor", "--model", "--campaign-root", "work/any"])
        with patch.object(gui_service, "_spawn") as spawn, \
                patch("kaizen_components.paths.resolve_declared_path", side_effect=AssertionError("resolved")), \
                self.assertRaises(KaizenDenied) as denied:
            manage_service.execute(invocation.leaf, invocation.options)
        self.assertEqual((denied.exception.code, denied.exception.exit_code, spawn.call_count),
                         ("DENIED_ARGUMENT_CONFLICT", 2, 0))
        self.assertEqual(denied.exception.fields,
                         {"flags": ["--model", "--campaign-root"],
                          "required_action": "pass --campaign-root only with --reprose, the window that reads a "
                                             "campaign root, or drop it to open the model window"})

    def test_a_flag_the_leaf_does_not_declare_is_refused(self):
        cases = (
            (["manage", "gui", "explorer", "--reprose"], "--reprose"),
            (["manage", "gui", "monitor", "--database"], "--database"),
            (["manage", "gui", "explorer", "--database", "--campaign-root", "x"], "--campaign-root"),
        )
        for argv, flag in cases:
            with self.subTest(argv=argv):
                with self.assertRaises(KaizenDenied) as denied:
                    parser.parse(argv)
                self.assertEqual((denied.exception.code, denied.exception.fields["flag"]),
                                 ("DENIED_UNDECLARED_FLAG", flag))

    def test_the_leaf_contract_and_its_words(self):
        explorer = contract.LEAVES[("manage", "gui", "explorer")]
        monitor = contract.LEAVES[("manage", "gui", "monitor")]
        self.assertIn("--database", contract.BOOLEAN_FLAGS)
        self.assertEqual(contract.VERBS[("manage", "gui")], ("monitor", "explorer"))
        self.assertEqual((explorer.flags, monitor.flags),
                         (("--output_json", "--database"), ("--output_json", "--reprose", "--model", "--campaign-root")))
        self.assertEqual(explorer.effect, "effect.gui.explorer")
        self.assertEqual(example_text(explorer), "kaizen.py manage gui explorer --database")
        self.assertEqual(example_text(monitor), "kaizen.py manage gui monitor --reprose --campaign-root <path>")
        self.assertEqual(effect_text(explorer),
                         "open the database explorer window on the control database; no record is written")


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core",
    "subjects": [
        "kaizen_components.manage.gui_service",
        "kaizen_components.manage.service",
        "kaizen_components.savmi.parser",
        "kaizen_components.savmi.contract",
        "kaizen_components.savmi.catalogue",
    ],
    "effect": "filesystem",
}

if __name__ == "__main__":
    unittest.main()
