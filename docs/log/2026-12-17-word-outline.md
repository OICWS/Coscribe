# Keep heading and nesting levels in a Doc exported to Word (shipped)

The shared Markdown reader recognises three heading levels and strips indentation.
It lost underlined headings and flattened lists and quotations.

## Shipped

The Doc export carries heading levels and nested blocks through the existing
export markers. Each list has a Word numbering instance, so an outer list
continues after its children. Quoted paragraphs retain their depth.
CheckDocument now counts pages for these documents and still compares the
exported structure with the source before trusting its layout.

## Not verified

The page count tests use a stub layout service. Desktop Word pagination and
the appearance of each list style in other viewers were not checked.
