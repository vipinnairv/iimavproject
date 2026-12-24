"""Works out the formulas of our own files on a computer without LibreOffice.

It knows only the few functions our writers use and stops at anything else. So a file never shows zeros in Protected View,
in an email preview or on a phone, where Excel does not calculate. LibreOffice is still the test when it is there.
"""
import operator
import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np
import openpyxl
from openpyxl.formula import Tokenizer
from openpyxl.utils import get_column_letter, range_boundaries
from openpyxl.utils.datetime import to_excel

NONE = float("nan")  # the result of a division by zero
COMPARE = {"=": operator.eq, "<>": operator.ne, "<": operator.lt, ">": operator.gt, "<=": operator.le, ">=": operator.ge}
SUMS = {"+": operator.add, "-": operator.sub}
TIMES = {"*": operator.mul, "/": lambda a, b: a / b if b else NONE}  # IF drops it when the divisor is 0


class Unknown(ValueError):
    pass


def _number(v) -> float:
    if v is None or v == "":
        return 0
    if isinstance(v, str):
        raise Unknown(f"{v[:30]} is not a number")
    return v


def _text(v) -> str:
    return "" if v is None else str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)


class Book:
    def __init__(self, path: Path):
        wb = openpyxl.load_workbook(path)
        self.cells = {(ws.title, c.row, c.column): to_excel(c.value) if isinstance(c.value, (date, datetime)) else c.value
                      for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None}
        self.done, self.busy, self.columns, self.masks = {}, set(), {}, {}

    def value(self, sheet: str, row: int, col: int):
        at = (sheet, row, col)
        v = self.cells.get(at)
        if not (isinstance(v, str) and v.startswith("=")):
            return v
        if at not in self.done:
            if at in self.busy:
                raise Unknown(f"{at} goes round in a circle")
            self.busy.add(at)
            self.done[at] = Formula(self, sheet, v).work()
        return self.done[at]

    def area(self, ref: tuple) -> list:
        if ref not in self.columns:
            sheet, c1, r1, c2, r2 = ref
            self.columns[ref] = [self.value(sheet, r, c) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)]
        return self.columns[ref]

    def mask(self, ref: tuple, rule) -> np.ndarray:
        """Cells that meet a SUMIFS or COUNTIFS rule."""
        if (ref, rule) not in self.masks:
            sign, want = re.match(r"(<>|<=|>=|=|<|>)?(.*)", rule, re.S).groups() if isinstance(rule, str) else ("=", rule)
            try:
                want = float(want)
            except ValueError:
                pass
            if isinstance(want, float) or not isinstance(want, str):
                test = COMPARE[sign or "="]
                hit = [isinstance(v, (int, float)) and test(v, want) if sign != "<>" else v != want for v in self.area(ref)]
            elif sign in (None, "=", "<>"):
                like = re.compile("".join(".*" if x == "*" else "." if x == "?" else re.escape(x) for x in want), re.I | re.S)
                hit = [bool(like.fullmatch(_text(v))) != (sign == "<>") for v in self.area(ref)]
            else:
                raise Unknown(f"Rule {rule}")
            self.masks[ref, rule] = np.array(hit, dtype=bool)
        return self.masks[ref, rule]


class Formula:
    def __init__(self, book: Book, sheet: str, text: str):
        self.book, self.sheet, self.text, self.at = book, sheet, text, 0
        self.tokens = [t for t in Tokenizer(text).items if t.type != "WHITE-SPACE"]

    def work(self):
        v = self.compare()
        if self.at != len(self.tokens):
            raise Unknown(self.text)
        return self.one(v)

    def look(self, kind: str, among=None) -> str | None:
        t = self.tokens[self.at] if self.at < len(self.tokens) else None
        return t.value if t and t.type == kind and (among is None or t.value in among) else None

    def one(self, v):
        if isinstance(v, tuple):
            if v[1:3] != v[3:5]:
                raise Unknown(self.text)
            return self.book.value(v[0], v[2], v[1])
        return v

    def chain(self, signs: dict, below):
        v = below()
        while s := self.look("OPERATOR-INFIX", signs):
            self.at += 1
            v = signs[s](_number(self.one(v)), _number(self.one(below())))
        return v

    def compare(self):
        v = self.join()
        if s := self.look("OPERATOR-INFIX", COMPARE):
            self.at += 1
            a, b = self.one(v), self.one(self.join())
            if isinstance(a, str) or isinstance(b, str):
                a, b = _text(a).lower(), _text(b).lower()
            return COMPARE[s](a or 0, b or 0) if not isinstance(a, str) else COMPARE[s](a, b)
        return v

    def join(self):
        v = self.sums()
        while self.look("OPERATOR-INFIX", "&"):
            self.at += 1
            v = _text(self.one(v)) + _text(self.one(self.sums()))
        return v

    def sums(self):
        return self.chain(SUMS, lambda: self.chain(TIMES, self.unit))

    def unit(self):
        t = self.tokens[self.at] if self.at < len(self.tokens) else None
        if t is None:
            raise Unknown(self.text)
        self.at += 1
        if t.type == "OPERATOR-PREFIX":
            v = _number(self.one(self.unit()))
            return -v if t.value == "-" else v
        if t.type == "OPERAND":
            return self.operand(t)
        if t.type == "PAREN" and t.subtype == "OPEN":
            v = self.compare()
            self.at += 1
            return v
        if t.type == "FUNC" and t.subtype == "OPEN":
            args = []
            while not (self.look("FUNC") == ")"):
                args.append(self.compare())
                if self.look("SEP"):
                    self.at += 1
            self.at += 1
            return self.call(t.value[:-1].upper(), args)
        raise Unknown(self.text)

    def operand(self, t):
        if t.subtype == "NUMBER":
            return float(t.value)
        if t.subtype == "TEXT":
            return t.value[1:-1].replace('""', '"')
        if t.subtype == "RANGE":
            sheet, _, ref = t.value.rpartition("!")
            if re.fullmatch(r"\$?[A-Z]{1,3}\$?\d+(:\$?[A-Z]{1,3}\$?\d+)?", ref):
                return (sheet.strip("'").replace("''", "'") or self.sheet, *range_boundaries(ref.replace("$", "")))
        raise Unknown(self.text)

    def numbers(self, args: list) -> list[float]:
        out = []
        for a in args:
            out += [v for v in self.book.area(a) if isinstance(v, (int, float)) and not isinstance(v, bool)] if isinstance(a, tuple) else [_number(a)]
        return out

    def call(self, name: str, args: list):
        if name == "SUM":
            return sum(self.numbers(args))
        if name == "SUBTOTAL" and self.one(args[0]) in (9, 109):
            return sum(self.numbers(args[1:]))
        if name == "AVERAGE" and (v := self.numbers(args)):
            return sum(v) / len(v)
        if name == "ABS":
            return abs(_number(self.one(args[0])))
        if name == "ROUND":
            return float(Decimal(repr(float(_number(self.one(args[0]))))).quantize(Decimal(1).scaleb(-int(self.one(args[1]))), ROUND_HALF_UP))
        if name in ("SUMIFS", "COUNTIFS"):
            rules = args[1:] if name == "SUMIFS" else args
            hit = np.logical_and.reduce([self.book.mask(a, self.one(b)) for a, b in zip(rules[::2], rules[1::2])])
            return int(hit.sum()) if name == "COUNTIFS" else sum(v for v, h in zip(self.book.area(args[0]), hit) if h and isinstance(v, (int, float)))
        if name == "IF" and len(args) == 3:
            return self.one(args[1] if self.one(args[0]) else args[2])
        raise Unknown(self.text)


def own_values(path: Path) -> dict[tuple[str, str], object] | None:
    """Value of every formula, or None when one of them is beyond this module."""
    try:
        book = Book(path)
        values = {(s, f"{get_column_letter(c)}{r}"): book.value(s, r, c) for (s, r, c), v in book.cells.items() if isinstance(v, str) and v.startswith("=")}
        return None if any(v != v for v in values.values()) else values
    except (Unknown, ValueError, TypeError, RecursionError):
        return None
