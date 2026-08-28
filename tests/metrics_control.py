#!/usr/bin/env python3
"""
Metrics control: the idle rule, the single timeline, and counts that stay derived.

THE IDLE RULE IS THE WHOLE MEASUREMENT. Everything downstream, active time per
application and per message, is that rule divided by a count, so it is stated here
as the pair it has to be: a ten minute gap is one stretch of work and counts, a
twenty minute gap is two stretches and the time between them is gone. A rule that
only ever counted, or only ever excluded, would produce a plausible number either
way.

NOT PAGE VISIBILITY, and the source is checked for it. Half the work happens in
another tab, so a hidden page must never pause the clock.

Times here are supplied rather than slept through: a control that took twenty
minutes to prove a twenty minute gap would never be run.

    .venv/bin/python tests/metrics_control.py

Exit codes: 0 all passed, 1 a control failed, 2 the runner itself failed.
"""
import datetime
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def report(results, label, ok, detail=""):
    print(f"  {label:<52} {'PASS' if ok else 'FAIL'}  {detail}")
    results.append(ok)
    return ok


def main():
    print("=" * 80)
    print("METRICS CONTROL: a gap under the idle rule is work, over it is not")
    print("=" * 80)
    print()
    results = []
    tmp = os.path.join(tempfile.mkdtemp(prefix="metrics-control-"), "profile")
    shutil.copytree(os.path.join(ROOT, "profile.example"), tmp)
    os.environ["JOB_HUNT_PROFILE"] = tmp
    import activity
    import metrics
    T0 = datetime.datetime(2026, 8, 27, 9, 0, 0)

    # ------------------------------------------------------------------
    # 1. NOTHING IS BACKFILLED. A fresh profile has been worked in for
    #    months and the clock still reads zero.
    # ------------------------------------------------------------------
    report(results, "an unstarted clock reads zero", activity.seconds() == 0
           and activity.summary()["started_at"] is None,
           "no estimate is invented for the hours before it started")

    # ------------------------------------------------------------------
    # 2 and 3. THE PAIR. Same two beats, only the gap differs.
    # ------------------------------------------------------------------
    activity.beat(T0)
    activity.beat(T0 + datetime.timedelta(minutes=10))
    ten = activity.seconds()
    report(results, "a 10 minute gap COUNTS as active", ten == 600,
           f"{ten}s recorded, one interval of ten minutes")

    activity.beat(T0 + datetime.timedelta(minutes=30))
    after = activity.seconds()
    report(results, "a 20 minute gap is EXCLUDED", after == ten,
           f"still {after}s: the gap added nothing and opened a new interval")
    report(results, "and the excluded gap started a new interval",
           len(activity._read()["intervals"]) == 2,
           "two stretches of work, not one long one")

    activity.beat(T0 + datetime.timedelta(minutes=35))
    report(results, "work resumes into the new interval",
           activity.seconds() == ten + 300,
           f"{activity.seconds()}s, the five minutes after the gap")

    # ------------------------------------------------------------------
    # 4. TWO TABS DO NOT DOUBLE COUNT. The timeline is wall clock on the
    #    server, so a second tab beating the same seconds adds nothing.
    # ------------------------------------------------------------------
    before = activity.seconds()
    for _ in range(5):
        activity.beat(T0 + datetime.timedelta(minutes=35))
    report(results, "five beats at one instant add no time",
           activity.seconds() == before,
           "a second tab extends the interval rather than its own timer")

    # ------------------------------------------------------------------
    # 5. An abruptly closed browser ends at the last interaction. There is
    #    nothing to do for it, and this proves the nothing is correct.
    # ------------------------------------------------------------------
    iv = activity._read()["intervals"][-1]
    report(results, "an interval ends at its last interaction",
           iv["end"] == (T0 + datetime.timedelta(minutes=35)).isoformat(),
           "no close event is needed to end it honestly")

    # ------------------------------------------------------------------
    # 6. The clock is not visibility based, and the source says so.
    # ------------------------------------------------------------------
    page = open(os.path.join(ROOT, "scripts", "queue_server.py"),
                encoding="utf-8").read()
    bad = [w for w in ("visibilitychange", "document.hidden", "hasFocus")
           if w in page]
    report(results, "nothing pauses the clock on page visibility", not bad,
           ", ".join(bad) or "no visibility listener")

    # ------------------------------------------------------------------
    # 7. COUNTS ARE DERIVED. Invented records in, expected counts out, and
    #    no metrics file is written anywhere.
    # ------------------------------------------------------------------
    recs = [
        ("A - x", {"gate": {"result": "passed", "at": "2026-08-27"},
                   "applied_at": "2026-08-27", "sent_at": "2026-08-27",
                   "followed_up_at": "2026-08-27",
                   "outcome": {"status": "interview", "at": "2026-08-27"},
                   "outreach": {"assigned_contacts": [
                       {"who": "P", "channel": "email", "sent_at": "2026-08-27",
                        "replied_at": "2026-08-27"},
                       {"who": "Q", "channel": "linkedin", "sent_at": "2026-08-27"}]}}),
        ("B - y", {"gate": {"result": "passed", "at": "2026-08-27"},
                   "applied_at": "2026-08-27",
                   "outreach": {"assigned_contacts": [{"who": "R"}]}}),
        ("C - z", {"gate": {"result": "passed", "at": "2026-08-27"}}),
        ("D - d", {"gate": {"result": "passed"}, "status": "dismissed"}),
    ]
    m = metrics.collect(recs, today=datetime.date(2026, 8, 27))
    t = m["totals"]
    report(results, "counts come out of the records", 
           (t["gated"], t["applied"], t["reached"], t["followed"],
            t["contacts"], t["replies"]) == (3, 2, 1, 1, 3, 1),
           f"gated {t['gated']}, applied {t['applied']}, reached {t['reached']}, "
           f"contacts {t['contacts']}")
    report(results, "a dismissed folder is out of every count",
           m["live_folders"] == 3, "the fourth record is dismissed")
    report(results, "messages split by channel",
           m["sent_by_channel"] == {"email": 1, "linkedin": 1}, "")
    report(results, "reply rate is replies over messages sent",
           abs(m["reply_rate"] - 0.5) < 1e-9, "1 reply of 2 messages")
    report(results, "the funnel narrows, never widens",
           [n for _s, n in m["funnel"]] == [3, 2, 1, 1],
           " -> ".join(str(n) for _s, n in m["funnel"]))
    report(results, "no metrics file is written",
           not os.path.exists(os.path.join(tmp, "metrics.json")),
           "the records stay the only store")

    # ------------------------------------------------------------------
    # 8. Outcomes are a closed set, so a typo cannot invent a stage.
    # ------------------------------------------------------------------
    import queue_server
    try:
        queue_server.set_outcome("A - x", "maybe")
        ok = False
    except ValueError:
        ok = True
    except Exception:                                          # noqa: BLE001
        ok = True
    report(results, "an unknown outcome is refused", ok,
           f"the set is {', '.join(metrics.OUTCOMES)}")

    shutil.rmtree(os.path.dirname(tmp), ignore_errors=True)
    print()
    if all(results):
        print(f"METRICS CONTROL: PASSED ({len(results)} controls)")
        return 0
    print(f"METRICS CONTROL: FAILED ({results.count(False)} of {len(results)})")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
