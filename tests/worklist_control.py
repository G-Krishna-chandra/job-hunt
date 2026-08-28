#!/usr/bin/env python3
"""
Worklist control: one task per job, the earliest one, and never a blocked one.

The applications table said what a row WAS and left the reader to work out what it
NEEDED. The worklist derives the need, which means the derivation is now load
bearing: a wrong verb sends the user to do the wrong thing, and the worst wrong
verb is "Reach out" on something not yet applied to. Telling somebody you have
applied before you have is the one order that cannot be walked back.

So the chain is controlled in both directions. Each rule is stated as the pair
that matters: the row that produces the verb, and the neighbouring row that must
NOT, differing in one field.

Rows here are invented. A fixture built from the profile would carry real people
and would drift the day a record changed.

    .venv/bin/python tests/worklist_control.py

Exit codes: 0 all controls passed, 1 a control failed, 2 the runner itself failed.
"""
import datetime
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import worklist as w                                          # noqa: E402

TODAY = "2026-08-26"


def row(**kw):
    """A row of the shape queue_server.rows() emits, with nothing outstanding."""
    base = dict(kind="folder", folder="X - Y", company="X", role="Y",
                status="generated", applied=False, emailed=False, linkedin=False,
                followed_up=False, contacts=0, sendable=0, unsent=0, bounced=0,
                profiles=0, opened_at=None, opened_days=None, followup_date=None,
                letter_words=200, files={}, url="https://example.invalid/j",
                generated_at="2026-08-20T00:00:00", age_at_fetch=0, dismissed=False,
                running=False, pages=1, fill=0.99)
    base.update(kw)
    return base


def kind_of(r):
    t = w.task_for(r, TODAY)
    return t["kind"] if t else None


def report(results, label, ok, detail=""):
    print(f"  {label:<52} {'PASS' if ok else 'FAIL'}  {detail}")
    results.append(ok)
    return ok


def main():
    print("=" * 80)
    print("WORKLIST CONTROL: one task per job, the earliest, never a blocked one")
    print("=" * 80)
    print()
    results = []

    # THE RULE THAT MATTERS MOST. Same row twice, differing only in `applied`.
    unapplied = row(contacts=5, sendable=5)
    applied = row(contacts=5, sendable=5, applied=True)
    report(results, "unapplied with contacts owes Apply, NOT Reach out",
           kind_of(unapplied) == "apply",
           f"got {kind_of(unapplied)!r} with five people already assigned")
    report(results, "the same row, once applied, owes Reach out",
           kind_of(applied) == "reach",
           f"got {kind_of(applied)!r}, so the guard is the applied flag alone")

    # The chain, link by link, each against the row that must not produce it.
    report(results, "no JD owes Paste the JD",
           kind_of(row(status="no JD")) == "paste", "")
    report(results, "a refused gate with an empty letter owes Write the letter",
           kind_of(row(status="refused", letter_words=0)) == "letter", "")
    report(results, "a refused gate with a written letter owes nothing",
           kind_of(row(status="refused", letter_words=240)) is None,
           "refused for some other reason is not a letter task")
    report(results, "opened and left owes Decide, not Apply",
           kind_of(row(opened_at="2026-08-23T09:00:00", opened_days=3)) == "decide",
           "")
    report(results, "opened today still owes Apply",
           kind_of(row(opened_at="2026-08-26T09:00:00", opened_days=0)) == "apply",
           "a decision in flight is not yet owed")
    report(results, "applied with nobody assigned owes Find contacts",
           kind_of(row(applied=True, contacts=0)) == "contacts", "")
    report(results, "sent and past the window owes Follow up",
           kind_of(row(applied=True, contacts=3, emailed=True,
                       followup_date="2026-08-19")) == "follow", "")
    report(results, "sent but inside the window owes nothing",
           kind_of(row(applied=True, contacts=3, emailed=True, sendable=3,
                       followup_date="2026-09-30")) is None,
           "the window is what makes it a task, not the sending")
    report(results, "a dismissed row owes nothing",
           kind_of(row(dismissed=True, status="no JD")) is None,
           "whatever state it is in")
    report(results, "a folder mid generation owes Running, not a stale verb",
           kind_of(row(running=True, status="no JD")) == "running",
           "its need is not knowable until the run lands")

    # ONE TASK PER JOB, over the real records rather than fixtures: a duplicate
    # would put the same job on the list twice under two verbs.
    try:
        import queue_server
        rows = queue_server.rows()
        ts = w.tasks(rows)
        folders = [t["folder"] for t in ts]
        report(results, "no job appears twice in the real worklist",
               len(folders) == len(set(folders)),
               f"{len(folders)} task(s), {len(set(folders))} distinct folder(s)")
        blocked = [t for t in ts if t["kind"] in ("reach", "follow", "contacts")
                   and not next((r for r in rows
                                 if r["folder"] == t["folder"]), {}).get("applied")]
        report(results, "no outreach task on anything unapplied", not blocked,
               f"{len(blocked)} blocked task(s)"
               + (f": {blocked[0]['folder'][:40]}" if blocked else ""))
        dated = [t["posted"] for t in ts if t["posted"]]
        report(results, "the list runs newest posting first",
               dated == sorted(dated, reverse=True),
               f"{len(dated)} dated task(s)")
    except Exception as exc:                                   # noqa: BLE001
        report(results, "the real worklist derives", False,
               f"{type(exc).__name__}: {exc}")

    # A kind with no pane default would open a job on whatever the last one left
    # open, which is the behaviour the per-kind defaults exist to replace.
    page = open(os.path.join(ROOT, "scripts", "queue_server.py"),
                encoding="utf-8").read()
    missing = [k for k in w.KINDS if f"{k}:[" not in page.replace(" ", "")]
    report(results, "every kind says which pane opens for it", not missing,
           ", ".join(missing) or "all " + str(len(w.KINDS)))

    print()
    if all(results):
        print(f"WORKLIST CONTROL: PASSED ({len(results)} controls)")
        return 0
    print(f"WORKLIST CONTROL: FAILED ({results.count(False)} of {len(results)})")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
