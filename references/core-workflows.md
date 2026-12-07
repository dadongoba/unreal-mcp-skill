# Core authoring and verification reference

Read only the rule relevant to the task. Scope the observations to their tested
UE build, backend, and editor language. Active routing and task ownership are
defined in [SKILL.md](../SKILL.md).

## Self-Maintenance Protocol

Maintainers can review [CONTRIBUTING.md](../CONTRIBUTING.md) to place verified
lessons. Ordinary editor tasks use the optional [experience workflow](experience-contribution.md).

## Verification by outcome

| Change | Evidence to collect |
|---|---|
| Property, component, or transform | Read back the affected state at the correct scope. |
| Graph wiring | Check the intended pins and connections, compile, and verify removal of the nodes that the edit was supposed to remove. |
| Runtime behavior | Run the relevant PIE scenario or assertion when available. Record the observed behavior. |
| Saved asset, duplicated level, or map | Verify persistence when requested or when the save path is known to report misleading success. |
| Layout, animation pose, or rendering | Capture the result when visual evidence answers the user's question. |

Verify the requested outcome even when a template matches. Use current results
to avoid repeating checks that add no evidence.

## Resource Lifecycle

Track temporary artifacts created for this task. Remove disposable task-owned
files after verification when they have no further use. Preserve user files,
existing project artifacts and evidence still needed for diagnosis.

## Blueprint Editing Workflow

For edits, inspect the existing Blueprint and modify the requested subgraph or
property. For creation, set up the parent, variables and components that the
design requires. Use the live schema and node registry for unfamiliar IDs.
Treat scripts/bp_template.py and scripts/verify_bp.py as scoped examples with
5.8 names. Discover a matching tool before running a batch script. Compilation,
state readback, persistence, and PIE answer different questions.

## Common Pitfalls (Law Groups)

Format: `G. [Tag] Law`: symptom → fix. Grouped by semantic law (v2.11 refactor) — original pitfall numbers cited in parens; do NOT renumber. Incidents #1-#4 predate this format (encoded as dsl_syntax R3/R4/R6 + Idempotency table — see `references/pitfalls_archive.md` v2.3.1). Full per-incident detail: `references/history/UE_Test_Achievements.md`.

### G1/G4 [Collision] → MOVED to `capabilities/physics-collision.md` §4 (G1: #10 #41 #45 #48 #51 · G4: #7 #8 #35 #38 #40)

### G2 [Node] DSL writes and readback (#49 #50 #33)
On the tested 5.8 workflow, clean same-name event writes could replace an event
body. Failed or partial writes could leave duplicate entry nodes or stale
chains. Inspect the affected graph, then delete only obsolete nodes identified
by exact reference within the intended edit. Verify the expected connections
and removals. Readback may print internal bool names (e.g. GetbArmed) or
different casing. Resolve node IDs against the registry when writing.

### G3 [Flow] Verify saves at the required scope (#19 #43 #46)
New assets need an explicit save when persistence is part of the task. World
Partition and .umap save/duplicate results were misleading in tested incidents.
Verify an affected map or duplicate by its destination file or by reopening it.
Treat temporary World Partition levels with private HLOD references as a separate
case and diagnose the save path before retrying.

### G5 [Input] Player interaction reality (#9 #52)
Flying DefaultPawn CANNOT push physics bodies — displacement triggers are unreachable; trigger on PROXIMITY: `Game|GetPlayerPawn` + `Transformation|GetDistanceTo(:OtherActor tgt)` < ~250 (#52). Non-Pawn actors ignore keyboard until `Input|EnableInput` + GetPlayerController in BeginPlay (#9, archived). Log forensics: `GetLogEntries(category:"", pattern:...)` — prints carry per-UAID identity + timestamps + build fingerprints (#52).

### G6 [Node] DSL structure laws (#12 #14 #30 #48b)
Top level = event/fn only; everything else nests inside (#30). Arithmetic binary-only, nest or bind (#14, R3). Input-key events must be `create_node`+Python wired, not DSL events (#12, R2). For/if bodies: keep to SetVar/PrintString only — pure nodes get hoisted & mis-wired (see G1 #48).

### G7 [Pin] Name & path formats (#5 #13 #27 #28 #29)
Path types differ: asset `BP.BP` / graph `BP.BP:EventGraph` / CDO `Default__BP_C` / component `BP_C:Comp_GEN_VARIABLE` — match to the tool (#5). SpawnActor Class pin wants `_C` (#13). Bool var nodes drop the b-prefix in input ids (#27, G2). Cast outputs have spaces (`AsBP Grid Game Mode`); wildcard Object needs typed source (#28). Cross-BP member id: `Class|<NameNoUnderscores>|<Func>` (#29).

### G8 [Node] Pick the shortest reliable discovery path (#11 #26 R8)
Reuse a live schema already confirmed for the selected editor generation.
Describe an unfamiliar toolset before writing. Use matching template IDs and the
offline dictionary as starting points; verify unfamiliar or version-sensitive
IDs and pin names with the live registry. A failed write requires readback
before retry if partial changes are possible.

### G9 [Flow] Resolve template, asset, and placed instance (#25 #34 #47 #53)
Check which object owns the value and whether the change should affect one
instance or the Blueprint class. Placed instances and PIE can retain stale
bindings after a class edit. Read back the instance before considering a
replacement, and preserve instance overrides and references. For the observed
5.8 instance struct write issue, use targeted leaf writes and verify the result.
See the versioned capability notes for Level Blueprint access.

### G10 [Other] Environment & session traps (#4 #6 #15 #16 #18 #22)
Scripts abort on first tool error (try/except does NOT catch) — keep idempotent, results[] lists, risky calls last (#4-family, active #42). Historical native Codely session behavior (#15): starting Codely before UE could leave its tool catalog empty. The managed bridge can start before Unreal. write_file needs absolute paths into Content/Saved (#16). Native dialogs (firewall/Restore Packages) block headlessly — see screen_control.md (#18). SlateInspector recovers via Observe cycle + 5s wait (#22). Console/OutputLog drawer + LiveCoding specifics: archived #17 #21 #23 #39; Sequencer/Niagara/SaveGame specifics: archived #31 #32 #36 #37 — `references/pitfalls_archive.md`.

### G11 [Flow] Ground height and live scene paths (#20 #24 #44)
Trace or inspect the ground when large terrain could hide a newly placed
actor. Use the user's requested location or an appropriate reference point such
as a PlayerStart. Resolve the PIE world for runtime reads; editor actor
references do not identify the active PIE actor automatically.

### G12 [Other] Use current tool schemas (2026-08-29 observations)
Parameter names and references vary across toolsets. Match the live schema and
check reference type errors against it. In the tested 5.8 tooling, class
parameters often wanted a full object path, World parameters expected the World
object, and actor properties needed live actor references. Use validation errors
to refine diagnosis; discover missing arguments before mutating the project.

### G13 [Other] Modal interruption and AnimBP boundary (UE 5.8 observations)
A native modal can interrupt an editor task. Identify the selected editor and
dialog before choosing a host-permitted recovery. After recovery, read back any
interrupted write. The tested 5.8 generic Blueprint creation route refused an
AnimBlueprint parent. Check the current version and schema before drawing a
broader conclusion.

### G14 [Flow] Level Instance coordinate systems (2026-08-29)
Target the parent-level shell to move an instance placement. Target the
sub-world actor when changing instance contents. Confirm the reference and read
back the relevant transform. Use a visual check when the requested outcome
depends on spatial appearance.

### G15 [Node] Diagnose residue without sweeping unrelated nodes (2026-08-29)
Repeated or interrupted DSL writes can leave duplicate event entries or call
chains. Inspect the changed graph region and compare it with the intended edit.
Only remove residue attributable to that edit. Unconnected nodes can be
intentional; preserve unrelated graph regions. If a read becomes empty after
compile/save, check other graph readers or refresh the asset before concluding
that nodes are absent.

### G16 [Node] Cross-BP node creation & the dictionary-namespace trap (2026-09-06)
Three user reports, all LIVE-TESTED FALSE: (a) create_node DOES create cross-BP nodes with `Class|<NameNoUnderscores>|<Func>` — Actor BP AND WBP graphs, against UNCOMPILED targets, no declaring_class (it cannot rescue bare names); (b) ToString works at the FULL path `Utilities|String|ToString(Integer)` — the reported form omitted the String segment; (c) BOTH create_node and write_graph_dsl build them (DSL preferred: wires in one shot). ROOT CAUSE = THE NAMESPACE TRAP: node_dictionary display_name/category are PALETTE names, not tool type_ids (`float * float`→`Utilities|Operators|Multiply`; `Flow Control|Branch`→`Utilities|FlowControl|Branch`; `To String (Integer)`→`Utilities|String|ToString(Integer)`); display forms FAIL in create_node — verify dictionary-sourced ids with find_node_types first. Same battery verified: return type needs add_function_param(input_param=false) (DSL (return x) does NOT infer it — call nodes otherwise show no ReturnValue pin); multi-param events = ONE parenthesized list `(MyGeometry InDeltaTime)`; widget events need `AddEvent|UserInterface|` prefix (bare EventTick FAILS in WBP graphs); cross-BP :self must be wired unless caller IS the target class. `[VERIFIED 2026-09-06 UE5.8-EN — PIE: spawned→called→printed "42"]`

### G17 [Node] Cast-family trap: inverted underscore rule + locale + the GAOC bypass (2026-09-06)
User finding validated + extended. DSL failed on `Utilities|Casting|...` in a zh-locale editor (palette `工具|Casting|...`); GAOC's ActorClass pin TYPES its output, so no Cast needed. LIVE-TESTED (EN) refined the root cause: the id form was ALSO wrong — Cast ids KEEP underscores (`Utilities|Casting|CastToBP_Inventory` works; stripped `CastToBPInventory` fails "does not exist" even in English), opposite of cross-BP rule R12. Project-BP casts are NOT in the palette list (engine-class casts only, 5964 nodes) — only find_node_types with the underscore-kept name finds them. Cast's category likely localizes in zh editors while function-node categories (Actor|, Game|...) stay untranslated — EITHER error kills Cast; the two opposite rules (R12 strip vs R15 keep) make Cast the #1 footgun. **PATTERN: prefer typed-source over Cast** (R27): generic nodes with Class pins output the specialized type — `(Actor|GetAllActorsOfClass :ActorClass "BP_Inventory_C")` → foreach elem feeds `Class|BPInventory|GetTotalItems :self elem` directly (PIE-verified: printed 42 per instance, zero Cast nodes). Use Cast only when no typed source exists (GameMode→Door chains) — remember its underscore-kept id. `[VERIFIED 2026-09-06 UE5.8-EN — CastToBP_Inventory + GAOC no-cast chain both compiled & PIE'd]`

### G21 [Other] Host-memory exhaustion masquerading as GPU OOM (`OutOfMemory` + `D3D12Util.cpp:815 "Out of video memory"`) (2026-09-30)
VRAM had 6.4 GB free of a 9.3 GB budget while RAM/commit was exhausted (1.76 GB free of 32 GB; commit 46.9/47.2 GB) — the D3D12 allocation died for lack of host commit. Read the full memory block at the fatal error before blaming the GPU; fixes (fewer shader workers, bigger pagefile) and the exact numbers: `capabilities/env-session.md` §4 G21. Related: G23 (SM6 targeted formats) and G22 (long first load / `wait` timeout). `[VERIFIED 2026-09-30 UE5.8-EN diagnosis; mitigation UNVERIFIED]`

## Reference Index

| Need | Read |
|---|---|
| Node IDs and pin syntax | [Node types](node_types.md), [DSL syntax](dsl_syntax.md), scripts/search_node_dict.py |
| Version evidence | [Capability boundaries](capability_boundaries.md#version-quick-reference) |
| Tool arguments | Live schemas, with [5.8.3 reference parameters](tool_schemas.md) as background |
| Common design patterns | [Unreal conventions](ue_conventions.md), [templates](templates/README.md) |
| Routing examples | [Workflow examples](few_shots.md) |
| Connection failure | [Editor session diagnostics](capabilities/env-session.md#connection-and-tool-discovery-troubleshooting) |
