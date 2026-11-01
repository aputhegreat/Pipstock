"""Time helpers. Everything is stored in UTC and shown in Dhaka time (UTC+6,
no daylight saving). Market sessions follow London and New York daylight
saving automatically through zoneinfo."""

from datetime import datetime, timedelta, timezone, time as dtime
from zoneinfo import ZoneInfo

DHAKA = ZoneInfo("Asia/Dhaka")
LONDON = ZoneInfo("Europe/London")
NEW_YORK = ZoneInfo("America/New_York")
TOKYO = ZoneInfo("Asia/Tokyo")


def utcnow():
    return datetime.now(timezone.utc)


def to_dhaka(dt):
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(DHAKA)


def fmt_dhaka(dt, with_date=True):
    d = to_dhaka(dt)
    t = d.strftime("%I:%M %p").lstrip("0")
    return f"{d.strftime('%a %d %b')}, {t}" if with_date else t


def _session(day, tz, start, end):
    s = datetime.combine(day, start, tz)
    e = datetime.combine(day, end, tz)
    if e <= s:
        e += timedelta(days=1)
    return s.astimezone(DHAKA), e.astimezone(DHAKA)


def sessions(on=None):
    """Return today's main FX sessions in Dhaka time, DST-aware."""
    on = to_dhaka(on or utcnow()).date()
    tokyo = _session(on, TOKYO, dtime(9), dtime(18))
    london = _session(on, LONDON, dtime(8), dtime(16, 30))
    ny = _session(on, NEW_YORK, dtime(8), dtime(17))
    overlap = (max(london[0], ny[0]), min(london[1], ny[1]))
    return {"tokyo": tokyo, "london": london, "new_york": ny, "overlap": overlap}


def fx_weekly_close(on=None):
    """FX and gold close Friday 17:00 New York time."""
    d = to_dhaka(on or utcnow()).astimezone(NEW_YORK)
    days = (4 - d.weekday()) % 7
    close = datetime.combine((d + timedelta(days=days)).date(), dtime(17), NEW_YORK)
    return close.astimezone(DHAKA)


def fx_open(on=None):
    """Forex and gold trade from Sunday 17:00 to Friday 17:00 New York time."""
    d = (on or utcnow()).astimezone(NEW_YORK)
    wd, h = d.weekday(), d.hour
    if wd == 5 or (wd == 4 and h >= 17) or (wd == 6 and h < 17):
        return False
    return True


def us_stocks_closed_day(on=None):
    """Saturday or Sunday in New York: no regular US stock session that day."""
    return (on or utcnow()).astimezone(NEW_YORK).weekday() >= 5


def dse_is_trading_day(d):
    return to_dhaka(d).weekday() in (6, 0, 1, 2, 3)  # Sun..Thu


def next_dse_open(on=None):
    d = to_dhaka(on or utcnow())
    cand = d
    for _ in range(8):
        open_t = datetime.combine(cand.date(), dtime(10), DHAKA)
        if dse_is_trading_day(open_t) and open_t > d:
            return open_t
        cand = cand + timedelta(days=1)
    return None


def dst_notes(on=None, horizon_days=10):
    """Warn about clock changes in London or New York within the horizon."""
    notes = []
    start = to_dhaka(on or utcnow())
    for name, tz in (("UK", LONDON), ("US", NEW_YORK)):
        prev = start.astimezone(tz).utcoffset()
        for i in range(1, horizon_days + 1):
            d = (start + timedelta(days=i)).astimezone(tz)
            if d.utcoffset() != prev:
                notes.append({"region": name, "date": d.date().isoformat(), "shift_hours": (d.utcoffset() - prev).total_seconds() / 3600})
                break
    return notes
