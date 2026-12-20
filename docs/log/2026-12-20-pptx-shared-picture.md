# Shared embedded picture replacement (partly shipped)

## Shipped

The app, CLI and local stdio MCP use the same raster checks and replacement
operation. The receipt retains the shape ID. Only the embed reference is
authorized within that shape. Crop, frame, effects and sibling objects stay
protected even when changed before the save plan is captured.

A PNG shared by two same-name pictures and a second slide was replaced with a
JPEG on one target. Tests reopened the files, compared image bytes and checked
the crop, rotation and frame. Changes to shared media or the target crop
refused publication. The CLI also exercised mixed edits in one new copy.

## Not verified

Desktop PowerPoint rendering and Windows file sharing require external checks.

## Follow-ups

Sync after the bounds prerequisite merges. Original media may remain in the
package. Replacement cannot guarantee redaction.
