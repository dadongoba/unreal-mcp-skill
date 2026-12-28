"""Optional on-disk AssetRegistry reads for verified UE 5.9 external Actors."""
import json
import re

from .asset_refresh import APP
from .external_actors import candidate_level
from .transport import ToolError

PYTHON = "editor_toolset.toolsets.python_scripting.PythonScriptingTools"
SYMBOLS = ("AssetRegistryHelpers.get_asset_registry", "AssetRegistryDependencyOptions",
           "AssetRegistry.is_loading_assets", "AssetRegistry.get_referencers", "AssetRegistry.get_dependencies")

# Only a validated package literal and a boolean precede this fixed query.
# Preserve None: the registry could not answer. An empty list is a valid answer.
QUERY = """
registry = unreal.AssetRegistryHelpers.get_asset_registry()
options = unreal.AssetRegistryDependencyOptions()
loading = registry.is_loading_assets()
refs = None if loading else registry.get_referencers(package, options)
deps = None if loading or not include_dependencies else registry.get_dependencies(package, options)
def names(values):
    if values is None or len(values) > 4096:
        return None
    return [str(x) for x in values]
{"package": package, "loading": loading or registry.is_loading_assets(),
 "referencers": names(refs), "dependencies": names(deps)}
"""


class ExternalRegistry:
    def __init__(self, read):
        self.read = read
        self.ready = False
        self.unavailable = None

    def _prepare(self):
        if not self.read(PYTHON, "read_me", {}):
            raise ValueError("Missing Python tool instructions")
        for name in SYMBOLS:
            doc = self.read(PYTHON, "get_symbol", {"name": name})
            if not isinstance(doc, str) or name.rsplit(".", 1)[-1] not in doc:
                raise ValueError("Unavailable registry API: " + name)
        self.ready = True

    def query(self, package, *, include_dependencies=False):
        if not candidate_level(package) or type(include_dependencies) is not bool:
            raise ValueError("Expected an external Actor package")
        if self.unavailable:
            raise ValueError(self.unavailable)
        try:
            if not self.ready:
                self._prepare()
            if self.read(APP, "IsPIERunning", {}) is not False:
                raise ValueError("play_active")
            source = f"package = {ascii(package)}\ninclude_dependencies = {include_dependencies}\n" + QUERY
            raw = self.read(PYTHON, "execute_python", {"script": {"language": "Python", "content": source}})
        except (ToolError, ValueError) as exc:
            self.unavailable = "External registry query unavailable: " + str(exc)[:180]
            raise ValueError(self.unavailable) from exc
        if not isinstance(raw, str):
            raise ValueError("Expected registry response text")
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("package") != package:
            raise ValueError("Mismatched external package in registry response")
        if data.get("loading") is not False:
            raise ValueError("External registry is not ready")
        for field in (("referencers", "dependencies") if include_dependencies else ("referencers",)):
            values = data.get(field)
            if not isinstance(values, list) or len(values) > 4096 or not all(
                    isinstance(item, str) and re.fullmatch(r"/[\w-]+(?:/[\w-]+)+", item) for item in values):
                raise ValueError("Unavailable or invalid external package " + field)
        return data
