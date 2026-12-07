"""Editor-only, read-only Asset Registry export for ue_project.py."""
import json
import os
from pathlib import Path

import unreal


def export_index(config):
    registry = unreal.AssetRegistryHelpers.get_asset_registry()
    registry.search_all_assets(True)
    root = config["root"]
    data = registry.get_assets_by_path(root, recursive=True, include_only_on_disk_assets=True) or []
    options = unreal.AssetRegistryDependencyOptions(
        include_soft_package_references=True, include_hard_package_references=True,
        include_searchable_names=False, include_soft_management_references=False,
        include_hard_management_references=False)
    assets, dependencies = [], {}
    for item in data:
        package = str(item.package_name)
        if package not in dependencies:
            dependencies[package] = sorted({str(name) for name in registry.get_dependencies(package, options) or []})
        tags = {name: str(value) for name in config["tags"]
                if (value := unreal.AssetRegistryHelpers.get_tag_value(item, name)) is not None}
        type_path = item.asset_class_path
        assets.append({"path": f"{package}.{item.asset_name}", "package": package,
                       "class": f"{type_path.package_name}.{type_path.asset_name}", "tags": tags})
    return {"schema": 1, "root": root, "engine": str(unreal.SystemLibrary.get_engine_version()),
            "scope": "on-disk hard and soft package references from indexed packages",
            "assets": sorted(assets, key=lambda asset: asset["path"]), "dependencies": dependencies}


if __name__ == "__main__":
    config = json.loads(Path(os.environ["UNREAL_AGENT_INDEX_CONFIG"]).read_text(encoding="utf-8"))
    Path(config["output"]).write_text(json.dumps(export_index(config), ensure_ascii=False, indent=2), encoding="utf-8")
