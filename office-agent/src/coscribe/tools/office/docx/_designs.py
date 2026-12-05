"""Word's own gallery designs (a header, footer, cover page, page number, text box or watermark
the person names, such as "Ion (Light)"), inserted by the Microsoft Word installed on Windows.

The designs are building blocks in the person's own Word: coscribe ships none of them, and only
Word lays one out as the gallery does, with its styles, theme colours and the content controls
bound to the document's properties. The job runs through `_office_com`, on a copy of the file."""

from __future__ import annotations

import json
from pathlib import Path

from ... import _office_com

WORD = "Word.Application"
TIMEOUT = 120.0

# WdBuildingBlockTypes (learn.microsoft.com, word.wdbuildingblocktypes).
GALLERIES = {
    "header": 5,
    "footer": 4,
    "cover_page": 2,
    "page_number_top": 11,
    "page_number_bottom": 12,
    "page_number_margin": 13,
    "page_number_here": 6,
    "text_box": 10,
    "watermark": 8,
}
# Where Word's own gallery puts each design: "replace" fills the first section's main header or
# footer, as the ribbon gallery does; a margin page number and a watermark are shapes anchored in
# the header, beside what it holds. A cover page replaces the gallery cover already there (a
# building block gallery control, type 5, of cover pages), as the ribbon does: the object model
# runs none of the ribbon's placement for us.
_PLACES = {
    "header": "header-replace",
    "page_number_top": "header-replace",
    "page_number_margin": "header-keep",
    "watermark": "header-keep",
    "footer": "footer-replace",
    "page_number_bottom": "footer-replace",
    "cover_page": "start",
    "page_number_here": "paragraph",
    "text_box": "paragraph",
}

_FIND_TYPE = """
$app.Templates.LoadBuildingBlocks()
$found = @()
foreach ($template in $app.Templates) {
  try { $type = $template.BuildingBlockTypes.Item([int]$env:COSCRIBE_GALLERY) } catch { continue }
  for ($c = 1; $c -le $type.Categories.Count; $c++) {
    $category = $type.Categories.Item($c)
    for ($i = 1; $i -le $category.BuildingBlocks.Count; $i++) {
      $found += ,@($category.BuildingBlocks.Item($i), $category.Name)
    }
  }
}
"""

_LIST = (
    """
$open = $app.Documents.Count
if ($open -eq 0) { $app.Visible = $false; $app.DisplayAlerts = 0 }
try {
"""
    + _FIND_TYPE
    + """
  $rows = @($found | ForEach-Object {
    [pscustomobject]@{ name = $_[0].Name; description = $_[0].Description }
  })
  $json = ConvertTo-Json -InputObject $rows -Compress
  [IO.File]::WriteAllText($env:COSCRIBE_TARGET, $json, (New-Object Text.UTF8Encoding $false))
  [Console]::Out.WriteLine('coscribe-saved'); [Console]::Out.Flush()
} finally { if ($open -eq 0) { $app.Quit() } }
"""
)

# A design's fields are content controls mapped to a document property part (core, extended or
# the cover page's); the leaf of the mapping's XPath names the property the same in every
# language, while a control's title is translated, so the title is only the fallback.
_PROPERTY_OF = """
$propertyOf = @{
  title = 'title'; subtitle = 'subject'; subject = 'subject'; author = 'creator';
  company = 'company'; manager = 'manager'; address = 'companyaddress';
  email = 'companyemail'; phone = 'companyphone'; fax = 'companyfax'; abstract = 'abstract';
  date = 'publishdate'; year = 'publishdate'; status = 'contentstatus'; category = 'category';
  keywords = 'keywords'; comments = 'description'; school = 'company';
  course = 'category'
}
"""

_FILL_FIELDS = (
    _PROPERTY_OF
    + """
$fields = @{}
($env:COSCRIBE_FIELDS | ConvertFrom-Json).PSObject.Properties |
  ForEach-Object { $fields[$_.Name.ToLower()] = [string]$_.Value }
$filled = @{}
function Fill($range) {
  foreach ($control in $range.ContentControls) {
    $key = $null
    if ($control.XMLMapping.IsMapped) {
      $leaf = ($control.XMLMapping.XPath -split '/')[-1]
      $leaf = ($leaf -replace '\\[\\d+\\]$', '' -replace '^.*:', '').ToLower()
      foreach ($k in $fields.Keys) { if ($propertyOf[$k] -eq $leaf) { $key = $k } }
    }
    if ($null -eq $key) {
      foreach ($k in $fields.Keys) {
        if ([string]$control.Title -ieq $k -or [string]$control.Tag -ieq $k) { $key = $k }
      }
    }
    if ($null -ne $key) { $control.Range.Text = $fields[$key]; $filled[$key] = $true }
  }
}
foreach ($story in $doc.StoryRanges) {
  $range = $story
  while ($null -ne $range) { Fill $range; $range = $range.NextStoryRange }
}
# A design's text box in a header or footer is a shape of that story, outside every story range,
# and often one item of a group (msoGroup, 6) whose own text frame is empty.
function FillShape($shape) {
  if ($shape.Type -eq 6) { foreach ($item in $shape.GroupItems) { FillShape $item }; return }
  try { if ($shape.TextFrame.HasText) { Fill $shape.TextFrame.TextRange } } catch { }
}
foreach ($shape in $doc.Sections.Item(1).Headers.Item(1).Shapes) { FillShape $shape }
$json = ConvertTo-Json -InputObject @($filled.Keys) -Compress
[IO.File]::WriteAllText($env:COSCRIBE_TARGET, $json, (New-Object Text.UTF8Encoding $false))
"""
)

_INSERT = (
    """
$open = $app.Documents.Count
if ($open -eq 0) { $app.Visible = $false; $app.DisplayAlerts = 0 }
try {
"""
    + _FIND_TYPE
    + """
  $entry = $null
  $wanted = $env:COSCRIBE_NAME.Trim()
  foreach ($row in $found) { if ($row[0].Name.Trim() -eq $wanted) { $entry = $row[0]; break } }
  if ($null -eq $entry) { throw "Word has no design of that name in this gallery." }
  $doc = $app.Documents.Open($env:COSCRIBE_SOURCE, $false, $false, $false)
  try {
    switch ($env:COSCRIBE_PLACE) {
      'header-replace' { $where = $doc.Sections.Item(1).Headers.Item(1).Range }
      'header-keep' { $where = $doc.Sections.Item(1).Headers.Item(1).Range; $where.Collapse(1) }
      'footer-replace' { $where = $doc.Sections.Item(1).Footers.Item(1).Range }
      'start' {
        $where = $doc.Range(0, 0)
        foreach ($control in $doc.ContentControls) {
          if ($control.Type -eq 5 -and $control.BuildingBlockType -eq 2) {
            $at = [Math]::Max($control.Range.Start - 1, 0)
            $control.Delete($true)
            $where = $doc.Range($at, $at)
            break
          }
        }
      }
      'paragraph' {
        $where = $doc.Range(0, 0)
        if ($env:COSCRIBE_NEAR) {
          $hit = $null
          foreach ($p in $doc.Paragraphs) {
            if ($p.Range.Text.Contains($env:COSCRIBE_NEAR)) { $hit = $p.Range; break }
          }
          if ($null -eq $hit) { throw "No paragraph contains the near_text given." }
          $where = $hit; $where.Collapse(1)
        }
      }
    }
    $null = $entry.Insert($where, $true)
"""
    + _FILL_FIELDS
    + """
    $doc.Save()
  } finally { $doc.Close($false) }
  [Console]::Out.WriteLine('coscribe-saved'); [Console]::Out.Flush()
} finally { if ($open -eq 0) { $app.Quit() } }
"""
)


def word_installed() -> bool:
    """True when Microsoft Word can be driven here; WPS has no building blocks of Word's."""
    return _office_com.installed(WORD)


def list_designs(gallery: str, scratch: Path) -> list[dict[str, str]]:
    """The designs of `gallery` in the installed Word, with their names and descriptions as this
    Word shows them (a Chinese Word names them in Chinese)."""
    listing = scratch / "designs.json"
    env = {"COSCRIBE_GALLERY": str(GALLERIES[gallery]), "COSCRIBE_TARGET": str(listing)}
    _office_com.run_job(WORD, _LIST, env, TIMEOUT, "list its designs")
    rows = json.loads(listing.read_text(encoding="utf-8-sig") or "[]")
    return [
        {"name": str(r.get("name", "")), "description": str(r.get("description") or "")}
        for r in (rows if isinstance(rows, list) else [rows])
    ]


def insert_design(
    document: Path, gallery: str, name: str, near_text: str, fields: dict[str, str], scratch: Path
) -> list[str]:
    """Inserts the design `name` of `gallery` into `document` (a copy the caller owns) where
    Word's own gallery puts it, fills its `fields`, and saves it in place. Returns the fields no
    content control of the document took."""
    filled = scratch / "filled.json"
    env = {
        "COSCRIBE_GALLERY": str(GALLERIES[gallery]),
        "COSCRIBE_NAME": name,
        "COSCRIBE_PLACE": _PLACES[gallery],
        "COSCRIBE_NEAR": near_text,
        "COSCRIBE_SOURCE": str(document.resolve()),
        "COSCRIBE_FIELDS": json.dumps(fields),
        "COSCRIBE_TARGET": str(filled),
    }
    _office_com.run_job(WORD, _INSERT, env, TIMEOUT, f"insert the design {name!r}")
    taken = json.loads(filled.read_text(encoding="utf-8-sig") or "[]") if filled.is_file() else []
    taken_keys = {str(k).lower() for k in (taken if isinstance(taken, list) else [taken])}
    return [key for key in fields if key.lower() not in taken_keys]
