"""Client-neutral MCP tools. A session owns its tasks, not other clients' tasks."""
import json
import sqlite3
import uuid

from . import VERSION
from .experience import ExperienceError, Queue, _validate
from .instances import InstanceError, Store, process_identity
from . import asset_review, asset_watch, changes, knowledge, runtime
from .backends import BACKENDS
from .version_router import OPERATIONS, route
from .updates import check as check_update
from .transport import MCPError, is_discovery, TransportError

PROTOCOLS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
INSTRUCTIONS = (
    "Read SKILL.md with ue_knowledge_read when its workflow guidance is needed. Follow next_offset for pagination. "
    "Knowledge-only requests need no editor. For live work, resolve the intended instance. Use ue_status when "
    "you need configured instances or runtime status, and ue_capabilities for a new endpoint. "
    "Follow the per-instance route returned by ue_begin_task. Use ue_inspect for mapped 5.8/5.9 reads. "
    "For non-discovery editor calls, begin a managed task, verify the requested outcome, and finish the task. "
    "Read back uncertain writes before retrying. Public experience contributions require the user's explicit opt-in.")


def text_rule(maximum=200):
    return {"type": "string", "minLength": 1, "maxLength": maximum}


def tool(name, description, properties=None, required=(), readonly=True):
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "properties": properties or {},
                            "required": list(required), "additionalProperties": False},
            "annotations": {"readOnlyHint": readonly, "destructiveHint": not readonly,
                            "openWorldHint": True}}


SOURCE_FILES = {"type": "array", "minItems": 1, "maxItems": 16,
                "items": {"type": "object", "additionalProperties": False,
                          "properties": {"source": text_rule(1024), "package": text_rule(512)},
                          "required": ["source", "package"]}}


TOOLS = [
    tool("ue_status", "Runtime version, registered instances and contribution mode; no UE mutation."),
    tool("ue_register_instance", "Register an explicitly chosen local UE project and MCP port. Does not launch UE.",
         {"instance": text_rule(80), "project": text_rule(4096), "url": text_rule(2048),
          "engine": text_rule(4096), "backend": {"type": "string", "enum": list(BACKENDS)}},
         ("instance", "project", "url"), False),
    tool("ue_capabilities", "Check editor build, project association, per-instance route and live backend schemas.",
         {"instance": text_rule(80)}, ("instance",)),
    tool("ue_inspect", "Read a common UE 5.8 or 5.9 operation via the bound editor and live schema. Use a package path for assets or a full object path for Blueprint, widget and Actor targets.",
         {"instance": text_rule(80), "task_id": text_rule(80),
          "operation": {"type": "string", "enum": list(OPERATIONS)}, "target": text_rule(2048)},
         ("instance", "task_id", "operation")),
    tool("ue_setup_project", "Set up an explicitly selected project: detect UE version, find matching stable GitHub plugin, verify SHA256, install/update managed plugin with backups and register an isolated port. Does not stop or launch editors; refuses local changes and active tasks.",
         {"instance": text_rule(80), "project": text_rule(4096), "engine": text_rule(4096),
          "port": {"type": "integer"}, "force": {"type": "boolean"}},
         ("instance", "project"), False),
    tool("ue_plugin_status", "Detect UE version and inspect matching upstream stable releases without installing. force bypasses the 24-hour catalog cache.",
         {"project": text_rule(4096), "engine": text_rule(4096), "force": {"type": "boolean"}}, ("project",)),
    tool("ue_launch_instance", "Launch the explicitly registered editor without stopping another process. Managed Avatar installs receive their own port environment; repeat calls do not spawn a second project editor.",
         {"instance": text_rule(80)}, ("instance",), False),
    tool("ue_check_update", "Check the original repository's stable release, or read the shared cache. Never installs or activates updates.",
         {"force": {"type": "boolean"}, "offline": {"type": "boolean"}}),
    tool("ue_begin_task", "Bind the editor and select version guidance. For UE 5.9, track_changes checks editor changes and pending source revisions without importing and marks on explicit finish.",
         {"instance": text_rule(80), "track_changes": {"type": "boolean"}}, ("instance",), False),
    tool("ue_editor_changes", "Compare native UE undo history and selection across tasks. Report before editing. Mark just before handoff to replace the local baseline. No user attribution.",
         {"instance": text_rule(80), "task_id": text_rule(80),
          "action": {"type": "string", "enum": ["mark", "report"]}},
         ("instance", "task_id", "action"), False),
    tool("ue_asset_watch", "Start, report or stop a bounded file watch. Reports stable source changes without importing. Only the starting session can stop its watch.",
         {"instance": text_rule(80), "action": {"type": "string", "enum": ["start", "report", "stop"]},
          "seconds": {"type": "integer", "minimum": 1, "maximum": 3600},
          "after": {"type": "integer", "minimum": 0},
          "wait_seconds": {"type": "integer", "minimum": 0, "maximum": 15},
          "files": SOURCE_FILES},
         ("instance", "action"), False),
    tool("ue_niagara_pie", "Inspect a User.* float on NiagaraActors in one running UE 5.9 PIE world via fixed editor Python. Optional transient position sampling is for small systems only. No PIE transitions.",
         {"instance": text_rule(80), "task_id": text_rule(80), "package": text_rule(512),
          "variable": text_rule(128), "sample_positions": {"type": "boolean", "default": False}},
         ("instance", "task_id", "package", "variable")),
    tool("ue_ik_check", "UE 5.9 read-only IK Rig reference-pose test. Target XYZ in component-space cm. Checks selected anchors and repeats the baseline. No animation edits.",
         {"instance": text_rule(80), "task_id": text_rule(80), "package": text_rule(512), "goal": text_rule(128),
          "target_cm": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
          "anchors": {"type": "array", "items": text_rule(128), "maxItems": 16},
          "tolerance_cm": {"type": "number", "exclusiveMinimum": 0, "maximum": 1000000, "default": 0.1}},
         ("instance", "task_id", "package", "goal", "target_cm")),
    tool("ue_asset_review", "Read-only import checks on explicit source/package pairs or pending watch events. Does not import, save or acknowledge events.",
         {"instance": text_rule(80), "task_id": text_rule(80), "files": SOURCE_FILES},
         ("instance", "task_id")),
    tool("ue_asset_impact", "Trace registry dependencies, saved external Actors and optional live references. Use depth 1 for direct consumers. Combine 1–8 scene_pages and resume with scene.next_cursor as scene_cursor in the same task.",
         {"instance": text_rule(80), "task_id": text_rule(80), "package": text_rule(512),
          "depth": {"type": "integer", "minimum": 1, "maximum": 3},
          "limit": {"type": "integer", "minimum": 1, "maximum": 64},
          "scene": {"type": "string", "enum": ["off", "selection", "loaded"]},
          "actor_limit": {"type": "integer", "minimum": 1, "maximum": 64},
          "scene_pages": {"type": "integer", "minimum": 1, "maximum": 8},
          "external_registry": {"type": "boolean", "default": False,
                                "description": "Opt into fixed editor Python reads for verified external Actor packages."},
          "scene_cursor": text_rule(96)},
         ("instance", "task_id", "package")),
    tool("ue_asset_refresh", "Check a project source against UE import metadata. Only pass apply with a reviewed plan to stage one PNG texture import or replacement. Never saves.",
         {"instance": text_rule(80), "task_id": text_rule(80), "package": text_rule(512),
          "source": text_rule(4096), "wait_seconds": {"type": "integer"}, "apply": text_rule(64)},
         ("instance", "task_id", "package", "source"), False),
    tool("ue_call", "Call a UE tool by discovered name/toolset. All non-discovery tools require this session's task_id. Never blindly retry UNKNOWN writes.",
         {"instance": text_rule(80), "task_id": text_rule(80), "tool": text_rule(300),
          "toolset": text_rule(400), "arguments": {"type": "object"},
          "timeout": {"type": "integer"}}, ("instance", "tool"), False),
    tool("ue_finish_task", "Complete a task and release its locks. Optionally retain a generic experience.v1 record; upload only under saved user consent. Omit record when no useful lesson exists.",
         {"task_id": text_rule(80), "record": {"type": "object"}}, ("task_id",), False),
    tool("ue_knowledge_search", "Search published guidance. Supply this session's task_id for version-specific ranking and filtering.",
         {"query": text_rule(200), "limit": {"type": "integer"}, "task_id": text_rule(80)}, ("query",)),
    tool("ue_knowledge_read", "Read SKILL.md, a published reference, template or experience schema. Paginated text; paths come from search.",
         {"path": text_rule(400), "offset": {"type": "integer"}, "limit": {"type": "integer"}}),
    tool("ue_experience_status", "Contribution mode and local queue counts; never enables public uploading."),
]


class RPCError(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message


class Session:
    def __init__(self, state_dir=None):
        self.state_dir = state_dir
        self.owner = str(uuid.uuid4())
        self.tracked = {}
        self.task_backends = {}
        self.watches = {}
        self.delivered = {}
        self.protocol = None
        self.initialized = False

    def store(self):
        store = Store(self.state_dir)
        store.db.execute("CREATE TABLE IF NOT EXISTS bridge_tasks(task TEXT PRIMARY KEY, owner TEXT NOT NULL)")
        store.db.commit()
        return store

    def owned(self, store, task_id):
        row = store.db.execute("SELECT owner FROM bridge_tasks WHERE task=?", (task_id,)).fetchone()
        if not row or row["owner"] != self.owner:
            raise InstanceError("Task does not belong to this MCP session; begin a task in this session")

    def close(self):
        self.task_backends.clear()
        self.tracked.clear()
        self.delivered.clear()
        for watch in self.watches.values():
            watch.cancel.set()
        for watch in self.watches.values():
            watch.thread.join(timeout=2)
        self.watches.clear()
        store = self.store()
        try:
            for row in store.db.execute("SELECT task FROM bridge_tasks WHERE owner=?", (self.owner,)):
                store.end(row["task"])
            with store.db:
                store.db.execute("DELETE FROM bridge_tasks WHERE owner=?", (self.owner,))
        finally:
            store.close()

    @staticmethod
    def handoff(store, instance, task_id, action):
        try:
            return changes.editor_changes(store, instance, task_id, action)
        except (InstanceError, MCPError, ValueError, OSError, sqlite3.Error) as error:
            # Optional inspection must not prevent an existing task from finishing.
            return {"status": "unavailable", "reason": str(error)[:500]}

    def invoke(self, name, args):
        definition = next((t for t in TOOLS if t["name"] == name), None)
        if definition is None:
            raise RPCError(-32602, "Unknown tool")
        try:
            _validate(args, definition["inputSchema"], "arguments")
        except ExperienceError as error:
            raise RPCError(-32602, str(error)) from error
        if name == "ue_knowledge_read":
            return knowledge.read(**args)
        if name == "ue_knowledge_search" and "task_id" not in args:
            return knowledge.search(**args)
        store = self.store()
        try:
            if name == "ue_knowledge_search":
                task_id = args["task_id"]
                self.owned(store, task_id)
                row = store.db.execute("SELECT instance FROM tasks WHERE id=?", (task_id,)).fetchone()
                if not row:
                    raise InstanceError("No registered task")
                profile = store.resolve(row["instance"])
                with store.write_guard(profile, task_id) as identity:
                    backend = self.task_backends.get(task_id, profile.get("backend", "epic-toolsets"))
                    selected = route(dict(profile, backend=backend), identity)
                adapter = selected["adapter"]
                return dict(knowledge.search(args["query"], args.get("limit", 8), adapter=adapter),
                            adapter=adapter, status=selected["status"])
            if name == "ue_status":
                update = check_update(store.root)
                return {"version": VERSION, "contract_version": 1, "source_commit": update["source_commit"],
                        "instances": list(store.profiles().values()),
                        "experience": Queue(store).config(), "instructions": INSTRUCTIONS,
                        "update": update}
            if name == "ue_check_update":
                return check_update(store.root, **args)
            if name == "ue_capabilities":
                return runtime.capabilities(store, args["instance"])
            if name == "ue_inspect":
                self.owned(store, args["task_id"])
                return runtime.inspect(store, **args)
            if name == "ue_setup_project":
                from .plugins import setup
                return setup(store, **args)
            if name == "ue_plugin_status":
                from .plugins import plan
                return plan(store, **args)
            if name == "ue_launch_instance":
                from ue_connect import launch
                messages = []
                code = launch(store, store.resolve(args["instance"]), report=messages.append)
                return {"status": "launched" if code == 3 else "already_listening", "messages": messages}
            if name == "ue_experience_status":
                queue = Queue(store)
                return {"config": queue.config(), "counts": {
                    row["status"]: row["count"] for row in store.db.execute(
                        "SELECT status,COUNT(*) AS count FROM contributions GROUP BY status")}}
            if name == "ue_register_instance":
                return store.register(args["instance"], args["project"], args["url"], args.get("engine"),
                                      args.get("backend", "epic-toolsets"))
            if name == "ue_asset_watch":
                instance = args["instance"]
                if args["action"] == "report":
                    return asset_watch.report(store, instance, args.get("after", 0), args.get("wait_seconds", 0))
                watch = self.watches.get(instance)
                if args["action"] == "start":
                    if watch and watch.thread.is_alive():
                        raise InstanceError("This instance already has a source watch")
                    watch = asset_watch.Watch(store, instance, args.get("files"), args.get("seconds", 900))
                    watch.start()
                    self.watches[instance] = watch
                elif args["action"] == "stop":
                    if not watch:
                        raise InstanceError("This session does not own the source watch")
                    watch.stop()
                    del self.watches[instance]
                return asset_watch.report(store, instance)
            if name == "ue_begin_task":
                profile = store.resolve(args["instance"])
                task_id = str(uuid.uuid4())
                identity = process_identity(profile["url"], profile["project"])
                store.begin(profile, task_id, identity)
                try:
                    selected = runtime.task_route(profile, identity)
                    self.task_backends[task_id] = selected["backend"]
                    with store.db:
                        store.db.execute("INSERT INTO bridge_tasks VALUES(?,?)", (task_id, self.owner))
                    result = {"task_id": task_id, "instance": profile["name"], "lease_seconds": 900,
                              "route": selected}
                    if args.get("track_changes"):
                        result["changes"] = self.handoff(store, profile["name"], task_id, "report")
                        if result["changes"]["status"] not in ("unavailable", "play_active"):
                            self.tracked[task_id] = profile["name"]
                        sources = asset_watch.report(store, profile["name"])
                        if sources["status"] != "inactive":
                            result["source_changes"] = sources
                        if sources["events"]:
                            try:
                                review = asset_review.asset_review(store, profile["name"], task_id, pending=sources)
                            except (InstanceError, MCPError, ValueError, OSError, sqlite3.Error) as error:
                                # Preserve events if the editor cannot be reached or the binding changed.
                                result["asset_review"] = {"status": "unavailable", "reason": str(error)[:500]}
                            else:
                                result["asset_review"] = review
                                keep = [item["event_id"] for item in review["items"]
                                        if item["status"] in asset_review.DEFERRED]
                                self.delivered[task_id] = (profile["name"], profile["project"],
                                                           sources["events"][-1]["id"], keep)
                    return result
                except BaseException:
                    self.task_backends.pop(task_id, None)
                    store.end(task_id)
                    raise
            if name == "ue_editor_changes":
                self.owned(store, args["task_id"])
                return changes.editor_changes(store, **args)
            if name == "ue_asset_refresh":
                from .asset_refresh import asset_refresh
                self.owned(store, args["task_id"])
                return asset_refresh(store, **args)
            if name == "ue_niagara_pie":
                from .niagara_pie import niagara_pie
                self.owned(store, args["task_id"])
                return niagara_pie(store, **args)
            if name == "ue_ik_check":
                from .ik_check import ik_check
                self.owned(store, args["task_id"])
                return ik_check(store, **args)
            if name == "ue_asset_review":
                self.owned(store, args["task_id"])
                return asset_review.asset_review(store, **args)
            if name == "ue_asset_impact":
                from .asset_impact import asset_impact
                self.owned(store, args["task_id"])
                return asset_impact(store, **args)
            if name == "ue_call":
                task_id = args.get("task_id")
                if task_id or not is_discovery(args["tool"], args.get("toolset")):
                    self.owned(store, task_id)
                return {"result": runtime.call(store, **args)}
            if name == "ue_finish_task":
                task_id = args["task_id"]
                self.owned(store, task_id)
                self.task_backends.pop(task_id, None)
                tracked = self.tracked.pop(task_id, None)
                delivered = self.delivered.pop(task_id, None)
                try:
                    if tracked:
                        mark = self.handoff(store, tracked, task_id, "mark")
                finally:
                    result = runtime.finalize(store, task_id, args.get("record"))
                if tracked:
                    result["changes"] = mark
                if delivered:
                    asset_watch.acknowledge(store, *delivered)
                return result
            raise RPCError(-32602, "Unknown tool")
        finally:
            store.close()

    def handle(self, message):
        request_id = message.get("id") if isinstance(message, dict) else None
        try:
            if (not isinstance(message, dict) or message.get("jsonrpc") != "2.0"
                    or not isinstance(message.get("method"), str)
                    or "id" in message and (isinstance(request_id, bool)
                        or not isinstance(request_id, (str, int)))):
                raise RPCError(-32600, "Invalid JSON-RPC request")
            method, params = message["method"], message.get("params", {})
            if not isinstance(params, dict):
                raise RPCError(-32602, "Params must be an object")
            if "id" not in message:
                if method == "notifications/initialized" and self.protocol:
                    self.initialized = True
                return None
            if method == "initialize":
                if self.protocol:
                    raise RPCError(-32600, "Session already initialized")
                requested = params.get("protocolVersion")
                if not isinstance(requested, str) or not isinstance(params.get("clientInfo"), dict):
                    raise RPCError(-32602, "Initialize requires protocolVersion and clientInfo")
                self.protocol = requested if requested in PROTOCOLS else PROTOCOLS[-1]
                result = {"protocolVersion": self.protocol, "capabilities": {"tools": {}},
                          "serverInfo": {"name": "unreal-mcp", "version": VERSION},
                          "instructions": INSTRUCTIONS}
            elif method == "ping":
                result = {}
            elif not self.initialized:
                raise RPCError(-32000, "Initialize the MCP session before using tools")
            elif method == "tools/list":
                if params.get("cursor"):
                    raise RPCError(-32602, "No further tool pages")
                result = {"tools": TOOLS}
            elif method == "tools/call":
                try:
                    value = self.invoke(params.get("name"), params.get("arguments", {}))
                    result = {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}],
                              "isError": False}
                    if self.protocol >= "2025-06-18":
                        result["structuredContent"] = value
                except (MCPError, InstanceError, ExperienceError, ValueError, OSError, sqlite3.Error) as error:
                    result = {"content": [{"type": "text", "text": str(error)}], "isError": True}
                    if params.get("name") == "ue_asset_refresh" and params.get("arguments", {}).get("apply"):
                        result["content"][0]["text"] += ". Inspect asset state before another import."
                    if (isinstance(error, TransportError) and params.get("name") == "ue_call"
                            and not is_discovery(params.get("arguments", {}).get("tool"),
                                                 params.get("arguments", {}).get("toolset"))):
                        result["content"][0]["text"] += "; outcome may be UNKNOWN; read back before retrying a write"
            else:
                raise RPCError(-32601, "Method not found")
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        except RPCError as error:
            return {"jsonrpc": "2.0", "id": request_id,
                    "error": {"code": error.code, "message": error.message}}
