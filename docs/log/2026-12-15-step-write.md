# Saved workflow permission for a text report

## Shipped

A person can review, save and revoke one exact report write under the saved
task's settings. The permission applies to subsequent runs only. A workflow
edit, a different file or overwrite policy, or changed workspace permissions
require fresh approval. Copied workflows carry no grant.
Windows uses the process account SID. The run takes a private copy of the grant ID
under the task lock. Two actions in the same clock tick remain ordered, and an
existing run cannot inherit permission saved later.

## Checked

Scripted model counts for #1106 and #1428. The two scheduled runs ask 1 + 1
without an edit and 1 + 0 after the explicit edit. PowerPoint still asks 2 / 0
and Excel 1 / 0 in Normal / Auto. No live model was used.

## Not verified

Windows user profiles and live model behavior. The grant covers one top-level
bounded step and a workspace text report. Other actions retain their policies.
