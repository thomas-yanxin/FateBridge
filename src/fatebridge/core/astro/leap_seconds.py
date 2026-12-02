"""Confirmed IERS leap-second mapping shared across astrological families."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from fatebridge.core.astro.tt_epoch import TTInstant
from fatebridge.core.astro.utc_policy import leap_table


@dataclass(frozen=True)
class ConfirmedLeapSecond:
    """A confirmed UTC second 60, with second 59 as its datetime carrier."""

    utc_anchor: datetime
    offset_before: int
    offset_after: int

    @classmethod
    def from_utc_anchor(cls, utc: datetime) -> ConfirmedLeapSecond:
        if (utc.hour, utc.minute, utc.second) != (23, 59, 59):
            raise ValueError("当地60秒未对应UTC闰秒分钟，不能归并到下一秒")
        effective_date = (utc.date() + timedelta(days=1)).isoformat()
        entries = leap_table()["entries"]
        for previous, following in zip(entries, entries[1:]):
            before = previous["tai_minus_utc_seconds"]
            after = following["tai_minus_utc_seconds"]
            if following["effective_date"] == effective_date and after - before == 1:
                return cls(utc, before, after)
        raise ValueError("冻结IERS记录未确认该UTC闰秒，不推测未来插秒")

    @property
    def effective(self) -> datetime:
        return self.utc_anchor + timedelta(seconds=1)

    @property
    def tt(self) -> TTInstant:
        return TTInstant.from_utc(
            self.effective, tai_minus_utc_seconds=self.offset_before
        )

    @property
    def utc_label(self) -> str:
        utc = self.utc_anchor
        return utc.isoformat()[:17] + f"60.{utc.microsecond:06d}+00:00"
