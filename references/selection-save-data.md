# Saving and gameplay data | 存档与数据

Classify data by its lifetime and audience. Inspect existing definitions,
slot formats and migrations before changing an existing project.

| Requirement | Start with |
|---|---|
| Authored item, ability, or quest definition | Data Asset for individually authored definitions and references. Data Table for many entries using the same row schema. |
| Health, score or equipped item during play | Keep state with its gameplay owner. Replicate only what the intended clients need. |
| State surviving a map change in the same game instance | GameInstance or GameInstanceSubsystem. Add persistence when the data must outlive the process. |
| Local progress, checkpoints or world changes | Custom SaveGame class and explicit slot/profile rules. Save versioned values and stable identifiers so the next session can reconstruct state. Consider async save for gameplay autosaves. |
| Supported graphics options | Reuse the project's GameUserSettings path and keep it separate from progression. |
| Shared or cross-device progress | Reuse the project's authorized account/backend storage. Define who can write, and how offline or conflicting changes are handled. |

Before changing a shipped save format, inspect and test old save data. Use
an additive change or a migration that preserves existing progress. Plan
behavior for missing and unreadable slots.

**Case:** “重进游戏要保留背包、门的状态和画质设置。” Save item IDs and
counts and stable door IDs with state. Resolve definitions from authored
data. Use GameUserSettings for applicable graphics settings. Verify a full
restart and load, a new profile, and an old save where applicable.

References: [Saving and loading](https://dev.epicgames.com/documentation/unreal-engine/saving-and-loading-your-game-in-unreal-engine),
[Game objects](https://dev.epicgames.com/documentation/en-us/unreal-engine/game-objects-in-unreal-engine).
