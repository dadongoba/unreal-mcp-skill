"""Read live UE Asset Registry edges and trace who uses a package."""
from collections import deque
import re

from .asset_refresh import APP, ASSET, asset_session
from .external_actors import SavedActors, candidate_level
from .external_registry import ExternalRegistry
from .transport import ToolError


def packages(paths, origin):
    """UE returns object paths. Traverse packages once, even for multiple exports."""
    if not isinstance(paths, list):
        raise ValueError("Expected an array of asset paths")
    distinct = {}
    for path in paths:
        if not isinstance(path, str) or not path.startswith("/") or path.count("/") < 2:
            raise ValueError("Invalid UE object path in registry result")
        package = path.split(".", 1)[0]
        if package.casefold() != origin.casefold():
            distinct.setdefault(package.casefold(), package)
    return sorted(distinct.values(), key=lambda p: (not p.casefold().startswith("/game/"), p.casefold()))


def preview(names, limit):
    return {"total": len(names), "packages": names[:limit], "truncated": len(names) > limit}


def referencers(read, package):
    return packages(read(ASSET, "GetReferencers", {"assetPath": package}), package)


def trace(read, package, depth=2, limit=24, scene="off", actor_limit=24, scene_cursor=None,
          scene_pages=1, external_registry=False, *, binding=None):
    if type(external_registry) is not bool:
        raise ValueError("external_registry must be a boolean")
    if scene not in ("off", "selection", "loaded") or type(actor_limit) is not int or not 1 <= actor_limit <= 64:
        raise ValueError("Use scene off, selection or loaded and actor_limit 1–64")
    if type(scene_pages) is not int or not 1 <= scene_pages <= 8:
        raise ValueError("Use scene_pages 1–8")
    if scene == "off" and (scene_cursor is not None or scene_pages != 1):
        raise ValueError("Scene pagination requires selection or loaded mode")
    if scene_cursor is not None:
        from .scene_refs import parse_cursor
        parse_cursor(scene_cursor)
    if not re.fullmatch(r"/[\w-]+(?:/[\w-]+)+", package):
        raise ValueError("Supply a mounted package path without an object suffix")
    if type(depth) is not int or not 1 <= depth <= 3 or type(limit) is not int or not 1 <= limit <= 64:
        raise ValueError("Use depth 1–3 and limit 1–64")
    extra = ExternalRegistry(read) if external_registry else None
    result = _registry(read, package, depth, limit, extra)
    if scene == "off" or "affected" not in result:
        return result

    from .scene_refs import inspect_scene
    chains = {row["package"].casefold(): row["chain"] for row in result["affected"]}
    chains[package.casefold()] = [package]

    def verify_registry():
        try:
            current = _registry(read, package, depth, limit, extra)
        except (ToolError, ValueError):
            result["status"] = "partial"
            raise
        if current != result:
            result["status"] = "partial"
            raise ValueError("registry_changed")

    context = [binding, package, depth, limit]
    if external_registry:
        context.append("external_registry")
    report = inspect_scene(read, chains, scene, actor_limit, scene_cursor,
                           context=context, pages=scene_pages,
                           verify_registry=verify_registry)
    result.update(registry_status=result["status"], scene=report)
    if report["status"] != "reviewed":
        result["status"] = "partial"
    return result


def _registry(read, package, depth, limit, extra=None):
    result = {"package": package, "depth_limit": depth, "limit": limit, "scope": "asset_registry"}
    if read(APP, "IsPIERunning", {}) is not False:
        return dict(result, status="play_active")

    def asset_exists(name):
        value = read(ASSET, "Exists", {"path": name})
        if type(value) is not bool:
            raise ValueError("Invalid asset existence result")
        return value

    saved = SavedActors(read)

    def describe_external(row, level):
        actor = saved.resolve(row["package"], level)
        row.update(saved_actor=actor, asset_class=actor["class_path"].rsplit(".", 1)[-1])

    def asset_class(name):
        value = read(ASSET, "GetAssetClass", {"assetPath": name})
        if not isinstance(value, str) or not value:
            raise ValueError("Asset class unavailable")
        return value

    if asset_exists(package):
        result["asset_class"] = asset_class(package)
        dependencies = read(ASSET, "GetDependencies", {"assetPath": package})
        direct = referencers(read, package)
    else:
        level = candidate_level(package)
        if not level:
            return dict(result, status="missing")
        try:
            describe_external(result, level)
            if extra is None:
                raise ValueError("external_actor_registry_unavailable")
            edges = extra.query(package, include_dependencies=True)
            dependencies = edges["dependencies"]
            direct = packages(edges["referencers"], package)
            result["registry_source"] = "unreal.AssetRegistry"
        except ValueError as error:
            return dict(result, status="partial", errors=[{"package": package, "reason": str(error)[:240]}])
    result["direct_dependencies"] = preview(packages(dependencies, package), limit)
    result["direct_referencers"] = preview(direct, limit)
    seen = {package.casefold()}
    affected, errors = [], []
    pending = deque()
    truncated = False

    def enqueue(paths, chain):
        nonlocal truncated
        for path in paths:
            key = path.casefold()
            if key in seen:
                continue
            if len(seen) - 1 >= limit:
                truncated = True
                break
            seen.add(key)
            pending.append([*chain, path])

    enqueue(direct, [package])
    while pending:
        if read(APP, "IsPIERunning", {}) is not False:
            truncated = True
            errors.append({"reason": "play_active"})
            break
        chain = pending.popleft()
        name = chain[-1]
        row = {"package": name, "depth": len(chain) - 1, "chain": chain}
        affected.append(row)
        try:
            level = candidate_level(name)
            if level:
                describe_external(row, level)
            else:
                row["asset_class"] = asset_class(name)
            if row["depth"] < depth and not truncated:
                if level and not asset_exists(name):
                    if extra is None:
                        raise ValueError("external_actor_referencers_unavailable")
                    refs = packages(extra.query(name)["referencers"], name)
                    row["registry_source"] = "unreal.AssetRegistry"
                    row["direct_referencers"] = preview(refs, limit)
                else:
                    refs = referencers(read, name)
                enqueue(refs, chain)
        except (ToolError, ValueError) as error:
            errors.append({"package": name, "reason": str(error)[:240]})
    result.update(affected=affected, errors=errors, truncated=truncated,
                  status="partial" if errors or truncated or result["direct_dependencies"]["truncated"] else "reviewed")
    return result


def asset_impact(store, instance, task_id, package, depth=2, limit=24, scene="off", actor_limit=24,
                 scene_cursor=None, scene_pages=1, external_registry=False):
    with asset_session(store, instance, task_id, timeout=15) as (read, _, _project, binding):
        return trace(read, package, depth, limit, scene, actor_limit, scene_cursor, scene_pages,
                     external_registry, binding=binding)
