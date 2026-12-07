#!/usr/bin/env python3
"""Project asset indexing, source builds, UE verification and build orchestration."""
import argparse
from collections import defaultdict, deque
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import re
import shutil
import sys
import tempfile
import uuid

from ue_batch import run, run_logged
from ue_mcp.instances import InstanceError, Store

ROOT = Path(__file__).resolve().parents[1]
INDEX_TAGS = ("ParentClass", "NativeParentClass", "PrimaryAssetType")
DOOR_PHASES = ("initial_closed", "opened", "closed")


def project_file(value):
    path = Path(value).expanduser().resolve()
    if path.suffix.casefold() != ".uproject" or not path.is_file():
        raise ValueError("Select an existing .uproject")
    return path


def write_report(path, report):
    with Path(path).open("x", encoding="utf-8") as output:
        json.dump(report, output, ensure_ascii=False, indent=2)
        output.write("\n")


def read_index(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("dependencies"), dict):
        raise ValueError("Expected an AgentWorkflow asset index (schema 1)")
    return data


def affected(data, package):
    dependencies = data["dependencies"]
    reverse = defaultdict(set)
    for owner, targets in dependencies.items():
        for target in targets:
            reverse[target].add(owner)
    if package not in dependencies and package not in reverse:
        raise ValueError("Package absent from this snapshot; check its mount path and refresh the index")
    distances, pending = {package: 0}, deque([package])
    while pending:
        current = pending.popleft()
        for owner in sorted(reverse[current]):
            if owner not in distances:
                distances[owner] = distances[current] + 1
                pending.append(owner)
    distances.pop(package)
    return {"package": package, "scope": data["scope"], "project": data.get("project"),
            "captured_at": data.get("captured_at"), "direct_dependencies": dependencies.get(package, []),
            "referencers": [{"package": name, "depth": depth}
                            for name, depth in sorted(distances.items(), key=lambda item: (item[1], item[0]))]}


def collect_index(store, args, project):
    if not re.fullmatch(r"/[A-Za-z0-9_]+(?:/[A-Za-z0-9_]+)*", args.root):
        raise ValueError("Supply a mounted package path such as /Game or /Game/Props")
    output = Path(args.output).resolve()
    if output.exists():
        raise FileExistsError(f"Choose a new index file: {output}")
    with tempfile.TemporaryDirectory(prefix="ue-agent-index-") as tmp:
        directory = Path(tmp)
        raw = directory / "index.json"
        config = directory / "config.json"
        write_report(config, {"root": args.root, "tags": args.tag or INDEX_TAGS, "output": str(raw)})
        env = dict(os.environ, UNREAL_AGENT_INDEX_CONFIG=str(config))
        script = ROOT / "scripts/py/export_project_index.py"
        exit_code = run(store, args.editor, project, args.log,
                        ["-run=pythonscript", f"-script={script}", "-unattended", "-nullrhi", "-nop4"], env)
        if exit_code:
            return exit_code
        if not raw.is_file():
            raise ValueError("UE did not produce an asset index; inspect the editor log")
        data = read_index(raw)
        data.update(project=project.name, captured_at=datetime.now(timezone.utc).isoformat())
        write_report(output, data)
    return 0


def automation_report(report_path, log_path, selected=None, door=False):
    path = Path(report_path)
    tests = json.loads(path.read_text(encoding="utf-8-sig")).get("tests", []) if path.is_file() else []
    if selected:
        tests = [test for test in tests if str(test.get("fullTestPath", "")).startswith(selected)]
    states = []
    for test in tests:
        errors = [{"message": entry["event"].get("message"), "file": entry.get("filename"),
                   "line": entry.get("lineNumber")} for entry in test.get("entries", [])
                  if entry.get("event", {}).get("type") == "Error"]
        states.append({"test": test.get("fullTestPath", test.get("testDisplayName")), "state": test.get("state"),
                       "seconds": test.get("duration"), "errors": errors[:10]})
    events = []
    with Path(log_path).open(encoding="utf-8-sig", errors="replace") as log:
        for line in log:
            prefix, separator, payload = line.partition("AGENT_UE_EVENT ")
            if separator and "LogAutomationController:" not in prefix:
                events.append(json.loads(payload))
    phases = tuple(event.get("phase") for event in events if event.get("scenario") == "door_overlap")
    passed = bool(states) and all(test["state"] == "Success" for test in states)
    if door:
        passed = passed and phases == DOOR_PHASES
    return {"passed": passed, "tests": states, "events": events, "automation_report": str(path.resolve())}


def verify(store, args, project):
    if not re.fullmatch(r"[A-Za-z0-9_. ]+", args.filter):
        raise ValueError("Expected a single Unreal Automation test name or prefix")
    report = Path(args.report_dir).resolve()
    report.mkdir(parents=True)
    launch = ["-unattended", "-nop4", "-nosplash", f"-ExecCmds=Automation RunTests {args.filter}",
              "-TestExit=Automation Test Queue Empty", f"-ReportExportPath={report}"]
    if not args.render:
        launch.append("-NullRHI")
    if args.trace:
        launch += ["-trace=cpu,frame", f"-tracefile={report / 'automation.utrace'}"]
    exit_code = run(store, args.editor, project, args.log, launch)
    result = automation_report(report / "index.json", args.log, args.filter, args.door)
    result["editor_exit_code"] = exit_code
    trace = report / "automation.utrace"
    if trace.is_file():
        result["trace"] = str(trace)
    result["passed"] = result["passed"] and exit_code == 0
    write_report(report / "agent-result.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return exit_code or int(not result["passed"])


def engine_tool(args, name):
    engine = Path(args.engine).expanduser().resolve() / "Engine"
    dll = engine / "Binaries/DotNET" / name / f"{name}.dll"
    if not dll.is_file():
        raise ValueError(f"Engine tool assembly not found: {dll}")
    binary = "dotnet.exe" if os.name == "nt" else "dotnet"
    system = {"win32": "win", "darwin": "mac", "linux": "linux"}.get(sys.platform)
    machine = platform.machine().lower()
    arch = {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(machine)
    directory = engine / "Binaries/ThirdParty/DotNet"
    candidates = [path for prefix in ({system, "osx"} if system == "mac" else {system})
                  for path in directory.glob(f"*/{prefix}-{arch}/{binary}")]
    bundled = max(candidates, key=lambda path: tuple(map(int, re.findall(r"\d+", path.parent.parent.name))),
                  default=None)
    host = args.dotnet or (str(bundled) if bundled else shutil.which(binary))
    if not host:
        raise ValueError("Provide the engine's .NET host with --dotnet")
    return [host, str(dll)]


def build(store, args, project):
    command = engine_tool(args, "UnrealBuildTool") + [
        args.target, args.platform, args.configuration, f"-Project={project}", "-WaitMutex"]
    with store.native_batch_guard(project):
        return run_logged(command, project.parent, args.log)


def pipeline(store, args, project):
    graph = ROOT / "integrations/BuildGraph/AgentWorkflow.xml"
    command = engine_tool(args, "AutomationTool") + ["BuildGraph", f"-Script={graph}", f"-Target={args.target}",
        f"-set:Project={project}", f"-set:GameTarget={args.game_target}", f"-set:Platform={args.platform}",
        f"-set:EditorTarget={args.editor_target}", f"-set:CookPlatform={args.cook_platform}",
        f"-set:RunKey=Agent{uuid.uuid4().hex[:12]}", "-NoP4"]
    if args.target == "Package":
        if not args.archive_dir:
            raise ValueError("Use --archive-dir for a Package target")
        archive = Path(args.archive_dir).resolve()
        if not args.list_only and archive.exists():
            raise FileExistsError(f"Choose a new archive directory: {archive}")
        command.append(f"-set:ArchiveDir={archive}")
    if args.list_only:
        command.append("-ListOnly")
        return run_logged(command, project.parent, args.log)
    with store.native_batch_guard(project):
        return run_logged(command, project.parent, args.log)


def playtest(store, args, project):
    command = engine_tool(args, "AutomationTool") + [
        "RunUnreal", f"-project={project}", f"-platform={args.platform}",
        f"-build={args.build_path}", f"-test={args.test}", "-NoP4"]
    if args.run_test:
        command.append(f"-runtest={args.run_test}")
    if args.artifacts:
        output = Path(args.artifacts).resolve()
        output.mkdir(parents=True)
        command += [f"-LogDir={output / 'Logs'}", f"-TempDir={output / 'Temp'}"]
    with store.native_batch_guard(project):
        return run_logged(command, project.parent, args.log)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    dependencies = actions.add_parser("affected", help="query transitive referencers from a saved index")
    dependencies.add_argument("--index", required=True)
    dependencies.add_argument("--package", required=True)
    results = actions.add_parser("report", help="read structured PIE evidence from an existing run")
    results.add_argument("--report", required=True)
    results.add_argument("--log", required=True)
    results.add_argument("--filter")
    results.add_argument("--door", action="store_true")
    for action in ("index", "verify", "warm-cache", "build", "pipeline", "playtest"):
        sub = actions.add_parser(action)
        sub.add_argument("--project", required=True)
        sub.add_argument("--log", required=True, help="new file for process output")
        sub.add_argument("--state-dir")
        if action in {"index", "verify", "warm-cache"}:
            sub.add_argument("--editor", required=True)
        else:
            sub.add_argument("--engine", required=True)
            sub.add_argument("--dotnet")
            sub.add_argument("--platform", default="Win64")
        if action == "index":
            sub.add_argument("--root", default="/Game")
            sub.add_argument("--tag", action="append")
            sub.add_argument("--output", required=True)
        elif action == "verify":
            sub.add_argument("--filter", required=True)
            sub.add_argument("--report-dir", required=True, help="new report directory")
            sub.add_argument("--door", action="store_true", help="require the sample door evidence phases")
            sub.add_argument("--render", action="store_true")
            sub.add_argument("--trace", action="store_true")
        elif action == "warm-cache":
            sub.add_argument("--map", help="limit cache work to a named map")
        elif action == "build":
            sub.add_argument("--target", required=True)
            sub.add_argument("--configuration", default="Development")
        elif action == "pipeline":
            sub.add_argument("--game-target", required=True)
            sub.add_argument("--editor-target", required=True)
            sub.add_argument("--target", choices=("Compile Editor", "Validate", "Cook", "Package"), default="Validate")
            sub.add_argument("--list-only", action="store_true")
            sub.add_argument("--cook-platform", default="Windows")
            sub.add_argument("--archive-dir")
        elif action == "playtest":
            sub.add_argument("--test", required=True, help="Gauntlet test class")
            sub.add_argument("--run-test", help="specific automation test for UE.EditorAutomation or UE.TargetAutomation")
            sub.add_argument("--build-path", required=True, help="Gauntlet build selector or packaged build directory")
            sub.add_argument("--artifacts", help="new directory for Gauntlet logs and temporary artifacts")
    args = parser.parse_args()
    try:
        if args.action in {"affected", "report"}:
            if args.action == "affected":
                print(json.dumps(affected(read_index(args.index), args.package), ensure_ascii=False, indent=2))
                return 0
            result = automation_report(args.report, args.log, args.filter, args.door)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return int(not result["passed"])
        project = project_file(args.project)
        store = Store(args.state_dir)
        try:
            if args.action == "warm-cache":
                flags = ["-run=DerivedDataCache", "-fill", "-projectonly", "-unattended", "-nop4"]
                if args.map:
                    flags.append(f"-Map={args.map}")
                return run(store, args.editor, project, args.log, flags)
            action = {"index": collect_index, "verify": verify, "build": build,
                      "pipeline": pipeline, "playtest": playtest}[args.action]
            return action(store, args, project)
        finally:
            store.close()
    except (InstanceError, OSError, ValueError, KeyError) as error:
        print(str(error), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
