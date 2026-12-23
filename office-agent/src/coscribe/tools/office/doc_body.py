"""A Doc's content as its export hands it to a writer (decision 0025): already parsed, so what a
person typed is never read as markup a second time. `office/doc` makes it, `office/docx` writes
it."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Picture:
    data: bytes
    alt: str


@dataclass(frozen=True)
class Run:
    """Text in one look. A line feed in it is a line break the person asked for."""

    text: str = ""
    bold: bool = False
    italic: bool = False
    strike: bool = False
    code: bool = False
    link: str | None = None
    picture: Picture | None = None


Runs = tuple[Run, ...]


@dataclass(frozen=True)
class ListOf:
    """The list an item belongs to: items of one list count on, another list starts afresh."""

    ident: int
    ordered: bool
    start: int = 1


@dataclass(frozen=True)
class Text:
    """A paragraph, a heading (`level` 1 to 6) or the first paragraph of a list item (`item`).
    `depth` counts the lists and quotes around it."""

    runs: Runs
    level: int = 0
    depth: int = 0
    item: ListOf | None = None
    task: bool = False
    quote: bool = False


@dataclass(frozen=True)
class Rule:
    pass


@dataclass(frozen=True)
class Table:
    rows: list[list[Runs]]
    header: bool = True


@dataclass(frozen=True)
class ChartOf:
    kind: str
    title: str
    categories: list[str]
    series: dict[str, list[float]]


@dataclass(frozen=True)
class Callout:
    kind: str
    body: list[BodyBlock]


BodyBlock = Text | Rule | Table | ChartOf | Callout


@dataclass(frozen=True)
class DocBody:
    blocks: list[BodyBlock]
    # The words alone, for choosing the document's language and typefaces.
    words: str = field(repr=False)


def plain(runs: Runs) -> str:
    return "".join(run.text for run in runs)
