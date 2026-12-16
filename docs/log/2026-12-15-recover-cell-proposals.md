# Keep a refused cell edit for explicit reapplication (#1381)

## Shipped

Keep the original SHA-256 and WriteCells arguments privately by chat and resolved workbook at either stale-write refusal. A local API review returns current workbook contents and records the reviewed version. Only a separate apply request with that version and draft ID can write, under the existing workbook lock and current access. Successful apply consumes the draft. Thread deletion removes its store. No new checks or I/O on successful ordinary saves.

## Checked

16 targeted tests passed, including both refusal paths, the edit guard and the updated OpenAPI snapshot. After restart a second chat saw no draft. A further peer save caused 409 and left the bytes intact. Review and explicit apply changed 120 to 90 while preserving the peer’s other cell. Backend fast checks passed.

Review fixes cover a chat-only folder, a downgrade to read access and a scheduled run’s writable folder. The latter was refused before the fix. Removing the folder still prevents recovery. All 22 targeted draft, thread and schema checks passed.

A successful apply keeps its receipt in the same private database. After a lost reply and restart, the same authorized request retrieves the original result, including a guarded copy path, without rewriting later changes. Both cases returned 404 before the fix. Another chat or a revoked grant cannot read the result.

A cached date formula used to return 422 after writing. The first response and retries now use the same JSON with an ISO timestamp.

## Not verified

Browser UI (API only), source CSV replay and interruptions inside the workbook writer.

## Follow-ups

CSV-backed blocks can be inspected but require separate source review. Replaying a mutable CSV by filename would not preserve the proposed values.
