# Verify real Office inputs for the edit-fidelity benchmark (partly shipped)

Why: #1510 needs repeatable edits on the same public files across systems.

## Shipped
- The Office runner takes a fidelity manifest and an explicit dev or held split.
  It verifies downloaded and cached inputs against pinned sizes and SHA-256 digests
  before running any tasks. Its usual cost and usage rows include edit correctness
  and preservation separately.
- A local HTTP fixture exercises scoring and refusal without a model call.

## Not verified
- No paid run or public file download.

## Follow-ups
- #1510 B2 adds the reviewed files' task descriptions. Stages C and D cover
  baselines and publication.
