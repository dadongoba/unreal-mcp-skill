"""Review current source revisions in one managed, read-only UE session."""
from collections import Counter
import os
import time

from . import asset_watch
from .asset_impact import preview, referencers
from .asset_refresh import APP, ASSET, asset_session, fingerprint, inspect, paths, stamp
from .transport import ToolError

READS = {(APP, "IsPIERunning"), (ASSET, "Exists"), (ASSET, "IsDirty"),
         (ASSET, "GetAssetClass"), (ASSET, "GetAssetTags"), (ASSET, "GetReferencers")}
DEFERRED = {"play_active", "registry_pending", "read_error", "source_unstable", "budget_exceeded"}


def _group(project, files):
    """Keep the latest observation per mapping, including the ID used for acknowledgement."""
    latest = {}
    root = os.path.dirname(os.path.abspath(project))
    for item in files:
        source = os.path.normcase(os.path.normpath(os.path.join(root, item["source"])))
        key = (source, item["package"].casefold())
        latest[key] = item
    counts = Counter(key[1] for key in latest)
    for (_, package), item in latest.items():
        row = {"source": item["source"], "package": item["package"]}
        if "id" in item:
            row["event_id"] = item["id"]
        if counts[package] > 1:
            row["status"] = "mapping_conflict"
        yield row


def check_batch(invoke, project, files, *, automatic=False, truncated=False):
    def read(group, name, args):
        if (group, name) not in READS:
            raise ValueError("Only asset inspection calls are permitted")
        return invoke(group, name, args)

    rows = list(_group(project, files))
    # Bound extra work at task entry. Explicit reviews can inspect larger exports.
    remaining = 256 * 1024 * 1024
    deadline = time.monotonic() + 15
    playing = False
    for row in rows:
        if "status" in row:
            continue
        if playing:
            row["status"] = "play_active"
            continue
        try:
            target, src = paths(project, row["package"], row["source"])
        except FileNotFoundError:
            row["status"] = "source_missing"
            continue
        except (OSError, ValueError, RuntimeError) as error:
            row.update(status="read_error", reason=str(error)[:240])
            continue
        try:
            size = src.stat().st_size
            if automatic and (size > remaining or time.monotonic() >= deadline):
                row["status"] = "budget_exceeded"
                continue
            remaining -= size
            version = fingerprint(src)
            result = inspect(read, row["package"], target, src, version, None)
            if result["status"] == "changed":
                try:
                    result["direct_referencers"] = preview(referencers(read, row["package"]), 5)
                except (ToolError, ValueError) as error:
                    result["direct_referencers"] = {"status": "unavailable", "reason": str(error)[:240]}
            if stamp(src) != version[2]:
                row["status"] = "source_unstable"
                continue
            row.update(result)
            playing = result["status"] == "play_active"
        except (OSError, ValueError, ToolError) as error:
            row.update(status="read_error", reason=str(error)[:240])
    counts = Counter(row["status"] for row in rows)
    deferred = sum(counts[key] for key in DEFERRED)
    return {"status": "partial" if truncated or deferred else "reviewed",
            "truncated": truncated, "observations": len(files), "unique": len(rows),
            "counts": dict(counts), "deferred": deferred, "items": rows}


def asset_review(store, instance, task_id, files=None, *, pending=None):
    if files is not None and not 1 <= len(files) <= 16:
        raise ValueError("Supply 1–16 explicit source and package mappings")
    automatic = pending is not None
    if files is None:
        if pending is None:
            pending = asset_watch.report(store, instance)
        files = pending["events"]
    with asset_session(store, instance, task_id, timeout=15) as (invoke, _, project, _binding):
        return check_batch(invoke, project, files, automatic=automatic,
                           truncated=bool(pending and pending.get("truncated")))
