import importlib.util
import re
from pathlib import Path
from typing import Literal, get_args, get_type_hints, is_typeddict

import pytest

_SCRIPT = Path(__file__).parents[1] / "scripts" / "gen_wire_ts.py"


def _generator():
    spec = importlib.util.spec_from_file_location("gen_wire_ts", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_checked_in_wire_types_match_the_generator() -> None:
    generator = _generator()
    checked_in = generator.OUTPUT.read_text(encoding="utf-8")
    assert checked_in == generator.render(), (
        f"{generator.OUTPUT.name} is out of date with conversation/wire.py; "
        f"run `{generator.REGENERATE}` from office-agent/ and commit the result"
    )
    assert generator.PAYLOAD_OUTPUT.read_text(encoding="utf-8") == generator.render_payloads()


def test_generated_payload_and_event_modules_keep_every_wire_declaration() -> None:
    from types import UnionType
    from typing import Union, get_origin

    from coscribe.conversation import wire

    generator = _generator()
    generated = generator.render() + generator.render_payloads()
    assert 'export type * from "./wirePayloads.gen";' in generator.render()
    for name, cls in vars(wire).items():
        if name.startswith("_"):
            continue
        if is_typeddict(cls) and cls.__module__ == wire.__name__:
            header = f"export interface {name} {{"
            assert generated.count(header) == 1
            block = generated.split(header, 1)[1].split("\n}", 1)[0].replace("Payload.", "")
            actual = [
                line.strip()
                for line in block.splitlines()
                if re.fullmatch(r"  [A-Za-z_]\w*\??: .+;", line)
            ]
            expected = []
            for key, annotation in get_type_hints(cls).items():
                optional = "?" if key in cls.__optional_keys__ else ""
                expected.append(f"{key}{optional}: {generator.ts_type(annotation)};")
            assert actual == expected
        elif get_origin(cls) in (Union, UnionType):
            header = f"export type {name} ="
            assert generated.count(header) == 1
            block = generated.split(header, 1)[1].split(";", 1)[0].replace("Payload.", "")
            assert [m.strip(" |") for m in block.split("\n") if m.strip()] == [
                member.__name__ for member in get_args(cls)
            ]


def test_every_wire_type_is_generated() -> None:
    from coscribe.conversation import wire

    generated = _generator().render()
    for classes in (*wire.SERVER_EVENTS.values(), *wire.CLIENT_MESSAGES.values()):
        for cls in classes:
            assert f"export interface {cls.__name__} {{" in generated


def test_the_unions_list_every_member() -> None:
    from coscribe.conversation import wire

    generated = _generator().render()
    for name, union in (("ServerEvent", wire.ServerEvent), ("ClientMessage", wire.ClientMessage)):
        block = generated.split(f"export type {name} =", 1)[1].split(";", 1)[0]
        assert [m.strip(" |") for m in block.split("\n") if m.strip()] == [
            cls.__name__ for cls in get_args(union)
        ]


def test_a_comment_cannot_end_itself_early() -> None:
    assert _generator()._doc("a */ b", "") == ["/** a *\\/ b */"]


@pytest.mark.parametrize("annotation", [set, tuple[int, ...], Literal[1, 2]])
def test_a_type_without_a_typescript_form_is_refused(annotation: object) -> None:
    with pytest.raises(TypeError):
        _generator().ts_type(annotation)
