"""Inspect UE import provenance and stage a single reviewed PNG import."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import struct
import time

from .backends import discover
from .instances import InstanceError, process_identity
from .native import unpack
from .transport import Client, MCPError
from .version_router import require_ue59

ASSET = "EditorToolset.AssetToolset"
APP = "EditorToolset.EditorAppToolset"
TEXTURE = "EditorToolset.TextureToolset"


def paths(project, package, source):
    if not re.fullmatch(r"/Game/(?:\w+/)*\w+", package):
        raise ValueError("Use a /Game package path without an object suffix")
    root = Path(project).resolve().parent
    content = (root / "Content").resolve()
    target = (content / package[6:]).with_suffix(".uasset")
    src = (root / source).resolve()
    if target.resolve() != target or not content.is_relative_to(root) or not src.is_relative_to(root):
        raise ValueError("Use a project-local source and a target under Content")
    if not src.exists():
        raise FileNotFoundError("Project source is missing")
    if not src.is_file() or src.suffix.lower() in (".uasset", ".umap"):
        raise ValueError("Expected an existing source file, not an Unreal package")
    return target, src


def stamp(file):
    st = file.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def fingerprint(source):
    before = stamp(source)
    checksum = hashlib.md5(usedforsecurity=False)  # UE AssetImportData.FileMD5
    with source.open("rb") as stream:
        header = stream.read(24)
        checksum.update(header)
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(block)
    if stamp(source) != before:
        raise ValueError("Source changed while being read. Wait for the exporter")
    size = None
    if (source.suffix.lower() == ".png" and len(header) == 24
            and header.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")):
        width, height = struct.unpack(">II", header[16:])
        if width and height:
            size = f"{width}x{height}"
    return checksum.hexdigest(), size, before


def inspect(invoke, package, target, source, version, binding):
    checksum, size, source_stamp = version
    args = {"assetPath": package}
    report = {"package": package, "importSent": False, "sourceMD5": checksum}
    # On UE 5.9 even Exists can log an error and return false in play mode.
    if invoke(APP, "IsPIERunning", {}) is not False:
        return dict(report, status="play_active")
    exists = invoke(ASSET, "Exists", {"path": package})
    if type(exists) is not bool:
        raise ValueError("Invalid asset existence result")
    if not exists:
        if target.exists() or target.with_suffix(".umap").exists():
            return dict(report, status="registry_pending")
        report["status"] = "missing"
        baseline = None
    else:
        dirty = invoke(ASSET, "IsDirty", args)
        if type(dirty) is not bool:
            raise ValueError("Invalid dirty state")
        report["dirty"] = dirty
        report["class"] = invoke(ASSET, "GetAssetClass", args)
        tags = invoke(ASSET, "GetAssetTags", args)
        report["dimensions"] = tags.get("Dimensions") if isinstance(tags, dict) else None
        raw = tags.get("AssetImportData") if isinstance(tags, dict) else None
        try:
            records = json.loads(raw) if isinstance(raw, str) else None
        except ValueError:
            records = None
        if not isinstance(records, list) or len(records) != 1 or not isinstance(records[0], dict):
            return dict(report, status="ambiguous_source")
        filename = records[0].get("RelativeFilename")
        if not isinstance(filename, str) or not filename or (target.parent / filename).resolve() != source:
            return dict(report, status="source_mismatch")
        imported = records[0].get("FileMD5")
        if not isinstance(imported, str) or not re.fullmatch("[a-fA-F0-9]{32}", imported) or not int(imported, 16):
            return dict(report, status="unknown_revision")
        report["importedMD5"] = imported.lower()
        if dirty:
            return dict(report, status="unsaved")
        if not target.is_file():
            return dict(report, status="registry_pending")
        if checksum == imported.lower():
            if size and report["class"] == "Texture2D" and report["dimensions"] != size:
                return dict(report, status="dimension_mismatch")
            return dict(report, status="current")
        report["status"] = "changed"
        if report["class"] != "Texture2D":
            return report
        baseline = stamp(target)
    if not size or binding is None:
        return report
    if stamp(source) != source_stamp:
        raise ValueError("Source changed during inspection")
    # Bind the review to this task, project, source version and on-disk package.
    plan = [binding, package, str(source), version, baseline, report]
    report["plan"] = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    report["operation"] = "replace_texture" if exists else "create_texture"
    return report


def refresh(invoke, verify, project, binding, package, source, apply=None, wait_seconds=0):
    if type(wait_seconds) is not int or not 0 <= wait_seconds <= 15:
        raise ValueError("wait_seconds must be an integer from 0 to 15")
    target, src = paths(project, package, source)
    version = fingerprint(src)
    report = inspect(invoke, package, target, src, version, binding)
    if wait_seconds and report["status"] in ("missing", "changed", "registry_pending"):
        time.sleep(wait_seconds)
        verify()
        version = fingerprint(src)
        report = inspect(invoke, package, target, src, version, binding)
    if stamp(src) != version[2]:
        raise ValueError("Source changed during inspection")
    if apply is None or report["status"] == "current":
        return report
    if not apply or report.get("plan") != apply:
        raise ValueError(f"Import blocked ({report['status']}). Review a fresh check before applying")
    verify()
    # Re-read after the process check so an intervening save or automatic import wins.
    if paths(project, package, source) != (target, src):
        raise ValueError("Source or package path changed")
    last = inspect(invoke, package, target, src, fingerprint(src), binding)
    if last["status"] == "current":
        return last
    if last.get("plan") != apply:
        raise ValueError("Asset changed before dispatch. Check again")
    if invoke(APP, "IsPIERunning", {}) is not False or stamp(src) != version[2]:
        raise ValueError("PIE or source state changed before import")
    folder, name = package.rsplit("/", 1)
    result = {"package": package, "importSent": True, "saveRequested": False,
              "operation": last["operation"], "status": "unverified"}
    try:
        objects = invoke(TEXTURE, "ImportFile", {"folderPath": folder, "assetName": name,
                         "sourceFile": src.as_posix(), "bReplaceExisting": last["status"] == "changed",
                         "bSave": False})
        if (not isinstance(objects, list) or len(objects) != 1 or not isinstance(objects[0], dict)
                or objects[0].get("refPath") != package + "." + name):
            return dict(result, reason="Unexpected import result. Inspect the destination before retrying")
        after = inspect(invoke, package, target, src, version, binding)
        result["readback"] = {k: v for k, v in after.items() if k not in ("plan", "operation", "importSent")}
        if (after["status"] == "unsaved" and after.get("class") == "Texture2D"
                and after.get("importedMD5") == version[0] and after["dimensions"] == version[1]
                and fingerprint(src) == version):
            result["status"] = "staged"
    except (MCPError, OSError, ValueError) as error:
        result.update(status="unknown", reason=str(error)[:500])
    return result


@contextmanager
def asset_session(store, instance, task_id, *, timeout=120):
    """Keep one task lock, editor identity and negotiated connection for a batch."""
    profile = store.resolve(instance)
    with store.write_guard(profile, task_id) as identity:
        require_ue59(profile, identity)

        def verify():
            if process_identity(profile["url"], profile["project"]) != identity:
                raise InstanceError("Editor changed. Inspect the asset before retrying")
            store.verify_task(profile, task_id, identity)

        with Client(profile["url"], timeout=timeout) as client:
            caps = discover(client, profile.get("backend", "epic-toolsets"))
            if caps["backend"] != "epic-toolsets" or not any(
                    t["name"] == "describe_tools" for t in caps["tools"]):
                raise ValueError("Native Epic tool discovery required")
            verify()

            def invoke(group, name, args):
                return unpack(client.call(name, args, group))

            yield invoke, verify, profile["project"], [instance, task_id, identity]
            verify()


def asset_refresh(store, instance, task_id, package, source, apply=None, wait_seconds=0):
    with asset_session(store, instance, task_id) as session:
        return refresh(*session, package, source, apply, wait_seconds)
