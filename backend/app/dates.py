"""Read time out of a query: "screenshots from last week", "photos in august", "notes from 2025".
Returns the time range and the query with the time phrase removed."""

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
          "october", "november", "december"]
_MON = {m: i + 1 for i, m in enumerate(MONTHS)} | {m[:3]: i + 1 for i, m in enumerate(MONTHS)} | {"sept": 9}
_MON_RE = "|".join(sorted(_MON, key=len, reverse=True))
_LEAD = r"(?:\b(?:from|in|during|on|since|taken|made|of)\s+)?"


@dataclass
class TimeRange:
    start: float
    end: float
    label: str


def _ts(d: date) -> float:
    return datetime(d.year, d.month, d.day).timestamp()


def _month_range(y: int, m: int) -> tuple[date, date]:
    return date(y, m, 1), date(y + (m == 12), m % 12 + 1, 1)


def parse(q: str, today: date | None = None) -> tuple[str, TimeRange | None]:
    today = today or date.today()
    low = q.lower()
    week_start = today - timedelta(days=today.weekday())
    rules: list[tuple[str, object]] = [
        (r"today", lambda m: (today, today + timedelta(1), "today")),
        (r"yesterday", lambda m: (today - timedelta(1), today, "yesterday")),
        (r"this week", lambda m: (week_start, today + timedelta(1), "this week")),
        (r"last week", lambda m: (week_start - timedelta(7), week_start, "last week")),
        (r"(?:past|last) (\d{1,3}) days", lambda m: (today - timedelta(int(m[1])), today + timedelta(1), f"past {m[1]} days")),
        (r"this month", lambda m: (today.replace(day=1), today + timedelta(1), "this month")),
        (r"last month", lambda m: (*_month_range(*((today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12))), "last month")),
        (r"this year", lambda m: (date(today.year, 1, 1), today + timedelta(1), "this year")),
        (r"last year", lambda m: (date(today.year - 1, 1, 1), date(today.year, 1, 1), "last year")),
        (rf"({_MON_RE})\s+(20\d\d)", lambda m: (*_month_range(int(m[2]), _MON[m[1]]), f"{MONTHS[_MON[m[1]] - 1].title()} {m[2]}")),
        # a bare month means the most recent one that has started
        (rf"({_MON_RE})", lambda m: (*_month_range(today.year - (_MON[m[1]] > today.month), _MON[m[1]]),
                                     f"{MONTHS[_MON[m[1]] - 1].title()} {today.year - (_MON[m[1]] > today.month)}")),
        (r"(20\d\d)", lambda m: (date(int(m[1]), 1, 1), date(int(m[1]) + 1, 1, 1), m[1])),
    ]
    for pat, make in rules:
        # "may" and "march" are also ordinary words, so a bare month needs a lead-in like "in" or "from"
        lead = r"\b(?:from|in|during|on|since|taken|made|of)\s+" if pat == f"({_MON_RE})" else _LEAD
        m = re.search(rf"{lead}\b{pat}\b", low)
        if m:
            start, end, label = make(re.search(rf"\b{pat}\b", m.group(0)))
            rest = (q[: m.start()] + q[m.end():]).strip()
            rest = re.sub(r"\s{2,}", " ", rest)
            return rest, TimeRange(_ts(start), _ts(end), label)
    return q, None


if __name__ == "__main__":  # self-check: python -m app.dates
    t = date(2026, 12, 17)  # a Thursday
    assert parse("screenshots from last week", t)[0] == "screenshots"
    assert parse("screenshots from last week", t)[1].label == "last week"
    assert parse("photos in august", t)[1].label == "August 2026"
    assert parse("photos in march", t)[1].label == "March 2026"
    assert parse("notes from 2025", t)[1].label == "2025"
    assert parse("may 2025 trip", t)[1].label == "May 2025"
    assert parse("may i see my resume", t)[1] is None  # "may" alone is a word, not a month
    assert parse("minecraft yesterday", t) [0] == "minecraft"
    print("ok")
