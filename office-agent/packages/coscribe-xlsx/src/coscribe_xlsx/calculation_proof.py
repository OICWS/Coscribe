"""An independent check of the narrow numeric subset accepted for exact copies.

The patcher uses IronCalc with unaffected formulas replaced by saved values. Checking its
result against those same values would let one stale precedent corrupt a whole chain.
Walk the original formulas from the proposed inputs instead, without reading a single cache.
"""

from __future__ import annotations

import operator
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal, localcontext

from .affected import Cell, address
from .blocks import split_cell
from .package import EditRefused, Source
from .parts import NAMESPACE as S
from .reading import Value
from .references import split_sheet_ref

_ARITHMETIC = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}
_PRECEDENCE = {"+": 1, "-": 1, "*": 2, "/": 2}
_NUMERIC = re.compile(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?")


def region(text: str, default: str, source: Source, *, limit: int = 100_000) -> Iterator[Cell]:
    """Only direct A1 ranges with a known sheet and two concrete endpoints."""
    sheet, ref = split_sheet_ref(text, default)
    if sheet not in source.parts:
        raise EditRefused("Unknown or unsupported worksheet in a formula or chart.")
    first, sep, last = ref.partition(":")
    top, left = split_cell(first)
    bottom, right = split_cell(last if sep else first)
    if top > bottom or left > right or (right - left + 1) * (bottom - top + 1) > limit:
        raise EditRefused("Unsupported range in a formula or chart.")
    for row in range(top, bottom + 1):
        for col in range(left, right + 1):
            yield sheet, row, col


def _aggregate(name: str, values: list[Decimal]) -> Decimal:
    if name == "COUNT":
        return Decimal(len(values))
    if name == "SUM":
        return sum(values, Decimal(0))
    if name == "AVERAGE" and values:
        return sum(values, Decimal(0)) / len(values)
    if name in ("MAX", "MIN"):
        return (max if name == "MAX" else min)(values, default=Decimal(0))
    raise EditRefused("Unsupported formula function or empty average.")


def _calculate(text: str, read: Callable[[str], list[Decimal | None]]) -> Decimal:
    from openpyxl.formula import Tokenizer

    tokens = [t for t in Tokenizer("=" + text).items if t.type != "WHITE-SPACE"]
    if not 1 <= len(tokens) <= 256:
        raise EditRefused("Empty or overlong numeric expression.")
    tokens.reverse()

    def atom() -> Decimal:
        token = tokens.pop()
        if token.type == "OPERATOR-PREFIX" and token.value in ("+", "-"):
            return atom() if token.value == "+" else -atom()
        if token.type == "PAREN" and token.subtype == "OPEN":
            result = expression()
            if tokens.pop().value == ")":
                return result
        if (
            token.type == "OPERAND"
            and token.subtype == "NUMBER"
            and _NUMERIC.fullmatch(token.value)
        ):
            return Decimal(token.value)
        if token.type == "OPERAND" and token.subtype == "RANGE":
            (value,) = read(token.value)
            return value or Decimal(0)
        if token.type == "FUNC" and token.subtype == "OPEN":
            ref = tokens.pop()
            # A single range, never a conditional expression, external name or dynamic array.
            if ref.subtype == "RANGE" and tokens.pop().value == ")":
                return _aggregate(
                    token.value[:-1].upper(), [x for x in read(ref.value) if x is not None]
                )
        raise EditRefused("Expected numeric arithmetic or a supported single-range aggregate.")

    def expression(minimum: int = 1) -> Decimal:
        result = atom()
        while tokens and (priority := _PRECEDENCE.get(tokens[-1].value, 0)) >= minimum:
            op = tokens.pop().value
            result = _ARITHMETIC[op](result, expression(priority + 1))
        return result

    value = expression()
    if tokens or not value.is_finite() or abs(value) > Decimal("9.99999999999999e307"):
        raise EditRefused("Unrecognized expression or non-finite formula result.")
    return value


@dataclass
class Calculation:
    source: Source
    inputs: dict[Cell, Value]
    results: dict[Cell, Decimal] = field(default_factory=dict)
    affected: set[Cell] = field(default_factory=set)
    _visiting: set[Cell] = field(default_factory=set)
    _budget: int = 1_000_000

    def _value(self, cell: Cell) -> Decimal | None:
        if cell in self.results:
            return self.results[cell]
        if cell in self.inputs:
            value = self.inputs[cell]
            if value is None:
                return None
            if type(value) not in (int, float):
                raise EditRefused("A formula reads a non-numeric input.")
            return Decimal(str(value))
        node = self.source.cells[cell[0]].get(address(cell))
        if node is None:
            return None
        formula = node.find(S + "f")
        if formula is None:
            if node.get("t", "n") != "n":
                raise EditRefused("A formula reads a non-numeric cell.")
            text = node.findtext(S + "v")
            return Decimal(text) if text else None
        if cell in self._visiting or len(self._visiting) >= 100:
            raise EditRefused("Circular or deeply nested formula dependencies.")
        self._visiting.add(cell)

        def read(ref: str) -> list[Decimal | None]:
            values = []
            for target in region(ref, cell[0], self.source):
                self._budget -= 1
                if self._budget < 0:
                    raise EditRefused("The formula dependency limit was exceeded.")
                values.append(self._value(target))
                if target in self.inputs or target in self.affected:
                    self.affected.add(cell)
            return values

        if (
            formula.get("t", "normal") != "normal"
            or set(formula.attrib) - {"t", "ca"}
            or len(node.findall(S + "f")) != 1
            or any(len(value) or value.attrib for value in node.findall(S + "v"))
            or node.get("cm")
            or node.get("vm")
        ):
            raise EditRefused("Shared, array, metadata or unsupported formulas.")
        self.results[cell] = _calculate(formula.text or "", read)
        self._visiting.remove(cell)
        return self.results[cell]

    def check(self) -> None:
        """Resolve all edges before invoking the writer, including dependencies across sheets."""
        with localcontext() as context:
            context.prec = 50
            for sheet, cells in self.source.cells.items():
                for at, node in cells.items():
                    if node.find(S + "f") is None:
                        continue
                    try:
                        self._value((sheet, *split_cell(at)))
                    except Exception as error:
                        reason = (
                            str(error)
                            if isinstance(error, EditRefused)
                            else "Invalid reference or arithmetic."
                        )
                        raise EditRefused(
                            f"Formula unverified at {sheet}!{at}. {reason}"
                        ) from error
