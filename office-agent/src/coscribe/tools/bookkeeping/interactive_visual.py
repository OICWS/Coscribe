"""A checkpointed description for controls the chat client can render locally."""

import json
from typing import Any, Literal

VisualKind = Literal[
    "receptive_field", "receptive_comparison", "matrix", "eigenvector", "coin", "bayes",
    "trajectory",
    "forgetting", "interest", "quiz", "timer", "checklist", "steps", "timeline",
    "board", "diagram", "chart",
]


def show_interactive_visual(
    kind: VisualKind, title: str, settings: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Place a native interactive visual in this chat at the current point in the answer.

    Give useful prose before or after it. Use separate calls to place multiple visuals between
    passages of text. Controls, simulation and grading run locally. Supply only data.

    Args:
        kind: Select from these built-in views. Settings below are optional for simulators.
            receptive_field: kernel (3 or 5), stride (1 or 2), layers (1 to 6).
            receptive_comparison: kernel (3 or 5), layers (2 to 6); compare stride 1 and 2.
            matrix: a, b, c, d (coefficients); eigenvector: angle in degrees.
            coin: limit (maximum flips, up to 2000).
            bayes: prevalence, sensitivity, specificity (0 to 100); illustrative only.
            trajectory: angle in degrees and speed in meters per second; educational ideal motion.
            forgetting: reviews (0 to 4); illustrative only.
            interest: principal, rate (annual percent), years (1 to 40); illustrative.
            timer: focus and rest in minutes.
            quiz: questions list with prompt, options (strings), answer (zero-based index),
                explanation, and optional hint. The same content also supports flashcards.
            checklist, steps, timeline: items list with label and optional detail, time and status.
            board: groups list with label and items (strings or objects with label and detail).
            diagram: nodes list with id, label and optional detail; edges list with from and to
                (node IDs). A center ID is optional for a hub diagram.
            chart: labels (strings), series (list of objects with name and values), optional
                style (line, bar, or stacked), optional unit and reference (numeric guide).
                Set sample to true if the values are illustrative; use ShowSpreadsheetChart
                when plotting workbook ranges.
        title: Short visible title in the user's language.
        settings: A JSON object following the selected kind's description above.
    """
    title = title.strip()
    if not title or len(title) > 160:
        raise ValueError("Use a visual title of 1 to 160 characters.")
    settings = settings or {}
    try:
        encoded = json.dumps(settings, allow_nan=False, ensure_ascii=False)
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError("Visual settings must contain finite JSON data.") from exc
    if len(encoded.encode("utf-8")) > 24_000:
        raise ValueError("Visual settings must fit within 24 KB.")
    return {"version": 1, "kind": kind, "title": title, "settings": settings}
