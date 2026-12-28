# Check UE 5.9 imports after external file changes

Use a registered, managed Epic MCP task. Resolve the intended source file
and package before checking. This workflow leaves the editor's automatic
import settings alone and runs on demand.
For an export expected later, [watch the source file](asset-watch.md) first.
Recheck its current revision after receiving an event.

## Batch review

With pending watch events, `ue_begin_task` with `track_changes=true`
includes `asset_review`. It rechecks the actual source and registered UE
package for each distinct mapping, even if a file was restored after export.
Use `counts` for a summary and `items` for evidence. `reviewed` describes
check coverage. Inspect each status before reporting that assets are current.
For a changed source, `direct_referencers` includes the direct package count
and up to five paths. An unavailable reference query gives no count. Inspect
[live reference chains](project-development.md#live-asset-impact) when a
replacement could affect other assets.

Call `ue_asset_review` with `instance` and `task_id` to repeat the pending
checks. To specify 1–16 mappings, supply `files` as an array of objects
containing `source` and `package`. The tool performs no import, save or
event acknowledgement and issues no write plans.

```sh
python scripts/ue_asset_review.py --instance NAME --task-id TASK
python scripts/ue_asset_review.py --instance NAME --task-id TASK --file SourceArt/T_Wall.png /Game/Art/T_Wall --file SourceArt/T_Roof.png /Game/Art/T_Roof
```

- `source_missing` means the file was absent on disk. `missing` means the
  editor and disk lack the target package. Never infer deletion intent.
- `mapping_conflict` means distinct source paths point at the same package.
  Confirm the correct source before requesting an individual refresh.
- `partial` indicates a truncated journal or deferred work. Review
  `play_active`, `registry_pending`, `source_unstable`, `read_error` and
  `budget_exceeded` again after the blocking condition clears. Automatic
  reviews budget 256 MiB of source reads and stop starting new checks after
  15 seconds. Explicit reviews can check larger files. CLI exit code 3
  signals partial coverage and 2 indicates a failed invocation.
- `unavailable` at handoff leaves pending events intact. Verify the editor
  binding and retry the read. For an authorized change, obtain a fresh
  single-file plan using the steps below.

## Check first

Call `ue_asset_refresh` with `instance`, `task_id`, `package` and `source`.
Use the package path without the object suffix. Supply a project-relative
source path or an absolute path inside the project. For a file just exported
into a monitored folder, `wait_seconds` allows one delayed recheck (0–15).

```sh
python scripts/ue_asset_refresh.py --instance NAME --task-id TASK --package /Game/Art/T_Wall --source SourceArt/T_Wall.png --wait-seconds 3
```

The checker compares the supplied file with a single `AssetImportData` record,
including the package-relative source path and UE's `FileMD5`. An identical
filename in another directory does not establish the source. The checksum
is a content comparison for import bookkeeping. It provides no authenticity
guarantee. For PNG textures the checker also reads dimensions from the PNG
header and the editor's asset tags.

| Status | Next action |
|---|---|
| `current` | Skip importing. The saved package exists and the observed source revision matches. |
| `missing` or `changed` | Inspect the proposed operation. Only a supported PNG can produce a plan. |
| `play_active` | Defer until PIE ends. Never stop someone else's play session for refresh. |
| `unsaved` | Preserve pending edits. Review current settings and source data with the owner. |
| `registry_pending` | Disk and registry disagree. Wait and check again before creating anything. |
| `ambiguous_source`, `source_mismatch`, `unknown_revision`, `dimension_mismatch` | Inspect the import path, settings and metadata. Do not force replacement. |

## Stage only when authorized

For a requested new PNG texture or an authorized replacement of an existing
Texture2D, pass the exact returned `plan` as `apply` with the same arguments
and task. A replacement uses native `ImportFile` and can change texture
settings. Review the intended compression, LOD group, normal map treatment
and sRGB. Use the project's own pipeline for custom import settings, multi-file
assets, meshes or materials.

```sh
python scripts/ue_asset_refresh.py --instance NAME --task-id TASK --package /Game/Art/T_Wall --source SourceArt/T_Wall.png --apply PLAN
```

The helper checks the task, source and package again and makes at most one
import request. A concurrent automatic import can satisfy the request without
another write. The final checks and UE import are separate operations. Avoid
simultaneous edits to the same asset. A plan does not authorize an overwrite.

- `staged` means the expected object path, class, source revision, dimensions
  and unsaved state were read back in the editor. Inspect the settings and
  visual result as needed. Save only the intended asset when authorized, then
  run the check again without `apply` and confirm `current`.
- `unknown` or `unverified` means a write may have landed. Read back before
  deciding what to do. Never retry a write on a timeout. Inspect the status
  field even when the MCP envelope succeeded.

## Editor evidence

On Windows UE 5.9.0 CL 61469031 in an isolated NullRHI project, placing and
changing a PNG in Content did not automatically import it during the observation
window. Import metadata distinguished a 16×16 source from a 32×32 replacement.
The MCP helper staged a replacement, preserved the dirty state, and skipped
the same revision after a separate save. The CLI also staged a new texture
from SourceArt. PIE blocked import. `GetSize` required rendering on this build,
so the test used `GetAssetTags` dimensions. Visual quality was not evaluated.
