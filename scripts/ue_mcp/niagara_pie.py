"""Inspect placed NiagaraActors in one running PIE world using a fixed editor query."""
import json
import re

from .asset_refresh import APP, asset_session
from .external_registry import PYTHON

SYMBOLS = ("EditorLevelLibrary.get_pie_worlds", "GameplayStatics.get_all_actors_of_class",
           "NiagaraActor", "NiagaraComponent", "Actor.get_components_by_class",
           "Object.get_path_name", "ActorComponent.is_active", "NiagaraComponent.get_variable_float",
           "NiagaraComponent.get_asset", "GameplayStatics.get_time_seconds")
CACHE = ("NiagaraSimCacheFunctionLibrary.capture_niagara_sim_cache_immediate",
         "NiagaraSimCacheFunctionLibrary.create_niagara_sim_cache", "NiagaraSimCacheCreateParameters",
         "NiagaraSimCache.get_num_frames", "NiagaraSimCache.get_emitter_names",
         "NiagaraSimCache.read_position_attribute")

# Fetch by world membership. A streamed component's path may start with /Memory,
# even when the PIE world itself is in /Temp. Never manufacture a PIE object path.
QUERY = """
worlds = list(unreal.EditorLevelLibrary.get_pie_worlds(False))
if len(worlds) != 1:
    raise ValueError("Expected exactly one non-dedicated PIE world")
w = worlds[0]
actors = unreal.GameplayStatics.get_all_actors_of_class(w, unreal.NiagaraActor)
if len(actors) > 512:
    raise ValueError("Too many NiagaraActors for a bounded inspection")
matched = []
for a in actors:
    for c in a.get_components_by_class(unreal.NiagaraComponent):
        asset = c.get_asset()
        if asset and asset.get_path_name() == system:
            matched.append(c)
if len(matched) > (2 if sample else 32):
    raise ValueError("Limit is two matches with position sampling, 32 otherwise")
rows = []
for c in matched:
    value, valid = c.get_variable_float(variable)
    active = c.is_active()
    positions = None
    if sample and active:
        lib = unreal.NiagaraSimCacheFunctionLibrary
        temp = lib.create_niagara_sim_cache(c)
        if temp:
            cache = lib.capture_niagara_sim_cache_immediate(
                temp, unreal.NiagaraSimCacheCreateParameters(), c, advance_simulation=False)
            if cache and cache.get_num_frames() == 1:
                positions = {str(name): len(cache.read_position_attribute(emitter_name=name))
                             for name in cache.get_emitter_names()}
    rows.append(dict(component=c.get_path_name(), active=active,
                     value=value if valid else None, positions=positions))
dict(world=w.get_path_name(), seconds=unreal.GameplayStatics.get_time_seconds(w),
     system=system, variable=variable, components=rows)
"""


def finite(value):
    return type(value) in (int, float) and -1e100 < value < 1e100


def inspect_pie(read, package, variable, sample_positions=False):
    if not isinstance(package, str) or not re.fullmatch(r"/[\w-]+(?:/[\w-]+)+", package) or len(package) > 512:
        raise ValueError("Supply a Niagara system package without an object suffix")
    if (not isinstance(variable, str) or not re.fullmatch(r"User\.[\w][\w .-]{0,122}", variable)
            or variable.strip() != variable or type(sample_positions) is not bool):
        raise ValueError("Supply a User.* float name and boolean sample_positions")
    system = package + "." + package.rsplit("/", 1)[-1]

    def guard():
        if read(APP, "IsPIERunning", {}) is not True:
            raise ValueError("A running PIE session is required")

    guard()
    if not read(PYTHON, "read_me", {}):
        raise ValueError("Missing UE Python tool instructions")
    for name in SYMBOLS + (CACHE if sample_positions else ()):
        doc = read(PYTHON, "get_symbol", {"name": name})
        if not isinstance(doc, str) or name.split(".")[-1] not in doc:
            raise ValueError("Missing UE Python API " + name)
    guard()
    source = f"system = {ascii(system)}\nvariable = {ascii(variable)}\nsample = {sample_positions}\n" + QUERY
    raw = read(PYTHON, "execute_python", {"script": {"language": "Python", "content": source}})
    guard()
    data = json.loads(raw) if isinstance(raw, str) else None
    if (not isinstance(data, dict) or data.get("system") != system or data.get("variable") != variable
            or not isinstance(data.get("world"), str) or not data["world"].startswith("/")
            or not finite(data.get("seconds")) or data["seconds"] < 0):
        raise ValueError("Missing or mismatched PIE snapshot")
    rows = data.get("components")
    if not isinstance(rows, list) or len(rows) > (2 if sample_positions else 32):
        raise ValueError("Invalid component list")
    seen = set()
    partial = False
    for row in rows:
        if not isinstance(row, dict) or not {"component", "active", "value", "positions"} <= row.keys():
            raise ValueError("Incomplete Niagara measurement")
        path, active, value, counts = (row[k] for k in ("component", "active", "value", "positions"))
        if (not isinstance(path, str) or not path.startswith("/") or path in seen or type(active) is not bool
                or value is not None and not finite(value)):
            raise ValueError("Invalid or duplicate Niagara component")
        seen.add(path)
        if counts is not None and (not sample_positions or not active or not isinstance(counts, dict)
                                   or any(type(n) is not int or n < 0 for n in counts.values())):
            raise ValueError("Invalid Niagara position counts")
        partial |= value is None or (sample_positions and not counts)
    data["sample_positions"] = sample_positions
    data["status"] = "no_match" if not rows else "partial" if partial else "observed"
    return data


def niagara_pie(store, instance, task_id, **args):
    with asset_session(store, instance, task_id, timeout=45) as (read, *_):
        return inspect_pie(read, **args)
