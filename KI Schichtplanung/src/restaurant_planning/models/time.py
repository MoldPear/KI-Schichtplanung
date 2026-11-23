"""Lokale Betriebszeiten; DST-Mehrdeutigkeiten werden nicht geraten."""
import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo


def clock(value, *, allow_24=False):
    if isinstance(value, time):
        if value.second or value.microsecond:
            raise ValueError("Sekunden werden nicht unterstützt")
        return value.hour * 60 + value.minute
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", str(value).strip())
    if not match:
        raise ValueError(f"Ungültige Uhrzeit: {value!r}")
    h, m = map(int, match.groups())
    if allow_24 and h == 24 and m == 0:
        return 1440
    if h > 23 or m > 59:
        raise ValueError(f"Ungültige Uhrzeit: {value!r}")
    return h * 60 + m


def interval(day, start, end, next_day=None):
    day = date.fromisoformat(str(day)[:10])
    a, b = clock(start), clock(end, allow_24=True)
    rollover = b < a if next_day is None else next_day
    if b == a and not rollover:
        raise ValueError("Gleiche Zeiten: Dauer 0 oder 24h unklar")
    begin = datetime.combine(day, time()) + timedelta(minutes=a)
    finish = datetime.combine(day, time()) + timedelta(minutes=b, days=int(rollover))
    if finish <= begin or finish - begin > timedelta(days=1):
        raise ValueError("Widersprüchlicher Tageswechsel")
    return begin, finish


def utc_candidates(local):
    zone = ZoneInfo("Europe/Berlin")
    return {local.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
            for fold in (0, 1)
            if local.replace(tzinfo=zone, fold=fold).astimezone(timezone.utc)
            .astimezone(zone).replace(tzinfo=None) == local}


def timezone_status(begin, end):
    counts = [len(utc_candidates(t)) for t in (begin, end)]
    return "nonexistent" if 0 in counts else "ambiguous" if 2 in counts else "valid"
