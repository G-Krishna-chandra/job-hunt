#!/usr/bin/env python3
"""What the process has produced, and what it cost, both read from the record.

NO NEW STORAGE. Every count here is derived from job-content/*/application.json,
which stays the only store. A metrics file would be a second copy of the truth,
and this repo has already thrown one of those away for going stale the moment a
record changed.

EFFORT IS NOT PROGRESS. Counting applications sent measures typing. The outcome
fields are what turn it into progress: an application is rejected, ghosted, in
screening, at interview, or an offer, and a contact either replied or did not.
Reply rate is the number that says whether the outreach is worth doing at all,
and it cannot be computed without them.

THE DERIVED RATES DIVIDE BY THE MEASURED WINDOW. Active time starts the first
time the page is touched and nothing before that is estimated, so dividing
lifetime applications by the hours since tracking began would flatter every rate.
Only what happened after `started_at` goes into the denominator, and the window
is reported beside the number.

    scripts/metrics.py            the whole picture
    scripts/metrics.py --json
"""
import argparse
import datetime
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import activity                                               # noqa: E402

# An application is one of these, or it is still out there unanswered. Ghosted is
# a judgment the user makes, not a timeout this file applies: silence is not a
# rejection and guessing a date for it would invent an outcome.
OUTCOMES = ("screening", "interview", "offer", "rejected", "ghosted")
# The order they run in. Only these two are progress; the rest are stops.
ADVANCING = ("screening", "interview", "offer")


def _date(stamp):
    if not stamp:
        return None
    try:
        return datetime.date.fromisoformat(str(stamp)[:10])
    except ValueError:
        return None


def _live(rec):
    return not (rec.get("dismissed") or rec.get("status") in ("closed", "dismissed"))


def collect(records=None, today=None):
    """-> the counts, the funnel, the outcomes and the cost. records is a list of
    (folder, record) so the caller decides where they come from."""
    if records is None:
        import application
        records = [(j.name, j.read_record()) for j in application.all_jobs()]
        records = [(n, r) for n, r in records if r]
    today = today or datetime.date.today()
    monday = today - datetime.timedelta(days=today.weekday())
    act = activity._read()
    started = activity._parse(act.get("started_at"))
    started_date = started.date() if started else None

    def bucket(d):
        """-> (counted_total, counted_this_week, counted_since_tracking)."""
        if d is None:
            return True, False, False
        return True, d >= monday, bool(started_date and d >= started_date)

    tot = {k: 0 for k in ("gated", "applied", "reached", "followed",
                          "contacts", "replies", "email", "linkedin")}
    week = dict.fromkeys(tot, 0)
    since = dict.fromkeys(tot, 0)
    outcomes = dict.fromkeys(OUTCOMES, 0)
    live = 0

    def add(key, d):
        t, w, s = bucket(d)
        tot[key] += 1
        week[key] += bool(w)
        since[key] += bool(s)

    for _folder, rec in records:
        if not _live(rec):
            continue
        live += 1
        out = rec.get("outreach") or {}
        people = out.get("assigned_contacts") or []
        if (rec.get("gate") or {}).get("result") == "passed":
            add("gated", _date((rec.get("gate") or {}).get("at")))
        if rec.get("applied_at"):
            add("applied", _date(rec["applied_at"]))
        if rec.get("sent_at"):
            add("reached", _date(rec["sent_at"]))
        if rec.get("followed_up_at"):
            add("followed", _date(rec["followed_up_at"]))
        for p in people:
            if not isinstance(p, dict):
                continue
            add("contacts", None)
            if p.get("sent_at"):
                add("email" if p.get("channel") == "email" else "linkedin",
                    _date(p["sent_at"]))
            if p.get("replied_at"):
                add("replies", _date(p["replied_at"]))
        o = rec.get("outcome") or {}
        if o.get("status") in outcomes:
            outcomes[o["status"]] += 1

    sent_msgs = {k: tot[k] for k in ("email", "linkedin")}
    messages = tot["email"] + tot["linkedin"]
    messages_since = since["email"] + since["linkedin"]

    secs = activity.seconds(act)
    per_app = (secs / since["applied"]) if since["applied"] else None
    per_msg = (secs / messages_since) if messages_since else None

    return {
        "live_folders": live,
        "totals": dict(tot, messages=messages),
        "week": dict(week, messages=week["email"] + week["linkedin"]),
        "since_tracking": dict(since, messages=messages_since),
        "week_starts": monday.isoformat(),
        # Each stage is a subset of the one before it, so a drop between two is
        # where the process stalls.
        "funnel": [("gated", tot["gated"]), ("applied", tot["applied"]),
                   ("reached out", tot["reached"]), ("followed up", tot["followed"])],
        "outcomes": outcomes,
        "outcomes_recorded": sum(outcomes.values()),
        "advancing": sum(outcomes[k] for k in ADVANCING),
        "reply_rate": (tot["replies"] / messages) if messages else None,
        "sent_by_channel": sent_msgs,
        "activity": activity.summary(act),
        "per_application_seconds": per_app,
        "per_message_seconds": per_msg,
    }


def render(m):
    h = activity.human
    a = m["activity"]
    L = []
    L.append(f"  {'':<22}{'total':>8}{'this week':>12}")
    for label, key in (("folders gated", "gated"), ("applied", "applied"),
                       ("reached out", "reached"), ("followed up", "followed"),
                       ("contacts staffed", "contacts"),
                       ("messages sent", "messages"), ("replies", "replies")):
        L.append(f"  {label:<22}{m['totals'][key]:>8}{m['week'][key]:>12}")
    L.append("")
    L.append(f"  by channel             email {m['sent_by_channel']['email']}, "
             f"linkedin {m['sent_by_channel']['linkedin']}")
    L.append("")
    L.append("  funnel")
    prev = None
    for stage, n in m["funnel"]:
        drop = "" if prev is None else f"   {n - prev:+d}"
        L.append(f"    {stage:<14}{n:>6}{drop}")
        prev = n
    L.append("")
    L.append("  outcomes recorded      " + (", ".join(
        f"{k} {v}" for k, v in m["outcomes"].items() if v)
        or "none yet, so progress is unmeasured"))
    rr = m["reply_rate"]
    L.append(f"  reply rate             "
             + (f"{rr * 100:.1f}% of {m['totals']['messages']} message(s)"
                if rr is not None else "no messages sent yet"))
    L.append("")
    if not a["started_at"]:
        L.append("  active time            not started; the clock begins on the "
                 "first interaction")
        return "\n".join(L)
    L.append(f"  active time            today {h(a['seconds_today'])}, "
             f"week {h(a['seconds_week'])}, total {h(a['seconds_total'])}")
    L.append(f"    measured since       {a['started_at']} "
             f"({a['intervals']} interval(s), {a['idle_seconds'] // 60}m idle rule)")
    s = m["since_tracking"]
    if m["per_application_seconds"]:
        L.append(f"    per application      {h(m['per_application_seconds'])} "
                 f"over {s['applied']} applied since then")
    else:
        L.append("    per application      nothing applied to since tracking began")
    if m["per_message_seconds"]:
        L.append(f"    per message sent     {h(m['per_message_seconds'])} "
                 f"over {s['messages']} sent since then")
    else:
        L.append("    per message sent     nothing sent since tracking began")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    m = collect()
    if args.json:
        print(json.dumps(m, indent=2, sort_keys=True, default=str))
    else:
        print(render(m))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
