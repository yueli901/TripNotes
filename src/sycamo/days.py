"""One rule for where a travel day starts. The small hours belong to the evening before."""
from datetime import date, datetime, time, timedelta

HOUR = 3
START = timedelta(hours=HOUR)


def day(moment):
    return (moment - START).date()


def opening(d):
    return datetime.combine(d, time(HOUR))


def inside(moment, window):
    """A trip window covers its dates and the small hours after the last one."""
    first, last = (date.fromisoformat(d) for d in window)
    return first <= moment.date() and day(moment) <= last
