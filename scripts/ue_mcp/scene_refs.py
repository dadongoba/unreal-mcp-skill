"""Read structured UE 5.9 references without returning unrelated editor properties."""
import json
import re

from .asset_refresh import APP
from .changes import HISTORY, WINDOW, digest, recent
from .transport import ToolError

LEVEL = "EditorToolset.LevelToolset"
ACTOR = "EditorToolset.ActorToolset"
MAX_EVIDENCE = 8


def parse_cursor(token):
    match = re.fullmatch(r"v1\.([1-9][0-9]{0,8})\.([0-9]{1,9})\.([01])\.([0-9a-f]{64})",
                         token if isinstance(token, str) else "")
    if not match or int(match[2]) > int(match[1]):
        raise ValueError("Invalid scene_cursor. Restart without a cursor")
    return int(match[1]), int(match[2]), bool(int(match[3]))


def cursor(snapshot, offset, inspected, incomplete):
    prefix = f"v1.{offset}.{inspected}.{int(incomplete)}"
    return prefix + "." + digest([snapshot, prefix])


def history_stamp(read):
    """Recent IDs alone cannot distinguish undo from redo. Locate the boundary."""
    try:
        ids = recent(read)[:WINDOW]
        lo, hi = 0, len(ids)
        while lo < hi:
            mid = (lo + hi) // 2
            info = read(HISTORY, "GetTransactionDetails", {"transactionId": ids[mid], "maxObjects": 0})
            if not isinstance(info, dict) or type(info.get("bIsUndone")) is not bool:
                raise ValueError("Invalid undo state")
            if info["bIsUndone"]:
                lo = mid + 1
            else:
                hi = mid
        return ids, lo
    except ToolError:
        # Some projects expose Actor reads without the optional history toolset.
        return None


def candidates(read, mode, chains):
    def paths(rows, key):
        if not isinstance(rows, list):
            raise ValueError("Invalid Actor list")
        result = {}
        for row in rows:
            path = row.get(key) if isinstance(row, dict) else None
            if not isinstance(path, str) or not path.startswith("/"):
                raise ValueError("Invalid Actor path")
            result[path] = row
        return result

    selected = paths(read(APP, "GetSelectedActors", {}), "refPath")
    if mode == "selection":
        return selected
    loaded = paths(read(LEVEL, "FindActors", {"filter": {"bLoadedOnly": True}}), "actorPath")

    def priority(path):
        cls = loaded[path].get("class")
        ref = cls.get("refPath") if isinstance(cls, dict) else None
        package = ref.split(".", 1)[0].casefold() if isinstance(ref, str) else ""
        return (path not in selected, package not in chains,
                ref != "/Script/Engine.StaticMeshActor", path.casefold())

    return {path: {**{k: loaded[path].get(k) for k in ("instanceGuid", "guid", "class", "label")},
                   "selected": path in selected} for path in sorted(loaded, key=priority)}


def references(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "refPath" and isinstance(child, str):
                yield child
            else:
                yield from references(child)
    elif isinstance(value, list):
        for child in value:
            yield from references(child)


def actor_refs(raw):
    if not isinstance(raw, str):
        raise ValueError("Missing canonical Actor JSON")
    state = json.loads(raw)
    if not isinstance(state, dict) or not isinstance(state.get("components"), dict):
        raise ValueError("Invalid canonical Actor state")
    for component, obj in [(None, state), *state["components"].items()]:
        if (not isinstance(obj, dict) or not isinstance(obj.get("class"), str)
                or not isinstance(obj.get("properties"), dict)):
            raise ValueError("Invalid Actor or component data")
        yield component, "class", obj["class"]
        # Each property is a separate JSON string. Never match free text or labels.
        for name, encoded in obj["properties"].items():
            if not isinstance(encoded, str):
                raise ValueError("Invalid canonical property")
            for ref in references(json.loads(encoded)):
                yield component, name, ref


def check_editor(read):
    if read(APP, "IsPIERunning", {}) is not False:
        raise ValueError("play_active")


def _read_page(read, paths, actors, chains, hits, errors):
    inspected = 0
    truncated = False
    before_hits, before_errors = len(hits), len(errors)
    for path in paths:
        check_editor(read)
        evidence = []
        seen = set()
        try:
            raw = read(ACTOR, "GetCanonicalActorState", {"actor": {"refPath": path}})
            for component, prop, ref in actor_refs(raw):
                chain = chains.get(ref.split(".", 1)[0].casefold())
                if not chain or (component, prop, ref) in seen:
                    continue
                if len(evidence) == MAX_EVIDENCE:
                    truncated = True
                    break
                seen.add((component, prop, ref))
                evidence.append(dict(component=component, property=prop, ref=ref,
                                     kind="direct" if len(chain) == 1 else "via_registry", chain=chain))
            inspected += 1
        except (ToolError, ValueError, RecursionError) as error:
            errors.append({"actor": path, "reason": str(error)[:240]})
            continue
        if evidence:
            hits.append(dict(actor=path, label=actors[path].get("label"), evidence=evidence))
    return dict(attempted=len(paths), inspected=inspected, matched=len(hits) - before_hits,
                failed=len(errors) - before_errors, evidence_truncated=truncated)


def inspect_scene(read, chains, mode, limit, token=None, *, context=None, pages=1, verify_registry=None):
    hits, errors, batches = [], [], []
    report = dict(mode=mode, actor_limit=limit, total=None, inspected=0, matches=hits, pages=batches,
                  errors=errors, truncated=False, status="partial", next_cursor=None)
    try:
        check_editor(read)
        level = read(LEVEL, "GetCurrentLevel", {})
        if not isinstance(level, str) or not level:
            raise ValueError("Missing current level")
        report["level"] = level
        history = history_stamp(read)
        report["history_checked"] = history is not None
        actors = candidates(read, mode, chains)
        report["total"] = len(actors)
        # Include ordering explicitly because digest() sorts mapping keys.
        snapshot = digest([context, mode, chains, level, history, list(actors.items())])
        start, previous, gaps = parse_cursor(token) if token is not None else (0, 0, False)
        if token is not None and (start >= len(actors) or token != cursor(snapshot, start, previous, gaps)):
            raise ValueError("stale_cursor")
        paths = list(actors)
        end = start
        report.update(offset=start, previous_incomplete=gaps)
        for index in range(pages):
            page = _read_page(read, paths[end:end + limit], actors, chains, hits, errors)
            page["offset"] = end
            end += page["attempted"]
            check_editor(read)
            # Recheck the graph once for a combined scan, before the final scene check.
            if index and (index + 1 == pages or end == len(paths)) and verify_registry:
                verify_registry()
                check_editor(read)
            if read(LEVEL, "GetCurrentLevel", {}) != level:
                raise ValueError("level_changed")
            current = candidates(read, mode, chains)
            if current != actors or list(current) != paths or history_stamp(read) != history:
                raise ValueError("scene_changed")
            check_editor(read)
            if page["attempted"]:
                batches.append(page)
            if end == len(paths):
                break

        inspected = sum(p["inspected"] for p in batches)
        truncated = any(p["evidence_truncated"] for p in batches)
        incomplete = gaps or bool(errors) or truncated
        direct = sum(any(e["kind"] == "direct" for e in hit["evidence"]) for hit in hits)
        report.update(inspected=inspected, inspected_total=previous + inspected, remaining=len(actors) - end,
                      matched=len(hits), direct_actors=direct, indirect_only_actors=len(hits) - direct,
                      evidence_truncated=truncated, truncated=truncated or end < len(actors))
        if end < len(actors):
            report["next_cursor"] = cursor(snapshot, end, previous + inspected, incomplete)
        elif not incomplete:
            report["status"] = "reviewed"
    except (ToolError, ValueError) as error:
        # Never combine evidence collected on opposite sides of an editor change.
        hits.clear()
        batches.clear()
        errors.append({"reason": str(error)[:240]})
    return report
