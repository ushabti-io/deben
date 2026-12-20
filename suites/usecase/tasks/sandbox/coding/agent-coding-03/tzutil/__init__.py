from datetime import datetime, timezone, timedelta


def to_utc(ts: str, default_offset_hours: int = 0) -> datetime:
    """Parse an ISO-8601 timestamp and return an aware UTC datetime.

    Timestamps without an offset are interpreted in `default_offset_hours` (e.g. -8 for PST).
    """
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc) + timedelta(hours=default_offset_hours)
    return dt.astimezone(timezone.utc)


def same_day(a: str, b: str, offset_hours: int = 0) -> bool:
    """True if both timestamps fall on the same calendar day in the given UTC offset."""
    tz = timezone(timedelta(hours=offset_hours))
    return to_utc(a).date() == to_utc(b).date()
