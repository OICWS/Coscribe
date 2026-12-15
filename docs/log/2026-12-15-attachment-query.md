# Read conversation attachments under current folder access

## Shipped

Activity resolves the attached files that still exist and retains fork markers. Replay, export,
workflow drafting and stored conversation reads check access after loading the snapshot.
A turn that could quote a withdrawn file retains its position with a notice. New turns record
the original root so a relative name cannot silently follow a workspace change. A missing
checkpoint has no references. A scheduled review needs the run and its grants.

## Not verified

Older turns without a recorded root still resolve relative paths in the current workspace.
Access checks cover structured references. Free text has no reliable file provenance.

## Follow-ups

The next stage in [Office Runtime](../office-runtime.md) moves decisions behind the runner boundary.
