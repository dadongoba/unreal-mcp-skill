import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ue59_blueprint as bp
from ue_mcp.transport import ToolError, TransportError


class NativeBlueprintTests(unittest.TestCase):
    def setUp(self):
        self.target = {"assetPath": "/Game/BP/A.A", "scope": "EventGraph"}
        self.before = {"revision": "r1", "dsl": "one aaa"}
        self.after = {"revision": "r2", "dsl": "two aaa"}
        self.snapshot = {**self.target, **self.before}
        self.result = {"revision": "r2", "bDslOmitted": True, "dsl": ""}
        self.report = {}

    def edit(self, invoke, old="one", new="two"):
        bp.edit_scope(invoke, self.target, self.snapshot, old, new, self.report)

    def test_read_unpacks_structured_or_json_result_and_accepts_empty_graph(self):
        data = {"returnValue": {"dsl": "", "revision": "r0"}}
        for result in ({"structuredContent": data}, {"content": [{"type": "text", "text": json.dumps(data)}]}):
            invoke = Mock(return_value=bp.unpack(result))
            self.assertEqual(bp.read_scope(invoke, self.target)["dsl"], "")
        with self.assertRaises(ValueError):
            bp.unpack({"content": [{"type": "text", "text": "unknown"}]})

    def test_omitted_dsl_is_verified_against_predicted_replacement(self):
        invoke = Mock(side_effect=[self.before, self.result, [], self.after])
        self.edit(invoke)
        self.assertEqual(self.report["edit"], "verified")
        self.assertEqual(self.report["compile"], "clean")
        self.assertEqual([c.args[1] for c in invoke.call_args_list], ["Read", "Edit", "CompileBlueprint", "Read"])
        self.assertEqual(invoke.call_args_list[1].args[2], {**self.target, "revision": "r1",
                         "edits": [{"oldString": "one", "newString": "two"}]})
        self.assertEqual(invoke.call_args_list[2].args[2], {"blueprint": {"refPath": "/Game/BP/A.A"}})

    def test_no_write_on_stale_snapshot_wrong_scope_or_ambiguous_match(self):
        for current, old in ((self.after, "one"), (self.before, "missing"), (self.before, "aa"),
                             (dict(self.before, dsl="human change"), "one")):
            invoke = Mock(return_value=current)
            with self.assertRaises(ValueError):
                self.edit(invoke, old)
            invoke.assert_called_once_with(bp.DSL, "Read", self.target)
        self.snapshot["scope"] = "Other"
        invoke = Mock()
        with self.assertRaises(ValueError):
            self.edit(invoke)
        invoke.assert_not_called()

    def test_conflict_or_disconnect_does_not_replay_or_fall_back_to_write(self):
        for error in (ToolError("[revision-mismatch]"), TransportError("disconnect")):
            invoke = Mock(side_effect=[self.before, error])
            with self.assertRaises(type(error)):
                self.edit(invoke)
            self.assertEqual([c.args[1] for c in invoke.call_args_list], ["Read", "Edit"])

    def test_compiler_errors_and_post_edit_changes_cannot_pass(self):
        for diagnostics, final in ((["Error: invalid"], self.after), (None, self.after),
                                   ([], self.before), ([], dict(self.after, dsl="human change"))):
            invoke = Mock(side_effect=[self.before, self.result, diagnostics, final])
            with self.assertRaises(ValueError):
                self.edit(invoke)
            self.assertEqual(self.report["edit"], "acknowledged")

    def test_canonical_text_and_compile_warnings(self):
        invoke = Mock(side_effect=[self.before, self.after, ["Warning: unused"], self.after])
        self.edit(invoke)
        self.assertEqual(self.report["compile"], "warnings")
        self.assertEqual(self.report["diagnostics"], ["Warning: unused"])

    def test_unexpected_reformatting_requires_review_even_if_readback_matches(self):
        canonical = dict(self.after, dsl="two  aaa")
        invoke = Mock(side_effect=[self.before, canonical, [], canonical])
        with self.assertRaisesRegex(ValueError, "normalized"):
            self.edit(invoke)
        self.assertEqual(self.report["edit"], "acknowledged")

    def test_incomplete_edit_response_stops_before_compile(self):
        for change in (None, {}, {"revision": "r2"}, {"revision": 1, "dsl": "text"}):
            invoke = Mock(side_effect=[self.before, change])
            with self.assertRaises(ValueError):
                self.edit(invoke)
            self.assertEqual(invoke.call_count, 2)

    def test_cli_rejects_snapshot_from_another_task_before_calling_ue(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "saved.json"
            path.write_text(json.dumps(dict(self.snapshot, instance="test", task="other")), encoding="utf8")
            argv = ["bp", "--instance", "test", "--task-id", "current", "--state-dir", folder,
                    "--asset", self.target["assetPath"], "--scope", "EventGraph", "edit",
                    "--snapshot", str(path), "--old", "one", "--new", "two"]
            with (patch.object(sys, "argv", argv), patch.object(bp, "call") as call,
                  contextlib.redirect_stderr(io.StringIO())):
                self.assertEqual(bp.main(), 2)
                call.assert_not_called()


if __name__ == "__main__":
    unittest.main()
