"""What a cell shows: its value with its number format applied."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Any

from coscribe_xlsx import value_text
from coscribe_xlsx.number_text import number_text

# A longer custom format is not one a person reads, and must not hide the worksheet.
_LONGEST_FORMAT = 200
_DATE_TOKEN = re.compile(
    r'"[^"]*"|\\.|\[[^\]]*\]|yyyy|yy|mmmmm|mmmm|mmm|mm|m|dddd|ddd|dd|d|hh|h|ss?(?:\.0{1,3}(?!0))?|am/pm|a/p|.',
    re.IGNORECASE,
)
_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_FRENCH_DAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
_FRENCH_MONTHS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)
_CHINESE_DAYS = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
_LONG_DATE_NAMES = {
    "[$-040c]": (_FRENCH_DAYS, _FRENCH_MONTHS),
    "[$-0804]": (_CHINESE_DAYS, _MONTHS),
}


def _second_text(moment: datetime, token: str) -> str:
    whole, _, places = token.partition(".")
    shown = str(moment.second).zfill(len(whole))
    if not places:
        return shown
    scale = 10 ** len(places)
    step = 1_000_000 // scale
    fraction = (moment.microsecond + step // 2) // step
    if fraction == scale:
        # Viewers disagree about carrying into another second or day. Keep
        # the stored precision rather than changing the event's timestamp.
        return shown + "." + f"{moment.microsecond:06d}".rstrip("0")
    return f"{shown}.{fraction:0{len(places)}d}"


def _date_display(value: date | time, fmt: str) -> str:
    moment = (
        value
        if isinstance(value, datetime)
        else datetime.combine(value, time())
        if isinstance(value, date)
        else datetime.combine(date(1900, 1, 1), value)
    )
    # Quoted and escaped semicolons belong to larger literal tokens.
    tokens = _DATE_TOKEN.findall(fmt)
    if ";" in tokens:
        tokens = tokens[: tokens.index(";")]
    codes = [t.lower() for t in tokens if t[0].lower() in "ymdhs"]
    if not codes:
        # General or a number format: a date cell still reads as a date.
        if isinstance(value, time):
            return value.isoformat(timespec="seconds")
        midnight = moment.time() == time()
        return moment.strftime("%Y-%m-%d" if midnight else "%Y-%m-%d %H:%M:%S")
    twelve = any(t.lower() in ("am/pm", "a/p") for t in tokens)
    hour = moment.hour % 12 or 12 if twelve else moment.hour
    out: list[str] = []
    # Only explicit locale tokens select long names. Quoted text stays literal.
    long_days, long_months = _DAYS, _MONTHS
    seen: list[str] = []
    for i, token in enumerate(tokens):
        low = token.lower()
        if low[0] in "ymdhs":
            # Excel reads m as minutes right after an hour code or right before a seconds code.
            later = [t.lower() for t in tokens[i + 1 :] if t[0].lower() in "ymdhs"]
            minutes = low in ("m", "mm") and (
                (seen and seen[-1][0] == "h") or (later and later[0][0] == "s")
            )
            seen.append(low)
            if minutes:
                out.append(f"{moment.minute:02d}" if low == "mm" else str(moment.minute))
            elif low[0] == "y":
                out.append(f"{moment.year % 100:02d}" if len(low) == 2 else str(moment.year))
            elif low[0] == "m":
                name = _MONTHS[moment.month - 1]
                out.append(
                    {
                        "m": str(moment.month),
                        "mm": f"{moment.month:02d}",
                        "mmm": name[:3],
                        "mmmm": long_months[moment.month - 1],
                        "mmmmm": name[0],
                    }[low]
                )
            elif low[0] == "d":
                day = _DAYS[moment.weekday()]
                out.append(
                    {
                        "d": str(moment.day),
                        "dd": f"{moment.day:02d}",
                        "ddd": day[:3],
                        "dddd": long_days[moment.weekday()],
                    }[low]
                )
            elif low[0] == "h":
                out.append(f"{hour:02d}" if low == "hh" else str(hour))
            else:
                out.append(_second_text(moment, low))
        elif low in ("am/pm", "a/p"):
            mark = "AM" if moment.hour < 12 else "PM"
            out.append(mark if low == "am/pm" else mark[0])
        elif token.startswith('"'):
            out.append(token[1:-1])
        elif token.startswith("\\"):
            out.append(token[1:])
        elif token.startswith("["):
            long_days, long_months = _LONG_DATE_NAMES.get(low, (long_days, long_months))
        else:
            out.append(token)
    return "".join(out)


def _elapsed_text(value: timedelta, number_format: str) -> str:
    if number_format.lower() in ("[h]:mm", r"[h]\:mm") and value >= timedelta(0):
        # Bracketed hours count whole days too. Round once at minute precision.
        minutes = (value + timedelta(seconds=30)) // timedelta(minutes=1)
        hours, remainder = divmod(minutes, 60)
        return f"{hours}:{remainder:02d}"
    return str(value)


def displayed_text(value: Any, number_format: str = "General") -> str:
    """The text a cell shows, whichever way it is read: preview, chat chart or column width."""
    fmt = (number_format or "General")[:_LONGEST_FORMAT]
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int | float):
        try:
            return number_text(value, fmt)
        except (ArithmeticError, ValueError):
            return str(value)
    if isinstance(value, date | time):
        return _date_display(value, fmt)
    if isinstance(value, timedelta):
        return _elapsed_text(value, fmt)
    return value_text(value)
