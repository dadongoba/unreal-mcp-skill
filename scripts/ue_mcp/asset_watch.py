"""Session-scoped, editor-independent monitoring for explicitly selected source files."""
from pathlib import Path
import re
import sqlite3
import threading
import time

from .asset_refresh import fingerprint, stamp
from .instances import InstanceError, Store

LIMIT = 64
INTERVAL = 1.0


def _tables(store):
    store.db.execute("""CREATE TABLE IF NOT EXISTS source_events(
        id INTEGER PRIMARY KEY AUTOINCREMENT, instance TEXT, project TEXT,
        source TEXT, package TEXT, kind TEXT, observed INTEGER)""")
    store.db.execute("""CREATE TABLE IF NOT EXISTS source_watches(
        instance TEXT PRIMARY KEY, project TEXT, status TEXT, updated INTEGER,
        expires INTEGER, files INTEGER, dropped INTEGER)""")


def report(store, instance, after=0, wait_seconds=0):
    if type(after) is not int or not 0 <= after < 2 ** 63:
        raise ValueError("Use a nonnegative event ID")
    if type(wait_seconds) is not int or not 0 <= wait_seconds <= 15:
        raise ValueError("Wait must be 0–15 seconds")
    project = store.resolve(instance)["project"]
    _tables(store)
    deadline = time.monotonic() + wait_seconds
    while True:
        data = _read(store, instance, project, after)
        left = deadline - time.monotonic()
        if data["events"] or data["status"] != "running" or left <= 0:
            return data
        time.sleep(min(.25, left))


def _read(store, instance, project, after):
    with store.transaction():
        if store.resolve(instance)["project"] != project:
            raise InstanceError("Project registration changed during the watch report")
        row = store.db.execute("SELECT status, updated, expires, files, dropped AS dropped_through FROM source_watches "
                               "WHERE instance=? AND project=?", (instance, project)).fetchone()
        if row is None:
            return {"status": "inactive", "events": []}
        result = dict(row)
        result["truncated"] = result["dropped_through"] > after
        result["events"] = [dict(r) for r in store.db.execute(
            "SELECT id,source,package,kind,observed FROM source_events "
            "WHERE instance=? AND project=? AND id>? ORDER BY id", (instance, project, after))]
    if result["status"] == "running" and time.time() - result["updated"] > 15:
        result["status"] = "stale"
    return result


def acknowledge(store, instance, project, through, keep=()):
    """Only remove entries already delivered. Later exports belong to the next task."""
    with store.transaction():
        query = "DELETE FROM source_events WHERE instance=? AND project=? AND id<=?"
        if keep:
            query += " AND id NOT IN (" + ",".join("?" for _ in keep) + ")"
        store.db.execute(query, (instance, project, through, *keep))
        store.db.execute("UPDATE source_watches SET dropped=0 WHERE instance=? AND project=? "
                         "AND dropped<=?", (instance, project, through))


def _publish(store, instance, project, events, status):
    key = (instance, project)
    now = int(time.time())
    with store.transaction():
        store.db.executemany("INSERT INTO source_events(instance,project,source,package,kind,observed) "
                             "VALUES(?,?,?,?,?,?)", [(*key, *event, now) for event in events])
        if events:
            excess = store.db.execute("SELECT id FROM source_events WHERE instance=? AND project=? "
                                      "ORDER BY id DESC LIMIT 1 OFFSET ?", (*key, LIMIT)).fetchone()
            if excess:
                store.db.execute("DELETE FROM source_events WHERE instance=? AND project=? AND id<=?",
                                 (*key, excess[0]))
                store.db.execute("UPDATE source_watches SET dropped=? WHERE instance=? AND project=?",
                                 (excess[0], *key))
        store.db.execute("UPDATE source_watches SET status=?,updated=? WHERE instance=? AND project=?",
                         (status, now, *key))


class Source:
    def __init__(self, root, source, package):
        self.path = root / source
        if (not self.path.is_relative_to(root) or ".." in self.path.parts
                or self.path.suffix.lower() in ("", ".uasset", ".umap")
                or not re.fullmatch(r"/Game/(?:\w+/)*\w+", package)):
            raise ValueError("Expected a project source file and a /Game package without object suffix")
        self.source = self.path.relative_to(root).as_posix()
        self.package = package
        self.previous = self._stat()
        self.digest = self._hash(self.previous)
        self.pending = self.previous
        self.failed = False

    def _stat(self):
        if self.path.resolve() != self.path:
            raise ValueError("Watch paths cannot pass through symbolic links")
        try:
            info = stamp(self.path)
        except FileNotFoundError:
            return None
        if not self.path.is_file():
            raise ValueError("Expected a regular file")
        return info

    def _hash(self, expected):
        if expected is None:
            return None
        digest, _, actual = fingerprint(self.path)
        if expected != actual:
            raise ValueError("Source changed during sampling")
        return digest

    def sample(self):
        try:
            current = self._stat()
            if current != self.pending:
                self.pending = current
                return None
            if current == self.previous and not self.failed:
                return None
            digest = self._hash(current)
        except (OSError, ValueError, RuntimeError):
            if not self.failed:
                self.failed = True
                return "unreadable"
            return None
        old, recovered = self.digest, self.failed
        self.previous, self.digest, self.failed = current, digest, False
        if old == digest:
            return "readable" if recovered else None
        return "deleted" if digest is None else "created" if old is None else "modified"


class Watch:
    def __init__(self, store, instance, files, seconds=900):
        if type(seconds) is not int or not 1 <= seconds <= 3600:
            raise ValueError("Watch duration must be 1–3600 seconds")
        if not files or len(files) > 16:
            raise ValueError("Supply 1–16 source and package mappings")
        self.instance = instance
        self.project = store.resolve(instance)["project"]
        self.root = store.root
        self.seconds = seconds
        self.files = files
        self.cancel = threading.Event()
        self.ready = threading.Event()
        self.error = None
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()
        if not self.ready.wait(30):
            self.cancel.set()
            raise InstanceError("Source watch could not establish a baseline in 30 seconds")
        if self.error:
            raise InstanceError(self.error)

    def stop(self):
        self.cancel.set()
        self.thread.join(timeout=5)
        if self.thread.is_alive():
            raise InstanceError("Source watch is still stopping")

    def _run(self):
        try:
            store = Store(self.root)
            try:
                with store.file_lock("asset-watch:" + self.instance):
                    self._monitor(store)
            finally:
                store.close()
        except (InstanceError, OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            self.error = str(error)
        finally:
            self.ready.set()

    def _monitor(self, store):
        project = Path(self.project)
        if store.resolve(self.instance)["project"] != self.project or not project.is_file():
            raise InstanceError("Registered project is no longer available")
        sources = [Source(project.parent, **item) for item in self.files]
        if len({item.path for item in sources}) != len(sources):
            raise ValueError("Supply each source only once")
        if self.cancel.is_set():
            return
        _tables(store)
        key = (self.instance, self.project)
        start = int(time.time())
        with store.transaction():
            if store.resolve(self.instance)["project"] != self.project:
                raise InstanceError("Project registration changed")
            store.db.execute("DELETE FROM source_events WHERE instance=? AND project<>?", key)
            store.db.execute("INSERT OR REPLACE INTO source_watches VALUES(?,?,?,?,?,?,"
                             "COALESCE((SELECT dropped FROM source_watches WHERE instance=? AND project=?),0))",
                             (*key, "running", start, start + self.seconds, len(sources), *key))
        self.ready.set()
        end = time.monotonic() + self.seconds
        heartbeat = time.monotonic()
        status = "failed"
        try:
            while not self.cancel.wait(INTERVAL):
                if store.resolve(self.instance)["project"] != self.project or not project.is_file():
                    status = "project_changed"
                    break
                events = []
                for item in sources:
                    if self.cancel.is_set():
                        break
                    kind = item.sample()
                    if kind:
                        events.append((item.source, item.package, kind))
                now = time.monotonic()
                if events or now - heartbeat >= 5:
                    _publish(store, *key, events, "running")
                    heartbeat = now
                if now >= end:
                    status = "expired"
                    break
            else:
                status = "stopped"
        finally:
            _publish(store, *key, [], status)
