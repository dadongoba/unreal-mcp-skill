"""Compare bounded native UE undo history across managed tasks, without a daemon."""
import hashlib
import json
import time

from .backends import discover
from .instances import InstanceError, process_identity
from .native import unpack
from .transport import Client
from .version_router import require_ue59

HISTORY = "EditorToolset.UndoHistoryToolset"
APP = "EditorToolset.EditorAppToolset"
LEVEL = "EditorToolset.LevelToolset"
WINDOW = 16
OBJECTS = 6
STATE = {"level": (LEVEL, "GetCurrentLevel"), "actors": (APP, "GetSelectedActors"),
         "assets": (APP, "GetSelectedAssets")}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def recent(invoke):
    rows = invoke(HISTORY, "GetRecentTransactions", {"count": WINDOW + 1, "offset": 0})
    if not isinstance(rows, list) or any(not isinstance(r, dict) or not isinstance(
            r.get("transactionId"), str) or not r["transactionId"] for r in rows):
        raise ValueError("Invalid UE transaction history")
    ids = [row["transactionId"] for row in rows]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate UE transaction IDs")
    return ids


def editor_state(invoke):
    playing = invoke(APP, "IsPIERunning", {})
    if type(playing) is not bool:
        raise ValueError("Invalid PIE state")
    # GetCurrentLevel is unavailable during PIE, even for read-only handoffs.
    state = {"playing": playing}
    if playing:
        return state
    state.update({key: invoke(group, name, {}) for key, (group, name) in STATE.items()})
    if (not isinstance(state["level"], str)
            or not isinstance(state["actors"], list) or not isinstance(state["assets"], list)):
        raise ValueError("Unexpected editor state")
    actors = [a.get("refPath") if isinstance(a, dict) else None for a in state["actors"]]
    if any(not isinstance(v, str) for v in actors + state["assets"]):
        raise ValueError("Invalid editor selection")
    state["actors"] = sorted(actors)
    state["assets"].sort()
    return state


def capture(invoke, marking):
    state = editor_state(invoke)
    if state["playing"]:
        return {}, state, False
    ids = recent(invoke)
    details = {}
    for tx in ids[:WINDOW]:
        info = invoke(HISTORY, "GetTransactionDetails",
                      {"transactionId": tx, "maxObjects": 0 if marking else OBJECTS})
        if not isinstance(info, dict) or type(info.get("bIsUndone")) is not bool:
            raise ValueError("Invalid transaction details")
        details[tx] = info
    if recent(invoke) != ids:
        raise ValueError("History changed during capture. Sample again")
    # Undo/redo moves the boundary without necessarily changing any IDs.
    boundary = sum(info["bIsUndone"] for info in details.values())
    for index, (tx, info) in enumerate(details.items()):
        if info["bIsUndone"] != (index < boundary):
            raise ValueError("Undo state moved during capture. Sample again")
        if index in (boundary - 1, boundary):
            check = invoke(HISTORY, "GetTransactionDetails", {"transactionId": tx, "maxObjects": 0})
            if not isinstance(check, dict) or check.get("bIsUndone") is not info["bIsUndone"]:
                raise ValueError("Undo state changed during capture. Sample again")
    return details, state, len(ids) > WINDOW


def checkpoint(details, state):
    # Keep no labels, raw selections, object paths or property values in the mark.
    return {"transactions": {tx: d["bIsUndone"] for tx, d in details.items()},
            "state": {key: digest(value) for key, value in state.items()},
            "marked_at": int(time.time())}


def compare(previous, details, state, older):
    old = previous["transactions"]
    ids = list(details)
    retained = [tx for tx in ids if tx in old]
    # The newest events should be a prefix followed by the old history.
    # A missing anchor can mean a new branch, buffer eviction or a level reset.
    prefix = len(ids) - len(retained)
    gap = (ids[prefix:] != list(old)[:len(retained)] or
           (len(retained) < len(old) and not older) or
           (not retained and (bool(old) or older)))
    events = []
    for tx, info in details.items():
        undone = info["bIsUndone"]
        if old.get(tx) == undone:
            continue
        change = ("undone" if undone else "redone") if tx in old else "newly_observed"
        objects = info.get("modifiedObjects")
        total = info.get("totalModifiedObjects")
        if not isinstance(objects, list) or type(total) is not int or total < len(objects):
            raise ValueError("Invalid modified object count")
        events.append({"transactionId": tx, "change": change, "undone": undone,
                       "label": info.get("label"), "context": info.get("context"),
                       "primaryObject": info.get("primaryObject"), "totalModifiedObjects": total,
                       "objectsTruncated": total > OBJECTS or total > len(objects),
                       "modifiedObjects": objects[:OBJECTS]})
    changed = {}
    for key, value in state.items():
        if digest(value) != previous["state"].get(key):
            changed[key] = ({"count": len(value), "paths": value[:20], "truncated": len(value) > 20}
                            if isinstance(value, list) else value)
    return {"status": "partial" if gap else "compared", "marked_at": previous["marked_at"],
            "historyGap": bool(gap), "olderHistoryOutsideWindow": older,
            "transactionsNewestFirst": events, "stateChanges": changed,
            "attribution": "unknown", "window": WINDOW}


def editor_changes(store, instance, task_id, action):
    if action not in ("mark", "report"):
        raise ValueError("Expected mark or report")
    profile = store.resolve(instance)
    with store.write_guard(profile, task_id) as identity:
        require_ue59(profile, identity)
        store.db.execute("CREATE TABLE IF NOT EXISTS editor_marks("
                         "instance TEXT PRIMARY KEY, generation TEXT, snapshot TEXT)")
        generation = digest(identity)
        if action == "report":
            row = store.db.execute("SELECT generation,snapshot FROM editor_marks WHERE instance=?",
                                   (instance,)).fetchone()
            if not row or row["generation"] != generation:
                return {"status": "needs_mark", "reason": "editor_changed" if row else "no_baseline"}
            previous = json.loads(row["snapshot"])

        def verify():
            if process_identity(profile["url"], profile["project"]) != identity:
                raise InstanceError("Editor changed during history capture")
            store.verify_task(profile, task_id, identity)

        # One bounded read-only batch under the task lock. No arbitrary tool names.
        with Client(profile["url"], timeout=15) as client:
            caps = discover(client, profile.get("backend", "epic-toolsets"))
            if caps["backend"] != "epic-toolsets" or not any(
                    t["name"] == "describe_tools" for t in caps["tools"]):
                raise ValueError("Native Epic tool discovery required for undo history")
            verify()
            def invoke(group, name, args):
                return unpack(client.call(name, args, group))
            details, state, older = capture(invoke, action == "mark")
            verify()

        if state["playing"]:
            return {"status": "play_active", "playing": True, "marked": False}
        if action == "report":
            return compare(previous, details, state, older)
        mark = checkpoint(details, state)
        with store.transaction():
            store.db.execute("INSERT OR REPLACE INTO editor_marks VALUES(?,?,?)",
                             (instance, generation, json.dumps(mark)))
        return {"status": "marked", "marked_at": mark["marked_at"], "tracked": len(details),
                "olderHistoryOutsideWindow": older, "window": WINDOW}
