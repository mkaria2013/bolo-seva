"""Today's date in India.

Docker and Vercel run on UTC, so dt.date.today() is yesterday in India between
00:00 and 05:30 IST: a date of birth "today" or a slip dated today would be
judged against the wrong day, and the PDF would carry yesterday's date. India
has one time zone and no daylight saving, so a fixed +05:30 offset is exact
and needs no time zone database (Windows has none).
"""

from __future__ import annotations

import datetime as dt

IST = dt.timezone(dt.timedelta(hours=5, minutes=30), "IST")


def today() -> dt.date:
    return dt.datetime.now(IST).date()
