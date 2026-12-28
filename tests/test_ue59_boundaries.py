import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ue59_boundaries as audit
from ue_mcp import knowledge


def definition(name, access="read", kind="boolean"):
    return dict(name=name, annotations={"accessMode": access, "readOnlyHint": access == "read"},
                inputSchema={"type": "object"}, outputSchema={"type": "object",
                "properties": {"returnValue": {"type": kind}}, "required": ["returnValue"]})


class BoundaryTests(unittest.TestCase):
    def test_lookup_by_scoped_name_preserves_warning_and_offset(self):
        tool = "MVVMToolset.MVVMToolset.ListWidgetViewModels"
        matches = knowledge.search(tool)["matches"]
        row = next(hit for hit in matches if hit["path"] == knowledge.UE59_AUDIT)
        self.assertTrue(row["excerpt"].startswith(tool + ",read,"))
        self.assertIn("may_dirty_widget_blueprint", row["excerpt"])
        self.assertTrue(knowledge.read(row["path"], offset=row["offset"])["text"].startswith(row["excerpt"]))
        reports = knowledge.search("能力边界")["matches"]
        self.assertTrue(any(hit["path"].endswith("ue59-boundaries.md") for hit in reports))

    def test_preserved_capture_matches_both_inventories(self):
        folder = ROOT / "references" / "validation"
        with (folder / "ue59-audit-cl61469031.csv").open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        current = json.loads((folder / "ue59-cl61469031.json").read_text(encoding="utf-8"))
        old = json.loads((folder.parent / "ue59_baseline.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(audit.differences(rows, current),
                         {"common": 2357, "only_current": [], "only_baseline": []})
        delta = audit.differences(rows, old)
        self.assertEqual((delta["common"], len(delta["only_baseline"]), len(delta["only_current"])),
                         (1843, 29, 514))
        self.assertEqual(len(rows), 2357)
        self.assertEqual(audit.summary(rows)["access"], {"read": 970, "write": 1297, "execute": 90})
        self.assertEqual({r["tool"] for r in rows if r["caution"]}, audit.DIRTY_READS)
        self.assertEqual({r["tool"] for r in rows if r["observation"] != "not_run"}, audit.READS)
        self.assertTrue(audit.READS.isdisjoint(audit.DIRTY_READS))
        for row in rows:
            self.assertRegex(row["signature_sha256"], "^[a-f0-9]{64}$")
            if row["level"] == "L2":
                self.assertEqual(row["access"], "read")
                self.assertIn(row["tool"], audit.READS)

    def test_unreviewed_or_changed_contracts_never_run(self):
        client = Mock()
        for name, mode in [(audit.PLAY, "write"), (audit.PLAY, "execute"),
                           ("Other.Scope.IsPIERunning", "read"), *[(n, "read") for n in audit.DIRTY_READS]]:
            tool = definition(name, mode)
            audit.probe(client, audit.compare(name, tool, tool))
        tool = definition(audit.PLAY)
        for other in (None, definition(audit.PLAY, kind="array"), definition(audit.PLAY, "write")):
            row = audit.compare(audit.PLAY, tool, other)
            self.assertEqual(row["level"], "L0")
            audit.probe(client, row)
        tool["inputSchema"].update(properties={"argument": {"type": "string"}}, required=["argument"])
        audit.probe(client, audit.compare(audit.PLAY, tool, tool))
        client.call.assert_not_called()

    def test_false_empty_null_and_malformed_results_are_distinct(self):
        client = Mock()
        for kind, value, level, evidence in [("boolean", False, "L2", "boolean"),
                                            ("array", [], "L2", "array:0"),
                                            ("object", None, "L1", "null"),
                                            ("integer", False, "L1", "shape_mismatch"),
                                            ("string", "sensitive", "L2", "string:9")]:
            tool = definition(audit.PLAY, kind=kind)
            row = audit.compare(audit.PLAY, tool, tool)
            client.call.return_value = {"structuredContent": {"returnValue": value}}
            audit.probe(client, row)
            self.assertEqual((row["level"], row["observation"]), (level, evidence))
            self.assertNotIn("sensitive", str(row))

    def test_pie_blocks_read_batch(self):
        tool = definition(audit.PLAY)
        client = Mock()
        client.call.return_value = {"structuredContent": {"returnValue": True}}
        with (patch.object(audit, "list_toolsets", return_value=(["EditorToolset.EditorAppToolset"], [])),
              patch.object(audit, "description_method", return_value="describe_toolsets"),
              patch.object(audit, "describe_tools", return_value={audit.PLAY: tool}),
              patch.object(audit, "describe_batch", return_value={audit.PLAY: tool})):
            with self.assertRaisesRegex(ValueError, "PIE active"):
                audit.collect(client, True, Mock())
        client.call.assert_called_once_with("IsPIERunning", {}, "EditorToolset.EditorAppToolset")

    def test_malformed_fields_and_missing_tools_cannot_pass(self):
        with self.assertRaises(ValueError):
            audit.fields({"type": "object", "required": ["missing"]})
        client = Mock()
        client.request.return_value = {"structuredContent": {"tools": {"foreign": {}}}}
        with self.assertRaises(ValueError):
            audit.describe_batch(client, [audit.PLAY])
        client.request.return_value = {"structuredContent": {"tools": {audit.PLAY: {}},
                                                              "errors": {audit.PLAY: "unavailable"}}}
        self.assertEqual(audit.describe_batch(client, [audit.PLAY]), {})

    def test_new_file_only(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "report.csv"
            audit.write_report(out, [])
            with self.assertRaises(FileExistsError):
                audit.write_report(out, [])
