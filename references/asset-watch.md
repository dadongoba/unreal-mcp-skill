# Watch project source files between tasks

Use this for a specific export or shared editing interval. The watcher checks
named local files without an editor connection or task lease. It never calls UE,
imports, deletes or saves assets. Review the current source and editor state
before acting on a report.

## MCP session

Start `ue_asset_watch` on the registered instance. Use a project-relative path
and its intended `/Game` package. The source can be absent when the watch starts.

```json
{
  "instance": "main",
  "action": "start",
  "files": [{"source": "SourceArt/T_Wall.png", "package": "/Game/Art/T_Wall"}],
  "seconds": 900
}
```

- One watch per instance in the local runtime covers 1–16 files for 1–3600
  seconds, default 900. Avoid symbolic links, binary Unreal packages and
  directories. Stop and start again to change the file list.
- Use `{"instance":"main","action":"report"}` for unacknowledged events.
  To wait up to 10 seconds for events newer than ID 27, add
  `"after":27,"wait_seconds":10`. Maximum wait is 15 seconds. No unsolicited
  messages are sent to chat.
- Use `{"instance":"main","action":"stop"}` from the session that started
  the watch. Closing that session or reaching the deadline also stops it.
  A different session using the same runtime can still read pending events.
- On `ue_begin_task` with `track_changes=true`, inspect `source_changes`
  and [asset_review](asset-refresh.md#batch-review) alongside [editor changes](editor-changes.md).
  Explicit successful finish acknowledges delivered events except the latest
  event per deferred mapping. A failed batch leaves all its events pending.
  Later changes and events from an interrupted task remain available.

## CLI

Run from the Skill directory, repeating `--file SOURCE PACKAGE` as needed.
The first command stays active and prints events. Use another terminal for
reports or acknowledgements. Ctrl+C stops the runner.

```sh
python scripts/ue_asset_watch.py --instance main run --file SourceArt/T_Wall.png /Game/Art/T_Wall --seconds 900
python scripts/ue_asset_watch.py --instance main report --wait-seconds 10
python scripts/ue_asset_watch.py --instance main ack --through 27
```

Replace 27 with the last reviewed ID. Acknowledgement affects the shared
pending list for this instance and registered project.

## Evidence and limits

The watcher samples file metadata about once a second. Two stable observations
trigger content comparison. A timestamp-only change produces no modification
event. Rapid intermediate edits and edits preserving all sampled metadata may
be missed. A quiet interval cannot guarantee the exporter has finished.

Use the newest event for each file. On `created` or `modified`, inspect the
automatic review or call `ue_asset_review` in a managed task.
On `deleted`, check whether the source moved. Never delete the UE asset based
on that event. On `unreadable`, wait for recovery and recheck. A `readable`
event indicates access returned with unchanged content.

The local runtime keeps up to 64 pending events per instance, including the
relative path, package, change kind, event ID and observation time. It stores
no source bytes in the event journal. If `truncated` is true, older events
through `dropped_through` were evicted. Recheck affected sources. A stale or
failed worker cannot establish coverage. Changes outside the watch interval
require a fresh check.
