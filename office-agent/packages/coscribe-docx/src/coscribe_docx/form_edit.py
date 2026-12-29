"""Bind a batch to the original form, then verify the values and every part of the copy."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256

from . import editing
from .editing import EditRefused, EditResult, StaleRevision
from .fields import body_fields, compare_fields
from .filling import _NUMBER, _PICTURE, Form, _day, _pictured
from .form_inspection import (
    MAX_FIELDS,
    FormField,
    FormValue,
    form_fields,
    holder,
    legacy_date_pattern,
)
from .form_proof import Answer, check_answers
from .forms import CHECK, DATE, LIST, Field
from .inspection import MAX_TEXT, inspect_package
from .package import Package, W, serialized
from .verification import checked_receipt


@dataclass(frozen=True)
class FormAnswer:
    name: str
    old_value: FormValue
    new_value: FormValue
    place: str | None = None


def _prompts(package: Package) -> set[str]:
    result = set()
    for part, _ in package.types("styles"):
        styles = package.xml(part)
        if styles is None:
            raise EditRefused("Cannot read the linked Word styles.")
        for style in styles.iterfind(W + "style"):
            name = style.find(W + "name")
            if name is not None and name.get(W + "val") == "Placeholder Text":
                result.add(style.get(W + "styleId"))
    return result


def _target(items: dict[str, tuple[Field, FormField]], op: FormAnswer) -> tuple[Field, FormField]:
    if op.place is not None:
        if op.place not in items:
            raise EditRefused("Unknown Word form address. Inspect the form again.")
        field, item = items[op.place]
        if item.name != op.name:
            raise StaleRevision(f"Field name mismatch at {item.place}. Inspect the form again.")
        return field, item
    if not op.name.strip():
        raise EditRefused("An unnamed field needs its inspected place.")
    matches = [pair for pair in items.values() if pair[0].name == op.name]
    if len(matches) != 1:
        raise EditRefused("Missing or ambiguous field name. Use its inspected place and name.")
    return matches[0]


def _check_number(field: Field, value: str, shown: str) -> None:
    # A legacy FORMTEXT stores only the display. The registered app formatter
    # can round or strip signs. A checked copy must preserve the exact amount.
    node = field.element.find(f"{W}ffData/{W}textInput/{W}format")
    picture = node.get(W + "val", "") if node is not None else ""
    match = _PICTURE.fullmatch(picture)
    currency, percent = (match[1], match[4]) if match else ("", "")
    error = f"{field.said} needs an exact number in its format, without rounding or a unit change."

    def amount(text: str, *, formatted: bool) -> Decimal:
        text = text.strip()
        if text.startswith("(") and text.endswith(")") and match and match[5]:
            text = "-" + text[1:-1]
        if percent and not text.endswith(percent):
            raise EditRefused(error)
        text = text.removesuffix(percent).rstrip()
        if currency:
            sign = "-" if text.startswith("-") else ""
            if formatted and not text.startswith(currency, len(sign)):
                raise EditRefused(error)
            text = sign + text[len(sign) :].removeprefix(currency)
        if not text.isascii() or not _NUMBER.fullmatch(text):
            raise EditRefused(error)
        return Decimal(text.replace(",", ""))

    if amount(value, formatted=False) != amount(shown, formatted=True):
        raise EditRefused(error)


def _expected(field: Field, item: FormField, value: FormValue) -> Answer:
    if field.kind == CHECK:
        if type(value) is not bool:
            raise EditRefused(f"{field.said} requires true or false.")
        return Answer(value)
    if not isinstance(value, str) or not value.strip() or "\r" in value:
        raise EditRefused(f"{field.said} requires nonempty text. Use a newline for a break.")
    if field.kind == LIST:
        if value not in item.choices:
            raise EditRefused(f"{field.said} requires one exact displayed choice.")
        return Answer(value, dict(field.choices)[value])
    if field.kind == DATE:
        day = date.fromisoformat(value)
        if day.isoformat() != value:
            raise EditRefused(f"{field.said} requires a YYYY-MM-DD date.")
        shown, _ = _day(field, value, field.said)
        return Answer(shown, f"{value}T00:00:00Z")
    if not field.control:
        text = field.element.find(f"{W}ffData/{W}textInput")
        kind = text.find(W + "type") if text is not None else None
        shown = _pictured(field.element, value, field.said)
        if kind is not None and kind.get(W + "val") == "date":
            picture = text.find(W + "format")
            pattern = legacy_date_pattern(picture.get(W + "val", "") if picture is not None else "")
            if not pattern or datetime.strptime(shown, pattern).date().isoformat() != value:
                raise EditRefused(f"{field.said} requires an exact YYYY-MM-DD date.")
        elif kind is not None and kind.get(W + "val") == "number":
            _check_number(field, value, shown)
        # Word only has room for maxLength characters, including any grouping
        # separators or currency signs that the display format adds.
        Form._check_text(field, shown, field.said)
        return Answer(shown)
    if (
        "\n" in value
        and holder(field).tag == W + "p"
        and field.element.find(f"{W}sdtPr/{W}text") is None
    ):
        raise EditRefused(f"Adding paragraphs inside {field.said} is unsupported.")
    return Answer(value)


def _bind(
    form: Form, field: Field, item: FormField, op: FormAnswer
) -> tuple[Answer, Callable[[], str]]:
    if item.value != op.old_value:
        raise StaleRevision(f"Old value mismatch at {field.said}. Inspect the form again.")
    try:
        answer = _expected(field, item, op.new_value)
        if item.value == answer.value:
            raise EditRefused(f"No change requested for {field.said}.")
        value = op.new_value
        if isinstance(value, bool):
            value = "checked" if value else "unchecked"
        old = op.old_value if isinstance(op.old_value, str) else ""
        apply = form.bind({"place": item.place, "value": value, "old": old}, "Fill")
    except EditRefused:
        raise
    except (ValueError, InvalidOperation) as exc:
        # Legacy app diagnostics can quote answers and parts of the form.
        raise EditRefused(
            f"Invalid answer for {field.said}. Check its format, length or line breaks."
        ) from exc
    # Legacy fills replace runs. A one-run copy also retains the original run's
    # editing attributes and the XML whitespace after it.
    run = holder(field).find(W + "r") if field.control else None
    if run is None:
        return answer, apply

    def write() -> str:
        result = apply()
        saved = holder(field).find(W + "r")
        saved.attrib.update(run.attrib)
        saved.tail = run.tail
        return result

    return answer, write


def _requests(operations: Sequence[FormAnswer]) -> None:
    if not 1 <= len(operations) <= MAX_FIELDS:
        raise EditRefused(f"Supply 1 to {MAX_FIELDS} form answers.")
    remaining = MAX_TEXT
    for op in operations:
        if (
            not isinstance(op, FormAnswer)
            or type(op.name) is not str
            or (op.place is not None and type(op.place) is not str)
            or type(op.old_value) not in (str, bool)
            or type(op.new_value) not in (str, bool)
        ):
            raise EditRefused(
                "Supply a field name, optional place and exact text or boolean values."
            )
        remaining -= sum(
            len(s) for s in (op.name, op.place, op.old_value, op.new_value) if isinstance(s, str)
        )
        if remaining < 0:
            raise EditRefused(f"Supply at most {MAX_TEXT} characters in one form edit.")


def fill_form(data: bytes, revision: str, operations: Sequence[FormAnswer]) -> EditResult:
    """Return checked form bytes. Bind every original field before filling any answer."""
    if sha256(data).hexdigest() != revision:
        raise StaleRevision("The Word file changed. Inspect the form again.")
    _requests(operations)
    try:
        return _fill(data, operations)
    except EditRefused:
        raise
    except Exception as error:
        raise EditRefused("Cannot verify this Word form or the saved answers.") from error


def _fill(data: bytes, operations: Sequence[FormAnswer]) -> EditResult:
    package, reason = inspect_package(data)
    editing._validate_xml(package.document, original=True)
    items = form_fields(package)
    prompts = _prompts(package)
    form = Form(package.document, prompts, selected=[f for f, _ in items.values()])
    answers: dict[str, Answer] = {}
    changes = []
    scope = set()
    for op in operations:
        field, item = _target(items, op)
        if reason or item.reason:
            raise EditRefused(f"Cannot fill {item.place} ({item.name!r}). {reason or item.reason}")
        if field.id in answers:
            raise EditRefused(f"Duplicate target for {field.said}.")
        answers[field.id], apply = _bind(form, field, item, op)
        changes.append(apply)
        scope.add(f"paragraph {item.paragraph}")
        if field.control and holder(field).tag == W + "p":
            scope.add("body structure")
    for change in changes:
        change()
    body = serialized(package.document.getroottree())
    candidate = editing._write(data, package.main, body)
    if editing._check_parts(data, candidate, package.main) != body:
        raise EditRefused("The form changed during serialization.")
    saved, refusal = inspect_package(candidate)
    if refusal:
        raise EditRefused(refusal)
    editing._validate_xml(saved.document, original=False)
    before, after = compare_fields(data, candidate)
    checked_receipt(before, after, scope, set(), body_fields(body))
    # A paragraph can hold two controls and ordinary text. Its field comparison alone
    # cannot establish that the requested control was the only change there.
    names = check_answers(Package(data), saved, prompts, answers)
    receipt = {"requested": names, "allowed_consequences": [], "collateral": []}
    return EditResult(candidate, sha256(candidate).hexdigest(), (package.main,), receipt)
