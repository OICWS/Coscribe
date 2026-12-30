"""Keep an Info edit from contradicting the document's unchanged XMP packet."""

from __future__ import annotations

from typing import Any
from xml.dom import XML_NAMESPACE, XMLNS_NAMESPACE, Node


def _elements(node: Any) -> list[Any]:
    return [child for child in node.childNodes if child.nodeType == Node.ELEMENT_NODE]


def _plain(node: Any, *, default_language: bool = False) -> bool:
    return all(
        attr.namespaceURI == XMLNS_NAMESPACE
        or (
            default_language
            and (attr.namespaceURI, attr.localName) == (XML_NAMESPACE, "lang")
            and attr.value == "x-default"
        )
        for attr in node.attributes.values()
    )


def _text(node: Any) -> str | None:
    if not _plain(node, default_language=True):
        return None
    if any(n.nodeType not in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE) for n in node.childNodes):
        return None
    return "".join(n.data for n in node.childNodes)


def _default(node: Any) -> str | None:
    from pypdf.xmp import RDF_NAMESPACE

    children = _elements(node)
    if not children:
        return _text(node)
    if len(children) != 1 or (children[0].namespaceURI, children[0].localName) != (
        RDF_NAMESPACE,
        "Alt",
    ):
        return None
    if not _plain(node) or not _plain(children[0]):
        return None
    defaults = [
        li
        for li in _elements(children[0])
        if (li.namespaceURI, li.localName) == (RDF_NAMESPACE, "li")
        and li.getAttributeNS(XML_NAMESPACE, "lang") == "x-default"
    ]
    return _text(defaults[0]) if len(defaults) == 1 else None


def check_xmp_properties(writer: Any, ops: list[dict[str, Any]]) -> None:
    fields = {"title": "title", "subject": "description"}
    requested = {
        k: str(v)
        for op in ops
        if op.get("op") == "properties"
        for k, v in op.items()
        if k in fields
    }
    if not requested or "/Metadata" not in writer.root_object:
        return
    from pypdf.errors import PyPdfError
    from pypdf.xmp import DC_NAMESPACE

    try:
        xmp = writer.xmp_metadata
    except (PyPdfError, ValueError, TypeError, AttributeError) as exc:
        raise ValueError(
            "PDF save refused: could not check the document's XMP properties."
        ) from exc
    if xmp is None:
        return
    roots = xmp.rdf_root.ownerDocument.getElementsByTagNameNS(xmp.rdf_root.namespaceURI, "RDF")
    # RDF attributes and child properties can both mirror Info. Only top-level subjects
    # describe this resource; a nested item's title is not the document title.
    for desc in (desc for root in roots for desc in _elements(root)):
        for field, value in requested.items():
            name = fields[field]
            attr = desc.getAttributeNodeNS(DC_NAMESPACE, name)
            mirrors = [attr.value] if attr is not None else []
            mirrors.extend(
                _default(prop)
                for prop in _elements(desc)
                if (prop.namespaceURI, prop.localName) == (DC_NAMESPACE, name)
            )
            if any(mirror != value for mirror in mirrors):
                raise ValueError(
                    f"PDF save refused: the {field} also exists in XMP (dc:{name}). "
                    "This edit cannot safely update both copies."
                )
