# Client compatibility checks

Use these checks when a host has trouble loading the skill or calling Unreal.

1. Confirm the host can load SKILL.md and follow next_offset when knowledge is
   paginated. On a CLI-only host, try launch.py knowledge read.
2. For a live task, verify the selected instance with ue_capabilities. Use its
   schema to make one task-relevant read-only call under an appropriate binding.
3. If catalog discovery works but the call fails, inspect the host error,
   listener identity and backend contract. See [connection diagnostics](capabilities/env-session.md#connection-and-tool-discovery-troubleshooting)
   and [backend compatibility](backends.md).

Use the same task and verification principles across clients. Choose the
verification step based on the requested result and the evidence available.
