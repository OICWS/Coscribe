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
slide hashes, package digest and picture fingerprints. It also records the
pictures, charts and embedded chart data used by each slide in an `assets`
digest. Matching these dependencies alone never allows a write. It refuses to overwrite a
deck changed since the last build. Use a new output name to keep those changes.

Both commands print JSON. Exit 0 means the checks passed, 1 means the report
has errors to fix and 2 means the command failed. A build may write a preview
with errors. Checking an existing deck inspects its slides without reading
page sources or writing files. The checker resolves layout placeholders and grouped
shapes in slide coordinates in memory. It warns when a text's lines
run out of its box or the card behind it. A built deck's theme takes the pages' own title
and text fonts, recorded as `fonts` in `build.json` so a later edit of one slide keeps them. In Python, call `build_deck(pages_dir, out)` or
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

For `fill`, supply a hex colour in `value`. For `delete`, omit `value`.
For `move` and `resize`, pass a JSON string in `value` with the two absolute coordinates
in English metric units (914,400 EMU per inch). For example, pass
`{"left":914400,"top":457200}` or `{"width":2743200,"height":914400}` as a string.
Moving a top-level group preserves all its members. A locked aspect ratio still applies.

To insert a picture,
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
from pathlib import Path

from coscribe_pptx import EditOperation, edit_deck, inspect_deck

data = Path("customer.pptx").read_bytes()
base = inspect_deck(data)
slide, label = next((s, o) for s in base.slides for o in s.objects if "text" in o.actions)
result = edit_deck(data, base.revision, [EditOperation(slide.id, "text", label.id, "New title")])
print(result.revision, result.affected, result.changed_members)
```

Choose the target from the inspected revision. Text takes one line, fill takes a hex colour
such as `#225588`, and delete takes the shape ID alone. Use
`EditOperation(slide.id, "picture", image=png_bytes)` to insert a picture. The batch
returns bytes in `result.data` only after reopening the package. A stale revision raises
`StaleRevision`. An unsupported target or invalid operation raises `ValueError`.
The caller controls where to publish the result and must check for concurrent writes.

For a text shape offering `format`, pass the properties as JSON in `value`.
For example, `{"selection":[3,6],"bold":true,"color":"#16335C"}` emphasises
the fourth through sixth characters. The selection counts Unicode code points
from zero and excludes the end. Each paragraph break counts as one newline. Omit it for all words.
Other properties are `italic`, `underline`, `font`, `sizePt`, and whole-paragraph
`align` (`left`, `center` or `right`). Fields, explicit line breaks and locked
text cannot be formatted this way. A split keeps each run's link and existing
attributes. Change words and format the same shape in separate revisions.
Reinspect the result before another edit, since a multi-run title
can still be formatted but no longer offers plain-text replacement.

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
