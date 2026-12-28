import ast
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ue_mcp.asset_impact import trace
from ue_mcp.external_actors import MAX_LEVELS, candidate_level
from ue_mcp.external_registry import ExternalRegistry, PYTHON, SYMBOLS
from ue_mcp.transport import Client, ResponseTooLarge, ToolError, TransportError


class SavedActorTests(unittest.TestCase):
    mesh = "/Game/Mesh"
    level = "/Game/Maps/House"
    reduced = "/Game/__ExternalActors__/Maps/House/1/SV/" + "A" * 22
    original = "/Game/__ExternalActors__/Maps/House/AB/CD/" + "B" * 21

    def setUp(self):
        self.calls = []
        self.packages = [self.reduced, self.original]
        self.rows = [self.descriptor(pkg, i) for i, pkg in enumerate(self.packages)]

    def descriptor(self, pkg, i):
        return {"actorPackage": pkg, "actorPath": f"{self.level}.House:PersistentLevel.Actor_{i}",
                "label": "Same label", "guid": str(i), "class": {"refPath": "/Script/Engine.StaticMeshActor"}}

    def read(self, group, name, args):
        if name == "IsPIERunning":
            return False
        if name == "Exists":
            return args["path"] == self.mesh
        if name == "FindActors":
            self.assertEqual(group, "EditorToolset.LevelToolset")
            self.assertEqual(set(args["filter"]), {"levelPackage"})
            self.calls.append(args["filter"]["levelPackage"])
            if isinstance(self.rows, Exception):
                raise self.rows
            return self.rows
        self.assertEqual(args["assetPath"], self.mesh)
        if name == "GetAssetClass":
            return "StaticMesh"
        if name == "GetDependencies":
            return []
        if name == "GetReferencers":
            return [pkg + ".Actor" for pkg in self.packages]
        self.fail("Unexpected tool " + name)

    def test_both_layouts_resolve_once_and_preserve_package_identity(self):
        self.rows.reverse()
        self.rows[0]["actorPackage"] = self.original.lower()
        r = trace(self.read, self.mesh, depth=1)
        self.assertEqual(r["status"], "reviewed")
        self.assertEqual(self.calls, [self.level])
        self.assertEqual([row["saved_actor"]["guid"] for row in r["affected"]], ["0", "1"])
        for row in r["affected"]:
            self.assertEqual(row["asset_class"], "StaticMeshActor")
            self.assertEqual(row["saved_actor"]["level"], self.level)
            self.assertEqual(row["chain"], [self.mesh, row["package"]])

    def test_nested_mount_and_rejected_paths(self):
        self.assertEqual(candidate_level(self.original.replace("/Game/", "/MyPlugin/")), "/MyPlugin/Maps/House")
        for pkg in (self.reduced[:-1], self.reduced.replace("Maps", ".."),
                    self.original.replace("AB/CD", "A/BCD"), "/Game/Maps/House"):
            self.assertIsNone(candidate_level(pkg))

    def test_no_label_fallback_or_conflicting_map(self):
        self.rows[0]["actorPath"] = "/Game/Maps/Other.Other:PersistentLevel.Actor_0"
        self.rows.pop()
        r = trace(self.read, self.mesh, depth=1)
        self.assertEqual(r["status"], "partial")
        self.assertEqual(len(r["errors"]), 2)
        self.assertFalse(any("saved_actor" in row for row in r["affected"]))

    def test_ambiguous_descriptor_keeps_other_actor(self):
        self.rows.append(self.rows[0].copy())
        r = trace(self.read, self.mesh, depth=1)
        self.assertEqual([e["package"] for e in r["errors"]], [self.reduced])
        self.assertIn("saved_actor", r["affected"][1])

    def test_resolved_actor_does_not_imply_complete_reverse_walk(self):
        r = trace(self.read, self.mesh, depth=2)
        self.assertEqual(r["status"], "partial")
        self.assertEqual([e["reason"] for e in r["errors"]], ["external_actor_referencers_unavailable"] * 2)
        self.assertEqual(self.calls, [self.level])

    def test_external_package_as_target_preserves_identity(self):
        r = trace(self.read, self.reduced)
        self.assertEqual(r["status"], "partial")
        self.assertEqual(r["saved_actor"]["guid"], "0")
        self.assertEqual(r["errors"][0]["reason"], "external_actor_registry_unavailable")
        self.assertNotIn("direct_referencers", r)

    def test_failed_or_oversized_map_is_not_retried(self):
        for error in (ToolError("Cannot read level"), ResponseTooLarge("Over limit")):
            self.calls.clear()
            self.rows = error
            r = trace(self.read, self.mesh, depth=1)
            self.assertEqual(self.calls, [self.level])
            self.assertEqual(len(r["errors"]), 2)
            self.assertEqual(r["status"], "partial")
        self.rows = TransportError("disconnected")
        with self.assertRaises(TransportError):
            trace(self.read, self.mesh, depth=1)

    def test_level_budget(self):
        self.packages = [self.reduced.replace("House", f"House{i}") for i in range(MAX_LEVELS + 1)]
        r = trace(self.read, self.mesh, depth=1)
        self.assertEqual(len(self.calls), MAX_LEVELS)
        self.assertIn("limit", r["errors"][-1]["reason"])

    def test_sse_limit_stays_a_transport_error(self):
        with patch("ue_mcp.transport.MAX_RESPONSE", 4):
            with self.assertRaises(ResponseTooLarge) as exc:
                Client._sse([b"data: {}"], 1)
        self.assertIsInstance(exc.exception, TransportError)

    def test_json_limit_stops_after_one_bounded_read(self):
        client = Client()
        with patch("ue_mcp.transport.MAX_RESPONSE", 4), patch.object(client.opener, "open") as send:
            response = send.return_value.__enter__.return_value
            response.headers.get_content_type.return_value = "application/json"
            response.read.return_value = b"12345"
            with self.assertRaises(ResponseTooLarge):
                client._exchange({"id": 1})
            response.read.assert_called_once_with(5)
            send.assert_called_once()


class ExternalRegistryTests(unittest.TestCase):
    def setUp(self):
        self.package = SavedActorTests.reduced
        self.mesh = SavedActorTests.mesh
        self.level = SavedActorTests.level
        self.calls = []
        self.reply = {"package": self.package, "loading": False,
                      "referencers": [self.level, self.level.lower()], "dependencies": [self.mesh]}
        self.actors = SavedActorTests()
        self.actors.setUp()
        self.actors.packages = [self.package]
        self.playing = False

    def read(self, group, name, args):
        if group == PYTHON:
            self.calls.append(name)
            if name == "read_me":
                return "usage"
            if name == "get_symbol":
                self.assertIn(args["name"], SYMBOLS)
                return args["name"]
            self.assertEqual(name, "execute_python")
            self.assertEqual(args["script"]["language"], "Python")
            statements = ast.parse(args["script"]["content"]).body
            self.assertEqual(ast.literal_eval(statements[0].value), self.package)
            return json.dumps(self.reply)
        if name == "IsPIERunning":
            return self.playing
        if name == "Exists" and args["path"] == self.level:
            return True
        if name == "GetAssetClass" and args["assetPath"] == self.level:
            return "World"
        return self.actors.read(group, name, args)

    def test_verified_two_hop_and_reverse_lookup(self):
        r = trace(self.read, self.mesh, external_registry=True)
        self.assertEqual(r["status"], "reviewed")
        self.assertEqual(r["affected"][1]["chain"], [self.mesh, self.package, self.level])
        self.assertEqual(r["affected"][0]["registry_source"], "unreal.AssetRegistry")
        self.assertEqual(self.calls, ["read_me"] + ["get_symbol"] * len(SYMBOLS) + ["execute_python"])
        root = trace(self.read, self.package, depth=1, external_registry=True)
        self.assertEqual(root["direct_dependencies"]["packages"], [self.mesh])
        self.assertEqual(root["direct_referencers"]["packages"], [self.level])
        self.assertEqual(root["saved_actor"]["level"], self.level)

    def test_default_off_and_no_unnecessary_execution(self):
        self.assertEqual(trace(self.read, self.mesh)["status"], "partial")
        self.assertEqual(trace(self.read, self.mesh, depth=1, external_registry=True)["status"], "reviewed")
        self.actors.rows = []
        self.assertEqual(trace(self.read, self.mesh, external_registry=True)["status"], "partial")
        self.assertEqual(self.calls, [])
        with self.assertRaises(ValueError):
            trace(self.read, self.mesh, external_registry="yes")

    def test_no_reference_is_not_an_unavailable_registry(self):
        self.reply["referencers"] = []
        r = trace(self.read, self.mesh, external_registry=True)
        self.assertEqual(r["status"], "reviewed")
        self.assertEqual(r["affected"][0]["direct_referencers"]["total"], 0)
        for change in ({"loading": True}, {"referencers": None}, {"package": self.level},
                       {"referencers": ["/Game/../Odd"]}, {"referencers": [self.mesh] * 4097}):
            self.reply = dict(package=self.package, loading=False, referencers=[])
            self.reply.update(change)
            r = trace(self.read, self.mesh, external_registry=True)
            self.assertEqual(r["status"], "partial")
            self.assertIn("saved_actor", r["affected"][0])
            self.assertNotIn("direct_referencers", r["affected"][0])

    def test_blocked_tool_is_not_retried_in_same_walk(self):
        self.actors.packages.append(SavedActorTests.original)
        attempts = []

        def blocked(group, name, args):
            if name == "execute_python":
                attempts.append(name)
                raise ToolError("Unavailable")
            return self.read(group, name, args)

        r = trace(blocked, self.mesh, external_registry=True)
        self.assertEqual(r["status"], "partial")
        self.assertEqual(len(r["errors"]), 2)
        self.assertEqual(attempts, ["execute_python"])

    def test_only_package_literals_and_no_execution_after_play_starts(self):
        registry = ExternalRegistry(self.read)
        for package in (self.mesh, self.package + "'", self.package.replace("House", "House\nOther")):
            with self.assertRaises(ValueError):
                registry.query(package)
        self.assertFalse(self.calls)
        self.playing = True
        with self.assertRaisesRegex(ValueError, "play_active"):
            registry.query(self.package)
        self.assertNotIn("execute_python", self.calls)
