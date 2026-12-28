from contextlib import ExitStack
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ue_mcp import changes
from ue_mcp.instances import InstanceError, Store
from ue_mcp.transport import ToolError
from test_universal import initialized


STATE = {"level": "/Game/PrivateLevel", "playing": False, "assets": [], "actors": ["/Game/PrivateActor"]}


def detail(undone=False):
    return {"bIsUndone": undone, "label": "Rename private actor",
            "modifiedObjects": [{"changedProperties": ["ActorLabel"]}], "totalModifiedObjects": 1}


class HistoryTests(unittest.TestCase):
    def test_active_pie_skips_level_and_history_queries(self):
        calls = []
        def invoke(group, name, args):
            calls.append(name)
            return True
        self.assertEqual(changes.capture(invoke, True), ({}, {"playing": True}, False))
        self.assertEqual(calls, ["IsPIERunning"])

    def test_mark_keeps_only_ids_flags_and_state_digests(self):
        mark = changes.checkpoint({"a": detail()}, STATE)
        self.assertNotIn("private", json.dumps(mark).lower())
        report = changes.compare(mark, {"a": detail()}, STATE, False)
        self.assertEqual(report["transactionsNewestFirst"], [])
        self.assertEqual(report["stateChanges"], {})
        self.assertFalse(report["historyGap"])

    def test_new_transactions_undo_redo_and_truncation(self):
        for undone, expected in ((True, "undone"), (False, "redone")):
            mark = changes.checkpoint({"a": detail(not undone)}, STATE)
            observed = {"b": dict(detail(), totalModifiedObjects=20), "a": detail(undone)}
            result = changes.compare(mark, observed, dict(STATE, actors=["a"] * 32), False)
            events = result["transactionsNewestFirst"]
            self.assertEqual([e["change"] for e in events], ["newly_observed", expected])
            self.assertTrue(events[0]["objectsTruncated"])
            self.assertEqual(events[0]["modifiedObjects"][0]["changedProperties"], ["ActorLabel"])
            self.assertTrue(result["stateChanges"]["actors"]["truncated"])
            self.assertEqual(result["attribution"], "unknown")

    def test_missing_anchor_and_empty_history_are_distinguished(self):
        for old, current, older, gap in (([], [], False, False), (["a"], [], False, True),
                ([], ["a"], True, True), (["a"], ["b"], True, True),
                (["b", "a"], ["c", "a"], False, True), (["b", "a"], ["c", "b"], True, False)):
            mark = changes.checkpoint({tx: detail() for tx in old}, STATE)
            report = changes.compare(mark, {tx: detail() for tx in current}, STATE, older)
            self.assertIs(report["historyGap"], gap)

    def test_capture_rejects_history_motion_or_undo_during_read(self):
        for move_ids in (True, False):
            def invoke(group, name, args):
                if name == "GetRecentTransactions":
                    return [{"transactionId": next(ids)}]
                if name == "GetTransactionDetails":
                    return detail(next(flags))
                return {"GetCurrentLevel": "world", "GetSelectedAssets": [],
                        "GetSelectedActors": [], "IsPIERunning": False}[name]
            ids = iter(["a", "b" if move_ids else "a"])
            flags = iter([False, True])
            with self.assertRaisesRegex(ValueError, "during capture"):
                changes.capture(invoke, False)


class ManagedHandoffTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(tmp.name)
        self.addCleanup(self.store.close)
        project = Path(tmp.name) / "Test.uproject"
        project.write_text('{"EngineAssociation":"5.9"}')
        self.profile = self.store.register("p", project)
        self.session = initialized(tmp.name)
        self.addCleanup(self.session.close)
        self.identity = {"pid": 12, "started": "first"}
        stack = ExitStack()
        self.addCleanup(stack.close)
        for module in ("changes", "instances", "bridge"):
            stack.enter_context(patch("ue_mcp." + module + ".process_identity", return_value=self.identity))
        stack.enter_context(patch.object(changes, "Client"))
        stack.enter_context(patch.object(changes, "discover", return_value={
            "backend": "epic-toolsets", "tools": [{"name": "describe_tools"}]}))
        self.capture = stack.enter_context(patch.object(changes, "capture", return_value=({"a": detail()}, STATE, False)))

    def begin(self):
        return self.session.invoke("ue_begin_task", {"instance": "p", "track_changes": True})

    def finish(self, task):
        return self.session.invoke("ue_finish_task", {"task_id": task["task_id"]})

    def test_automatic_handoff_across_tasks_and_editor_restart(self):
        first = self.begin()
        self.assertEqual(first["changes"]["status"], "needs_mark")
        self.assertEqual(self.finish(first)["changes"]["status"], "marked")
        self.capture.return_value = ({"b": detail(), "a": detail()}, STATE, False)
        second = self.begin()
        self.assertEqual(second["changes"]["transactionsNewestFirst"][0]["transactionId"], "b")
        self.finish(second)
        self.identity["started"] = "new"
        restarted = self.begin()
        self.assertEqual(restarted["changes"]["reason"], "editor_changed")
        self.finish(restarted)

    def test_failed_read_preserves_last_mark_and_releases_task(self):
        self.finish(self.begin())
        self.capture.side_effect = ToolError("UE unavailable")
        failed = self.begin()
        self.assertEqual(failed["changes"]["status"], "unavailable")
        self.assertNotIn("changes", self.finish(failed))
        self.capture.side_effect = None
        next_task = self.begin()
        self.assertEqual(next_task["changes"]["status"], "compared")
        self.capture.side_effect = ToolError("closed")
        self.assertEqual(self.finish(next_task)["changes"]["status"], "unavailable")
        self.assertFalse(self.store.db.execute("SELECT * FROM leases").fetchall())

    def test_play_keeps_the_previous_mark_until_the_next_editor_task(self):
        self.finish(self.begin())
        self.capture.return_value = ({}, {"playing": True}, False)
        task = self.begin()
        self.assertEqual(task["changes"]["status"], "play_active")
        self.assertNotIn("changes", self.finish(task))
        self.capture.return_value = ({"b": detail(), "a": detail()}, STATE, False)
        next_task = self.begin()
        self.assertEqual(next_task["changes"]["status"], "compared")
        self.finish(next_task)

    def test_active_task_required_and_failed_generation_check_does_not_mark(self):
        with self.assertRaises(InstanceError):
            changes.editor_changes(self.store, "p", "expired", "report")
        task = self.begin()
        with patch.object(changes, "process_identity", side_effect=[self.identity, {"pid": 123}]):
            self.assertEqual(self.finish(task)["changes"]["status"], "unavailable")
        self.assertFalse(self.store.db.execute("SELECT * FROM editor_marks").fetchall())
