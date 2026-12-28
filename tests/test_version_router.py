import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ue_mcp import knowledge, runtime
from ue_mcp.instances import InstanceError, Store
from ue_mcp.transport import ToolError
from ue_mcp.version_router import OPERATIONS, arguments_for, editor_build, inspect_live, require_ue59, route
from test_backends_updates import EPIC, NativeServer, definition
from test_universal import initialized


SINGLE = definition("describe_toolset", {"toolset_name": {"type": "string"}})
PLURAL = definition("describe_toolsets", {"toolset_names": {"type": "array"},
                                         "include_schemas": {"type": "boolean"}})
CAPS = {"backend": "epic-toolsets", "tools": [EPIC, PLURAL]}
ROOT = Path(__file__).resolve().parents[1]


def fake_engine(root, minor):
    engine = root / ("engine-" + str(minor))
    info = engine / "Engine/Build/Build.version"
    info.parent.mkdir(parents=True)
    info.write_text(json.dumps(dict(MajorVersion=5, MinorVersion=minor, PatchVersion=3,
                                    Changelist=12345)), encoding="utf-8-sig")
    return engine


class VersionRoutes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "P.uproject"
        self.project.write_text('{"EngineAssociation":"5.8"}')
        self.profile = {"project": str(self.project)}
        self.engine = fake_engine(self.root, 8)
        self.binary = self.engine / "Engine/Binaries/Win64/UnrealEditor.exe"
        self.identity = {"build": editor_build(self.binary)}

    def test_process_build_precedes_association_and_ignores_folder_label(self):
        result = route(self.profile, self.identity, CAPS)
        self.assertEqual((result["adapter"], result["engine_version"], result["changelist"]),
                         ("ue58", "5.8.3", 12345))
        self.assertEqual(result["description_method"], "describe_toolsets")
        self.assertEqual(result["source"], "editor_build")
        self.assertEqual(editor_build(self.engine / "Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor"),
                         self.identity["build"])
        self.assertIsNone(editor_build(self.root / "UE_5.9/UnrealEditor.exe"))

    def test_missing_metadata_and_custom_associations(self):
        self.assertEqual(route(self.profile, {}, CAPS)["status"], "provisional")
        self.project.write_text('{"EngineAssociation":"{custom}"}')
        self.assertEqual(route(self.profile, {}, CAPS)["status"], "unknown")
        self.assertIsNone(route(self.profile, {}, CAPS)["adapter"])
        self.profile["engine"] = str(self.engine)
        self.assertEqual(route(self.profile, {}, CAPS)["source"], "registered_build")
        (self.engine / "Engine/Build/Build.version").write_text('{"MajorVersion":true,"MinorVersion":9}')
        self.assertIsNone(editor_build(self.binary))
        self.assertIsNone(route(self.profile, {}, CAPS)["adapter"])

    def test_mismatch_disables_automation(self):
        for key in ("project", "registered"):
            profile = dict(self.profile)
            if key == "project":
                self.project.write_text('{"EngineAssociation":"5.9"}')
            else:
                self.project.write_text('{"EngineAssociation":"5.8"}')
                profile["engine"] = str(fake_engine(self.root, 9))
            selected = route(profile, self.identity, CAPS)
            self.assertEqual(selected["status"], "conflict")
            self.assertFalse(selected["inspection_available"])
            client = Mock()
            with self.assertRaises(ToolError):
                inspect_live(client, selected, "current_level", None, Mock())
            client.request.assert_not_called()
            client.call.assert_not_called()
            with self.assertRaises(ToolError):
                require_ue59(profile, self.identity)

    def test_unrecognized_future_build_and_other_backends(self):
        self.assertEqual(route({}, {"build": {"version": "6.0"}}, CAPS)["status"], "unsupported")
        for backend in ("native-mcp", "avatar-unreal"):
            info = route(self.profile, self.identity, dict(CAPS, backend=backend))
            self.assertIsNone(info["adapter"])
            self.assertFalse(info["inspection_available"])
        for tools in ([EPIC], [EPIC, definition("describe_toolsets", {"toolset_names": {}})]):
            self.assertFalse(route(self.profile, self.identity, dict(CAPS, tools=tools))["inspection_available"])

    def test_all_mappings_exist_in_recorded_inventories(self):
        for i, name in enumerate(("ue583_baseline.json", "validation/ue59-cl61469031.json")):
            inventory = json.loads((ROOT / "references" / name).read_text(encoding="utf-8-sig"))["toolsets"]
            for action, row in OPERATIONS.items():
                group, method = row[i].rsplit(".", 1)
                self.assertIn(method, [x.split(".")[-1] for x in inventory[group]], action)
        for adapter in ("ue58", "ue59"):
            version = {"ue58": "5.8", "ue59": "5.9"}[adapter]
            for path in route({}, {"build": {"version": version}}, CAPS)["references"]:
                self.assertTrue(knowledge.read(path)["text"])

    def test_no_guessing_on_schema_drift_or_duplicate_keys(self):
        _, _, keys, kind = OPERATIONS["asset_class"]
        for props in ({"other": {}}, {"asset_path": {}, "assetPath": {}}, {"assetPath": {"type": "number"}}):
            with self.assertRaises(ToolError):
                arguments_for(definition("GetAssetClass", props), keys, kind, "/Game/T")
        for flag in ({"accessMode": "write"}, {"readOnlyHint": False}, {"destructiveHint": True}):
            with self.assertRaises(ToolError):
                arguments_for(dict(definition("Exists", {}), annotations=flag), (), None, None)
        with self.assertRaises(ToolError):
            arguments_for({"inputSchema": {"required": ["other"]}}, (), None, None)
        with self.assertRaises(ToolError):
            arguments_for(definition("GetWidgets", {"widgetBlueprint": {"type": "object"}}),
                          ("widgetBlueprint",), "object", "/Game/W.W")

    def test_detected_58_cannot_use_59_helpers(self):
        with self.assertRaises(ToolError):
            require_ue59(self.profile, self.identity)
        with self.assertRaises(ToolError):
            require_ue59({}, {})
        require_ue59({}, {"build": {"version": "5.9.0"}})

    def test_absent_tool_never_dispatches(self):
        client = Mock()
        group = "editor_toolset.toolsets.scene.SceneTools"
        client.request.return_value = {"structuredContent": {
            "toolsets": {group: {"tools": [definition("get_other", {})]}}}}
        with self.assertRaises(ToolError):
            inspect_live(client, route(self.profile, self.identity, CAPS), "current_level", None, Mock())
        client.call.assert_not_called()

    def test_changed_process_before_inspection_dispatch(self):
        client = Mock()
        group = "editor_toolset.toolsets.scene.SceneTools"
        client.request.return_value = {"structuredContent": {
            "toolsets": {group: {"tools": [definition("get_current_level", {})]}}}}
        with self.assertRaises(InstanceError):
            inspect_live(client, route(self.profile, self.identity, CAPS), "current_level", None,
                         Mock(side_effect=InstanceError("restarted")))
        client.call.assert_not_called()

    def test_route_rechecks_generation_after_handshake(self):
        identity = dict(self.identity, url="http://127.0.0.1:8013/mcp")
        with patch.object(runtime, "Client"), patch.object(runtime, "discover", return_value=CAPS), \
                patch.object(runtime, "process_identity", return_value={"pid": 8}):
            with self.assertRaises(InstanceError):
                runtime.task_route(dict(self.profile, url=identity["url"]), identity)


def reply(minor, params):
    """Synthetic MCP responses. Tool names checked independently against both captures."""
    if params["name"] == "call_tool":
        return {"structuredContent": {"returnValue": minor}}
    if minor == 8:
        details = definition("get_asset_class", {"asset_path": {"type": "string"}})
        return {"content": [{"type": "text", "text": json.dumps({"tools": [details]})}]}
    details = definition("GetAssetClass", {"assetPath": {"type": "string"}})
    return {"structuredContent": {"toolsets": {"EditorToolset.AssetToolset": [details]}, "errors": {}}}


class TwoEditors(unittest.TestCase):
    def test_two_live_http_endpoints_in_one_session(self):
        with tempfile.TemporaryDirectory() as tmp, \
                NativeServer([EPIC, SINGLE], lambda p: reply(8, p)) as old, \
                NativeServer([EPIC, PLURAL], lambda p: reply(9, p)) as new:
            store, session = Store(tmp), initialized(tmp)
            identities, tasks = {}, {}
            for i, server in ((8, old), (9, new)):
                project = Path(tmp) / f"P{i}.uproject"
                project.write_text(json.dumps({"EngineAssociation": f"5.{i}"}))
                profile = store.register(f"p{i}", project, server.url, backend="auto")
                identities[server.url] = dict(pid=i, started="first", project=profile["project"],
                                              url=server.url, build={"version": f"5.{i}.0"})
            def identity(url, project):
                return identities[url]
            try:
                with patch("ue_mcp.bridge.process_identity", identity), \
                        patch("ue_mcp.instances.process_identity", identity), \
                        patch("ue_mcp.runtime.process_identity", identity):
                    for i in (8, 9):
                        result = session.invoke("ue_begin_task", {"instance": f"p{i}"})
                        tasks[i] = result["task_id"]
                        self.assertEqual(result["route"]["adapter"], f"ue5{i}")
                        self.assertTrue(result["route"]["inspection_available"])
                    for i in (8, 9, 8):
                        result = session.invoke("ue_inspect", dict(instance=f"p{i}", task_id=tasks[i],
                                                operation="asset_class", target="/Game/Probe"))
                        self.assertEqual(result["result"]["structuredContent"]["returnValue"], i)
                        matches = session.invoke("ue_knowledge_search", dict(query="blueprint", task_id=tasks[i]))
                        self.assertEqual(matches["adapter"], f"ue5{i}")
                        self.assertTrue(matches["matches"])
                        self.assertFalse(any(("ue59" if i == 8 else "ue583") in r["path"] for r in matches["matches"]))
                    self.assertEqual(old.calls[0], {"name": "describe_toolset",
                        "arguments": {"toolset_name": "editor_toolset.toolsets.asset.AssetTools"}})
                    self.assertEqual(old.calls[1]["arguments"], dict(tool_name="get_asset_class",
                        toolset_name="editor_toolset.toolsets.asset.AssetTools", arguments={"asset_path": "/Game/Probe"}))
                    self.assertEqual(new.calls[0]["name"], "describe_toolsets")
                    self.assertEqual(new.calls[1]["arguments"], dict(tool_name="GetAssetClass",
                        toolset_name="EditorToolset.AssetToolset", arguments={"assetPath": "/Game/Probe"}))
                    self.assertEqual(old.calls[1], old.calls[3])
                    identities[old.url] = dict(identities[old.url], started="restarted")
                    with self.assertRaises(InstanceError):
                        session.invoke("ue_inspect", dict(instance="p8", task_id=tasks[8], operation="pie_state"))
                    with self.assertRaises(InstanceError):
                        session.invoke("ue_inspect", dict(instance="p9", task_id=tasks[8], operation="pie_state"))
                    self.assertEqual(len(new.calls), 2)
                    self.assertEqual(len(old.calls), 4)
                    for task in tasks.values():
                        session.invoke("ue_finish_task", {"task_id": task})
                    self.assertFalse(session.task_backends)
            finally:
                session.close()
                store.close()
