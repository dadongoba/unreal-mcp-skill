import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ue_mcp.asset_refresh import fingerprint, refresh
from ue_mcp.asset_review import check_batch
from ue_mcp.transport import ToolError, TransportError


class RefreshTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "Probe.uproject"
        self.project.write_text("{}")
        self.src = self.project.parent / "Content" / "Folder" / "T.png"
        self.src.parent.mkdir(parents=True)
        self.src.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x10\x00\x00\x00\x20")
        self.target = self.src.with_suffix(".uasset")
        self.package = "/Game/Folder/T"
        self.target.write_bytes(b"old")
        self.exists, self.dirty, self.playing = True, False, False
        self.source_name = "T.png"
        self.imported = "1" * 32
        self.kind = "Texture2D"
        self.writes = []
        self.verify = Mock()
        self.error = None
        self.dimensions = "16x32"

    def invoke(self, group, name, args):
        if name == "Exists":
            self.assertEqual(args, {"path": self.package})
            return self.exists
        if name == "GetAssetClass":
            return self.kind
        if name == "GetAssetTags":
            files = [{"RelativeFilename": self.source_name, "FileMD5": self.imported}]
            return {"AssetImportData": json.dumps(files), "Dimensions": self.dimensions}
        if name == "GetReferencers":
            return [f"/Game/Mesh/M{i}.M{i}" for i in range(8)]
        if name == "IsDirty":
            return self.dirty
        if name == "IsPIERunning":
            return self.playing
        if name == "ImportFile":
            self.writes.append(args)
            if self.error:
                raise self.error
            self.exists = self.dirty = True
            self.imported = fingerprint(self.src)[0]
            return [{"refPath": self.package + ".T"}]
        self.fail("Unexpected call " + name)

    def check(self, token=None, wait=0, binding="same"):
        return refresh(self.invoke, self.verify, self.project, binding,
                       self.package, str(self.src), token, wait)

    def test_review_coalesces_latest_mapping_by_id_without_import_plans(self):
        event = {"source": "Content/Folder/T.png", "package": self.package, "id": 3}
        invoke = Mock(side_effect=self.invoke)
        result = check_batch(invoke, self.project, [event, dict(event, id=8, source=str(self.src))])
        self.assertEqual(result["counts"], {"changed": 1})
        self.assertEqual(result["items"][0]["event_id"], 8)
        self.assertNotIn("plan", result["items"][0])
        refs = result["items"][0]["direct_referencers"]
        self.assertEqual((refs["total"], len(refs["packages"]), refs["truncated"]), (8, 5, True))
        self.assertEqual([call.args[1] for call in invoke.call_args_list],
                         ["IsPIERunning", "Exists", "IsDirty", "GetAssetClass", "GetAssetTags", "GetReferencers"])

    def test_reference_query_failure_does_not_imply_zero_impact(self):
        def invoke(group, name, args):
            if name == "GetReferencers":
                raise ToolError("unavailable")
            return self.invoke(group, name, args)
        item = {"source": str(self.src), "package": self.package}
        row = check_batch(invoke, self.project, [item])["items"][0]
        self.assertEqual(row["status"], "changed")
        self.assertEqual(row["direct_referencers"]["status"], "unavailable")
        self.assertNotIn("total", row["direct_referencers"])

    def test_review_blocks_ambiguous_mapping_and_reports_missing_source(self):
        event = {"source": "Content/Folder/T.png", "package": self.package}
        conflict = {"source": "Archive/T.png", "package": self.package.lower()}
        gone = {"source": "Art/Gone.png", "package": "/Game/Gone"}
        invoke = Mock()
        result = check_batch(invoke, self.project, [event, conflict, gone], truncated=True)
        self.assertEqual(result["counts"], {"mapping_conflict": 2, "source_missing": 1})
        self.assertEqual(result["status"], "partial")
        invoke.assert_not_called()

    def test_review_continues_after_one_tool_error_and_preserves_dirty_state(self):
        def inspect(group, name, args):
            if args.get("path") == "/Game/Bad":
                raise ToolError("Cannot read")
            return self.invoke(group, name, args)

        item = {"source": str(self.src), "package": self.package}
        self.dirty = True
        result = check_batch(inspect, self.project, [dict(item, package="/Game/Bad"), item])
        self.assertEqual(result["counts"], {"read_error": 1, "unsaved": 1})
        self.assertEqual(result["deferred"], 1)
        self.assertFalse(self.writes)

    def test_review_play_blocks_subsequent_editor_queries(self):
        item = {"source": str(self.src), "package": self.package}
        invoke = Mock(return_value=True)
        result = check_batch(invoke, self.project, [item, dict(item, package="/Game/Other")])
        self.assertEqual(result["counts"], {"play_active": 2})
        invoke.assert_called_once_with("EditorToolset.EditorAppToolset", "IsPIERunning", {})

    def test_review_budget_only_applies_to_automatic_checks(self):
        item = {"source": str(self.src), "package": self.package}
        with patch("ue_mcp.asset_review.time.monotonic", side_effect=[0, 16]):
            result = check_batch(self.invoke, self.project, [item], automatic=True)
        self.assertEqual(result["counts"], {"budget_exceeded": 1})
        self.assertEqual(check_batch(self.invoke, self.project, [item])["counts"], {"changed": 1})

    def test_review_never_dispatches_writes_even_if_a_helper_requests_one(self):
        def bad_call(read, *args):
            return read("EditorToolset.TextureToolset", "ImportFile", {})
        with patch("ue_mcp.asset_review.inspect", side_effect=bad_call):
            item = {"source": str(self.src), "package": self.package}
            result = check_batch(self.invoke, self.project, [item])
        self.assertEqual(result["counts"], {"read_error": 1})
        self.assertFalse(self.writes)

    def test_stage_once_check_dirty_and_skip_current(self):
        plan = self.check()
        self.assertEqual(plan["operation"], "replace_texture")
        self.assertFalse(self.writes)
        self.assertEqual(self.check(plan["plan"])["status"], "staged")
        self.assertTrue(self.writes[0]["bReplaceExisting"])
        self.assertFalse(self.writes[0]["bSave"])
        self.assertEqual(self.check()["status"], "unsaved")
        self.dirty = False
        self.assertEqual(self.check(plan["plan"])["status"], "current")
        self.assertEqual(len(self.writes), 1)

    def test_create_never_overwrites_and_waits_for_registry(self):
        self.exists = False
        self.assertEqual(self.check()["status"], "registry_pending")
        self.target.unlink()
        plan = self.check()
        self.assertEqual(plan["operation"], "create_texture")
        self.assertEqual(self.check(plan["plan"])["status"], "staged")
        self.assertFalse(self.writes[0]["bReplaceExisting"])

    def test_rejects_new_task_package_save_and_source_changes(self):
        token = self.check()["plan"]
        with self.assertRaises(ValueError):
            self.check(token, binding="different")
        self.target.write_bytes(b"another save")
        with self.assertRaises(ValueError):
            self.check(token)
        token = self.check()["plan"]
        self.src.write_bytes(self.src.read_bytes() + b"another version")
        with self.assertRaises(ValueError):
            self.check(token)
        self.assertFalse(self.writes)

    def test_human_changes_or_automatic_import_before_send(self):
        token = self.check()["plan"]
        self.verify.side_effect = lambda: setattr(self, "dirty", True)
        with self.assertRaises(ValueError):
            self.check(token)
        self.dirty = False
        self.verify.side_effect = lambda: setattr(self, "imported", fingerprint(self.src)[0])
        self.assertEqual(self.check(token)["status"], "current")
        self.assertFalse(self.writes)

    def test_wait_catches_automatic_import(self):
        token = self.check()["plan"]
        with patch("ue_mcp.asset_refresh.time.sleep", side_effect=lambda _: setattr(
                self, "imported", fingerprint(self.src)[0])):
            self.assertEqual(self.check(token, wait=2)["status"], "current")
        self.assertFalse(self.writes)

    def test_no_plan_for_unsafe_targets(self):
        for field, value, status in (("dirty", True, "unsaved"), ("playing", True, "play_active"),
                                     ("kind", "Material", "changed"), ("imported", "", "unknown_revision"),
                                     ("source_name", "other.png", "source_mismatch")):
            with patch.object(self, field, value):
                report = self.check()
                self.assertEqual(report["status"], status)
                self.assertNotIn("plan", report)
        self.assertFalse(self.writes)

    def test_disconnect_after_dispatch_is_never_replayed(self):
        self.error = TransportError("Disconnected")
        result = self.check(self.check()["plan"])
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(len(self.writes), 1)

    def test_readback_must_confirm_dimensions(self):
        self.dimensions = "4x4"
        result = self.check(self.check()["plan"])
        self.assertEqual(result["status"], "unverified")
        self.assertEqual(len(self.writes), 1)

    def test_pie_check_precedes_editor_only_queries(self):
        with patch.object(self, "invoke", return_value=True) as invoke:
            self.assertEqual(self.check()["status"], "play_active")
            invoke.assert_called_once_with("EditorToolset.EditorAppToolset", "IsPIERunning", {})

    def test_inconsistent_size_requires_inspection_without_reimport(self):
        self.imported = fingerprint(self.src)[0]
        self.dimensions = "1x1"
        result = self.check()
        self.assertEqual(result["status"], "dimension_mismatch")
        self.assertNotIn("plan", result)

    def test_invalid_paths_are_rejected_before_dispatch(self):
        for package in ("/Engine/Foo", "/Game/../Foo", "/Game/T.T"):
            with patch.object(self, "package", package), self.assertRaises(ValueError):
                self.check()
        with patch.object(self, "src", Path(__file__).resolve()), self.assertRaises(ValueError):
            self.check()
        self.assertFalse(self.writes)
