# Complete the validation evidence for the first three checks (#1438)

## Shipped

The existing checks used identical names for two storage modes and only checked the status for missing skills. Distinguish the names, verify both messages and confirm an unavailable registered asset leaves the existing copy intact.

## Checked

Normal tier. All 85 tests across the five relevant suites passed on Linux. Ruff passed. #1449 already supplies the response corrections and the accepted and refused operation pairs. This PR adds the missing checks without changing production behavior.

Collins can use these categories to match tests to private findings. Alert numbers were unavailable to this session.

| Finding | Evidence | Proposed disposition |
|---|---|---|
| Workspace read | `test_workspace_operation_preserves_unrelated_files[read]` | Keep open for scope comparison |
| Workspace write | `test_workspace_operation_preserves_unrelated_files[write]` | Keep open for scope comparison |
| Design lookup | `test_lookup_and_copy_require_a_registered_asset` | Compare registration and missing asset cases |
| Design copy | `test_lookup_and_copy_require_a_registered_asset` | Compare destination and preservation checks |
| Conversation state | `test_state_files_belong_to_one_conversation` | Compare both naming modes |
| Skill source | `test_skill_failures_offer_fixed_corrections` | Candidate fix in #1449 pending rescan |
| Plugin lookup | `test_skill_failures_offer_fixed_corrections`, `test_plugin_file_and_install_feedback` | Candidate fix in #1449 pending rescan |
| Skill removal | `test_skill_failures_offer_fixed_corrections` | Candidate fix in #1449 pending rescan |
| Upload | `test_upload_skill_rejects_malformed_skill_md`, `test_upload_skill_rejects_unsupported_extension` | Candidate fix in #1449 pending rescan |
| Workflow answer | `test_an_ask_steps_answer_is_checked_then_continues_the_run_lg` | Candidate fix in #1449 pending rescan |

Missing skill feedback is also pinned by `test_get_skill_files_unknown_skill_name_404s` and `test_get_skill_file_content_unknown_skill_name_404s`.

## Not verified

Windows and private Code Scanning comparison. No alerts were dismissed.

## Follow-ups

Collins can compare each finding with the named test and rescan before making a decision.
