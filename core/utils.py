# -*- coding: utf-8 -*-
import datetime
import random

from django.utils import timezone
from django.utils.translation import ngettext

random.seed()

COLORS = [
    "#ff0000",
    "#00ff00",
    "#0000ff",
    "#ff00ff",
    "#ffff00",
    "#00ffff",
    "#ff7f7f",
    "#7fff7f",
    "#7f7fff",
    "#ff7fff",
    "#ffff7f",
    "#7fffff",
    "#7f0000",
    "#007f00",
    "#00007f",
    "#7f007f",
    "#7f7f00",
    "#007f7f",
]


def duration_string(duration, precision="s"):
    """Format hours, minutes and seconds as a human-friendly string (e.g. "2
    hours, 25 minutes, 31 seconds") with precision to h = hours, m = minutes or
    s = seconds.
    """
    h, m, s = duration_parts(duration)

    duration = ""
    if h > 0:
        duration = ngettext("%(hours)s hour", "%(hours)s hours", h) % {"hours": h}
    if m >= 0 and precision != "h":
        if duration != "":
            duration += ", "
        duration += ngettext("%(minutes)s minute", "%(minutes)s minutes", m) % {
            "minutes": m
        }
    if s > 0 and precision != "h" and precision != "m":
        if duration != "":
            duration += ", "
        duration += ngettext("%(seconds)s second", "%(seconds)s seconds", s) % {
            "seconds": s
        }

    return duration


def duration_parts(duration):
    """Get hours, minutes and seconds from a timedelta."""
    if not isinstance(duration, timezone.timedelta):
        raise TypeError("Duration provided must be a timedetla")
    h, remainder = divmod(duration.seconds, 3600)
    h += duration.days * 24
    m, s = divmod(remainder, 60)
    return h, m, s


def random_color():
    return COLORS[random.randrange(0, len(COLORS))]


def timezone_aware_duration(
    start: timezone.datetime, end: timezone.datetime
) -> datetime.timedelta:
    """
    Calculate a duration between timezone aware dates in UTC. This accounts for DST changes between dates.
    """
    utc = datetime.timezone.utc
    return end.astimezone(utc) - start.astimezone(utc)


def calculate_duration_within_day(
    start: timezone.datetime,
    end: timezone.datetime,
    day_date: datetime.date,
) -> datetime.timedelta:
    """
    Calculate the duration of an event that falls within a specific day.
    This handles cross-midnight events by only counting the portion that
    falls within the specified day.
    """
    utc = datetime.timezone.utc
    start_utc = start.astimezone(utc)
    end_utc = end.astimezone(utc)

    day_start = timezone.make_aware(
        datetime.datetime.combine(day_date, datetime.time.min)
    ).astimezone(utc)
    day_end = timezone.make_aware(
        datetime.datetime.combine(day_date + datetime.timedelta(days=1), datetime.time.min)
    ).astimezone(utc)

    effective_start = max(start_utc, day_start)
    effective_end = min(end_utc, day_end)

    if effective_start >= effective_end:
        return datetime.timedelta(0)

    return effective_end - effective_start


def get_daily_summary(child, date):
    """
    Generate a daily summary for a child on a specific date.
    
    Returns a dictionary containing:
    - sleep: total duration, count, naps_count
    - feeding: count, total_amount, by_type
    - diaper_change: count, by_type (wet, solid, both)
    - tummy_time: total_duration, count
    - notes: list of notes
    """
    from django.db.models import Sum, Count
    from core import models

    day_start = timezone.make_aware(
        datetime.datetime.combine(date, datetime.time.min)
    )
    day_end = timezone.make_aware(
        datetime.datetime.combine(date + datetime.timedelta(days=1), datetime.time.min)
    )

    summary = {
        "child": child,
        "date": date,
        "sleep": {"total_duration": datetime.timedelta(0), "count": 0, "naps_count": 0},
        "feeding": {"count": 0, "total_amount": 0, "by_type": {}},
        "diaper_change": {"count": 0, "by_type": {"wet": 0, "solid": 0, "both": 0}},
        "tummy_time": {"total_duration": datetime.timedelta(0), "count": 0},
        "notes": [],
    }

    sleep_entries = models.Sleep.objects.filter(
        child=child,
        start__lt=day_end,
        end__gte=day_start,
    ).order_by("start")

    for sleep in sleep_entries:
        duration = calculate_duration_within_day(sleep.start, sleep.end, date)
        if duration > datetime.timedelta(0):
            summary["sleep"]["total_duration"] += duration
            summary["sleep"]["count"] += 1
            if sleep.nap:
                summary["sleep"]["naps_count"] += 1

    feeding_entries = models.Feeding.objects.filter(
        child=child,
        start__gte=day_start,
        start__lt=day_end,
    ).order_by("start")

    feeding_by_type = {}
    total_amount = 0
    for feeding in feeding_entries:
        summary["feeding"]["count"] += 1
        if feeding.amount:
            total_amount += feeding.amount
        if feeding.type not in feeding_by_type:
            feeding_by_type[feeding.type] = {"count": 0, "total_amount": 0}
        feeding_by_type[feeding.type]["count"] += 1
        if feeding.amount:
            feeding_by_type[feeding.type]["total_amount"] += feeding.amount

    summary["feeding"]["total_amount"] = total_amount
    summary["feeding"]["by_type"] = feeding_by_type

    diaper_entries = models.DiaperChange.objects.filter(
        child=child,
        time__gte=day_start,
        time__lt=day_end,
    ).order_by("time")

    for diaper in diaper_entries:
        summary["diaper_change"]["count"] += 1
        if diaper.wet and diaper.solid:
            summary["diaper_change"]["by_type"]["both"] += 1
        elif diaper.wet:
            summary["diaper_change"]["by_type"]["wet"] += 1
        elif diaper.solid:
            summary["diaper_change"]["by_type"]["solid"] += 1

    tummy_entries = models.TummyTime.objects.filter(
        child=child,
        start__lt=day_end,
        end__gte=day_start,
    ).order_by("start")

    for tummy in tummy_entries:
        duration = calculate_duration_within_day(tummy.start, tummy.end, date)
        if duration > datetime.timedelta(0):
            summary["tummy_time"]["total_duration"] += duration
            summary["tummy_time"]["count"] += 1

    note_entries = models.Note.objects.filter(
        child=child,
        time__gte=day_start,
        time__lt=day_end,
    ).order_by("time")

    summary["notes"] = list(note_entries)

    return summary
