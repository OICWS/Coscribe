# coscribe-pptx

Turn a folder of SVG pages or positioned HTML sections into editable PowerPoint slides.
Install the wheel and run these commands from the parent of the pages folder.

```sh
coscribe-pptx build pages out.pptx
coscribe-pptx check out.pptx
```

Name one slide per file. The builder sorts by number in the file name, so
`2.svg` precedes `10.html`. Keep linked pictures under the pages folder.
The builder writes `build.json` in the pages folder with the relative deck path, source and
slide hashes, package digest and picture fingerprints. It refuses to overwrite a
deck changed since the last build. Use a new output name to keep those changes.

Both commands print JSON. Exit 0 means the checks passed, 1 means the report
has errors to fix and 2 means the command failed. A build may write a preview
with errors. Checking an existing deck inspects its slides without reading
page sources or writing files. The checker resolves layout placeholders and grouped
shapes in slide coordinates in memory. In Python, call `build_deck(pages_dir, out)` or
`check_file(path)` with pathlib paths and call `as_dict()` on the report.

## Edit a new copy

Run `coscribe-pptx inspect original.pptx` first. The JSON includes the SHA-256
`revision`, slide IDs and each shape's ID, permitted actions and refusal reasons.
A deck-wide `reason` means the file is read-only. Use IDs from this snapshot.

Save a UTF-8 array as `changes.json`. For example, if shape 2 on slide 256 permits text edits:

```json
[{"action":"text","slide_id":256,"shape_id":2,"value":"Quarterly results"}]
```

```sh
coscribe-pptx edit original.pptx updated.pptx --revision SHA256_FROM_INSPECT --operations changes.json
coscribe-pptx inspect updated.pptx
```

For an object offering `bounds`, read its `bounds_emu` first. Use absolute slide
coordinates in integer EMUs (914400 per inch), before rotation. For example,
`{"action":"bounds","slide_id":256,"shape_id":2,"bounds_emu":{"left":0,"width":2743200}}`
moves the left edge to zero and sets a three-inch width. Top and height stay
unchanged. Dimensions must be positive. The copy editor offers this only for
unlocked top-level shapes with explicit geometry, excluding placeholders.

When a table permits `cell`, specify zero-based coordinates and literal text.
For example, `{"action":"cell","slide_id":256,"shape_id":3,"row":0,"col":1,"value":"125"}`
edits the second cell in the first row. The first run supplies the font. Name each
cell once and use the top-left cell of a merge. A bad address refuses the batch.

When the inspected picture offers `replace_picture`, supply its own ID and the
replacement path relative to the JSON file. For example,
`{"action":"replace_picture","slide_id":256,"shape_id":4,"image":"photo.jpg"}`.
Use each replacement target once per batch. Its frame, rotation, crop and
other pictures stay in place. The existing crop also applies to the new image.
Linked pictures, media posters and SVG fallbacks are unsupported. Supply a
PNG, JPEG, GIF, BMP or TIFF up to 15 MiB and 40 million pixels. Previous media
can remain embedded in the package. Do not use replacement for redaction.

For `fill`, supply a hex colour in `value`. For `delete`, omit `value`. To insert a picture,
use `{"action":"picture","slide_id":256,"image":"photo.png"}` with an image path relative
to the JSON file. Review the paths in the batch before running it.

The command returns the new path, revision, affected IDs, changed members, diagnostics
and a `receipt`. It lists requested changes and allowed consequences separately.
Unexpected changes stop the save and the error identifies the affected fields or parts.
Use a new name in an existing folder on a filesystem that supports hard links. A stale
revision, invalid edit, existing output or unsupported filesystem fails with exit 2.
Editing a copy leaves the input and any page manifest untouched.

## Inspect an existing presentation in Python

```python
from pathlib import Path
from coscribe_pptx import inspect_deck

snapshot = inspect_deck(Path("customer.pptx").read_bytes())
if snapshot.reason:
    print(snapshot.reason)
for slide in snapshot.slides:
    for obj in slide.objects:
        print(slide.id, obj.id, obj.name, obj.actions, obj.refusals)
```

The snapshot identifies the exact bytes by SHA-256 and gives the physical slide size in
English metric units (EMU). Slide IDs follow presentation order and object IDs are local
to each slide. A deck refusal leaves no edit targets. An object can allow some actions and
give reasons for refusing others. The Slides panel uses these same checks. Inspection
does not render the deck, write files or create history.

## Compare two presentations in memory

Use IDs from the original presentation, even if the candidate changed the slide order.

```python
from coscribe_pptx.verification import Target, compare

target = Target(slide_id=256, shape_id=2, field="text")
report = compare(original_bytes, edited_bytes, [target])
print(report.requested, report.allowed, report.collateral)
print(report.unchanged, report.unverified)
```

Fields include text, fill, left, top, width, height, rotation and cell. A cell takes
zero-based row and col. A text or cell field covers its text body, including rich text.
Omit the targets for a preservation check. Locations use the original slide order and
shape IDs. Check unverified locations even when no collateral changes are reported.
A requested change only establishes which field changed. The writers also compare
the saved values to their independent pre-save plan.

## Edit an imported presentation in memory

```python
from coscribe_pptx import EditOperation, edit_deck

data = Path("customer.pptx").read_bytes()
base = inspect_deck(data)
slide, label = next((s, o) for s in base.slides for o in s.objects if "text" in o.actions)
result = edit_deck(data, base.revision, [EditOperation(slide.id, "text", label.id, "New title")])
print(result.revision, result.affected, result.changed_members)
```

Use `inspect_deck(data, include_replacements=True)` before calling
`EditOperation(slide.id, "replace_picture", picture.id, image=image_bytes)`.
The receipt names the affected shape and checks the image reference separately
from its layout. The file inspector enables this action automatically.

For a Python client supporting frame edits, call `inspect_deck(data, include_bounds=True)`
and use `EditOperation(slide.id, "bounds", shape.id, bounds_emu=Bounds(top=914400))`.
Import `Bounds` from `coscribe_pptx`. Each changed axis has its own receipt entry.

Call `inspect_deck(data, include_cells=True)` to opt into table targets. The file
inspector enables them automatically. Use `EditOperation(slide.id, "cell", table.id,
"125", row=0, col=1)`. Each changed cell has its own receipt entry.

Choose the target from the inspected revision. Text takes one line, fill takes a hex colour
such as `#225588`, and delete takes the shape ID alone. Use
`EditOperation(slide.id, "picture", image=png_bytes)` to insert a picture. The batch
returns bytes in `result.data` only after reopening the package. A stale revision raises
`StaleRevision`. An unsupported target or invalid operation raises `ValueError`.
The caller controls where to publish the result and must check for concurrent writes.

## Compile from strings

Each
compiler accepts ordered pairs of page names and source strings, plus the output path.
Use the matching checker on the returned report. A caller can supply source text for
number checks.

```python
from pathlib import Path

from coscribe_pptx import check_deck, compile_pages

page = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720">' \
       '<text x="80" y="100" font-size="36">Results</text></svg>'
report = compile_pages([("01.svg", page)], Path("results.pptx"))
check_deck(report)
```

For HTML sections use `compile_sections` and `check_sections`. The app shares
the builder’s compilation, checks and manifest format. It adds source document
reading, design checks, the Slides panel and history.

From `office-agent`, build with `uv build packages/coscribe-pptx`. The standalone
wheel job runs all four commands in a clean environment on Linux and Windows. The
existing integration tests live in `tests/test_deck_engine*.py` and
`tests/test_deck_sections.py`.

The package includes the [SVG converter](src/coscribe_pptx/_native_svg/NOTICE.md),
[formula compiler](src/coscribe_pptx/_native_formula/NOTICE.md),
[animation presets](src/coscribe_pptx/_native_animation_presets/NOTICE.md),
[OOXML schemas](src/coscribe_ooxml/_ooxml_schemas/NOTICE.md) and
[icon data](src/coscribe_pptx/ICONS_NOTICE.md) with their notices.

## Inspect selection boundaries

Use `inspect_deck(data, include_tree=True)` for a native presentation. The additional
`slide.tree` is in EMU. Existing `slide.objects` stays top-level. Group members have
no native write actions. For an SVG page, call `inspect_page(svg_text, slide_key="city")`.
It returns the converted section and a selection tree in SVG user units. The revision is
the SHA-256 of that UTF-8 page. It does not cover adjacent resources or authorize a save.

Both trees list parents before children. Scope each key to its source, slide and revision.
`transform` maps local coordinates to the parent as (a, b, c, d, x, y). The world box is
axis-aligned. Use `paint_path` for drawing order only. Generated `members` are zero-based
positions in that exact section, including a definitions holder when present. A panel
and an icon can share a drawing while retaining different source keys. Anonymous keys
expire on source changes. Duplicate keys and reordered paint refuse projection.
Neither representation promises identity across export and detached reimport.

## Edit a grouped SVG icon

Call `edit_page_icon` with the original SVG, its slide key, the inspected revision
and the icon key. Use only actions listed on that node. Move takes the new local
top-left x and y in the parent group's SVG units. Tint takes a six-digit hex color
with a leading #. Delete takes no values. The result is the updated SVG and the
successor key, or None for deletion. Reinspect the new revision. Unrelated anonymous
handles expire, and an export opened independently has native identities.

The engine returns source text to its host. The host checks the deck version,
resources and page identity before publication. Templates, inherited or locked
targets, and drawings without a unique source symbol cannot use this operation.

## Python boundaries

Preview code uses `coscribe_pptx.rendering` for fonts, scale and chart colours,
and `coscribe_pptx.sections.plan_element` for the same element plan as the compiler.
Equation tools use `coscribe_pptx.formula`. Underscored modules are engine internals.

This wheel also ships `coscribe_ooxml`. Word and slide writers import that standalone
validator directly. It owns the shared schemas and loads no presentation engine.
