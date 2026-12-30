# Agent Plugins 1.0.0 manifest schema

Codex 0.180.0 accepts a root manifest with the [1.0.0 schema](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/utils/plugins/src/plugin_namespace.rs).
It rejects 1.1.0 before trying the Codex manifest. The PDF plugin therefore
targets 1.0.0 for installation from the same checkout in both clients.

The offline test uses an unmodified copy of
[`schemas/1.0.0/plugin.schema.json`](https://github.com/agentplugins/agent-plugins-spec/blob/3d00b03add3144cf21697ece5b233cb2af41d886/schemas/1.0.0/plugin.schema.json).
Its SHA-256 is `0a4aad95ce337878ad38802ebf0daa3fde76abe3f65400c86bcbb1ec0b3ab883`.
The project's [licensing terms](https://github.com/agentplugins/agent-plugins-spec/blob/3d00b03add3144cf21697ece5b233cb2af41d886/LICENSE.md)
place both schemas under the [Apache License 2.0](../agent-plugins-1.1.0/Apache-2.0.txt).
