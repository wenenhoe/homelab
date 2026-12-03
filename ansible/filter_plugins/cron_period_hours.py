"""cron_period_hours: derive a freshness threshold from a cron expression.

backup_agent's own per-app cron (app_catalog's `backup.cron`, defaulting
to backup_defaults.cron) is the one thing that actually determines how
often an app's backup runs. A separately hand-set freshness threshold can
drift from it the moment the cron changes and nobody remembers to update
both — this filter makes that structurally impossible by computing the
threshold directly from the cron string every time, so there is nothing
second to keep in sync.

Returns the LONGEST gap (in whole hours, rounded up) between two
consecutive firings - not the average interval. A plain daily cron has one
constant 24h gap either way, but a "weekdays only" cron has a 72h gap
over the weekend that an average would hide, and a freshness check must
tolerate the worst case, not the typical one. Gaps are measured between
firings only, from a fixed date (not "now"), so the same cron string
always renders the same value - required for Ansible's idempotence check
(see docs/topics/testing/molecule-testing.md), which a "now"-dependent
value would fail every single run.
"""

from __future__ import annotations

import datetime
import functools
import itertools
import math

try:
    from croniter import croniter
except ImportError as exc:  # pragma: no cover - surfaced as a clear Jinja error instead
    raise ImportError(
        "cron_period_hours needs the 'croniter' package on the controller (pyproject.toml's own dependencies) - it is not installed here."
    ) from exc

# A fixed, arbitrary Monday, so every run and every controller measures the same firings.
_REFERENCE = datetime.datetime(2024, 1, 1)

# The calendar repeats every 28 years, weekdays included. A shorter span can miss the
# longest gap of a cron that restricts both the month and the weekday.
_SPAN = datetime.timedelta(days=28 * 365 + 7)


@functools.cache
def cron_period_hours(cron_expr: str) -> int:
    """The worst-case gap, in whole hours (rounded up, minimum 1), between
    two consecutive firings of `cron_expr`.
    """
    # get_next is strictly later than its start, so start before the reference's midnight.
    first = croniter(cron_expr, _REFERENCE - datetime.timedelta(seconds=1)).get_next(datetime.datetime)

    # The minute and hour fields do not depend on the date, so every day the cron
    # fires on has the same times: one day's gaps, then the gaps between days.
    day = [first]
    itr = croniter(cron_expr, first)
    while (following := itr.get_next(datetime.datetime)).date() == first.date():
        day.append(following)
    longest = max((later - earlier for earlier, later in itertools.pairwise(day)), default=datetime.timedelta())

    last_of_day = day[-1]
    while last_of_day - day[-1] < _SPAN:
        end_of_day = datetime.datetime.combine(last_of_day.date(), datetime.time(23, 59, 59))
        following = croniter(cron_expr, end_of_day).get_next(datetime.datetime)
        longest = max(longest, following - last_of_day)
        last_of_day = datetime.datetime.combine(following.date(), day[-1].time())
    return max(1, math.ceil(longest.total_seconds() / 3600))


class FilterModule:
    def filters(self):
        return {"cron_period_hours": cron_period_hours}
