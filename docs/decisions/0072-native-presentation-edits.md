# 0072. An imported presentation keeps its native slide parts

Status: proposed. Adds to 0010 and 0016 for #1359. Narrowed by 0105 for generated decks.

## Context

An uploaded PPTX can contain masters, third-party parts, macros, nested groups, comments,
animations and relationships the page compiler does not author. Inferring a page source
from the preview would lose information. Even serializing an entire imported presentation
through a high-level library can remove package parts that it did not load.

## Decision

Keep one owner for each deck. An existing pages manifest keeps the SVG and section workflow.
An imported deck owns its OOXML. It keeps the Office preview and advertises an optional native
editing capability. Clients without the capability keep their read-only fallback.

A native edit carries the scoped path, the SHA-256 of the complete original package, the
presentation's slide ID and a non-visual shape ID local to that slide. The server resolves
the target again under the deck lock, checks the requested operation against that object,
validates the changed slide and atomically replaces the file after a final revision check.
The operation changes a single slide XML part. A new image also appends its media part,
relationship and content type. Unrelated members keep their uncompressed bytes. A failed
edit cannot advance history. Neither preview nor selection rewrites the package.

## Consequences

Simple text, fill, deletion and insertion can be offered without approximating unsupported
objects. Rich text and groups need finer-grained operations before editing their contents.
A bounded process-local undo history keeps original package bytes out of workspace sidecars.
Closing the process, eviction or external changes can end that history. The final external
file check and replacement are separate filesystem calls. Office file locks still apply.
