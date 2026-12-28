from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ue_mcp import asset_watch as watch
from ue_mcp.instances import InstanceError, Store
from test_universal import initialized


class SourceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.file = self.root / "source.png"
        self.spec = {"source": "source.png", "package": "/Game/Test/T"}
        self.sample = watch.Source(self.root, **self.spec).sample

    def test_debounce_and_coalesce(self):
        self.file.write_bytes(b"a")
        self.assertIsNone(self.sample())
        self.file.write_bytes(b"ab")
        self.assertIsNone(self.sample())
        self.assertEqual(self.sample(), "created")
        other = self.root / "export.tmp"
        other.write_bytes(b"ab")
        other.replace(self.file)
        self.assertIsNone(self.sample())
        self.assertIsNone(self.sample())
        self.file.write_bytes(b"replacement")
        self.assertIsNone(self.sample())
        self.assertEqual(self.sample(), "modified")
        self.file.unlink()
        self.assertIsNone(self.sample())
        self.assertEqual(self.sample(), "deleted")
        self.assertIsNone(self.sample())

    def test_transient_gap_is_not_deletion(self):
        self.file.write_bytes(b"a")
        sample = watch.Source(self.root, **self.spec).sample
        self.file.unlink()
        self.assertIsNone(sample())
        self.file.write_bytes(b"a")
        self.assertIsNone(sample())
        self.assertIsNone(sample())

    def test_unreadable_is_distinct_and_reported_once(self):
        with patch.object(watch, "stamp", side_effect=PermissionError("locked")):
            self.assertEqual(self.sample(), "unreadable")
            self.assertIsNone(self.sample())
        self.assertEqual(self.sample(), "readable")

    def test_rejects_escape_and_binary_packages(self):
        for src, package in (("../escape.png", "/Game/T"), ("T.uasset", "/Game/T"),
                             ("T.umap", "/Game/T"), ("src.png", "/Game/../Bad")):
            with self.assertRaises(ValueError):
                watch.Source(self.root, src, package)


class JournalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / "Demo.uproject"
        self.project.write_text("{}")
        self.store = Store(self.root / "state")
        self.addCleanup(self.store.close)
        self.key = ("demo", self.store.register("demo", self.project)["project"])
        self.session = initialized(self.store.root)
        self.addCleanup(self.session.close)
        self.spec = {"source": "src.png", "package": "/Game/Probe"}
        interval = patch.object(watch, "INTERVAL", .03)
        interval.start()
        self.addCleanup(interval.stop)

    def action(self, action, **kwargs):
        return self.session.invoke("ue_asset_watch", {"instance": "demo", "action": action, **kwargs})

    def start(self):
        return self.action("start", files=[self.spec], seconds=30)

    def publish(self, n=1):
        watch._publish(self.store, *self.key, [("src.png", "/Game/Probe", "modified")] * n, "stopped")

    def test_real_session_watch_and_reconnect(self):
        self.assertEqual(self.start()["status"], "running")
        other = initialized(self.store.root)
        self.addCleanup(other.close)
        with self.assertRaises(InstanceError):
            other.invoke("ue_asset_watch", {"action": "stop", "instance": "demo"})
        with self.assertRaises(InstanceError):
            other.invoke("ue_asset_watch", {"action": "start", "instance": "demo", "files": [self.spec]})
        (self.root / "src.png").write_bytes(b"version one")
        until = time.monotonic() + 4
        while not self.action("report")["events"] and time.monotonic() < until:
            time.sleep(.04)
        self.session.close()
        data = other.invoke("ue_asset_watch", {"action": "report", "instance": "demo"})
        self.assertEqual(data["status"], "stopped")
        self.assertEqual([e["kind"] for e in data["events"]], ["created"])
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM leases").fetchone()[0], 0)

    def test_bounded_retention_and_project_rebinding(self):
        self.start()
        self.action("stop")
        self.publish(watch.LIMIT + 4)
        result = self.action("report")
        self.assertEqual(len(result["events"]), watch.LIMIT)
        self.assertTrue(result["truncated"])
        self.assertGreater(result["dropped_through"], 0)
        tail = self.action("report", after=result["events"][-2]["id"])
        self.assertEqual(tail["events"], result["events"][-1:])
        self.assertFalse(tail["truncated"])
        new = self.root / "Other.uproject"
        new.write_text("{}")
        self.store.register("demo", new)
        self.assertEqual(self.action("report")["events"], [])

    def test_only_delivered_events_are_acknowledged(self):
        self.start()
        self.action("stop")
        self.publish()
        with (patch("ue_mcp.bridge.process_identity", return_value={"pid": 1}),
              patch("ue_mcp.bridge.asset_review.asset_review", return_value={"items": []}),
              patch.object(self.session, "handoff", return_value={"status": "marked"})):
            task = self.session.invoke("ue_begin_task", {"instance": "demo", "track_changes": True})
            delivered = task["source_changes"]["events"]
            self.assertEqual(len(delivered), 1)
            self.publish()
            self.session.invoke("ue_finish_task", {"task_id": task["task_id"]})
            remaining = self.action("report")["events"]
            self.assertEqual(len(remaining), 1)
            self.assertGreater(remaining[0]["id"], delivered[0]["id"])

    def test_failed_or_partial_review_retains_only_unchecked_events(self):
        self.start()
        self.action("stop")
        self.publish(2)
        with (patch("ue_mcp.bridge.process_identity", return_value={"pid": 1}),
              patch.object(self.session, "handoff", return_value={"status": "marked"}),
              patch("ue_mcp.bridge.asset_review.asset_review") as review):
            review.side_effect = InstanceError("offline")
            task = self.session.invoke("ue_begin_task", {"instance": "demo", "track_changes": True})
            self.assertEqual(task["asset_review"]["status"], "unavailable")
            self.session.invoke("ue_finish_task", {"task_id": task["task_id"]})
            first, second = self.action("report")["events"]
            review.side_effect = None
            review.return_value = {"items": [{"status": "play_active", "event_id": first["id"]},
                                             {"status": "current", "event_id": second["id"]}]}
            task = self.session.invoke("ue_begin_task", {"instance": "demo", "track_changes": True})
            self.session.invoke("ue_finish_task", {"task_id": task["task_id"]})
            self.assertEqual(self.action("report")["events"], [first])

    def test_interrupted_task_keeps_events(self):
        self.start()
        self.action("stop")
        self.publish()
        with (patch("ue_mcp.bridge.process_identity", return_value={"pid": 1}),
              patch("ue_mcp.bridge.asset_review.asset_review", return_value={"items": []}),
              patch.object(self.session, "handoff", return_value={"status": "unavailable"})):
            self.session.invoke("ue_begin_task", {"instance": "demo", "track_changes": True})
            self.session.close()
        self.assertEqual(len(watch.report(self.store, "demo")["events"]), 1)

    def test_rejects_invalid_duration_and_duplicate_sources(self):
        with self.assertRaises(ValueError):
            self.action("start", seconds=0, files=[self.spec])
        with self.assertRaises(InstanceError):
            self.action("start", files=[self.spec, self.spec])
        self.assertEqual(self.action("report")["status"], "inactive")

    def test_wait_returns_on_first_event_without_consuming_it(self):
        self.start()
        (self.root / "src.png").write_bytes(b"one")
        event = self.action("report", wait_seconds=3)["events"][0]
        self.assertEqual(event["kind"], "created")
        self.assertEqual(self.action("report")["events"], [event])
        self.assertEqual(self.action("report", after=event["id"])["events"], [])
        with self.assertRaises(ValueError):
            self.action("report", wait_seconds=16)
