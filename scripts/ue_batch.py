#!/usr/bin/env python3
"""Run a native Unreal batch job under the managed project lock."""
import argparse
from pathlib import Path
import subprocess
import sys

from ue_mcp.instances import InstanceError, Store


def run_logged(command, cwd, log, env=None):
    with Path(log).open("xb") as output:
        with subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, env=env,
                              stdout=output, stderr=subprocess.STDOUT) as process:
            try:
                return process.wait()
            except KeyboardInterrupt:
                process.terminate()
                process.wait()
                raise


def run(store, editor, project, log, arguments, env=None):
    editor = Path(editor).expanduser().resolve()
    project = Path(project).expanduser().resolve()
    log = Path(log).expanduser().resolve()
    if not editor.is_file() or editor.name.casefold() not in {
            "unrealeditor-cmd.exe", "unrealeditor-cmd", "unrealeditor"}:
        raise ValueError("Select a native Unreal Editor command-line executable")
    if not project.is_file() or project.suffix.casefold() != ".uproject":
        raise ValueError("Select an existing .uproject")
    if not arguments:
        raise ValueError("Supply the native batch arguments after --")

    command = [str(editor), str(project), "-stdout", "-FullStdOutLogOutput", *arguments]
    with store.native_batch_guard(project):
        exit_code = run_logged(command, project.parent, log, env)
    print(f"UE batch exit code: {exit_code}. Log: {log}")
    return exit_code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--editor", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--log", required=True, help="new file for combined stdout and stderr")
    parser.add_argument("--state-dir")
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.arguments[1:] if args.arguments[:1] == ["--"] else args.arguments
    store = Store(args.state_dir)
    try:
        return run(store, args.editor, args.project, args.log, command)
    except (InstanceError, OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
