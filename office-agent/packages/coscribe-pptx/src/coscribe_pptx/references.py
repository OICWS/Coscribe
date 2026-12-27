"""Take a shape off a slide together with what refers to it by its number.

A later shape can get the number of a deleted one. A connector or an animation that still names
it would then attach to a shape nobody chose."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from .transitions import wrapped_timing
from .xmlns import A_NS, P_NS

_A = "{" + A_NS + "}"
_P = "{" + P_NS + "}"
_GLUE = (_A + "stCxn", _A + "endCxn")
_NODES = {_P + tag for tag in ("par", "seq", "excl", "audio", "video", "cmd", "set", "anim")} | {
    _P + tag for tag in ("animClr", "animEffect", "animMotion", "animRot", "animScale")
}
_BUILDS = ("bldP", "bldDgm", "bldGraphic", "bldOleChart")


@dataclass
class Removed:
    """What went with the shape. `connectors` are the numbers of the lines that came loose."""

    connectors: list[int] = field(default_factory=list)
    animations: int = 0


def _ids(shape: Any) -> set[str]:
    return {node.get("id") for node in shape.iter(_P + "cNvPr")}


def _named(timing: Any, ids: set[str]) -> list[Any]:
    return [target for target in timing.iter(_P + "spTgt") if target.get("spid") in ids]


def animates_paragraphs(slide: Any, shape_id: int) -> bool:
    """Whether an animation of the shape names single paragraphs of it, by their position."""
    ids = {str(shape_id)}
    # A newer-version animation stands in a wrapper, which `iter` looks into as well.
    return any(
        next(target.iter(_P + "pRg", _P + "charRg"), None) is not None
        for timing in slide.iter(_P + "timing")
        for target in _named(timing, ids)
    )


def _effect(target: Any) -> Any | None:
    """The animation that plays on the target, or None where the target only starts another."""
    found = None
    for node in target.iterancestors():
        if node.tag == _P + "cond":
            return None
        if node.tag in _NODES:
            timer = node.find(_P + "cTn")
            if timer is not None and timer.get("presetID") is not None:
                return node
            # Media and commands that no preset holds are nodes of their own.
            found = found if found is not None else node
    return found


def _drop(node: Any) -> None:
    """Remove the node and each one around it that would be left with nothing to play."""
    while node.getparent() is not None:
        parent = node.getparent()
        parent.remove(node)
        if parent.tag != _P + "childTnLst" or len(parent):
            return
        timer = parent.getparent()
        node = timer.getparent()
        if timer.get("nodeType") == "tmRoot":
            timer.remove(parent)
            return


def _drop_own_triggers(timing: Any, ids: set[str]) -> int:
    """A sequence that a click on the shape starts goes with it if it plays nothing else, as
    the one that starts and stops a video does."""
    count = 0
    for sequence in list(timing.iter(_P + "seq")):
        timer = sequence.find(_P + "cTn")
        if timer is None or timer.get("nodeType") != "interactiveSeq":
            continue
        targets = {t.get("spid") for t in sequence.iter(_P + "spTgt")}
        if targets and targets <= ids:
            count += 1
            _drop(sequence)
    return count


def _plays_nothing(timing: Any) -> bool:
    """Whether only the root is left. Media can stand beside the root or in its place."""
    nodes = [node for node in timing.iter() if node.tag in _NODES]
    timers = [node.find(_P + "cTn") for node in nodes]
    return len(timing) == 1 and all(
        node.tag == _P + "par" and timer is not None and timer.get("nodeType") == "tmRoot"
        for node, timer in zip(nodes, timers, strict=True)
    )


def _remove_animations(slide: Any, ids: set[str]) -> int:
    timing = slide.find(_P + "timing")
    if timing is None:
        return 0
    known = {timer.get("id") for timer in timing.iter(_P + "cTn")}
    count = _drop_own_triggers(timing, ids)
    # One effect usually names its shape more than once.
    for effect in dict.fromkeys(map(_effect, _named(timing, ids))):
        if effect is None:
            continue
        if any(t.get("spid") not in ids for t in effect.iter(_P + "spTgt")):
            raise ValueError(
                "An animation on this slide plays on this shape and on another one together. "
                "Remove it in PowerPoint first, then delete the shape."
            )
        _drop(effect)
        count += 1
    if _named(timing, ids):
        raise ValueError(
            "A click on this shape starts the animation of another one. Remove that animation "
            "in PowerPoint first, or keep the shape."
        )
    left = {timer.get("id") for timer in timing.iter(_P + "cTn")}
    if any(node.get("val") in known - left for node in timing.iter(_P + "tn")):
        raise ValueError(
            "Another animation starts together with or after the one on this shape. Remove that "
            "animation in PowerPoint first, or keep the shape."
        )
    builds = timing.find(_P + "bldLst")
    for build in list(builds) if builds is not None else ():
        if build.tag in {_P + tag for tag in _BUILDS} and build.get("spid") in ids:
            builds.remove(build)
    if builds is not None and not len(builds):
        timing.remove(builds)
    if count and _plays_nothing(timing):
        slide.remove(timing)
    return count


def _release(slide: Any, shape: Any, ids: set[str]) -> list[int]:
    released = []
    inside = set(shape.iter(*_GLUE))
    for glue in [g for g in slide.iter(*_GLUE) if g not in inside and g.get("id") in ids]:
        properties = glue.getparent()
        properties.remove(glue)
        number = properties.getparent().find(_P + "cNvPr").get("id")
        released.append(int(number))
    return list(dict.fromkeys(released))


def _still_named(slide: Any, ids: set[str]) -> Iterable[str]:
    for node in slide.iter():
        if isinstance(node.tag, str):
            names = {node.get("spid"), node.get("objId")}
            if names & ids or (node.tag in _GLUE and node.get("id") in ids):
                yield node.tag.rpartition("}")[2]


def remove_shape(slide: Any, shape: Any) -> Removed:
    """Delete `shape` from the `<p:sld>` element. Lines glued to it keep their place and come
    loose, and its own animations go. Whatever else depends on it is a reason to refuse."""
    ids = _ids(shape)
    wrapped = wrapped_timing(slide)
    if wrapped is not None and _named(wrapped, ids):
        raise ValueError(
            "This shape is animated in a way that only newer PowerPoint versions read. Remove "
            "the animation in PowerPoint first, then delete the shape."
        )
    removed = Removed(_release(slide, shape, ids), 0)
    shape.getparent().remove(shape)
    removed.animations = _remove_animations(slide, ids)
    if left := next(iter(_still_named(slide, ids)), None):
        raise ValueError(
            f"Something else on this slide still refers to this shape ({left}). Delete it in "
            "PowerPoint, which updates that too."
        )
    return removed
