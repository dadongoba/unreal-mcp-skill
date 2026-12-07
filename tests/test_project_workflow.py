import contextlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ue_mcp.instances import InstanceError
from ue_mcp.packages import ROOT, package_files
from ue_mcp.transport import TransportError
from ue_project import affected, automation_report, verify
import ue_tune


class ProjectWorkflowTests(unittest.TestCase):
    def test_asset_impact_returns_shortest_distance_without_cycles(self):
        data = {"scope": "saved packages", "dependencies": {
            "/Game/Base": ["/Game/Door"], "/Game/Door": ["/Game/Base"],
            "/Game/Level": ["/Game/Base", "/Game/Door"], "/Game/World": ["/Game/Level"]}}
        result = affected(data, "/Game/Base")
        self.assertEqual(result["direct_dependencies"], ["/Game/Door"])
        self.assertEqual(result["referencers"], [
            {"package": "/Game/Door", "depth": 1}, {"package": "/Game/Level", "depth": 1},
            {"package": "/Game/World", "depth": 2}])

    def test_report_requires_success_and_distinguishes_original_events_from_replay(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            log = root / "ue.log"
            report = root / "index.json"
            name = "Project.AgentWorkflow.DoorOverlap"
            report.write_text(json.dumps({"tests": [{"fullTestPath": name, "state": "Success"}]}), encoding="utf-8")
            lines = []
            for phase in ("initial_closed", "opened", "closed"):
                payload = json.dumps({"scenario": "door_overlap", "phase": phase})
                lines += ["LogTemp: Display: AGENT_UE_EVENT " + payload,
                          "LogAutomationController: LogTemp: AGENT_UE_EVENT " + payload + " [log]"]
            log.write_text("\n".join(lines), encoding="utf-8")
            self.assertTrue(automation_report(report, log, name, door=True)["passed"])
            self.assertFalse(automation_report(report, log, "MissingTest", door=True)["passed"])
            self.assertFalse(automation_report(root / "missing.json", log)["passed"])

    def test_editor_exit_zero_does_not_mask_failed_automation(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "report"
            name = "Project.AgentWorkflow.DoorOverlap"
            args = SimpleNamespace(filter=name, report_dir=output, editor="fixture", log=root / "ue.log",
                                   render=False, trace=False, door=False)

            def fail_in_editor(*unused):
                args.log.touch()
                (output / "index.json").write_text(json.dumps({"tests": [
                    {"fullTestPath": name, "state": "Fail", "entries": [
                        {"event": {"type": "Error", "message": "fixture failed"}, "lineNumber": 7}]}]}),
                    encoding="utf-8")
                return 0

            with patch("ue_project.run", side_effect=fail_in_editor), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(verify(None, args, "fixture"), 1)
            receipt = json.loads((output / "agent-result.json").read_text(encoding="utf-8"))
            self.assertFalse(receipt["passed"])
            self.assertEqual(receipt["tests"][0]["errors"][0]["line"], 7)

    def test_portable_package_contains_project_tools_and_plugin_source(self):
        names = {p.relative_to(ROOT).as_posix() for p in package_files(ROOT)}
        self.assertTrue({"scripts/ue_project.py", "scripts/ue_tune.py", "scripts/py/export_project_index.py",
                         "integrations/AgentWorkflow/AgentWorkflow.uplugin",
                         "integrations/AgentWorkflow/Source/AgentWorkflow/Private/AgentWorkflowDoorTest.cpp",
                         "integrations/BuildGraph/AgentWorkflow.xml"}.issubset(names))


class RemoteControlWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.profile = {"project": "Project.uproject"}
        self.identity = {"pid": 3, "started": "start", "project": "Project.uproject"}
        self.args = SimpleNamespace(instance="project", task_id="task", port=30010, preset="Demo",
                                    property="Intensity", expect=1.0, value=2.0)
        identity = self.identity
        profile = self.profile

        class Store:
            def resolve(self, instance):
                return profile

            @contextlib.contextmanager
            def write_guard(self, selected, task_id):
                yield identity

        self.store = Store()

    def test_tuning_refuses_a_listener_owned_by_another_editor(self):
        with (patch("ue_tune.process_identity", return_value={**self.identity, "pid": 4}),
              patch("ue_tune.request") as send):
            with self.assertRaises(InstanceError):
                ue_tune.operate(self.store, self.args)
            send.assert_not_called()

    def test_tuning_requires_matching_readback_from_same_object(self):
        before = {"ObjectPath": "/Game/Before", "PropertyValue": 1.0}
        after = {"ObjectPath": "/Game/After", "PropertyValue": 2.0}
        with (patch("ue_tune.process_identity", return_value=self.identity),
              patch("ue_tune.binding", side_effect=[before, after]), patch("ue_tune.request") as send):
            with self.assertRaises(TransportError):
                ue_tune.operate(self.store, self.args)
            send.assert_called_once_with(30010, "/remote/preset/Demo/property/Intensity",
                                         {"PropertyValue": 2.0, "GenerateTransaction": True})


if __name__ == "__main__":
    unittest.main()
