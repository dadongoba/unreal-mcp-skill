# Multiplayer and state ownership | 联机与状态归属

Identify who can change the state, who needs to see it, and how long it must
survive. Inspect the project's gameplay classes and online flow before adding
a new owner.

| Requirement | Start with |
|---|---|
| Match rules, spawning, and win conditions | Server GameMode. Publish the public match state through GameState. |
| Score or team visible to other players | Replicated PlayerState. Keep private data on an appropriate owner-only path or on the server. |
| Shared door, pickup, or objective state | Server-authoritative actor or component. Replicate the state other players need to reconstruct. |
| Client requests an interaction | Send intent through an appropriate client-owned actor. Validate and apply it on the server. Network ownership controls RPC routing; authority determines whose state is accepted. |
| Temporary sound or flash | Derive presentation from gameplay state when appropriate. A transient event can be missed by late joiners and should carry only effects that can be missed. |
| Progress needed after reconnect or a server restart | Decide the persistence boundary separately. See [saving and data](selection-save-data.md). |

For an existing project, reuse its replication model before introducing
prediction, new replicated actors, or online service dependencies. Confirm
whether the goal requires a listen server, a dedicated server, or only local
multiplayer, since these change the runtime checks.

**Case:** “两个人都能开门，后进来的玩家也要看见门开着。” Replicate the
server's door state. Test two clients, late join, and rejection of an
out-of-range interaction. Add dedicated-server or packaged coverage when
that is part of the target deployment.

References: [Networking overview](https://dev.epicgames.com/documentation/unreal-engine/networking-overview-for-unreal-engine),
[GameMode and GameState](https://dev.epicgames.com/documentation/en-us/unreal-engine/game-mode-and-game-state-in-unreal-engine).

