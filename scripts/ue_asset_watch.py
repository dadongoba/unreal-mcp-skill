"""Run a bounded project source watch or read its local event journal."""
import argparse
import json
import sqlite3
import sys

from ue_mcp.asset_watch import Watch, acknowledge, report
from ue_mcp.instances import InstanceError, Store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--state-dir")
    commands = parser.add_subparsers(dest="action", required=True)
    run = commands.add_parser("run")
    run.add_argument("--file", action="append", nargs=2, metavar=("SOURCE", "PACKAGE"), required=True)
    run.add_argument("--seconds", type=int, default=900)
    read = commands.add_parser("report")
    read.add_argument("--after", type=int, default=0)
    read.add_argument("--wait-seconds", type=int, default=0)
    commands.add_parser("ack").add_argument("--through", required=True, type=int)
    args = parser.parse_args()
    store = Store(args.state_dir)
    try:
        if args.action == "run":
            files = [{"source": source, "package": package} for source, package in args.file]
            watch = Watch(store, args.instance, files, args.seconds)
            watch.start()
            try:
                previous = report(store, args.instance)["events"]
                last = previous[-1]["id"] if previous else 0
                print(json.dumps({"status": "running", "seconds": args.seconds}), flush=True)
                while watch.thread.is_alive():
                    watch.thread.join(timeout=1)
                    for event in report(store, args.instance, last)["events"]:
                        if event["id"] > last:
                            print(json.dumps(event, ensure_ascii=False), flush=True)
                            last = event["id"]
            except KeyboardInterrupt:
                pass
            finally:
                watch.stop()
            if watch.error:
                raise InstanceError(watch.error)
        elif args.action == "ack":
            project = store.resolve(args.instance)["project"]
            if not any(e["id"] == args.through for e in report(store, args.instance)["events"]):
                raise ValueError("Choose an event ID in the current report")
            acknowledge(store, args.instance, project, args.through)
        data = (report(store, args.instance, args.after, args.wait_seconds)
                if args.action == "report" else report(store, args.instance))
        print(json.dumps(data, ensure_ascii=False))
        return 0
    except (InstanceError, OSError, ValueError, sqlite3.Error) as error:
        print(str(error), file=sys.stderr)
        return 2
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
