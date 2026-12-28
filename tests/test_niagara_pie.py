import ast
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ue_mcp.niagara_pie import inspect_pie


class NiagaraPIETests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.playing = True
        self.api = Mock()
        self.world = Mock()
        self.world.get_path_name.return_value = "/Temp/UEDPIE_0_W.W"
        self.api.EditorLevelLibrary.get_pie_worlds.return_value = [self.world]
        self.actor, self.component = Mock(), Mock()
        self.api.GameplayStatics.get_all_actors_of_class.return_value = [self.actor]
        self.api.GameplayStatics.get_time_seconds.return_value = 2.0
        self.actor.get_components_by_class.return_value = [self.component]
        c = self.component
        c.get_asset.return_value.get_path_name.return_value = "/Game/NS.NS"
        c.is_active.return_value = True
        c.get_path_name.return_value = "/Memory/Stream.OpenWorld:PersistentLevel.A.NiagaraComponent0"
        c.get_variable_float.return_value = (0, True)
        self.capture = self.api.NiagaraSimCacheFunctionLibrary.capture_niagara_sim_cache_immediate
        self.cache = self.capture.return_value
        self.cache.get_num_frames.return_value = 1
        self.cache.get_emitter_names.return_value = ["smoke"]
        self.cache.read_position_attribute.return_value = [1, 2, 3]

    def read(self, group, name, args):
        self.calls.append(name)
        if name == "IsPIERunning":
            return self.playing
        if name == "read_me":
            return "instructions"
        if name == "get_symbol":
            return args["name"]
        self.assertEqual(name, "execute_python")
        # Execute only the package's fixed query against this synthetic Unreal module.
        tree = ast.parse(args["script"]["content"])
        last = tree.body.pop()
        scope = {"unreal": self.api}
        exec(compile(tree, "<test query>", "exec"), scope)
        return json.dumps(eval(compile(ast.Expression(last.value), "<result>", "eval"), scope))

    def check(self, **opts):
        return inspect_pie(self.read, **({"package": "/Game/NS", "variable": "User.Spawn Rate"} | opts))

    def test_zero_is_valid_and_default_does_not_capture(self):
        out = self.check()
        self.assertEqual(out["status"], "observed")
        self.assertEqual(out["components"][0]["value"], 0)
        self.assertTrue(out["components"][0]["component"].startswith("/Memory/"))
        self.capture.assert_not_called()
        self.api.GameplayStatics.get_all_actors_of_class.assert_called_once_with(self.world, self.api.NiagaraActor)

    def test_missing_float_is_not_zero(self):
        self.component.get_variable_float.return_value = (0, False)
        out = self.check()
        self.assertEqual(out["status"], "partial")
        self.assertIsNone(out["components"][0]["value"])

    def test_active_frame_and_zero_positions(self):
        out = self.check(sample_positions=True)
        self.assertEqual(out["components"][0]["positions"], {"smoke": 3})
        self.assertIs(self.capture.call_args.kwargs["advance_simulation"], False)
        self.cache.read_position_attribute.return_value = []
        out = self.check(sample_positions=True)
        self.assertEqual(out["components"][0]["positions"], {"smoke": 0})
        self.assertEqual(out["status"], "observed")

    def test_inactive_or_missing_cache_has_no_count(self):
        self.component.is_active.return_value = False
        out = self.check(sample_positions=True)
        self.assertEqual(out["status"], "partial")
        self.assertIsNone(out["components"][0]["positions"])
        self.capture.assert_not_called()
        self.component.is_active.return_value = True
        self.capture.return_value = None
        self.assertEqual(self.check(sample_positions=True)["status"], "partial")

    def test_wrong_system_not_counted(self):
        self.assertEqual(self.check(package="/Game/Other")["status"], "no_match")
        self.component.get_variable_float.assert_not_called()

    def test_stopped_or_multiple_worlds(self):
        self.playing = False
        with self.assertRaisesRegex(ValueError, "running PIE"):
            self.check()
        self.assertEqual(self.calls, ["IsPIERunning"])
        self.playing = True
        self.api.EditorLevelLibrary.get_pie_worlds.return_value = [self.world, Mock()]
        with self.assertRaisesRegex(ValueError, "exactly one"):
            self.check()

    def test_session_ends_during_read(self):
        def read(*args):
            value = self.read(*args)
            if args[1] == "execute_python":
                self.playing = False
            return value
        with self.assertRaisesRegex(ValueError, "running PIE"):
            inspect_pie(read, "/Game/NS", "User.Rate")

    def test_oversize_rejected_before_capture(self):
        self.actor.get_components_by_class.return_value = [self.component] * 3
        with self.assertRaisesRegex(ValueError, "two matches"):
            self.check(sample_positions=True)
        self.capture.assert_not_called()

    def test_bad_arguments_never_contact_editor(self):
        for options in [dict(variable="User.X'"), dict(variable="User.X\n"), dict(package="/Game/A.A"),
                        dict(package="/Game/../A"), dict(variable="X"), dict(sample_positions=1)]:
            with self.assertRaises(ValueError):
                self.check(**options)
        self.assertFalse(self.calls)

    def test_invalid_result(self):
        self.component.get_variable_float.return_value = (float("nan"), True)
        with self.assertRaises(ValueError):
            self.check()
        self.component.get_variable_float.return_value = (1, True)
        self.actor.get_components_by_class.return_value = [self.component] * 2
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.check()
