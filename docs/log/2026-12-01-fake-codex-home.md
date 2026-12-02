# Code module tests keep fake threads in their temporary home (shipped)

The adapter, agent and installer tests pass their temporary Codex home to the fake app-server. A run from a Codex session previously inherited the developer's home and timed out when the fake could not save its thread there.

The round-trip test checks where its thread was saved. The fake serializes access to its thread file so parallel turns in the same test can share it.
