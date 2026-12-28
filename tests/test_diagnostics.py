import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import refresh_schemas
import snapshot_toolsets
import ue_batch
import verify_bp
from ue_mcp import knowledge
from ue_mcp.instances import InstanceError, Store
from ue_mcp.packages import Manager
from ue_mcp.updates import local


class SchemaChecks(unittest.TestCase):
    def test_native_reference_matches_verified_inventory(self):
        refs = Path(refresh_schemas.skill_dir()) / "references"
        inventory = json.loads((refs / "validation/ue59-cl61469031.json").read_text(encoding="utf-8"))
        tools = {tool for names in inventory["toolsets"].values() for tool in names}
        self.assertTrue(inventory["identity_verified"])
        self.assertEqual(inventory["tool_count"], len(tools))
        self.assertEqual(inventory["toolset_count"], len(inventory["toolsets"]))
        self.assertEqual(inventory["unique_tool_name_count"], len({n.rsplit(".", 1)[1] for n in tools}))
        documented = refresh_schemas.parse_tool_schemas(refs / "ue59-schemas.md")
        self.assertGreaterEqual(len(documented), 81)
        self.assertFalse(set(documented) - tools)

    def test_nested_options_are_one_top_level_parameter(self):
        cell = "options:{bSimulate:bool, playMode:str, nested:{x:int, y:int}}, timeout"
        self.assertEqual(refresh_schemas.parse_param_cell(cell), ["options", "timeout"])

    def test_strict_cli_fails_on_drift_and_missing_coverage(self):
        documented = {"A": ["parameter"]}
        for capabilities in ({"A": ["different"]}, {}):
            with (patch.object(refresh_schemas, "parse_tool_schemas", return_value=documented),
                  patch.object(refresh_schemas, "parse_capability_docs", return_value=capabilities),
                  contextlib.redirect_stdout(io.StringIO())):
                for flags, expected in (([], 0), (["--strict"], 1)):
                    with patch.object(sys, "argv", ["refresh_schemas.py", *flags]):
                        self.assertEqual(refresh_schemas.main(), expected)

    def test_snapshot_keeps_scoped_names_and_accepts_fenced_or_formatted_json(self):
        def call(tool, args=None):
            if tool == "list_toolsets":
                return {"content": [{"type": "text", "text": "- Alpha.Group: first\n- Beta.Group: second"}]}
            scope = args["toolset_name"]
            name = "Rebuild" if scope == "Alpha.Group" else scope + ".Rebuild"
            text = json.dumps({"tools": [{"name": name, "inputSchema": {"properties": {}}}]}, indent=2)
            if scope == "Alpha.Group":
                text = "Toolset schema\n" + chr(96) * 3 + "json\n" + text + "\n" + chr(96) * 3
            return {"content": [{"type": "text", "text": text}]}

        with patch.object(snapshot_toolsets, "Client") as client:
            client.return_value.__enter__.return_value.call.side_effect = call
            client.return_value.__enter__.return_value.request.return_value = {"tools": []}
            result = snapshot_toolsets.snapshot("unused")
        self.assertEqual(result["tool_count"], 2)
        self.assertEqual(result["unique_tool_name_count"], 1)
        self.assertEqual(result["toolsets"]["Beta.Group"], ["Beta.Group.Rebuild"])
        old = {"toolsets": {scope: ["Rebuild"] for scope in result["toolsets"]}}
        self.assertEqual(snapshot_toolsets.diff(old, result), "no differences")

    def test_plural_toolset_descriptions_require_scoped_schemas(self):
        client = Mock()
        scope = "EditorToolset.EditorAppToolset"
        client.request.return_value = {"tools": [{"name": "describe_toolsets", "inputSchema": {
            "properties": {"toolset_names": {}, "include_schemas": {}}}}]}
        method = snapshot_toolsets.description_method(client)
        definition = {"name": "StartPIE", "inputSchema": {"properties": {}}}
        payload = {"toolsets": {scope: {"tools": [definition]}}, "errors": {}}
        client.request.return_value = {"content": [{"type": "text", "text": json.dumps(payload)}]}
        self.assertEqual(snapshot_toolsets.describe_tools(client, scope, method), {scope + ".StartPIE": {}})
        client.request.assert_called_with("tools/call", {"name": "describe_toolsets",
            "arguments": {"toolset_names": [scope], "include_schemas": True}})
        client.request.return_value = {"structuredContent": {"toolsets": {}, "errors": {scope: "missing"}}}
        with self.assertRaisesRegex(ValueError, "missing"):
            snapshot_toolsets.describe_tools(client, scope, method)
        client.request.return_value = {"structuredContent": {"tools": [definition]}}
        with self.assertRaisesRegex(ValueError, "No structured tools"):
            snapshot_toolsets.describe_tools(client, scope, method)

    def test_native_check_without_blueprint_plugin_detects_missing_scoped_tool(self):
        scope = "EditorToolset.EditorAppToolset"
        tools = {scope + "." + name: {} for name in
                 ("GetSelectedActors", "GetSelectedAssets", "IsPIERunning", "StopPIE")}
        tools[scope + ".ExitEditor"] = {"bDiscardUnsavedChanges": {}}
        tools[scope + ".SelectActors"] = {"actors": {}, "bSelectSelectionParents": {}}
        tools[scope + ".StartPIE"] = {"options": {}}
        with (patch.object(snapshot_toolsets, "Client"),
              patch.object(snapshot_toolsets, "description_method", return_value="describe_toolsets"),
              patch.object(snapshot_toolsets, "list_toolsets", return_value=([scope], [])),
              patch.object(snapshot_toolsets, "describe_tools", return_value=tools),
              contextlib.redirect_stdout(io.StringIO()) as output):
            self.assertFalse(refresh_schemas.live_check({}, "unused"))
            self.assertIn("7 compared, 0 DRIFT, 0 WARN", output.getvalue())
            del tools[scope + ".StartPIE"]
            self.assertTrue(refresh_schemas.live_check({}, "unused"))
            self.assertIn(scope + ".StartPIE: missing", output.getvalue())

    def test_live_check_reports_empty_toolset_even_with_other_successful_results(self):
        def describe(client, name, method):
            if name == "Beta.Group":
                raise ValueError("No structured tools parsed")
            return {"Alpha.Group.Rebuild": {"asset": {}}}

        with (patch.object(snapshot_toolsets, "Client"),
              patch.object(snapshot_toolsets, "inventory", return_value=[]),
              patch.object(snapshot_toolsets, "list_toolsets", return_value=(["Alpha.Group", "Beta.Group"], [])),
              patch.object(snapshot_toolsets, "describe_tools", side_effect=describe),
              contextlib.redirect_stdout(io.StringIO())):
            self.assertTrue(refresh_schemas.live_check({"Rebuild": ["asset"]}, "unused"))
            self.assertFalse(refresh_schemas.live_check({"Rebuild": ["asset"]}, "unused", ["Alpha.Group"]))


class VerificationChecks(unittest.TestCase):
    def test_compile_requires_an_explicit_result(self):
        for response, expected in (({"returnValue": True}, "PASS"),
                                   ({"returnValue": False}, "FAIL"),
                                   ({"isError": True}, "FAIL"),
                                   ({"returnValue": {}}, "UNKNOWN")):
            with (patch.object(verify_bp, "call", side_effect=lambda name, *args:
                               response if name == "compile_blueprint" else {"returnValue": True}),
                  patch.multiple(verify_bp, EXPECTED_COMPONENTS=[], TRIGGER_COMPONENTS=[],
                                 EXPECTED_VARS=[], DSL_MUST_CONTAIN=[])):
                result = verify_bp.run()
            self.assertTrue(result["checks"][-1].startswith(expected))
            self.assertEqual(result["summary"].startswith("ALL PASS"), expected == "PASS")

    def test_published_baseline_and_template_index_are_readable_and_chinese_query_matches(self):
        self.assertIn("PLACEHOLDER_UNVERIFIED", knowledge.read("references/ue57_baseline.json")["text"])
        self.assertIn("Index", knowledge.read("references/templates/README.md")["text"])
        self.assertTrue(knowledge.search("任务绑定")["matches"])
        page = knowledge.read(limit=32)
        command = [sys.executable, "-X", "utf8", str(knowledge.ROOT / "scripts/unreal_mcp.py"),
                   "knowledge", "read", "SKILL.md", "--offset", str(page["next_offset"]), "--limit", "32"]
        result = subprocess.run(command, capture_output=True, encoding="utf-8", check=True)
        self.assertEqual(json.loads(result.stdout)["text"], knowledge.read(offset=32, limit=32)["text"])

    def test_source_commit_is_reported_for_a_packaged_revision(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            manager = Manager(root / "state")
            self.assertIsNone(local(manager, root)["source_commit"])
            (root / "package.json").write_text(json.dumps({"source_commit": "a" * 40}), encoding="utf-8")
            self.assertEqual(local(manager, root)["source_commit"], "a" * 40)


class NativeBatchChecks(unittest.TestCase):
    def test_batch_conflicts_with_managed_task_and_holds_lock_until_process_exit(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            project, editor = root / "Game.uproject", root / "UnrealEditor-Cmd.exe"
            project.touch()
            editor.touch()
            store = Store(root / "state")
            try:
                profile = store.register("game", project)
                store.begin(profile, "online", {"pid": 1})
                with self.assertRaises(InstanceError):
                    ue_batch.run(store, editor, project, root / "blocked.log", ["-run=DataValidation"])
                self.assertFalse((root / "blocked.log").exists())
                store.end("online")

                def wait():
                    with self.assertRaises(InstanceError):
                        store.begin(profile, "during-batch", {"pid": 1})
                    return 12

                process = Mock(wait=wait)
                with (patch("ue_mcp.instances.project_is_running", return_value=False),
                      patch.object(ue_batch.subprocess, "Popen") as start,
                      contextlib.redirect_stdout(io.StringIO())):
                    start.return_value.__enter__.return_value = process
                    self.assertEqual(ue_batch.run(store, editor, project, root / "job.log", ["-run=DataValidation"]), 12)
                    self.assertEqual(start.call_args.args[0][:2], [str(editor.resolve()), str(project.resolve())])
                self.assertTrue((root / "job.log").is_file())
                store.begin(profile, "after-batch", {"pid": 1})
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
