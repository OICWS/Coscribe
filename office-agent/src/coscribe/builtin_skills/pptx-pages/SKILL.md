---
name: PPTX Pages
description: How to build a new PowerPoint deck as one SVG page per slide with BuildPresentation -- the workflow, the page language, layout and colour choices, a deck on the user's own template, redrawing a picture as an editable slide, and how to edit a deck built this way. Load before writing any new deck or redrawing a picture as slides.
---
A deck built this way is a folder of SVG pages, one per slide, compiled into a .pptx whose shapes
and text stay editable in PowerPoint. The pages are the deck's source: to change the deck later,
edit the pages and build again. Design guidance below is condensed in part from ppt-master's design
references (MIT licence, copyright Hugo He).

## Workflow

1. **Read the material** the user gave (Read). Every
   number, name and date on a slide comes from it; a figure you compute (a sum, a share) must be
   exact. Never add a year, a version number or a statistic the material does not have: no date
   on the cover or in a footer unless the material gives one. Write a figure with its unit as the
   material writes it ("399 元" stays "399 元", not "¥399"; "41%" stays "41%"), because the reader
   checks the slide against the material.
2. **Plan the deck** before drawing: one line per page with its role (cover, agenda, section,
   content, closing), its title (a short claim, not a label: "华东增长最快", not "区域数据"; a
   title the request gives is used word for word instead, even a label), and
   the figures it must show. A breakdown keeps all its parts (every share of a survey, every
   price of an offer); before writing pages, check that each figure in the material is on a
   page or left out on purpose. One idea per page. Page count as the user asked; otherwise about
   one page per two minutes of talk.
3. **Write the design spec** (section "Design spec" below) into `design.md` in the pages folder,
   after reading the one visual-style file it picks. Every page follows it.
4. **Write the pages** with Write into a folder next to the deck, e.g. `q3-review-pages/`,
   named so they sort in order: `01-cover.svg`, `02-agenda.svg`, ... Write every page before the
   first build, and write each one carefully once: every extra round trip costs the user
   money, so send the Write calls for several pages together in one reply.
   Speaker notes for a talk deck, or when the user asks for them (讲稿, 演讲者备注): what the
   presenter says on that page, in its `<desc id="notes">`, a few sentences, not the slide's text
   again.
5. **Build once**: BuildPresentation(pages_dir, path, sources=[the material's files]). Fix
   every error it reports by editing the named page, then build again; at most two repair rounds.
   Fix the warnings that are real (an invented number, faint body text) in the same edits; do not
   rebuild for a warning you decide to keep (an axis tick, a watermark).
6. **Look once**: when the build has no errors, PreviewSlides(path) once, open its
   `contact_sheets` with ViewImage in one reply (nine slides to a sheet; a single slide's preview
   only for a detail a sheet doesn't show), and change only what is clearly wrong, with one
   more build at most. No ReviewWork and no second look: the
   build has checked every page, and each extra reply re-sends the whole conversation.

To redesign a deck the user made ("美化", a rough draft to make presentable): Read gives
every slide's text, tables, chart data and pictures; keep all of it, the pictures saved as above,
pass the old deck in `sources` so the number check holds the new pages to it, and write the new
deck under a new name.

To revise a deck built this way, identify its original PPTX and list the current source folder.
A slide the user saved in the app can now have an `.html` section instead of an `.svg` page. Read
the files that exist now. Edit each slide in its current format (load the **Slides** skill for
HTML sections, and keep their embedded SVG for drawings). Mixed SVG and HTML slides share
one source folder. Keep `data-page-size`, `data-template-slide` and `data-layout` on sections that
carry them. Template artwork stays separate from the slide’s own objects.
Build back to the same PPTX path and preserve the other source files.
Finish the source edits and rebuild before making any PPTX-only changes. Use the existing
slide history for undo. If the user asks for a separate version, use a separate output name
and copy the source folder so both decks stay editable.

If the builder refuses to replace the original, preserve the current PPTX. Use the
`edit_pptx_*` tools on that same file if they can make the requested change while keeping its
existing edits. Otherwise ask the user before using `replace_changes`. A rebuild to a second
path followed by a move or copy over the original also replaces its edits and needs the same
explicit approval. Leave the original in place while waiting.

Not for this way: a few words in a deck the user brought (use the edit tools); for their
template, see "Changing the template's own slides".

When pictures are style references for new content ("参考这个风格", "参考配色"), read them
once for palette, type, spacing and layout. Use those choices in the design spec and write
the new content as SVG pages. Keep style-only references out of the redraw size check in
`sources`. If a picture also supplies facts, include it as a source.

## Redrawing a picture as an editable slide

When the user gives a picture (a flowchart, a process diagram, an infographic, a slide screenshot)
to turn into an editable slide ("做成可编辑的 PPT", "不要图片"), the picture is the spec. Skip the
plan and the design spec and copy it:

1. **Measure it on a page of its own shape.** Open it with ViewImage to read it. Unless the
   user names a slide size or shape (16:9, 30×20 cm) or the slide goes into an existing deck, the
   page's viewBox is the picture's own size in pixels (scaled in proportion to at most 1920 on its
   longer side, whole pixels): the slide then has the picture's size and proportions, so every box,
   line and label sits at the same fraction of the slide as in the picture with nothing stretched,
   where a 16:9 page would shift it or squeeze it. Then run MeasurePicture on it with that width
   and height as page_width and page_height: it lists each box, diamond, ellipse, line, arrow and
   line of text with its position, size, fill, border and colour in the page's coordinates. Take
   those numbers into the page source rather than judging by eye, the font size it gives for each
   line of text included: text set smaller than the picture's fails a check on size even when it
   looks close. When the slide has a set size (16:9, the size the user names or the deck's), map
   the picture's frame onto the whole canvas of W × H (1280 × 720 for 16:9; a size in cm is
   96 px to the inch, so 30 × 20 cm is 1134 × 756), each axis on its own: x × W / width and
   y × H / height, keeping circles, icons and text unstretched at the smaller of the two scales,
   centred on their mapped spot; if the user asks to keep its proportions ("不改变横纵比", "等比"),
   scale both axes by that smaller scale and centre the result. One picture is one slide, unless
   the user asks otherwise.
2. **Copy every element.** Each box, circle, diamond, label and icon in the picture gets its own
   shape, with the same text word for word, the same fill and outline colours, and font sizes
   in the same ratio to each other. Count them against the picture before building. A
   diamond, an upright triangle, a box, a five-pointed star with its point up or a hexagon with
   a flat top drawn as a `<polygon>` of its corners becomes that PowerPoint shape. A ring's
   slice, a pie wedge or a circle cut by a chord drawn as one `<path>` with a circular `A` arc
   (the ring's slice: outer arc, `L` in, inner arc back, `Z`) becomes a block arc, pie or chord,
   so draw each slice of a segmented ring as its own path.
3. **An arrow is one element with an arrowhead.** Draw it as one `<line>` or `<path>` with
   `marker-end="url(#arrow)"` (a `<marker>` in `<defs>` filled in the line's colour); a
   `<polyline>` takes no arrowhead. The build makes it a native PowerPoint line with an
   arrowhead. An elbow is one path of straight legs (`M x y H x V y`, up to two bends), which
   becomes PowerPoint's elbow connector; a loop back is one path too, never several lines. Never draw a line and a separate triangle: PowerPoint then has no arrow, only
   two shapes.
4. **A dashed line** is one element with `stroke-dasharray`, never a row of short lines. The
   build gives it PowerPoint's nearest dash type ("dash" is 4 and 3 line widths). A dashed box
   MeasurePicture lists is one `<rect>` with that dash, its border colour and the fill it gives:
   a group frame's faint tint is part of the copy.
5. **Every icon in the picture is drawn.** Use the nearest `data-icon` from icons.md. Where none
   is close, build it from a few simple shapes (a laptop is a rounded screen and a base bar). An
   icon is never left out or replaced by text, and it fills the box MeasurePicture lists for it
   under Icons: drawn smaller, it fails a check on size.
6. **Leave only the deck.** A helper file (an empty template, a test build) is deleted before
   the reply, so the folder holds one deck: the answer.
7. **Compare once.** Build with the picture in `sources` (one picture per page, in order): the
   build then names any text set much smaller than the picture's, which fails a check on size;
   set those at the picture's size. After the build, look at the preview and the original
   picture one after the other. List every difference at once: a missing element, an arrow's direction, an offset,
   a colour, a size. Fix all of them in one edit, then build again.

## Design spec

A deck looks designed when one decision runs through every page. Before any page, choose:

1. **Talk or read**: whether someone presents the deck or people read it on their own. The user
   decides, not the style: take it from the request ("汇报", "演讲", "听众", a talk → talk; "发给",
   "阅读", "读者", a report to send round → read). When the request does not say and you can ask,
   ask once with AskUserQuestion, the two choices in one line each; a deck made with no one to
   ask is read.
   - **Talk**: the speaker carries the content, the page carries one point. A claim title, then
     one figure, chart or picture, or at most three short lines; body 24-28 px. What the speaker
     will say is in the speaker notes, not on the page. In two languages, the second one is a
     smaller line under the title and the key points only.
   - **Read**: the page stands on its own, as a document would. Full statements, tables and
     sources are fine; body 18-22 px, annotations 14-16. Still one idea per page, and room
     between blocks.
2. **A visual style**: how the deck looks. Pick one from the list by the content and audience, read
   its file with ReadSkillFile("PPTX Pages", "visual-styles/<id>.md"), and no other style file.
3. **A method** (optional): how the deck argues, for a kind of deck the list names; read
   ReadSkillFile("PPTX Pages", "methods/<id>.md"). Its fallback colours and typography are
   defaults the spec may take.

Then write `design.md` in the pages folder, short, with exactly these parts:

- **Use**: talk or read, and how the request said it.
- **Direction**: the style's id and one sentence that names this deck's look (e.g. "双语公报：数据
  新闻式栅格，中文主行与英文副行成对").
- **Palette**: field, surface, ink, primary, accent (and at most two more), each as #RRGGBB with
  its job. The accent marks the key figure only.
- **Type**: the families by role, from fonts every Windows PC has: Chinese titles SimSun (serif,
  authority) or Microsoft YaHei / SimHei (sans); Chinese body Microsoft YaHei or DengXian; Latin
  and figures Cambria or Times New Roman (serif) or Arial, Calibri, Segoe UI (sans), not Georgia
  (its digits rise and drop, so amounts look misaligned); Consolas for code. At most three families. A text sets its own `font-family`
  ("SimSun, Cambria") when it differs from the root's. Sizes in px: display 56-80, title 36-44,
  lead 24-28, body as talk or read sets it, annotation 16-18 (14-16 when read), source line
  13-14.
- **Grid**: margins (56-80 px), columns, the gap between blocks, the corner radius (0 for a
  hard-edged style).
- **Recurring elements**: what sits in the same place on every content page (a rule under the
  title, a footer line with the section's name, the source and the page number) and what the
  cover and the section pages share.
- **Pages**: one line each, its role and its composition (a hero number, chart and takeaway, a
  table, a comparison, a timeline, cards...). No three pages in a row with the same composition;
  a dense page is followed by a lighter one.

Visual styles (`visual-styles/<id>.md`):

| id | Look |
|---|---|
| `swiss-minimal` | Strict grid, sharp geometry, aggressive whitespace, near-zero decoration |
| `editorial` | Magazine hierarchy: columns, hairline rules, serif and sans interplay |
| `data-journalism` | Economist / Bloomberg infographic: dense grid, hero numbers, sidebars, source lines |
| `brutalist` | Newspaper density, heavy rules, raw structure |
| `photo-editorial` | Photography leads, text as captions and points |
| `soft-rounded` | Rounded cards, gentle elevation, approachable (product, training) |
| `glassmorphism` | Frosted-glass panels, gradient light (SaaS, product) |
| `dark-tech` | Dark canvas, luminous accents, geometric precision (tech, AI, launches) |
| `blueprint` | Engineering schematic: line work on dark paper, annotated |
| `ink-wash` | New-Chinese ink wash: rice paper, brush, seal red |
| `ink-notes` | Whiteboard ink, minimal hand-drawn marks |
| `sketch-notes` | Warm hand-drawn sketchnotes |
| `chalkboard` | Classroom chalkboard |
| `paper-cut` | Layered cut paper, soft shadows |
| `memphis` | Pop colour blocks, geometric confetti |
| `zine` | Risograph zine, halftone, limited palette |
| `vintage-poster` | Mid-century print poster |
| `pixel-art` | 8-bit retro game |

Methods (`methods/<id>.md`): `operating-review` (business reviews: result, variance, cause, owned
action), `consulting-decision` and `mbb-consulting` (answer-first decision documents),
`solution-proposal`, `investor-pitch`, `product-launch`, `creative-pitch`, `narrative-keynote`,
`academic-research`, `science-explainer`, `technical-deepdive`, `incident-postmortem`,
`workshop-teaching` (training), `duty-manual` (rules and procedures). Their mentions of
confirmation steps, workspaces and image rows belong to the project they come from: take the
method and the defaults, not the procedure.

The style files and methods are ppt-master's (MIT licence, copyright Hugo He; `NOTICE.md`).

## On the user's own template

When the user names their template (a .pptx or .potx), the deck is built on it:

1. BuildPresentation(pages_dir, path, template="公司模板.pptx") with the pages folder still
   empty returns the template's `viewBox`, theme `colours` and `fonts`, its `layouts`, and each
   `example_slides` entry's layout, `background` and `decoration` (bands, panels, pictures with
   their box and fill).
2. Fix the look from it, not from a visual style's defaults: the template's colours (the decoration's fills
   first; they are what the template looks like), its fonts, and its decoration's place.
3. Each page's root takes `data-template-slide="N"`: the slide starts with example slide N's
   background and decoration, and the page draws only the content, around them and in colours
   that read on that background. A cover starts from the template's cover, a content page from
   a content slide, a closing page from its last slide. No page draws a full background.
   Everything in the slide's `decoration` comes along, its `text` and any `table` too, and a
   page cannot take it off: for a slide whose decoration holds sample words or a table you do not
   want, start from its layout instead (`data-layout="<name>"`, the master's look without them).
4. Build with the same `template`; every later build passes it too.

### Changing the template's own slides, a little or a lot

When the user wants their template's slides themselves changed ("改模板里的内容", "在模板上改"),
pick the way by how much changes:

- **A little** (the slides stay; words, numbers, a table's cells, a picture, a chart added):
  CopyFile the template to the new deck's name and edit the copy: Read for what each slide
  holds, DuplicateSlide / DeleteSlide / MoveSlide for the slides you need,
  EditSlideText, EditTableCell, EditTableCells, ReplaceImage, AddSlideChart. These tools add no
  new table, and a table's rows stay as many as the template has. For the same phrase
  everywhere, use one EditSlideText with `slide=0`, `find` and `replace`. Send a slide's
  title and body together when both placeholders change. For several targets, EditSlideText
  and EditShape accept `path` and `edits`, a JSON array string of edits with slide numbers.
  Group cell edits by table with
  EditTableCells.
- **A lot** (new slides, a new table, another structure): build pages on the template as above,
  each page starting from the template slide whose look it keeps (`data-template-slide`), with
  native tables and charts ("Charts and tables" below) and your own text. Put the template
  slide's useful content (its words, its table's rows) into the page yourself; Read gives it.

Never tell the user something cannot be done on their template before checking both ways.

## Layout

Canvas 1280 x 720. Keep text inside a 64 px margin. A title zone of about 100 px at the top, the
content field below it, an optional footer line at the bottom.

The title is the topmost text of its page, on the cover too. Set no small line above it (a section
name, "02 · 现状", "PUBLIC BRIEFING", a date), even where a style file names kickers or eyebrows:
it is read first and taken for the title. A section's name and the page number go in the footer
line, a date or an audience under the title. Only a user who asks for such a line gets one.

Pick the structure from how the content relates, not from habit:

| Content | Structure |
|---|---|
| One claim or one number | A single focus: the number large (72-120 px) with one line of context, lots of space |
| Two things compared | Two matched halves with one difference marked, or a table |
| A few parallel points (3-4) | Columns or a row of cards with the same treatment |
| Steps or a timeline | A line with nodes, or chevrons, labels above or below |
| Evidence and its conclusion | An uneven split: the chart or table large (60-70%), the takeaway beside it |
| A whole and its parts | A centre with satellites, or a stacked bar |

Vary the structure from page to page; a deck of identical card grids reads as a template. After a
dense page, a lighter one.

## Type and colour

- Sizes: as the design spec fixes them (body never under 24 on a talk page, 18 on a read page). Bold for the title and for one or two
  load-bearing words or numbers per sentence, not for whole paragraphs.
- Left-align body text. Break lines at phrase or punctuation boundaries; a line should not end
  with a single character.
- Colour by proportion: the dominant colour on about 60% of the visual weight, the support on 30%,
  the accent on 10% (the key number, the one word that matters). Green for up and red for down only
  when the content has a direction.
- Contrast: body text at least 4.5:1 against what is behind it; secondary grey text not lighter
  than about #6B7280 on white. White text needs a dark field under all of it.
- Depth comes from spacing and tints, not shadows: at most two or three shadowed objects per page
  (feDropShadow, dy 4-8, opacity 0.06-0.10). Cards in a row stay flat.

## Charts and tables

A chart or a table is a native PowerPoint chart or table, not drawn shapes: the user can change
its data in PowerPoint, and its JSON is shorter than drawing it. The group holds the JSON only:

```xml
<g id="revenue-chart" data-pptx-replace-with="chart"><metadata type="application/json">
{"x": 64, "y": 160, "width": 560, "height": 480, "type": "column",
 "categories": ["华东", "华南", "华北"],
 "series": [{"name": "Q3 营收（万元）", "values": [5410, 3980, 2120],
             "point_colors": ["#C2410C", "#94A3B8", "#94A3B8"]}],
 "data_labels": {"number_format": "#,##0"}, "font_size": 18,
 "style": {"colors": ["#94A3B8"], "text_color": "#374151", "grid_color": "#E5E7EB"}}
</metadata></g>
```

- `type`: column, bar (horizontal; categories top-down), line, area, pie, doughnut. Several
  series for a comparison, with `"show_legend": true`; `point_colors` on a column or bar series
  marks the bar the point is about.
- Values are the material's numbers as plain numbers (5410, not "5,410"); `number_format`
  writes them: "#,##0", "0.0", and `0"%"` for a share written as 41 (shows 41%). `font_size`
  is in px like the page.
- Negative values: `"axes": {"category": {"label_position": "low"}}`, so the category names
  sit below the plot instead of on the bars.
- The text above the chart says the finding with its figure ("位置便利占 41%，居首"), not the
  axis: the reader, and the checks, read the figure there.
- The preview draws a chart or table from its data, as PowerPoint will; a labelled box in its
  place is still in the deck. Fix it in its JSON, never by drawing it again as shapes.

```xml
<g id="regions" data-pptx-replace-with="table"><metadata type="application/json">
{"x": 680, "y": 180, "width": 536, "height": 260, "schema": "ppt-master.semantic-table.v2",
 "columns": ["区域", "营收（万元）", "同比"],
 "rows": [["华东", {"text": "5,410", "align": "r"},
           {"text": "+12.2%", "align": "r", "color": "#15803D", "bold": true}],
          ["华北", {"text": "2,120", "align": "r"}, {"text": "-3.1%", "align": "r"}]],
 "style": {"font_size": 18, "header_fill": "#0F172A", "header_text": "#FFFFFF",
           "band_fill": "#F1F5F9", "border_color": "#E5E7EB"}}
</metadata></g>
```

- A cell is a string, or `{"text", "align": "r"}` for a number, plus `bold`, `color`, `fill` to
  mark the cell the point is about. Every row is in `rows`, written as the material writes it.
- A long table goes over two pages rather than below 16 px.

## Icons

An icon is one line: `<use data-icon="ship" x="100" y="200" width="48" height="48"
stroke="#0E3A66"/>` (an `id` names it for the edit tools). The build draws the icon at that box
in the colour given, with the deck's other icons' line weight. The names are listed in
ReadSkillFile("PPTX Pages", "icons.md"): trending-up, users, building-factory, ship, target,
shield-check, calendar, coin, bolt, leaf, rocket and about 280 more; a wrong name is reported
with the nearest ones. Use them where they carry meaning (a category, a step, a status), one
size per role, never drawn from scratch.

## Illustrations

A picture the deck needs (a cover scene, a section divider, a metaphor beside a point) is drawn on
the page in SVG, and the build turns every part of it into a shape the user can recolour and
move. Draw it flat, from the deck's palette: a few large shapes (`path` with curves, `polygon`,
`circle`, `ellipse`, `rect`), layered back to front, in one `<g id="...">`, about 40 shapes at
most. A silhouette reads better than detail: a ship is a hull, a deck and two funnels.

What carries over: linear and radial gradients, `opacity` and `fill-opacity`, `stroke-dasharray`,
`rotate`, a drop shadow (a `<filter>` with `feOffset` and `feGaussianBlur`) and a glow (the
blur alone). What does not: `<mask>` (an error: cut the shape out instead) and `<pattern>` (it
turns solid: draw the repeated dots or lines as shapes).

One illustration on the cover and section pages at most, none on a page of numbers. Text keeps
a plain area of its own: never on top of the drawing's busy part.

## Photos

A photograph earns its place when the content is a real place, product, team or event; otherwise
draw (above) or let the page's figures carry it. The user's own pictures come first: those in the
material, in the workspace, or inside a deck they gave you (Read lists them; save each into
the pages folder with RunPython: a python-pptx picture's `image.blob`, `image.ext`). Without them, and only when the
deck's style is built on photographs, SearchLicensedImages (an English query, orientation
"landscape") returns openly licensed images; DownloadImage the chosen one into the pages folder.
Never SearchImages for a deck: its results carry no licence. When the first message lists a
design system's pictures (`brand/...`), CopyFile its logo into the pages folder and place it with
`<image href="logo.svg" x y width height/>` where its note says (a cover, a closing slide, a small
mark in a corner), never redrawn, recoloured or stretched; the build warns when no page places it. Place a photo with
`<image href="store.jpg" x y width height preserveAspectRatio="xMidYMid slice"/>` (cropped to
fill its box), text over it only on a dark scrim, and for an "attribution-required" result its
`attribution_text` as a 13-14 px credit line on the same page. One search per photo, at most
three photos a deck unless the user asks for more. Say what a picture shows in its `aria-label`:
the deck keeps it as the alternative text.

## Avoid

- A text box that runs past its card or the page; long sentences on slides (split them).
- Decoration with no job: stripes down every edge, gradients on body text, icons drawn from
  scratch instead of taken from the icon set.
- Every page the same layout; every card with a shadow.
- Light grey text on a light background; text over a picture without a dark scrim under it.
- Facts, dates or numbers the material does not have.
