# Vendored SVG-element -> DrawingML emitter

Copied from [`hugohe3/ppt-master`](https://github.com/hugohe3/ppt-master), commit
`bf89859cbf3c5f5974de70e0dd2ccf2239c8c51b` (2026-10-13), from `skills/ppt-master/scripts/`:
the import closure of `svg_to_pptx/drawingml/elements.py` (37 modules, about 24k lines),
including the imports made inside functions, plus the three pre-passes upstream's converter runs
before it (`svg_to_pptx/tspan_flattener.py` with `svg_finalize/flatten_tspan.py` for text lines,
`svg_to_pptx/geometry_properties.py`). Why this part and nothing else, and how it was
measured: `docs/assessments/2026-10-13-office-route.md` (2.6) and decision 0010.

Added from the same commit on 2026-10-14: the import closure of
`svg_to_pptx/native_objects/__init__.py` (native charts with their embedded workbook, native
tables, and the markers and checks around them; 12 modules, about 10.7k lines, among them
`semantic_table.py` from the scripts directory), so a page can carry a chart or a table as data
and the deck gets a PowerPoint chart or table instead of drawn shapes.

This copy is ours to maintain: a fixed snapshot, updated only on purpose (re-copy, then diff).
The standalone compiler in `coscribe_pptx` walks SVG pages and packages the slides.
The app also imports the conversion helpers for viewing and editing.

## Changes from upstream

1. Imports of the upstream scripts directory's top-level modules (`from pptx_shapes import`,
   `from language_tags import`, ...) are rewritten to package-relative imports
   (`from ...pptx_shapes import`): 21 lines, mechanical, so the copy is a package inside
   coscribe instead of a set of top-level modules on `sys.path`.
2. The package `__init__.py` files of `svg_to_pptx/`, `svg_to_pptx/drawingml/` and
   `pptx_to_svg/` are empty: upstream they import modules outside this copy (the exporter CLI).
   `pptx_shapes/__init__.py` is unchanged; `svg_to_pptx/native_objects/__init__.py` differs only
   by the import in change 6.
3. `svg_finalize/flatten_tspan.py` no longer configures the process's stdout encoding at import
   (three lines for its command-line use, which pulled in upstream's attribution check);
   `svg_to_pptx/tspan_flattener.py` imports it package-relatively instead of editing `sys.path`.
4. `svg_to_pptx/drawingml/utils.py`'s `get_font_advances` looks advances up for the face the
   run's Latin text is written in (`parse_font_family`'s `latin`, which the emitter writes as
   `a:latin`), not the stack's first family: for `"Microsoft YaHei, Arial"` PowerPoint draws
   digits in Arial, which upstream measured, where the first family left them guessed. It also
   reads `font_advances_windows.json`, which is ours (below), over upstream's table: 6 lines.
5. `svg_to_pptx/drawingml/elements.py`'s `convert_image` keeps an SVG picture as itself: the
   blip embeds a PNG resvg draws at four times the picture's size and names the SVG in an
   `asvg:svgBlip` extension (`_build_image_blip_xml`, `_svg_fallback_png`), because the slide's
   relationships are made by python-pptx, which opens every image part with Pillow.
6. The five formula compiler files upstream keeps in `svg_to_pptx/native_objects/`
   (`formula_ast.py`, `formula_compiler.py`, `formula_omml.py`, `formula_parser.py`,
   `formula_profile.py`) are not copied here: they are byte-identical to `../_native_formula/`,
   vendored earlier from the same upstream directory. The five lines that imported them
   (`native_objects/__init__.py`, `formula.py`, `inline_formula.py`,
   `formula_run_properties.py`, and `drawingml/elements.py`) import `..._native_formula`
   instead, so `native_objects/__init__.py` now differs from upstream by that one line.
7. `svg_to_pptx/native_objects/table.py`'s `_build_native_table` falls back to the page's
   inherited `font-family` when the table's own text gives no face: a table marker holds its
   cells as JSON, so there is no text to read, and the table fell to the theme's Calibri: 1 line.
8. The DrawingML context shares local picture references and input digests with child
   contexts. The image, cropped picture and text fill conversions in `elements.py`
   observe the original bytes before optimization. The deck engine checks them on
   panel edits and undo (#1406). `ProjectImageSource` now lives beside `ShapeResult`
   in `context.py`. The image resolver is unchanged.
9. Conversions in `elements.py`, `styles.py`, `utils.py` and `native_objects/` follow the SVG
   where upstream's did not. A circle with one dash is an arc at any thickness, starts at three
   o'clock, takes any transform, its own or a group's, honours an offset (`drawn_dash`) and has
   the ends its `stroke-linecap` names (`_arc_end`). It shows its part of the circle's linear
   gradient and refuses a radial one; its outline is in `rings.py`, which is ours. A linear gradient's stops are placed across
   the whole box, solid beyond its two ends (`_stops_across_box`). A `<polyline>` keeps its fill.
   A picture carries its `aria-label` or `<title>` as `descr` (`picture_description`). A line feed
   in a table cell or a chart's title is an `a:br` (`text_runs_xml`).
10. `svg_to_pptx/native_objects/table.py` refuses an object or a list where a cell's text belongs
    and names the cell (`_reject_structured_text`); upstream showed its Python source as the text.
    `semantic_table.py` hands such a list on instead of turning it into text.
11. `resource_paths.py` has `PICTURE_CHECK` and `check_picture`, which `elements.py`'s
   `load_project_image_source` calls: a caller looks at each picture file before it is read
   (`compiler.checking_pictures`, decision 0106).
12. Nothing else. Docstrings still show upstream's usage examples with top-level imports.

The upstream project checks its own attribution (SKILL.md metadata, LICENSE, SPONSORS) at its
script entry points; none of those entry points is in this copy. The MIT licence below is kept
as it requires.

`pptx_shapes/data/` carries its own provenance (`pptx_shapes/data/NOTICE.md`): DrawingML
preset geometry from Apache POI (Apache-2.0) and the shape type list from the Open XML SDK (MIT).
`svg_to_pptx/drawingml/font_metrics.json` and `font_advances.json` are numeric font metrics
measured by upstream from Office for Mac fonts. `svg_to_pptx/drawingml/font_advances_windows.json`
is coscribe's, not upstream's: the same table for the Windows fonts pages are written in
(Microsoft YaHei, DengXian, SimHei and others upstream has no advances for), measured on the
Windows CI job by `office-agent/scripts/measure_font_advances.py`, which also checks it nightly.

## Files

- `hyperlink_contract.py`
- `language_tags.py`
- `pptx_effects.py`
- `pptx_gradients.py`
- `pptx_shapes/errors.py`
- `pptx_shapes/formula.py`
- `pptx_shapes/loader.py`
- `pptx_shapes/models.py`
- `pptx_shapes/registry.py`
- `pptx_shapes/semantic_hash.py`
- `pptx_shapes/semantics.py`
- `pptx_shapes/xml_safety.py`
- `pptx_to_svg/emu_units.py`
- `pptx_to_svg/preset_authoring.py`
- `pptx_to_svg/preset_registry_to_svg.py`
- `pptx_to_svg/preset_svg_markup.py`
- `resource_paths.py`
- `slide_roster.py`
- `svg_finalize/flatten_tspan.py`
- `svg_to_pptx/drawingml/context.py`
- `svg_to_pptx/drawingml/elements.py`
- `svg_to_pptx/drawingml/hyperlinks.py`
- `svg_to_pptx/drawingml/paths.py`
- `svg_to_pptx/drawingml/styles.py`
- `svg_to_pptx/drawingml/text_baseline.py`
- `svg_to_pptx/drawingml/text_properties.py`
- `svg_to_pptx/drawingml/theme_colors.py`
- `svg_to_pptx/drawingml/theme_fonts.py`
- `svg_to_pptx/drawingml/utils.py`
- `svg_to_pptx/geometry_properties.py`
- `semantic_table.py`
- `svg_to_pptx/native_objects/__init__.py`
- `svg_to_pptx/native_objects/chart_data.py`
- `svg_to_pptx/native_objects/chart_style.py`
- `svg_to_pptx/native_objects/chart_xml.py`
- `svg_to_pptx/native_objects/chartex.py`
- `svg_to_pptx/native_objects/fallback_hash.py`
- `svg_to_pptx/native_objects/formula.py`
- `svg_to_pptx/native_objects/formula_run_properties.py`
- `svg_to_pptx/native_objects/inline_formula.py`
- `svg_to_pptx/native_objects/marker_attributes.py`
- `svg_to_pptx/native_objects/marker_common.py`
- `svg_to_pptx/native_objects/marker_status.py`
- `svg_to_pptx/native_objects/table.py`
- `svg_to_pptx/native_objects/workbook.py`
- `svg_to_pptx/tspan_flattener.py`

## License

MIT License

Copyright (c) 2025-2026 Hugo He

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
