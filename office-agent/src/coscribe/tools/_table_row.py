"""How a table's row is written for the model, apart from the Markdown reader so that the script
tools, which every format's folder rules reach, can compare documents without importing it."""

import re
from collections.abc import Iterable


def table_row(cells: Iterable[str]) -> str:
    """One row of a table, each cell told from its neighbours whatever it says: a bar in a cell
    is written `\\|` and a line break `<br>`."""

    def one(text: str) -> str:
        text = re.sub(r"(\\*)\|", r"\1\1\|", text).replace("<br>", r"\<br>")
        return re.sub(r"\r\n?|\n", "<br>", text)

    return "| " + " | ".join(map(one, cells)) + " |"
