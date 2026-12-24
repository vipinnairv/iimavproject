"""Amounts, percentages and dates as F&A writes them: Rs 4.5 Lacs, Rs 2.09 Cr, 30.11.2026."""
from datetime import date


def grouped(v: float) -> str:
    """Indian grouping of the whole rupee, without sign."""
    whole = f"{abs(round(v)):d}"
    head, tail = whole[:-3], whole[-3:]
    while head:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return tail


def rs(v: float) -> str:
    size, sign = abs(v), "minus " if round(v) < 0 else ""
    for unit, name in ((1e7, "Cr"), (1e5, "Lacs")):
        if round(size / 1e5, 2) >= unit / 1e5:
            return f"{sign}Rs {size / unit:.2f}".rstrip("0").rstrip(".") + f" {name}"
    return f"{sign}Rs {grouped(v)}"


def pct(v: float) -> str:
    return f"{v:.0%}"


def day(d: date) -> str:
    return f"{d:%d.%m.%Y}"


def count(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"
