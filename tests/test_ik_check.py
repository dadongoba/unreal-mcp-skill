import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ue_mcp.bridge import TOOLS
from ue_mcp.experience import _validate
from ue_mcp.ik_check import EVAL, evaluate, translations


class IKCheckTests(unittest.TestCase):
    def setUp(self):
        self.calls, self.poses = [], []
        self.inputs = dict(package="/Game/Test/IK", goal="Left", anchors=["ROOT"], target_cm=[5, 2.5, 0])
        self.values = dict(IsPIERunning=False, IsDirty=False, ValidateIKRig={"bIsValid": True, "errors": []},
                           GetBoneForGoal="hand_l", GetNumSolvers=1, IsGoalConnectedToSolver=True,
                           GetSolverEnabled=True)
        self.drift = self.reset = 0
        self.endpoint = [5, 2.5, 0]

    def read(self, group, name, args):
        self.calls.append(name)
        if name != "SolveIKRig":
            return self.values[name]
        self.assertEqual(group, EVAL)
        self.assertEqual(args["iKRig"], {"refPath": "/Game/Test/IK.IK"})
        self.assertEqual(args["inputPose"], {})
        self.poses.append(args["goals"])
        if args["goals"]:
            bones = {"hand_l": self.endpoint, "root": [self.drift, 0, 0]}
        else:
            bones = {"root": [0, 0, 0], "hand_l": [self.reset if len(self.poses) == 3 else 0, 0, 0]}
        return {"boneNames": list(bones), "worldSpacePoses": [
            {"translation": dict(zip("xyz", v))} for v in bones.values()]}

    def check(self, **changes):
        return evaluate(self.read, **(self.inputs | changes))

    def test_pass_with_reordered_transforms_and_two_reference_solves(self):
        result = self.check()
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["target_error_cm"], 0)
        self.assertEqual(result["anchor_drift_cm"], {"ROOT": 0})
        self.assertEqual(self.poses, [[], [dict(name="Left", boneName="hand_l", positionSpace="Component",
                                             position=dict(x=5, y=2.5, z=0), positionAlpha=1, rotationAlpha=0)], []])

    def test_reports_all_failures(self):
        self.drift = self.reset = 1
        result = self.check(target_cm=[200, 200, 200])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["failures"], ["target_missed", "anchor_moved", "baseline_changed"])

    def test_no_op_is_inconclusive(self):
        self.endpoint = [0, 0, 0]
        self.assertEqual(self.check(target_cm=self.endpoint)["status"], "inconclusive")
        self.endpoint = [0.15, 0, 0]
        self.assertEqual(self.check(target_cm=[0.08, 0, 0])["status"], "inconclusive")

    def test_invalid_inputs_never_contact_editor(self):
        for changes in [dict(package="/Game/Test/IK.IK"), dict(target_cm=[True, 2, 3]),
                        dict(target_cm=[float("nan"), 0, 0]), dict(tolerance_cm=float("inf")),
                        dict(goal=" "), dict(anchors=["root", "Root"]), dict(tolerance_cm=False)]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check(**changes)
        self.assertFalse(self.calls)

    def test_reject_unsafe_or_unbound_before_solving(self):
        for key, value in dict(IsPIERunning=True, IsDirty=None, GetNumSolvers=0, GetBoneForGoal="None",
                               ValidateIKRig={"bIsValid": True, "errors": ["bad"]},
                               GetSolverEnabled=False, IsGoalConnectedToSolver=False).items():
            old, self.values[key] = self.values[key], value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check()
            self.values[key] = old
        self.assertFalse(self.poses)

    def test_abort_if_dirty_after_last_pose(self):
        def read(group, name, args):
            if name == "IsDirty" and len(self.poses) == 3:
                return True
            return self.read(group, name, args)
        with self.assertRaisesRegex(ValueError, "dirty"):
            evaluate(read, **self.inputs)

    def test_unknown_anchor_or_target_as_anchor(self):
        for anchor in ["leg", "HAND_L"]:
            with self.assertRaises(ValueError):
                self.check(anchors=[anchor])
        self.assertEqual(self.poses, [[], []])

    def test_ambiguous_or_incomplete_pose(self):
        valid = {"translation": dict(x=0, y=1, z=2)}
        for names, poses in [(["root"], []), (["a", "A"], [valid, valid]), (["root"], [{}])]:
            with self.assertRaises(ValueError):
                translations({"boneNames": names, "worldSpacePoses": poses})

    def test_mcp_allows_integer_and_float_but_rejects_boolean(self):
        tool = next(t for t in TOOLS if t["name"] == "ue_ik_check")
        self.assertTrue(tool["annotations"]["readOnlyHint"])
        args = dict(self.inputs, task_id="probe", instance="editor")
        _validate(args, tool["inputSchema"])
        with self.assertRaises(ValueError):
            _validate(dict(args, target_cm=[0, True, 0]), tool["inputSchema"])
