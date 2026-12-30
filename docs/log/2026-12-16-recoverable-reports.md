# [workflows] Allow future report writes for five recoverable formats (#1106)

## Shipped

Bind the saved permission to the resolved report and its format-specific writer. Preserve the previous bytes during replacement under the revision lock. A fallback copy leaves the retained undo intact. The workflow control lists the supported formats.

## Checked

The new Markdown case failed before the change. Workflow prompt counts, step writes and scheduled reach tests passed (24 passed, one Windows skip). These check 1 + 0 prompts for supported reports, 1 + 1 for an unsupported extension, binding changes and exact undo bytes. Backend fast checks and tsc -b passed.

## Not verified

Windows account binding locally. Screenshots use the actual control with a fixture task.
