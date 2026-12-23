"""Slide transitions: the registry and the hand-built `<p:transition>` XML of
`SetTransition`."""

from __future__ import annotations

import copy
from typing import Any

from .xmlns import MC_NS, P14_NS, P15_NS, P159_NS, P_NS

_TRANSITION_NAMESPACES = {"p": P_NS, "p14": P14_NS, "p15": P15_NS, "p159": P159_NS}
_TRANSITION_MCE_PREFIXES = ("p14", "p15", "p159")

# PowerPoint's real native transition gallery (48 effects across its own
# Subtle/Exciting/Dynamic Content categories) plus common legacy aliases
# (8 more) -- retyped from hugohe3/ppt-master's own `pptx_transitions.py`
# (`TRANSITION_SPECS`/`TRANSITION_ALIASES`, commit `6e3ce9c5a3b994a0e223
# a14a0f7eddf42fd0b9f5`), the real element/attribute mapping for each
# effect having been reverse-engineered against actual PowerPoint-authored
# XML there -- not independently guessable, and not worth re-deriving.
# Deliberately narrower than the source in one way: each effect here is
# its own single, sensible default variant (e.g. "push" always defaults to
# `dir="r"`) with no exposed per-transition options (direction/shape/style
# overrides) -- ppt-master's own effect_options system is real, scoped-out
# extra surface for a later pass, not ported here. "prefix" absent means
# the base "p" (ECMA-376) namespace; "fallback" is only meaningful for a
# non-"p" prefix, naming which base transition an older/non-MCE-aware
# reader should see instead (this codebase's own mc:Ignorable-based
# approach doesn't use it today -- see set_slide_transition -- but it's
# kept in the data for a future AlternateContent-based upgrade).
TRANSITION_SPECS: dict[str, dict[str, Any]] = {
    "fade": {"element": "fade", "attrs": {}},
    "push": {"element": "push", "attrs": {"dir": "r"}},
    "wipe": {"element": "wipe", "attrs": {"dir": "r"}},
    "split": {"element": "split", "attrs": {"orient": "horz", "dir": "out"}},
    "cover": {"element": "cover", "attrs": {"dir": "r"}},
    "random": {"element": "random", "attrs": {}},
    "blinds": {"element": "blinds", "attrs": {"dir": "vert"}},
    "checkerboard": {"element": "checker", "attrs": {"dir": "horz"}},
    "comb": {"element": "comb", "attrs": {"dir": "horz"}},
    "cut": {"element": "cut", "attrs": {"thruBlk": "0"}},
    "dissolve": {"element": "dissolve", "attrs": {}},
    "random_bars": {"element": "randomBar", "attrs": {"dir": "vert"}},
    "zoom": {"element": "warp", "attrs": {"dir": "in"}, "prefix": "p14", "fallback": "fade"},
    "morph": {
        "element": "morph",
        "attrs": {"option": "byObject"},
        "prefix": "p159",
        "fallback": "fade",
    },
    "reveal": {"element": "reveal", "attrs": {"dir": "r"}, "prefix": "p14", "fallback": "fade"},
    "shape": {"element": "circle", "attrs": {}},
    "uncover": {"element": "pull", "attrs": {"dir": "r"}},
    "flash": {"element": "flash", "attrs": {}, "prefix": "p14", "fallback": "fade"},
    "fall_over": {
        "element": "prstTrans",
        "attrs": {"prst": "fallOver", "invX": "1"},
        "prefix": "p15",
        "fallback": "fade",
    },
    "drape": {
        "element": "prstTrans",
        "attrs": {"prst": "drape", "invX": "1"},
        "prefix": "p15",
        "fallback": "fade",
    },
    "curtains": {
        "element": "prstTrans",
        "attrs": {"prst": "curtains"},
        "prefix": "p15",
        "fallback": "fade",
    },
    "wind": {
        "element": "prstTrans",
        "attrs": {"prst": "wind"},
        "prefix": "p15",
        "fallback": "fade",
    },
    "prestige": {
        "element": "prstTrans",
        "attrs": {"prst": "prestige"},
        "prefix": "p15",
        "fallback": "fade",
    },
    "fracture": {
        "element": "prstTrans",
        "attrs": {"prst": "fracture"},
        "prefix": "p15",
        "fallback": "fade",
    },
    "crush": {
        "element": "prstTrans",
        "attrs": {"prst": "crush"},
        "prefix": "p15",
        "fallback": "fade",
    },
    "peel_off": {
        "element": "prstTrans",
        "attrs": {"prst": "peelOff", "invX": "1"},
        "prefix": "p15",
        "fallback": "fade",
    },
    "page_curl": {
        "element": "prstTrans",
        "attrs": {"prst": "pageCurlSingle", "invX": "1"},
        "prefix": "p15",
        "fallback": "fade",
    },
    "airplane": {
        "element": "prstTrans",
        "attrs": {"prst": "airplane"},
        "prefix": "p15",
        "fallback": "fade",
    },
    "origami": {
        "element": "prstTrans",
        "attrs": {"prst": "origami"},
        "prefix": "p15",
        "fallback": "fade",
    },
    "clock": {"element": "wheel", "attrs": {"spokes": "1"}},
    "ripple": {"element": "ripple", "attrs": {}, "prefix": "p14", "fallback": "fade"},
    "honeycomb": {"element": "honeycomb", "attrs": {}, "prefix": "p14", "fallback": "fade"},
    "glitter": {"element": "glitter", "attrs": {}, "prefix": "p14", "fallback": "fade"},
    "vortex": {"element": "vortex", "attrs": {"dir": "r"}, "prefix": "p14", "fallback": "fade"},
    "shred": {"element": "shred", "attrs": {"dir": "out"}, "prefix": "p14", "fallback": "fade"},
    "switch": {"element": "switch", "attrs": {"dir": "r"}, "prefix": "p14", "fallback": "fade"},
    "flip": {"element": "flip", "attrs": {"dir": "r"}, "prefix": "p14", "fallback": "fade"},
    "gallery": {"element": "gallery", "attrs": {"dir": "r"}, "prefix": "p14", "fallback": "fade"},
    "cube": {"element": "prism", "attrs": {"dir": "r"}, "prefix": "p14", "fallback": "fade"},
    "doors": {"element": "doors", "attrs": {"dir": "vert"}, "prefix": "p14", "fallback": "fade"},
    "box": {"element": "zoom", "attrs": {}},
    "pan": {"element": "pan", "attrs": {"dir": "r"}, "prefix": "p14", "fallback": "fade"},
    "ferris_wheel": {
        "element": "ferris",
        "attrs": {"dir": "r"},
        "prefix": "p14",
        "fallback": "fade",
    },
    "conveyor": {
        "element": "conveyor",
        "attrs": {"dir": "r"},
        "prefix": "p14",
        "fallback": "fade",
    },
    "rotate": {
        "element": "prism",
        "attrs": {"dir": "r", "isContent": "1"},
        "prefix": "p14",
        "fallback": "fade",
    },
    "window": {"element": "window", "attrs": {}, "prefix": "p14", "fallback": "fade"},
    "orbit": {
        "element": "prism",
        "attrs": {"dir": "r", "isContent": "1", "isInverted": "1"},
        "prefix": "p14",
        "fallback": "fade",
    },
    "fly_through": {"element": "flythrough", "attrs": {}, "prefix": "p14", "fallback": "fade"},
}

# Legacy/compatibility names mapping onto one of the 48 canonical keys
# above -- e.g. an older "strips"/"wheel" name a caller (or a round-
# tripped PPTX) might still use.
TRANSITION_ALIASES: dict[str, str] = {
    "strips": "wipe",
    "circle": "shape",
    "diamond": "shape",
    "newsflash": "flash",
    "plus": "shape",
    "pull": "uncover",
    "wedge": "clock",
    "wheel": "clock",
}

TRANSITIONS = frozenset({*TRANSITION_SPECS, *TRANSITION_ALIASES, "none"})




def _spd_for(duration: float) -> str:
    if duration <= 0.5:
        return "fast"
    if duration <= 1.5:
        return "med"
    return "slow"


def _holder(slide_element: Any, tag: str) -> Any | None:
    """The slide's own element of that name, or the choice between versions that holds it."""
    for child in slide_element:
        if child.tag == f"{{{P_NS}}}{tag}":
            return child
        if child.tag == f"{{{MC_NS}}}AlternateContent":
            if child.find(f"./*/{{{P_NS}}}{tag}") is not None:
                return child
    return None


def wrapped_timing(slide_element: Any) -> Any | None:
    """The slide's animations where they are a choice between versions, which no tool edits."""
    holder = _holder(slide_element, "timing")
    return None if holder is None or holder.tag == f"{{{P_NS}}}timing" else holder


def find_transition(slide_element: Any) -> tuple[Any, Any] | None:
    """The child of the slide that holds its transition, and the transition PowerPoint plays.
    PowerPoint writes most of its own as a choice between a new and an old version."""
    holder = _holder(slide_element, "transition")
    if holder is None:
        return None
    tag = f"{{{P_NS}}}transition"
    return holder, holder if holder.tag == tag else holder.find(f"./*/{tag}")


def insert_in_order(slide_element: Any, node: Any) -> None:
    """Put a transition or a timing where the schema wants it among the slide's children."""
    later = [_holder(slide_element, "timing")] if node.tag == f"{{{P_NS}}}transition" else []
    later.append(slide_element.find(f"{{{P_NS}}}extLst"))
    following = next((element for element in later if element is not None), None)
    if following is None:
        slide_element.append(node)
    else:
        following.addprevious(node)


# When the slide goes on and what it sounds like are settings of their own.
_ADVANCE = ("advClick", "advTm")
_NOT_EFFECT = {f"{{{P_NS}}}sndAc", f"{{{P_NS}}}extLst"}
# What tells two effects with the same element apart. The rest is a direction or a variant.
_IDENTITY = ("prst", "isContent", "isInverted")


def _effect_of(transition: Any) -> Any | None:
    children = (c for c in transition if isinstance(c.tag, str) and c.tag not in _NOT_EFFECT)
    return next(children, None)


def _is_effect(element: Any, namespace: str, spec: dict[str, Any]) -> bool:
    return element.tag == f"{{{namespace}}}{spec['element']}" and all(
        element.get(name) == spec["attrs"].get(name) for name in _IDENTITY
    )


def _lasts(transition: Any, duration: float) -> bool:
    exact = transition.get(f"{{{P14_NS}}}dur")
    if exact is not None:
        return bool(exact == str(round(duration * 1000)))
    return bool(transition.get("spd", "fast") == _spd_for(duration))


def set_slide_transition(slide_element: Any, transition: str, duration: float) -> None:
    """Give the slide (a `<p:sld>`) this transition. When the slide advances and its sound stay,
    and so does the direction of an effect it already has.

    `p14:dur` holds the exact milliseconds, since the base schema only has `spd` with its three
    values. An effect from an extension namespace also needs its prefix declared ignorable."""
    from lxml import etree

    found = find_transition(slide_element)
    holder, old = found if found is not None else (None, None)
    spec = TRANSITION_SPECS.get(TRANSITION_ALIASES.get(transition, transition), {})
    prefix = str(spec.get("prefix", "p"))
    namespace = _TRANSITION_NAMESPACES[prefix]
    effect = _effect_of(old) if old is not None else None
    if transition == "none":
        if old is None or (effect is None and not _duration_named(old)):
            return
    elif effect is not None and _is_effect(effect, namespace, spec):
        if _lasts(old, duration):
            return
    else:
        effect = None

    new = etree.Element(
        f"{{{P_NS}}}transition", nsmap=None if transition == "none" else {"p14": P14_NS}
    )
    if transition != "none":
        new.set("spd", _spd_for(duration))
        new.set(f"{{{P14_NS}}}dur", str(round(duration * 1000)))
        if effect is None:
            effect = etree.SubElement(
                new,
                f"{{{namespace}}}{spec['element']}",
                nsmap={prefix: namespace} if prefix != "p" else None,
            )
            for key, value in spec["attrs"].items():
                effect.set(key, str(value))
        else:
            new.append(copy.deepcopy(effect))
    if old is not None:
        for name in _ADVANCE:
            if old.get(name) is not None:
                new.set(name, old.get(name))
        new.extend(copy.deepcopy([child for child in old if child.tag in _NOT_EFFECT]))
        slide_element.remove(holder)
    if transition != "none" or new.attrib or len(new):
        insert_in_order(slide_element, new)
    for extension in _TRANSITION_MCE_PREFIXES:
        if not _uses(slide_element, _TRANSITION_NAMESPACES[extension]):
            _unmark_mce_ignorable(slide_element, extension)
    if transition != "none":
        mark_mce_ignorable(slide_element, "p14")
        if prefix != "p":
            mark_mce_ignorable(slide_element, prefix)


def _duration_named(transition: Any) -> bool:
    return any(transition.get(name) is not None for name in ("spd", f"{{{P14_NS}}}dur"))


def _uses(root_element: Any, namespace: str) -> bool:
    start = f"{{{namespace}}}"
    return any(
        str(name).startswith(start)
        for element in root_element.iter()
        for name in (element.tag, *element.attrib)
    )


def mark_mce_ignorable(root_element: Any, prefix: str) -> None:
    """Add `prefix` to `mc:Ignorable`, which lets `coscribe_ooxml` tell a real OOXML defect
    from declared p14:/a14: extension content. Registering `mc` makes lxml spell the prefix as
    PowerPoint does instead of an `ns0` that depends on what else the root declares.

    The prefix is also declared on the root itself: markup compatibility resolves an Ignorable
    prefix where the attribute is, and PowerPoint asks to repair a slide whose Ignorable names a
    prefix only a descendant declares."""
    from lxml import etree

    etree.register_namespace("mc", MC_NS)
    existing_tokens = (root_element.get(f"{{{MC_NS}}}Ignorable") or "").split()
    if prefix not in existing_tokens:
        root_element.set(f"{{{MC_NS}}}Ignorable", " ".join([*existing_tokens, prefix]))
    uri = next((el.nsmap[prefix] for el in root_element.iter() if prefix in el.nsmap), None)
    if uri is not None and root_element.nsmap.get(prefix) != uri:
        etree.cleanup_namespaces(
            root_element,
            top_nsmap={prefix: uri},
            keep_ns_prefixes=[*root_element.nsmap, prefix],
        )


def _unmark_mce_ignorable(root_element: Any, prefix: str) -> None:
    """Inverse of `mark_mce_ignorable` -- drops `prefix` from the token
    list (and the attribute entirely once empty), keeping a slide that no
    longer has any p14:-namespaced content from still claiming it does."""
    remaining = [
        token
        for token in (root_element.get(f"{{{MC_NS}}}Ignorable") or "").split()
        if token != prefix
    ]
    if remaining:
        root_element.set(f"{{{MC_NS}}}Ignorable", " ".join(remaining))
    elif root_element.get(f"{{{MC_NS}}}Ignorable") is not None:
        del root_element.attrib[f"{{{MC_NS}}}Ignorable"]
