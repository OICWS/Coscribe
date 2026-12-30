"""An independent check of the narrow numeric subset accepted for exact copies.

The patcher uses IronCalc with unaffected formulas replaced by saved values. Checking its
result against those same values would let one stale precedent corrupt a whole chain.
Walk the original formulas from the proposed inputs instead, without reading a single cache.
"""

from __future__ import annotations

import operator
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal, localcontext

from .affected import Cell, address
from .blocks import split_cell
from .inspection import checked_number, stored_number
from .package import EditRefused, Source
from .parts import NAMESPACE as S
from .reading import Value
from .references import split_sheet_ref

_ARITHMETIC = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}
_PRECEDENCE = {"+": 1, "-": 1, "*": 2, "/": 2}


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
    if name == "SUM" or (name == "AVERAGE" and values):
        total = Decimal(0)
        for value in values:
            total = checked_number(total + value)
        return total if name == "SUM" else checked_number(total / len(values))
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
        if token.type == "OPERAND" and token.subtype == "NUMBER":
            return stored_number(token.value)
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
            result = checked_number(_ARITHMETIC[op](result, expression(priority + 1)))
        return result

    value = expression()
    if tokens:
        raise EditRefused("Unrecognized numeric expression.")
    return value


@dataclass
class Calculation:
    source: Source
    inputs: dict[Cell, Value]
    results: dict[Cell, Decimal] = field(default_factory=dict)
    affected: set[Cell] = field(default_factory=set)
    _visiting: list[Cell] = field(default_factory=list)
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
        at = address(cell)
        node = self.source.cells[cell[0]].get(at)
        if node is None:
            return None
        formula = node.find(S + "f")
        if formula is None:
            if node.get("t", "n") != "n":
                raise EditRefused("A formula reads a non-numeric cell.")
            text = node.findtext(S + "v")
            return stored_number(text) if text else None
        if cell in self._visiting or len(self._visiting) >= 100:
            raise EditRefused("Circular or deeply nested formula dependencies.")
        self._visiting.append(cell)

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

        kind = formula.get("t", "normal")
        allowed = {"t", "ca", "si", "ref"} if kind == "shared" else {"t", "ca"}
        if (
            kind not in {"normal", "shared"}
            or set(formula.attrib) - allowed
            or len(node.findall(S + "f")) != 1
            or any(len(value) or value.attrib for value in node.findall(S + "v"))
            or node.get("cm")
            or node.get("vm")
        ):
            raise EditRefused("Unsupported array formula or formula metadata.")
        text = self.source.shared[cell[0]][at] if kind == "shared" else formula.text or ""
        self.results[cell] = _calculate(text, read)
        self._visiting.pop()
        return self.results[cell]

    def check(self) -> None:
        """Resolve all edges before invoking the writer, including dependencies across sheets."""
        with localcontext() as context:
            context.prec = 50
            for sheet, cells in self.source.cells.items():
                for at, node in cells.items():
                    if node.find(S + "f") is None:
                        continue
                    cell = (sheet, *split_cell(at))
                    try:
                        self._value(cell)
                    except Exception as error:
                        failed = self._visiting[-1] if self._visiting else cell
                        reason = (
                            str(error)
                            if isinstance(error, EditRefused)
                            else "Invalid reference or arithmetic."
                        )
                        raise EditRefused(
                            f"Formula unverified at {failed[0]}!{address(failed)}. {reason}"
                        ) from error
