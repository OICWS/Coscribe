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
    "text_box": 10,
    "watermark": 8,
}
# Where Word's own gallery puts each design: "replace" fills the first section's main header or
# footer, as the ribbon gallery does; a margin page number and a watermark are shapes anchored in
# the header, beside what it holds.
_PLACES = {
    "header": "header-replace",
    "page_number_top": "header-replace",
    "page_number_margin": "header-keep",
    "watermark": "header-keep",
    "footer": "footer-replace",
    "page_number_bottom": "footer-replace",
    "cover_page": "start",
    "text_box": "paragraph",
}
# Content controls in the designs are bound to these core properties.
FIELDS = ("title", "subject", "author", "keywords", "category", "comments")

_FIND_TYPE = """
$app.Templates.LoadBuildingBlocks()
$found = @()
foreach ($template in $app.Templates) {
  try { $type = $template.BuildingBlockTypes.Item([int]$env:COSCRIBE_GALLERY) } catch { continue }
  for ($c = 1; $c -le $type.Categories.Count; $c++) {
    $category = $type.Categories.Item($c)
    for ($i = 1; $i -le $category.BuildingBlocks.Count; $i++) {
      $found += ,@($category.BuildingBlocks.Item($i), $category.Name, $template.Name)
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
    [pscustomobject]@{ name = $_[0].Name; description = $_[0].Description; category = $_[1] }
  })
  $json = ConvertTo-Json -InputObject $rows -Compress
  [IO.File]::WriteAllText($env:COSCRIBE_TARGET, $json, (New-Object Text.UTF8Encoding $false))
  [Console]::Out.WriteLine('coscribe-saved'); [Console]::Out.Flush()
} finally { if ($open -eq 0) { $app.Quit() } }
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
  foreach ($row in $found) { if ($row[0].Name -eq $env:COSCRIBE_NAME) { $entry = $row[0]; break } }
  if ($null -eq $entry) { throw "Word has no design of that name in this gallery." }
  $doc = $app.Documents.Open($env:COSCRIBE_SOURCE, $false, $false, $false)
  try {
    switch ($env:COSCRIBE_PLACE) {
      'header-replace' { $where = $doc.Sections.Item(1).Headers.Item(1).Range }
      'header-keep' { $where = $doc.Sections.Item(1).Headers.Item(1).Range; $where.Collapse(1) }
      'footer-replace' { $where = $doc.Sections.Item(1).Footers.Item(1).Range }
      'start' { $where = $doc.Range(0, 0) }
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


def insert_design(document: Path, gallery: str, name: str, near_text: str) -> None:
    """Inserts the design `name` of `gallery` into `document` (a copy the caller owns) where
    Word's own gallery puts it, and saves it in place."""
    env = {
        "COSCRIBE_GALLERY": str(GALLERIES[gallery]),
        "COSCRIBE_NAME": name,
        "COSCRIBE_PLACE": _PLACES[gallery],
        "COSCRIBE_NEAR": near_text,
        "COSCRIBE_SOURCE": str(document.resolve()),
    }
    _office_com.run_job(WORD, _INSERT, env, TIMEOUT, f"insert the design {name!r}")
