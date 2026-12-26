"""Structural OOXML schema validation for this package's own hand-written
XML -- originally just `presentations.py`'s (`SetTransition`,
`AddAnimation`, `EditThemeColors`, the theme-blob edits inside
`WritePresentation`/`FillTemplate`), now also `office/docx/`'s `WriteDocument`
via `assert_wml_valid`. Those are places this package writes OOXML
python-pptx/python-docx has no public API for, or edits a whole document
tree by hand; this is the safety net a schema-conformant library call
doesn't need, catching a wrong-order or missing-required-field mistake in
hand-built XML that `prs.save()`/`document.save()` + LibreOffice's own
more forgiving parser would silently let through.

`_ooxml_schemas/transitional/pml.xsd` and `wml.xsd` (see that directory's
NOTICE.md for provenance) are the real presentationml/wordprocessingml
schemas real-world `.pptx`/`.docx` files -- PowerPoint's/Word's own,
python-pptx's/python-docx's, pptxgenjs's -- conform to. `pml.xsd`'s own
`xsd:import` chain pulls in drawingml (`dml-main.xsd`, the same namespace
`<a:theme>` lives in), so one compiled schema validates both a `<p:sld>`
slide element and an `<a:theme>` theme-part root -- confirmed empirically,
not assumed: both validate clean against this same compiled object for a
real python-pptx-authored file, and the schema does reject real defects
(verified with a deliberately reordered `<p:transition>` before `<p:cSld>`,
which the ECMA-376 sequence requires the other way around).

Every call site runs this *before* the mutated element is serialized back
into the file being written -- `assert_ooxml_valid`/`assert_wml_valid`
raising here means the user's file was never touched, the same guarantee
`AddAnimation`'s own `verify_animation_readback` (`animation.py`) already
makes for its own narrower, application-level check. This is a stronger, general
check on top of that one, not a replacement for it: readback confirms
*the specific animation we meant to add is there*; schema validation
confirms *the whole slide/document is still a schema-conformant OOXML
document*, catching classes of mistake the readback check was never
designed to notice (e.g. an attribute on an unrelated element, or a child
added in the wrong position elsewhere in the tree).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any, NamedTuple

from ._pictures import upright_picture as upright_picture

_SCHEMA_DIR = Path(__file__).parent / "_ooxml_schemas" / "transitional"
_PML_XSD = _SCHEMA_DIR / "pml.xsd"
CHART_SCHEMA = _SCHEMA_DIR / "dml-chart.xsd"
WORD_SCHEMA = _SCHEMA_DIR / "wml.xsd"

# Namespace URI wml.xsd imports (for `xml:space` on `<w:t>`/`<w:instrText>`)
# with no `schemaLocation` in Ecma's own published file -- see NOTICE.md.
_XSD_NS = "http://www.w3.org/2001/XMLSchema"
_XML_1998_NS = "http://www.w3.org/XML/1998/namespace"

# ECMA-376 Part 3's Markup Compatibility and Extensibility namespace -- the
# vendored Part 4 (Transitional) schema this module validates against
# doesn't itself encode MCE's leniency (`CT_Slide`/`CT_SlideTransition`
# have no `xsd:anyAttribute` wildcard, confirmed by reading pml.xsd
# directly), because MCE processing is specified as a step a conformant
# consumer runs *before* schema validation, not something the base schema
# expresses. Real PowerPoint-authored files rely on exactly this: an
# extension attribute/element in a foreign namespace (e.g. `p14:dur` on
# `<p:transition>`, see `transitions.py`'s `set_slide_transition`) is
# valid OOXML only because its namespace prefix is declared ignorable via
# `mc:Ignorable` on an ancestor -- `_strip_mce_ignorable` below is this
# module's side of that same mechanism, so a real, deliberate extension
# doesn't get flagged as if it were a genuine schema defect.
_MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
_MC_IGNORABLE = f"{{{_MC_NS}}}Ignorable"


@lru_cache(maxsize=2)
def _compiled_schema(schema_path: Path = _PML_XSD) -> Any:
    """Compiled once per process per schema (~30ms measured), cached after
    that -- every call site below shares these objects rather than
    recompiling per call."""
    from lxml import etree

    tree = etree.parse(str(schema_path))
    if schema_path == WORD_SCHEMA:
        # Patch the missing schemaLocation onto this in-memory copy only
        # -- never the file on disk, which stays byte-identical to Ecma's
        # own download (see NOTICE.md). `xml.xsd` sits alongside wml.xsd
        # in the same directory, so the relative schemaLocation resolves.
        for import_element in tree.getroot().findall(f"{{{_XSD_NS}}}import"):
            if import_element.get("namespace") == _XML_1998_NS:
                import_element.set("schemaLocation", "xml.xsd")
    return etree.XMLSchema(tree)


def _strip_mce_ignorable(element: Any) -> Any:
    """Return a deep copy of `element` with every namespace listed in an
    `mc:Ignorable` declaration -- on `element` itself or any descendant --
    removed: the ignorable attributes stripped, elements in an ignorable
    namespace dropped along with their whole subtree, and the now-consumed
    `mc:Ignorable` attribute itself removed (it isn't part of the base
    schema's own attribute list either -- keeping it would just trade one
    false positive for another). Operates on a copy; the caller's real,
    in-memory element (the one about to be saved) is never touched by
    validation. A no-op copy when nothing declares any ignorable
    namespace, which is the common case for most of this file's writes."""
    import copy

    working = copy.deepcopy(element)
    _resolve_alternate_content(working)

    # Every prefix->URI binding visible anywhere in the tree, not just at
    # whichever element carries `mc:Ignorable` -- a real OOXML part often
    # binds an extension prefix (e.g. "p14") on the specific descendant
    # that actually uses it (python-pptx/coscribe both do: see
    # `set_slide_transition`'s own `nsmap={"p14": ...}` on the
    # `<p:transition>` child, not the `<p:sld>` root the Ignorable
    # declaration sits on) while the declaration itself lives higher up.
    # `mc:Ignorable`'s value is a plain space-separated token list, not a
    # QName an XML processor resolves positionally, so resolving each
    # token against the tree's full binding set (rather than strictly the
    # declaring element's own in-scope bindings) is what actually matches
    # real, valid OOXML content instead of rejecting it.
    all_bindings: dict[str, str] = {}
    for descendant in working.iter():
        all_bindings.update(descendant.nsmap)

    ignorable_namespaces: set[str] = set()
    for descendant in working.iter():
        tokens = descendant.get(_MC_IGNORABLE)
        if not tokens:
            continue
        ignorable_namespaces.update(
            all_bindings[prefix] for prefix in tokens.split() if prefix in all_bindings
        )
        del descendant.attrib[_MC_IGNORABLE]
    if not ignorable_namespaces:
        return working

    def _namespace_of(qname: str) -> str | None:
        return qname[1:].split("}", 1)[0] if qname.startswith("{") else None

    for descendant in list(working.iter()):
        parent = descendant.getparent()
        if parent is None:
            continue  # never remove the root itself
        if _namespace_of(descendant.tag) in ignorable_namespaces:
            parent.remove(descendant)
            continue
        for attr_name in list(descendant.attrib):
            if _namespace_of(attr_name) in ignorable_namespaces:
                del descendant.attrib[attr_name]
    return working


def _resolve_alternate_content(working: Any) -> None:
    """Each `mc:AlternateContent` replaced by its `mc:Fallback`'s children, as MCE has a
    consumer do when it does not claim a Choice's namespaces; the base schema has no place
    for the wrapper itself. Word and WPS wrap every drawing shape and text box in one, so
    without this any edit of such a document was refused as invalid."""
    tag = f"{{{_MC_NS}}}AlternateContent"
    for wrapper in reversed(list(working.iter(tag))):
        parent = wrapper.getparent()
        if parent is None:
            continue
        fallback = wrapper.find(f"{{{_MC_NS}}}Fallback")
        for child in list(fallback) if fallback is not None else []:
            wrapper.addprevious(child)
        parent.remove(wrapper)


def ooxml_errors(element: Any, schema_path: Path = _PML_XSD) -> list[str]:
    """Validate an already-parsed lxml `element` (e.g. a `<p:sld>`/
    `<a:theme>` root against `pml.xsd`, or a `<w:document>` root against
    `wml.xsd`) against the ECMA-376 Transitional schema named by
    `schema_path`, after stripping any content a declared `mc:Ignorable`
    namespace marks as extension content (see `_strip_mce_ignorable`).
    Returns human-readable error strings, empty if valid."""
    schema = _compiled_schema(schema_path)
    if schema.validate(_strip_mce_ignorable(element)):
        return []
    return [str(error) for error in schema.error_log]


def new_ooxml_errors(element: Any, before: Any, schema_path: Path = _PML_XSD) -> list[str]:
    """The errors of `element` that `before`, the same part ahead of the edit, does not have.

    Programs write small faults that Office opens, such as a border colour of eight digits, and
    those are the document's own. An edit may also copy one, as splitting a run does, so a fault
    said before in the same surroundings is not new however often it occurs. Where a sibling came
    or went before an old fault, it is still the same one if it stands in the same words. The
    schema stops judging an element's order at its first misplaced child: a second one behind an
    old one in the same element goes unnoticed."""
    after = _faults(element, schema_path)
    if not after or before is None:
        return [fault.text for fault in after]
    old = _faults(before, schema_path)
    known = {(fault.message, fault.near) for fault in old}
    kept = {(fault.message, fault.stands) for fault in old}
    grown = Counter(f.message for f in after) - Counter(f.message for f in old)
    return [
        fault.text
        for fault in after
        if (fault.message, fault.near) not in known
        and (fault.message in grown or (fault.message, fault.stands) not in kept)
    ]


class _Fault(NamedTuple):
    text: str
    message: str
    # The tags of the parent and of the sibling before.
    near: tuple[str, ...]
    # The tags it is inside of, and the words of the closest of them that has any.
    stands: tuple[str, ...]


def _faults(element: Any, schema_path: Path) -> list[_Fault]:
    schema = _compiled_schema(schema_path)
    working = _strip_mce_ignorable(element)
    if schema.validate(working):
        return []
    names = {prefix: uri for node in working.iter() for prefix, uri in node.nsmap.items() if prefix}
    faults = []
    for error in schema.error_log:
        found = working.getroottree().xpath(error.path, namespaces=names) if error.path else []
        near: tuple[str, ...] = ()
        stands: tuple[str, ...] = ()
        if found:
            above = list(found[0].iterancestors())
            around = (above[0] if above else None, found[0].getprevious())
            near = tuple("" if node is None else str(node.tag) for node in around)
            words = next((said for node in above if (said := "".join(node.itertext()))), "")
            stands = (*(str(node.tag) for node in above), words)
        faults.append(_Fault(str(error), error.message, near, stands))
    return faults


def assert_ooxml_valid(
    element: Any,
    context: str,
    schema_path: Path = _PML_XSD,
    *,
    before: Callable[[], Any] | None = None,
) -> None:
    """Raise `RuntimeError` if `element` fails schema validation. For an edit of an existing
    part, `before` gives the part as it was, and only what the edit brought in counts. Call this
    strictly before the element (or the blob it's serialized into) is
    written to the real file -- every call site does, so the error
    message's "not modified" claim is always true, not aspirational."""
    errors = ooxml_errors(element, schema_path)
    if errors and before is not None:
        errors = new_ooxml_errors(element, before(), schema_path)
    if not errors:
        return
    raise RuntimeError(
        f"{context}: the generated OOXML failed schema validation -- the file "
        f"was not modified. Errors:\n" + "\n".join(errors)
    )


def assert_wml_valid(
    element: Any, context: str, *, before: Callable[[], Any] | None = None
) -> None:
    """`assert_ooxml_valid` against `wml.xsd` (WordprocessingML) instead of
    `pml.xsd` -- for `office/docx/`'s hand-written/hand-mutated docx XML
    (`WriteDocument`'s tracked-changes markup, comment anchors, TOC field,
    template body-clearing)."""
    assert_ooxml_valid(element, context, schema_path=WORD_SCHEMA, before=before)
