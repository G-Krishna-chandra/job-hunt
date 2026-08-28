#!/usr/bin/env python3
"""Active time on the job process, measured by gaps rather than by attention.

NOT PAGE VISIBILITY. Half this work happens in another tab: the application form
itself, LinkedIn while sending the outreach, the company's engineering blog before
writing to somebody. A tracker that pauses when the page is hidden throws away
exactly the minutes that were the work. So nothing here asks whether the page is
visible.

THE RULE IS A GAP. Any interaction stamps the clock. Two stamps closer together
than the idle window are one stretch of work and the time between them counts.
Two stamps further apart are two stretches and the time between them is gone: it
was lunch, or the night, or another day's work entirely.

ONE TIMELINE, NOT ONE PER TAB. The intervals live on the server and describe wall
clock, so a second tab stamping the same seconds extends the same interval rather
than adding its own. Summing per-tab timers would count an hour twice for anybody
who keeps the queue open beside the focus view, which is how it is meant to be
used.

A BROWSER THAT CLOSES ABRUPTLY needs no handling. The interval already ends at the
last interaction, because that is the only moment anything was known to be
happening. There is no close event to miss.

IT STARTS WHEN IT STARTS. `started_at` is written on the first beat and nothing is
backfilled: the applications sent before that were sent in hours nobody measured,
and a made-up estimate for them would make every derived rate a fiction. The
derived numbers divide by what happened after that stamp only.

    scripts/activity.py            what has been recorded
    scripts/activity.py --beat     stamp the clock, for a hand test
"""
import argparse
import contextlib
import datetime
import fcntl
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import profile_paths                                          # noqa: E402

# Fifteen minutes. Long enough to read a posting, write a paragraph, or fill a
# form field by field without the clock deciding you left.
IDLE_SECONDS = 900


def path():
    return profile_paths.profile_path("activity.json", required=False)


@contextlib.contextmanager
def _locked():
    """Exclusive across the read, the mutate and the write.

    The lock is held on a SIDECAR, never on activity.json itself, because the
    write replaces that file and a lock on a replaced inode excludes nothing.
    Two tabs beating in the same second is the ordinary case here, not the rare
    one.
    """
    p = path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    lock = p + ".lock"
    with open(lock, "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _read():
    p = path()
    if not os.path.exists(p):
        return {"idle_seconds": IDLE_SECONDS, "started_at": None, "intervals": []}
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {"idle_seconds": IDLE_SECONDS, "started_at": None, "intervals": []}
    d.setdefault("intervals", [])
    d.setdefault("idle_seconds", IDLE_SECONDS)
    d.setdefault("started_at", None)
    return d


def _write(d):
    p = path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, p)


def _parse(stamp):
    try:
        return datetime.datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return None


def beat(now=None, idle=None):
    """Stamp the clock. -> (data, extended) where extended says which it was."""
    now = now or datetime.datetime.now()
    if isinstance(now, str):
        now = _parse(now) or datetime.datetime.now()
    with _locked():
        d = _read()
        idle = idle if idle is not None else d.get("idle_seconds", IDLE_SECONDS)
        stamp = now.isoformat(timespec="seconds")
        if d["started_at"] is None:
            d["started_at"] = stamp
        extended = False
        if d["intervals"]:
            last = d["intervals"][-1]
            end = _parse(last.get("end"))
            # A clock that went backwards, from a restart or a timezone change,
            # is not a gap. Treat it as the same moment rather than opening an
            # interval that ends before it starts.
            if end is not None and 0 <= (now - end).total_seconds() <= idle:
                last["end"] = stamp
                last["beats"] = int(last.get("beats", 1)) + 1
                extended = True
        if not extended:
            d["intervals"].append({"start": stamp, "end": stamp, "beats": 1})
        _write(d)
        return d, extended


def seconds(d=None, since=None):
    """Active seconds, optionally only counting intervals that end at or after
    `since` (a date or datetime). An interval is the time between its first and
    last interaction, so a single stamp is worth nothing."""
    d = d or _read()
    if isinstance(since, datetime.date) and not isinstance(since, datetime.datetime):
        since = datetime.datetime.combine(since, datetime.time.min)
    total = 0
    for iv in d.get("intervals", []):
        a, b = _parse(iv.get("start")), _parse(iv.get("end"))
        if a is None or b is None or b < a:
            continue
        if since is not None:
            if b < since:
                continue
            a = max(a, since)
        total += int((b - a).total_seconds())
    return total


def summary(d=None):
    d = d or _read()
    today = datetime.date.today()
    monday = today - datetime.timedelta(days=today.weekday())
    return {
        "started_at": d.get("started_at"),
        "idle_seconds": d.get("idle_seconds", IDLE_SECONDS),
        "intervals": len(d.get("intervals", [])),
        "seconds_total": seconds(d),
        "seconds_week": seconds(d, since=monday),
        "seconds_today": seconds(d, since=today),
    }


def human(sec):
    sec = int(sec or 0)
    h, m = divmod(sec // 60, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--beat", action="store_true")
    args = ap.parse_args()
    if args.beat:
        d, ext = beat()
        print("extended the current interval" if ext else "started a new interval")
    s = summary()
    if not s["started_at"]:
        print("nothing recorded yet. The clock starts at the first interaction.")
        return 0
    print(f"  since        {s['started_at']}")
    print(f"  idle rule    {s['idle_seconds'] // 60} minutes")
    print(f"  intervals    {s['intervals']}")
    print(f"  today        {human(s['seconds_today'])}")
    print(f"  this week    {human(s['seconds_week'])}")
    print(f"  total        {human(s['seconds_total'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
