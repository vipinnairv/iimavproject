"""Rate of spending and the months left in the FY. The workbook, the insights and the packs all use this one."""
import calendar
from dataclasses import dataclass
from datetime import date

import pandas as pd

BACK = 3  # months in the average


@dataclass
class Pace:
    used: list[pd.Timestamp]  # months in the average. A month that is still running is left out
    divisor: float
    ahead: list[tuple[pd.Timestamp, float]]  # (first of month, share of the month still to come)
    elapsed: float  # share of the FY that is over

    @property
    def left(self) -> float:
        return sum(share for _, share in self.ahead)


def pace(as_on: date, months: list[pd.Timestamp]) -> Pace:
    size = calendar.monthrange(as_on.year, as_on.month)[1]
    done = as_on.day == size
    full = months if done else months[:-1]
    this = pd.Timestamp(as_on).replace(day=1)
    end = pd.Timestamp(as_on.year + (as_on.month >= 4), 3, 31)
    start = pd.Timestamp(end.year - 1, 4, 1)
    ahead = [(m, 1.0) for m in pd.date_range(this, end, freq="MS")[1:]]
    if not done:
        ahead.insert(0, (this, (size - as_on.day) / size))
    return Pace(full[-BACK:] or [this], len(full[-BACK:]) or as_on.day / size, ahead,
                ((pd.Timestamp(as_on) - start).days + 1) / ((end - start).days + 1))
