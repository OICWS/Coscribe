# Edit a PowerPoint copy from a local agent (#1261 E4)

The [PPTX Editing guide](../../plugins/pptx-editing/skills/pptx-editing/SKILL.md) is in
both marketplaces. Local stdio checks the source, output and picture paths against
the shared folder. It uses the same revision check and new-copy writer as the CLI.
The HTTP tool list is unchanged.

## Checked

The stdio test inspects a deck, changes its title and reopens the two outputs with
the CLI. It checks refusal of stale revisions, existing outputs and paths outside
the folder. The plugin installation test reads each marketplace and its manifest.

## Not verified

The live agent run and fidelity comparison follow separately.
