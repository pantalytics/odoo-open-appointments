# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Moments are UTC without a zone in the database. Opening hours are the clock on the wall of the appointment type."""

from bisect import bisect_right
from datetime import datetime, time, timedelta

import pytz


def to_local(moment, tz):
    """The clock on the wall in ``tz`` at a UTC moment, both without a zone."""
    return pytz.utc.localize(moment).astimezone(pytz.timezone(tz)).replace(tzinfo=None)


def to_utc(wall, tz):
    """The UTC moment at which the clock in ``tz`` shows ``wall``.

    A time the clock skips in spring is an hour later, a time it shows twice in autumn is the first of the two.
    """
    zone = pytz.timezone(tz)
    try:
        moment = zone.localize(wall, is_dst=None)
    except pytz.NonExistentTimeError:
        moment = zone.localize(wall, is_dst=False)
    except pytz.AmbiguousTimeError:
        moment = zone.localize(wall, is_dst=True)
    return moment.astimezone(pytz.utc).replace(tzinfo=None)


def exists(wall, tz):
    """Whether the clock in ``tz`` ever shows ``wall``: it skips an hour in spring."""
    return to_local(to_utc(wall, tz), tz) == wall


def day_start(day, tz):
    return to_utc(datetime.combine(day, time.min), tz)


def at_hour(day, hour):
    """The clock on the wall at ``hour`` (a float, up to 24) of ``day``."""
    return datetime.combine(day, time.min) + timedelta(minutes=round(hour * 60))


def aware(moment):
    return pytz.utc.localize(moment)


def naive(moment):
    """In whole seconds, up: for Odoo's working hours a day ends a microsecond before midnight."""
    moment = moment.astimezone(pytz.utc).replace(tzinfo=None)
    if moment.microsecond:
        moment += timedelta(microseconds=1_000_000 - moment.microsecond)
    return moment


def valid_tz(name):
    known = isinstance(name, str) and name in pytz.all_timezones_set
    return name if known else None


def merge(intervals):
    """Sorted intervals that do not touch each other."""
    merged = []
    for start, stop in sorted(i for i in intervals if i[0] < i[1]):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], stop)
        else:
            merged.append([start, stop])
    return [tuple(i) for i in merged]


def invert(intervals, start, stop):
    """What the merged ``intervals`` leave free between ``start`` and ``stop``."""
    free = []
    for first, last in intervals:
        if first > start:
            free.append((start, min(first, stop)))
        start = max(start, last)
    if start < stop:
        free.append((start, stop))
    return [i for i in free if i[0] < i[1]]


def overlaps(merged, start, stop):
    """Whether something in ``merged`` overlaps start to stop. Ending when it starts is not overlapping."""
    index = bisect_right(merged, (start, datetime.max))
    if index and merged[index - 1][1] > start:
        return True
    return index < len(merged) and merged[index][0] < stop


def peak(uses, start, stop):
    """The most that is in use at one moment between start and stop. ``uses``: (start, stop, how many)."""
    edges = []
    for first, last, count in uses:
        if first < stop and last > start:
            edges += [(max(first, start), 1, count), (last, 0, -count)]
    highest = now = 0
    for _moment, _kind, count in sorted(edges):
        now += count
        highest = max(highest, now)
    return highest


def make_ics(*, uid, sequence, start, stop, summary, location, description, cancelled):
    """A calendar file (RFC 5545) with one appointment. The same ``uid`` with a higher ``sequence`` replaces it."""

    def escape(text):
        text = str(text or "").replace("\\", "\\\\").replace("\r", "")
        for char in ",;":
            text = text.replace(char, f"\\{char}")
        return text.replace("\n", "\\n")

    def fold(line):
        """At most 75 bytes on a line, never cut inside a letter."""
        rows, row = [], ""
        for char in line:
            if len((row + char).encode()) > 74:
                rows.append(row)
                row = " "
            row += char
        return [*rows, row]

    def moment(value):
        return value.strftime("%Y%m%dT%H%M%SZ")

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Pantalytics//Open Appointments//EN",
        f"METHOD:{'CANCEL' if cancelled else 'PUBLISH'}",
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"SEQUENCE:{sequence}",
        f"DTSTAMP:{moment(datetime.utcnow())}",
        f"DTSTART:{moment(start)}",
        f"DTEND:{moment(stop)}",
        f"SUMMARY:{escape(summary)}",
        f"LOCATION:{escape(location)}",
        f"DESCRIPTION:{escape(description)}",
        f"STATUS:{'CANCELLED' if cancelled else 'CONFIRMED'}",
        "END:VEVENT",
        "END:VCALENDAR",
        "",
    ]
    return "\r\n".join(row for line in lines for row in fold(line)).encode()
