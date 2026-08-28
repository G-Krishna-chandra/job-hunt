#!/usr/bin/env python3
"""One task per job, named by its verb, in the order they should be worked.

The applications tab is a table of state: it says what each row IS and leaves the
reader to work out what it NEEDS. This derives the need. Every task here is read
off a record, and a kind that no record can produce does not exist.

ONE TASK PER JOB, THE EARLIEST ONE. A folder that is unapplied AND unstaffed owes
an application, not outreach: reaching out to say you have applied, before you
have, is the one order that cannot be recovered from. So the kinds are a chain and
the first link that fits wins.

    paste     no posting text, so nothing else can be judged
    letter    the gate refused and the letter is the reason
    decide    the form was opened and never resolved
    apply     gated, ready, not applied
    contacts  applied with nobody to write to
    reach     applied, people assigned, nothing sent
    follow    sent, and past the window

Anything with no link that fits owes nothing today and is not a task.

    python scripts/worklist.py              counts by kind, then the list
    python scripts/worklist.py --kind apply just that kind
"""
import argparse
import datetime
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# The chain, in the order it is tested. The verb is what the card leads with, and
# it is an instruction rather than a status: "Apply", not "generated".
KINDS = ("paste", "letter", "decide", "apply", "contacts", "reach", "follow")
VERB = {"paste": "Paste the JD", "letter": "Write the letter", "decide": "Decide",
        "apply": "Apply", "contacts": "Find contacts", "reach": "Reach out",
        "follow": "Follow up"}

# A form opened and left is a decision the user started. Under a day it is still
# in flight and says nothing; a day later it is owed.
OPEN_STALE_DAYS = 1


def posted_on(r):
    """-> the date the posting went up, derived, or None.

    Nothing records it. What is recorded is when this repo fetched the posting and
    how many days old the feed said it was at that moment, so the date is the
    difference. Where either is missing the fetch date stands in, which orders a
    hand-pasted row by when it entered rather than by when it was published.
    """
    stamp = r.get("generated_at")
    base = None
    if stamp:
        try:
            base = datetime.datetime.fromisoformat(stamp).date()
        except ValueError:
            base = None
    if base is None and r.get("cohort") is not None:
        # A pending row carries only the age it had when the cohort ran.
        base = datetime.date.today()
    if base is None:
        return None
    age = r.get("age_at_fetch")
    if age is None:
        age = r.get("cohort")
    try:
        return base - datetime.timedelta(days=int(age or 0))
    except (TypeError, ValueError):
        return base


def chips(r, kind):
    """The two or three facts needed to act, as chips rather than sentences."""
    out = []
    if kind == "decide" and r.get("opened_days") is not None:
        out.append(f"opened {r['opened_days']}d")
    if kind == "follow" and r.get("followup_date"):
        out.append(f"due {r['followup_date']}")
    if kind in ("reach", "follow", "contacts"):
        if r.get("contacts"):
            out.append(f"{r['contacts']} assigned")
        if r.get("sendable"):
            out.append(f"{r['sendable']} sendable")
    if kind == "apply" and r.get("pages") is not None:
        out.append(f"{r['pages']}p {r.get('fill')}")
    if r.get("bounced"):
        out.append(f"{r['bounced']} bounced")
    if kind in ("reach", "follow") and r.get("unsent"):
        out.append(f"{r['unsent']} unsent")
    if kind in ("reach", "follow") and r.get("contacts") and not r.get("sendable"):
        out.append("unverified")
    return out[:3]


def task_for(r, today):
    """-> the one task this row owes, or None. The chain, first link that fits."""
    if r.get("dismissed") or r.get("status") in ("closed",):
        return None
    if r.get("running"):
        # A generation is rewriting this folder. Its task is whatever it needs
        # when the run lands, which is not knowable yet.
        return {"kind": "running", "verb": "Running"}
    if r["kind"] == "pending":
        return {"kind": "paste"} if r.get("status") == "no JD" else None
    if r.get("status") == "no JD":
        return {"kind": "paste"}
    if r.get("status") == "refused" and r.get("letter_words") in (0, None):
        return {"kind": "letter"}
    if not r.get("applied"):
        if r.get("opened_at") and (r.get("opened_days") or 0) >= OPEN_STALE_DAYS:
            return {"kind": "decide"}
        if r.get("status") == "generated":
            return {"kind": "apply"}
        return None                      # staged or refused for another reason
    # Applied. Outreach follows applying, and following up follows sending.
    if not r.get("contacts"):
        return {"kind": "contacts"}
    if not (r.get("emailed") or r.get("linkedin")):
        return {"kind": "reach"}
    if (r.get("followup_date") and not r.get("followed_up")
            and r["followup_date"] <= today):
        return {"kind": "follow"}
    if r.get("unsent") or r.get("bounced"):
        return {"kind": "reach"}
    return None


def tasks(rows, today=None):
    """-> [task] newest posting first."""
    today = today or datetime.date.today().isoformat()
    out = []
    for r in rows:
        t = task_for(r, today)
        if not t:
            continue
        kind = t["kind"]
        posted = posted_on(r)
        out.append({
            "kind": kind, "verb": VERB.get(kind, "Running"),
            "folder": r["folder"], "company": r.get("company", ""),
            "role": r.get("role", ""), "url": r.get("url") or "",
            "posted": posted.isoformat() if posted else None,
            "chips": chips(r, kind) if kind != "running" else [],
            "files": r.get("files") or {},
            "status": r.get("status"), "n": r.get("n"),
        })
    # Newest posting first. A row with no derivable date sorts last rather than
    # first: an unknown date is not evidence of freshness.
    out.sort(key=lambda t: (t["posted"] is None, t["posted"] or ""), reverse=False)
    out.sort(key=lambda t: t["posted"] or "", reverse=True)
    return out


def counts(ts):
    from collections import Counter
    c = Counter(t["kind"] for t in ts)
    return [(k, c[k]) for k in KINDS + ("running",) if c[k]]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--kind", choices=KINDS)
    ap.add_argument("--limit", type=int, default=40)
    args = ap.parse_args()
    import queue_server
    ts = tasks(queue_server.rows())
    print(f"{len(ts)} task(s) from {len(queue_server.rows())} row(s)\n")
    for k, n in counts(ts):
        print(f"  {VERB.get(k, k):<16} {n}")
    print()
    shown = [t for t in ts if not args.kind or t["kind"] == args.kind]
    for t in shown[: args.limit]:
        chip = "  ".join(t["chips"])
        print(f"  {t['verb']:<15} {t['posted'] or '?':<11} "
              f"{t['company'][:20]:<21} {t['role'][:34]:<35} {chip}")
    if len(shown) > args.limit:
        print(f"  ... and {len(shown) - args.limit} more")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
