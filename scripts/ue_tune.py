#!/usr/bin/env python3
"""Read or tune a single exposed Remote Control preset property on a verified editor."""
import argparse
import json
import math
import sys
from urllib.parse import quote
from urllib.request import ProxyHandler, Request, build_opener

from ue_mcp.instances import InstanceError, Store, process_identity
from ue_mcp.transport import MCPError, NoRedirect, TransportError

LIMIT = 1024 * 1024


def request(port, path, body=None):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    data = None if body is None else json.dumps(body, allow_nan=False).encode("utf-8")
    req = Request(f"http://127.0.0.1:{port}{path}", data=data,
                  method="GET" if body is None else "PUT",
                  headers={"Content-Type": "application/json", "Accept": "application/json"})
    with opener.open(req, timeout=5) as response:
        content = response.read(LIMIT + 1)
    if len(content) > LIMIT:
        raise TransportError("Remote Control response exceeds the size limit")
    return json.loads(content) if content else {}


def binding(port, path):
    result = request(port, path)
    entries = result.get("PropertyValues", []) if isinstance(result, dict) else []
    if len(entries) != 1 or "PropertyValue" not in entries[0] or not entries[0].get("ObjectPath"):
        raise ValueError("Expected one exposed property bound to exactly one object")
    return entries[0]


def same_value(left, right):
    if type(left) in {int, float} and type(right) in {int, float}:
        return math.isclose(left, right, rel_tol=1e-6, abs_tol=1e-6)
    return type(left) is type(right) and left == right


def operate(store, args):
    profile = store.resolve(args.instance)
    if not 1 <= args.port <= 65535:
        raise ValueError("Invalid Remote Control port")
    path = f"/remote/preset/{quote(args.preset, safe='')}/property/{quote(args.property, safe='')}"
    target = f"http://127.0.0.1:{args.port}/mcp"
    with store.write_guard(profile, args.task_id) as expected:
        def confirm_identity():
            live = process_identity(target, profile["project"])
            if any(live[key] != expected[key] for key in ("pid", "started", "project")):
                raise InstanceError("The Remote Control listener belongs to a different editor")

        confirm_identity()
        before = binding(args.port, path)
        confirm_identity()
        if args.value is None:
            return {"binding": before}

        value, observed = args.value, args.expect
        if type(value) not in {int, float, bool} or (type(value) is float and not math.isfinite(value)):
            raise ValueError("Tuning accepts a finite scalar number or boolean")
        old = before["PropertyValue"]
        if not same_value(old, observed):
            raise ValueError("Exposed value changed since inspection")
        if isinstance(old, bool) != isinstance(value, bool):
            raise ValueError("Boolean and numeric properties require matching value types")
        if same_value(old, value):
            return {"binding": before, "changed": False}

        try:
            request(args.port, path, {"PropertyValue": value, "GenerateTransaction": True})
            confirm_identity()
            after = binding(args.port, path)
            confirm_identity()
        except (InstanceError, MCPError, OSError, ValueError, KeyError) as error:
            raise TransportError(f"Remote Control write outcome may be unknown: {error}") from error
        if after["ObjectPath"] != before["ObjectPath"] or not same_value(after["PropertyValue"], value):
            raise TransportError("Readback did not confirm the requested update on the same object")
        return {"before": before, "binding": after, "changed": True}


def scalar(text):
    value = json.loads(text)
    if type(value) not in {int, float, bool} or (type(value) is float and not math.isfinite(value)):
        raise argparse.ArgumentTypeError("Expected a finite JSON number or boolean")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--state-dir")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--preset", required=True)
    parser.add_argument("--property", required=True)
    parser.add_argument("--value", type=scalar, help="numeric/boolean JSON value to set")
    parser.add_argument("--expect", type=scalar, help="value returned by the prior read")
    args = parser.parse_args()
    if args.value is not None and args.expect is None:
        parser.error("--value requires --expect")
    store = Store(args.state_dir)
    try:
        print(json.dumps(operate(store, args), ensure_ascii=False, indent=2))
        return 0
    except TransportError as error:
        print(str(error), file=sys.stderr)
        return 4 if args.value is not None else 2
    except (InstanceError, OSError, ValueError, KeyError) as error:
        print(str(error), file=sys.stderr)
        return 2
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
