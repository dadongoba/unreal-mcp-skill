import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ue_mcp.asset_impact import trace
from ue_mcp.transport import ToolError


class ImpactTests(unittest.TestCase):
    def setUp(self):
        self.edges = {
            "/Game/T": ["/Game/M.M", "/Game/M.Other", "/Game/T.T", "/Game/N.N"],
            "/Game/M": ["/Game/T.T", "/Game/A.A", "/Game/N.N"],
            "/Game/N": ["/Game/A.A", "/Game/B.B"],
            "/Game/A": ["/Game/B.B"],
            "/Game/B": [],
        }
        self.expanded = []

    def read(self, group, method, args):
        if method == "IsPIERunning":
            return False
        if method == "Exists":
            return args["path"] in self.edges
        package = args["assetPath"]
        if method == "GetAssetClass":
            return "Texture2D" if package == "/Game/T" else "Material"
        if method == "GetDependencies":
            return ["/Engine/Input.Input"]
        if method == "GetReferencers":
            self.expanded.append(package)
            return self.edges[package]
        self.fail("Unexpected call " + method)

    def test_reverse_walk_shortest_paths_and_cycles(self):
        result = trace(self.read, "/Game/T", 3)
        self.assertEqual(result["status"], "reviewed")
        self.assertEqual(result["direct_dependencies"]["packages"], ["/Engine/Input"])
        self.assertEqual(result["direct_referencers"]["packages"], ["/Game/M", "/Game/N"])
        self.assertEqual([row["depth"] for row in result["affected"]], [1, 1, 2, 2])
        self.assertEqual(result["affected"][-1]["chain"], ["/Game/T", "/Game/N", "/Game/B"])
        self.assertEqual(len(self.expanded), len(set(self.expanded)))

    def test_limit_preserves_totals_and_prioritizes_project_paths(self):
        self.edges["/Game/T"].insert(0, "/Engine/Other.Other")
        r = trace(self.read, "/Game/T", 3, 1)
        self.assertTrue(r["truncated"])
        self.assertEqual(r["direct_referencers"]["total"], 3)
        self.assertEqual(r["affected"][0]["package"], "/Game/M")
        self.assertEqual(self.expanded, ["/Game/T"])

    def test_one_hop_never_expands_children(self):
        result = trace(self.read, "/Game/T", 1)
        self.assertEqual(self.expanded, ["/Game/T"])
        self.assertEqual(len(result["affected"]), 2)

    def test_invalid_input_and_pie_block_registry_reads(self):
        invoke = Mock(return_value=True)
        for args in (("/Game/T.T", 2, 2), ("/Game/../T", 1, 1), ("/Game/T", 4, 1), ("/Game/T", 1, 0)):
            with self.assertRaises(ValueError):
                trace(invoke, *args)
        invoke.assert_not_called()
        self.assertEqual(trace(invoke, "/Game/T")["status"], "play_active")
        invoke.assert_called_once_with("EditorToolset.EditorAppToolset", "IsPIERunning", {})

    def test_missing_and_empty_are_distinct(self):
        self.assertEqual(trace(self.read, "/Game/Gone")["status"], "missing")
        self.assertEqual(trace(self.read, "/Game/B")["affected"], [])

    def test_unavailable_branch_is_partial(self):
        def read(group, method, args):
            if args.get("assetPath") == "/Game/M":
                raise ToolError("Unavailable")
            return self.read(group, method, args)
        result = trace(read, "/Game/T")
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["errors"][0]["package"], "/Game/M")
        self.assertIn("/Game/B", [row["package"] for row in result["affected"]])


class SceneTests(unittest.TestCase):
    def setUp(self):
        self.registry = ImpactTests()
        self.registry.setUp()
        self.selected = ["/Temp/World.World:Level.A"]
        self.inspected = []
        self.level = "/Temp/World"
        self.playing = False
        self.history = {}
        self.state = {"class": "/Game/A.A_C", "properties": {
            "note": json.dumps({"note": "/Game/T.T"}),
            "other": json.dumps({"other": {"refPath": "/Game/T2.T2"}})},
            "components": {"Mesh": {"class": "/Script/Engine.StaticMeshComponent", "properties": {
                "overrideMaterials": json.dumps({"overrideMaterials": [{"refPath": "/game/m.M"}] * 2})}}}}

    def read(self, group, method, args):
        if method == "IsPIERunning":
            return self.playing
        if method == "GetCurrentLevel":
            return self.level
        if method == "GetSelectedActors":
            return [{"refPath": p} for p in self.selected]
        if method == "GetRecentTransactions":
            return [{"transactionId": key} for key in self.history]
        if method == "GetTransactionDetails":
            return {"bIsUndone": self.history[args["transactionId"]]}
        if method == "FindActors":
            self.assertEqual(args, {"filter": {"bLoadedOnly": True}})
            return [{"actorPath": "/Temp/World.World:Level.B", "label": "/Game/T.T"},
                    {"actorPath": self.selected[0], "label": "Selected"}]
        if method == "GetCanonicalActorState":
            self.inspected.append(args["actor"]["refPath"])
            return json.dumps(self.state)
        return self.registry.read(group, method, args)

    def test_default_off_and_range_validation(self):
        self.assertNotIn("scene", trace(self.read, "/Game/T"))
        invalid = Mock()
        for opts in ({"scene": "all"}, {"actor_limit": 65}, {"actor_limit": True}):
            with self.assertRaises(ValueError):
                trace(invalid, "/Game/T", **opts)
        invalid.assert_not_called()

    def test_live_indirect_and_direct_are_distinct(self):
        report = trace(self.read, "/Game/T", scene="selection")
        hit = report["scene"]["matches"][0]
        self.assertEqual(hit["actor"], self.selected[0])
        self.assertEqual([e["property"] for e in hit["evidence"]], ["class", "overrideMaterials"])
        self.assertEqual(hit["evidence"][1]["chain"], ["/Game/T", "/Game/M"])
        self.assertTrue(all(e["kind"] == "via_registry" for e in hit["evidence"]))
        direct = trace(self.read, "/Game/A", scene="selection")["scene"]["matches"][0]["evidence"]
        self.assertEqual(direct[0]["kind"], "direct")
        self.assertEqual(direct[0]["ref"], "/Game/A.A_C")

    def test_loaded_prefers_selection_and_reports_cap(self):
        report = trace(self.read, "/Game/T", scene="loaded", actor_limit=1)
        self.assertEqual(self.inspected, self.selected)
        self.assertEqual(report["registry_status"], "reviewed")
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["scene"]["total"], 2)
        self.assertTrue(report["scene"]["truncated"])
        self.assertEqual(report["scene"]["matches"][0]["label"], "Selected")

    def page(self, cursor=None, count=1, **kwargs):
        return trace(self.read, "/Game/T", scene="selection", actor_limit=count,
                     scene_cursor=cursor, **kwargs)["scene"]

    def test_combined_pages_visit_each_actor_once_and_count_actors_not_edges(self):
        self.selected = [f"/Temp/World.World:Level.A{i}" for i in range(5)]
        self.state["properties"]["target"] = json.dumps({"target": {"refPath": "/Game/T.T"}})
        sc = self.page(count=2, scene_pages=8)
        self.assertEqual(self.inspected, self.selected)
        self.assertEqual([p["attempted"] for p in sc["pages"]], [2, 2, 1])
        self.assertEqual([p["offset"] for p in sc["pages"]], [0, 2, 4])
        self.assertEqual((sc["matched"], sc["direct_actors"], sc["indirect_only_actors"]), (5, 5, 0))
        self.assertEqual([hit["actor"] for hit in sc["matches"]], self.selected)
        self.assertEqual(sc["status"], "reviewed")
        self.assertIsNone(sc["next_cursor"])
        self.assertEqual(self.registry.expanded.count("/Game/T"), 2)

    def test_combined_pages_resume_at_exact_cap(self):
        self.selected = [f"/Temp/World.World:Level.A{i}" for i in range(5)]
        first = self.page(scene_pages=2)
        self.assertEqual((first["remaining"], first["inspected"], first["indirect_only_actors"]), (3, 2, 2))
        self.assertEqual(first["status"], "partial")
        last = self.page(first["next_cursor"], count=2, scene_pages=3)
        self.assertEqual(self.inspected, self.selected)
        self.assertEqual((last["offset"], last["inspected"], last["inspected_total"]), (2, 3, 5))
        self.assertEqual(last["status"], "reviewed")
        self.assertEqual([p["offset"] for p in last["pages"]], [2, 4])

    def test_failed_actor_does_not_leak_half_read_evidence(self):
        self.selected.extend(["/Temp/World.World:Level.B", "/Temp/World.World:Level.C"])

        def read(group, method, args):
            if method == "GetCanonicalActorState" and args["actor"]["refPath"] == self.selected[1]:
                return json.dumps(dict(self.state, properties={"invalid": "bad"}))
            return self.read(group, method, args)

        sc = trace(read, "/Game/T", scene="selection", actor_limit=1, scene_pages=3)["scene"]
        self.assertEqual(sc["status"], "partial")
        self.assertEqual([p["failed"] for p in sc["pages"]], [0, 1, 0])
        self.assertEqual([hit["actor"] for hit in sc["matches"]], self.selected[::2])
        self.assertEqual((sc["inspected_total"], sc["remaining"]), (2, 0))
        self.assertEqual(sc["errors"][0]["actor"], self.selected[1])

    def test_registry_change_invalidates_combined_results(self):
        self.selected.append("/Temp/World.World:Level.B")

        def read(group, method, args):
            if method == "GetCanonicalActorState":
                self.registry.edges["/Game/T"] = []
            return self.read(group, method, args)

        result = trace(read, "/Game/T", scene="selection", actor_limit=1, scene_pages=2)
        self.assertEqual(result["registry_status"], "partial")
        sc = result["scene"]
        self.assertEqual(sc["errors"], [{"reason": "registry_changed"}])
        self.assertEqual(sc["matches"], [])
        self.assertIsNone(sc["next_cursor"])

    def test_editor_change_after_first_page_clears_all_batches(self):
        self.selected = [f"/Temp/World.World:Level.A{i}" for i in range(3)]

        def read(group, method, args):
            if method == "GetCanonicalActorState" and len(self.inspected) == 1:
                self.history["edit"] = False
            return self.read(group, method, args)

        sc = trace(read, "/Game/T", scene="selection", actor_limit=1, scene_pages=3)["scene"]
        self.assertEqual(len(self.inspected), 2)
        self.assertEqual(sc["errors"], [{"reason": "scene_changed"}])
        self.assertEqual((sc["matches"], sc["pages"], sc["inspected"]), ([], [], 0))
        self.assertIsNone(sc["next_cursor"])

    def test_invalid_page_budget(self):
        invoke = Mock()
        for mode, pages in (("off", 2), ("selection", 0), ("loaded", 9), ("loaded", True)):
            with self.assertRaises(ValueError):
                trace(invoke, "/Game/T", scene=mode, scene_pages=pages)
        invoke.assert_not_called()

    def test_combined_scan_does_not_mask_registry_cap(self):
        self.selected.append("/Temp/World.World:Level.B")
        result = trace(self.read, "/Game/T", scene="selection", actor_limit=1, scene_pages=2, limit=1)
        self.assertEqual(result["scene"]["status"], "reviewed")
        self.assertEqual(result["scene"]["inspected"], 2)
        self.assertEqual((result["status"], result["registry_status"]), ("partial", "partial"))

    def test_failed_registry_recheck_discards_merged_hits(self):
        self.selected.append("/Temp/World.World:Level.B")

        def read(group, method, args):
            if method == "GetDependencies" and self.inspected:
                raise ToolError("Unable to recheck dependencies")
            return self.read(group, method, args)

        result = trace(read, "/Game/T", scene="selection", actor_limit=1, scene_pages=2)
        self.assertEqual(result["registry_status"], "partial")
        self.assertFalse(result["scene"]["matches"])
        self.assertIn("recheck dependencies", result["scene"]["errors"][0]["reason"])

    def test_resume_preserves_order_and_supports_resizing(self):
        self.selected.extend(["/Temp/World.World:Level.C", "/Temp/World.World:Level.B"])
        first = self.page()
        self.assertEqual((first["remaining"], first["offset"], first["inspected_total"]), (2, 0, 1))
        self.assertFalse(first["evidence_truncated"])
        self.assertNotIn("World", first["next_cursor"])
        last = self.page(first["next_cursor"], count=2)
        self.assertEqual(self.inspected, self.selected)
        self.assertEqual(last["status"], "reviewed")
        self.assertEqual((last["remaining"], last["offset"], last["inspected_total"]), (0, 1, 3))
        self.assertIsNone(last["next_cursor"])
        self.assertEqual([m["actor"] for m in last["matches"]], self.selected[1:])

    def test_stale_cursor_refused_before_actor_reads(self):
        self.selected.append("/Temp/World.World:Level.B")
        self.history = {"tx2": True, "tx1": False}
        token = self.page(binding=["instance", "task"])["next_cursor"]
        for kwargs in ({"binding": ["instance", "other"]},
                       {"binding": ["instance", "task"], "depth": 1}):
            sc = self.page(token, **kwargs)
            self.assertEqual(sc["errors"], [{"reason": "stale_cursor"}])
            self.assertIsNone(sc["next_cursor"])
        self.history["tx1"] = True
        self.assertEqual(self.page(token, binding=["instance", "task"])["errors"][0]["reason"], "stale_cursor")
        self.history["tx1"] = False
        self.selected.reverse()
        self.assertEqual(self.page(token, binding=["instance", "task"])["status"], "partial")
        self.assertEqual(len(self.inspected), 1)

    def test_bad_cursor_and_missing_scene_mode(self):
        invoke = Mock()
        for mode, token in (("off", "unused"), ("selection", "123"),
                            ("loaded", "v1.1.9.0." + "a" * 64), ("loaded", 2)):
            with self.assertRaises(ValueError):
                trace(invoke, "/Game/T", scene=mode, scene_cursor=token)
        invoke.assert_not_called()

    def test_previous_errors_survive_clean_last_page(self):
        self.selected.append("/Temp/World.World:Level.B")
        self.state["properties"]["broken"] = "invalid"
        first = self.page()
        del self.state["properties"]["broken"]
        last = self.page(first["next_cursor"])
        self.assertTrue(last["previous_incomplete"])
        self.assertEqual((last["status"], last["remaining"], last["inspected_total"]), ("partial", 0, 1))
        self.assertIsNone(last["next_cursor"])

    def test_evidence_truncation_survives_pagination(self):
        self.selected.append("/Temp/World.World:Level.B")
        self.state["properties"]["refs"] = json.dumps([{"refPath": f"/Game/T.T{i}"} for i in range(9)])
        first = self.page()
        self.assertTrue(first["evidence_truncated"])
        del self.state["properties"]["refs"]
        last = self.page(first["next_cursor"])
        self.assertEqual(last["inspected_total"], 2)
        self.assertEqual(last["status"], "partial")
        self.assertFalse(last["evidence_truncated"])

    def test_mid_page_edit_discards_hits_and_cursor(self):
        self.selected.append("/Temp/World.World:Level.B")
        def read(group, method, args):
            if method == "GetCanonicalActorState":
                self.history["new"] = False
            return self.read(group, method, args)
        sc = trace(read, "/Game/T", scene="selection", actor_limit=1)["scene"]
        self.assertEqual(sc["errors"], [{"reason": "scene_changed"}])
        self.assertEqual(sc["matches"], [])
        self.assertIsNone(sc["next_cursor"])

    def test_missing_undo_toolset_is_explicit(self):
        def read(group, method, args):
            if method == "GetRecentTransactions":
                raise ToolError("unavailable")
            return self.read(group, method, args)
        sc = trace(read, "/Game/T", scene="selection")["scene"]
        self.assertFalse(sc["history_checked"])
        self.assertEqual(sc["status"], "reviewed")

    def test_empty_selection_does_not_expand_scope(self):
        self.selected.clear()
        scene = trace(self.read, "/Game/T", scene="selection")["scene"]
        self.assertEqual((scene["status"], scene["total"], scene["matches"]), ("reviewed", 0, []))

    def test_scene_unavailable_preserves_registry(self):
        def read(group, method, args):
            if method == "GetCanonicalActorState":
                raise ToolError("Actor removed")
            return self.read(group, method, args)
        r = trace(read, "/Game/T", scene="selection")
        self.assertTrue(r["affected"])
        self.assertEqual(r["status"], "partial")
        self.assertEqual(r["scene"]["inspected"], 0)
        self.assertEqual(r["scene"]["errors"][0]["actor"], self.selected[0])

    def test_bad_property_is_partial(self):
        self.state["properties"]["note"] = "invalid"
        scene = trace(self.read, "/Game/T", scene="selection")["scene"]
        self.assertEqual(scene["status"], "partial")
        self.assertTrue(scene["errors"])

    def test_map_switch_invalidates_matches(self):
        def read(group, method, args):
            if method == "GetCanonicalActorState":
                self.level = "/Game/NewMap"
            return self.read(group, method, args)
        sc = trace(read, "/Game/T", scene="selection")["scene"]
        self.assertEqual(sc["errors"], [{"reason": "level_changed"}])
        self.assertEqual(sc["matches"], [])

    def test_pie_start_stops_scan(self):
        def read(group, method, args):
            if method == "GetSelectedActors":
                self.playing = True
            return self.read(group, method, args)
        sc = trace(read, "/Game/T", scene="selection")["scene"]
        self.assertEqual(sc["errors"], [{"reason": "play_active"}])
        self.assertFalse(self.inspected)
