#!/usr/bin/env python3
"""
Control for the outreach drafts: one message, one person, nothing left to fill in.

    .venv/bin/python tests/outreach_control.py

Three rules are checked against the files that were actually written, plus the
refusals that enforce them, plus the ranking rules that no current company exercises.
A rule proved only where it happens to hold today is not proved.

  1. Each folder carries exactly one message, and it belongs to the person that
     folder was assigned. A folder that printed every contact at the company let one
     person be written to from two folders.
  2. No message ships a placeholder. [NAME] is homework, not a draft.
  3. A recruiter never gets the engineer's message, and the recruiter template never
     names their work.

Exit codes: 0 passed, 1 a control failed, 2 the runner itself failed.
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
PY = os.path.join(ROOT, ".venv", "bin", "python")

PLACEHOLDERS = ("[NAME]", "[THEIR WORK]", "[THEIR PROJECT]", "CONFIRM:", "TODO")


def report(results, label, ok, detail=""):
    print(f"  {label:<50} {'PASS' if ok else 'FAIL'}  {detail}")
    results.append(ok)
    return ok


class FakeJob:
    """The two things assign_contacts asks of a job: its folder name and its role."""

    def __init__(self, name, role):
        self.name, self.role = name, role

    def read_record(self):
        return {"role": self.role}


def main():
    import application
    import outreach
    import outreach_build

    print("=" * 78)
    print("OUTREACH CONTROL: one message, one person, no placeholders")
    print("=" * 78)
    results = []

    live = [j for j in application.all_jobs()
            if (j.read_record() or {}).get("status") != "closed"
            and j.read_record()]
    assigned = {j.name: ((j.read_record().get("outreach") or {})
                         .get("assigned_contact")) for j in live}
    people = [a["who"] for a in assigned.values() if a]

    # 1. nobody is approached twice, whatever they applied to at that company
    dupes = {w for w in people if people.count(w) > 1}
    report(results, "nobody is assigned to two applications", not dupes,
           f"{len(people)} person(s), {len(set(people))} distinct")

    # 2. every application has somebody, or the folder says plainly that it does not
    silent = [n for n, a in assigned.items() if not a
              and "No contact assigned" not in
              open(application.Job(n).outreach, encoding="utf-8").read()]
    report(results, "an unassigned folder says so in the file", not silent,
           f"{sum(1 for a in assigned.values() if not a)} unassigned")

    # 3. one message per file, and it is the assigned person's
    stray, unnamed = [], []
    for job in live:
        rec = job.read_record()
        person = assigned[job.name]
        if not person or not os.path.exists(job.outreach):
            continue
        text = open(job.outreach, encoding="utf-8").read()
        heads = re.findall(r"^## (Email to|LinkedIn) .*$", text, re.M)
        if len(heads) != 1:
            stray.append(f"{job.name}: {len(heads)} message block(s)")
        # every other person known at this company must not appear in a body
        others = [r["who"] for r in (rec.get("outreach") or {}).get(
            "company_roster") or [] if r["who"] != person["who"]]
        body = text.split("## Already spoken for")[0]
        for other in others:
            if other in body:
                stray.append(f"{job.name}: {other} appears in the message half")
        if person["who"] not in text:
            unnamed.append(job.name)
    report(results, "exactly one message per folder, the assigned one",
           not stray, "; ".join(stray)[:44] or f"{len(live)} folder(s)")
    report(results, "the assigned person is named in their own file", not unnamed,
           "; ".join(unnamed)[:40])

    # 4. no placeholder survives into a written file
    left = []
    for job in live:
        if not os.path.exists(job.outreach):
            continue
        text = open(job.outreach, encoding="utf-8").read()
        for token in PLACEHOLDERS:
            if token in text:
                left.append(f"{job.name}: {token}")
    report(results, "no placeholder in any written draft", not left,
           "; ".join(left)[:44])

    # 5. a recruiter gets the recruiter template, and it never names their work
    wrong = []
    for job in live:
        rec = job.read_record()
        person = assigned[job.name]
        if not person or person.get("kind") != "recruiter":
            continue
        primary = (rec.get("classification") or {}).get("primary") or "systems"
        hook = outreach.HOOKS.get(primary, outreach.HOOKS["systems"])
        _h, body, _f = outreach.build_message(rec["company"], rec["role"], person,
                                              hook)
        if hook["body"] in body or hook["note"] in body:
            wrong.append(f"{person['who']}: got the engineer message")
        # the headline is what a recruiter recruits for. Naming it back to them is
        # the mail merge tell this template exists to avoid.
        headline_words = {w for w in re.split(r"\W+",
                                              (person.get("headline") or "").lower())
                          if len(w) > 4} - {"quantbot", "bytedance", "trading",
                                            "technologies"}
        hit = headline_words & set(re.split(r"\W+", body.lower()))
        if hit:
            wrong.append(f"{person['who']}: names their work ({', '.join(hit)})")
    recruiters = sum(1 for a in assigned.values()
                     if a and a.get("kind") == "recruiter")
    report(results, "a recruiter gets the light touch, not the benchmark",
           not wrong, "; ".join(wrong)[:40] or f"{recruiters} recruiter(s)")

    # 6. a weak identification is called out where it will be read
    missing = []
    for job in live:
        person = assigned[job.name]
        if not person or person.get("identification") != "weak":
            continue
        text = open(job.outreach, encoding="utf-8").read()
        if "Confirm this is the right person" not in text:
            missing.append(job.name)
    weak = sum(1 for a in assigned.values()
               if a and a.get("identification") == "weak")
    report(results, "a weak identification carries its warning", not missing,
           f"{weak} weak")

    # ------------------------------------------------------------------
    # REFUSALS. Each of the rules above is enforced by something that has to be
    # seen failing, or it is a rule that happens to hold rather than one that holds.
    # ------------------------------------------------------------------

    # 7. an engineer profile with no mention cannot produce a note
    try:
        outreach.engineer_note("Acme", "Software Engineer Intern",
                               {"who": "Nobody Recorded", "channel": "linkedin",
                                "kind": "engineer"}, outreach.HOOKS["systems"])
        report(results, "a profile with no mention refuses to render", False,
               "it rendered")
    except outreach.Unfinished as exc:
        report(results, "a profile with no mention refuses to render", True,
               str(exc)[:40])

    # 8. and the refusal reaches the caller rather than being swallowed
    probe = application.Job(live[0].name)
    rec = probe.read_record()
    keep = rec["outreach"].get("assigned_contact")
    rec["outreach"]["assigned_contact"] = {"who": "Nobody Recorded",
                                           "channel": "linkedin",
                                           "kind": "engineer",
                                           "identification": "strong"}
    probe.write_record(rec)
    try:
        proc = subprocess.run([PY, os.path.join(ROOT, "scripts", "outreach.py"),
                               "--job", probe.name], capture_output=True, text=True,
                              cwd=ROOT)
        report(results, "outreach.py exits nonzero rather than writing a blank",
               proc.returncode != 0
               and "unfinished-message" in (proc.stdout + proc.stderr),
               f"exit={proc.returncode}")
    finally:
        rec["outreach"]["assigned_contact"] = keep
        probe.write_record(rec)
        subprocess.run([PY, os.path.join(ROOT, "scripts", "outreach.py"),
                        "--job", probe.name], capture_output=True, cwd=ROOT)

    # 9. the mix rule. No company has three applications today, so the only way to
    #    know it still works is to hand it three.
    pool_profiles = [
        {"name": "Eng One", "kind": "engineer", "identification": "strong",
         "mention": "the storage team", "headline": "storage"},
        {"name": "Eng Two", "kind": "engineer", "identification": "strong",
         "mention": "the storage team", "headline": "storage"},
        {"name": "Eng Three", "kind": "engineer", "identification": "strong",
         "mention": "the storage team", "headline": "storage"},
        {"name": "Rec One", "kind": "recruiter", "identification": "strong",
         "headline": "university relations"},
    ]
    entries = [({"title": f"Role {i}"}, FakeJob(f"Acme - Role {i}", f"Role {i}"))
               for i in range(3)]
    out, _pool = outreach_build.assign_contacts("Acme", entries, pool_profiles, [])
    kinds = [out[f"Acme - Role {i}"]["kind"] for i in range(3)]
    report(results, "two engineers, then a recruiter",
           kinds.count("engineer") == 2 and kinds[-1] == "recruiter",
           ", ".join(kinds))

    # 10. team match beats channel: a LinkedIn profile that names the team outranks
    #     an email address belonging to a stranger.
    entries = [({"title": "AML Engine Orchestration Intern"},
                FakeJob("Acme - AML", "AML Engine Orchestration Intern"))]
    out, _pool = outreach_build.assign_contacts(
        "Acme", entries,
        [{"name": "On The Team", "kind": "engineer", "identification": "strong",
          "mention": "the orchestration team",
          "headline": "AML Engine Orchestration platform"}],
        [{"name": "Has An Address", "email": "a@acme.com",
          "verification": "confirmed", "source": "github commit author, acme/repo"}])
    pick = out["Acme - AML"]
    report(results, "a team match outranks a bare address",
           pick["who"] == "On The Team", pick["who"])

    # 11. and a strong identification outranks a weak one, whatever the channel
    entries = [({"title": "Software Engineer Intern"},
                FakeJob("Acme - SWE", "Software Engineer Intern"))]
    out, _pool = outreach_build.assign_contacts(
        "Acme", entries,
        [{"name": "Truncated N.", "kind": "engineer", "identification": "weak",
          "mention": "x", "headline": "y"},
         {"name": "Fully Named", "kind": "engineer", "identification": "strong",
          "mention": "x", "headline": "y"}], [])
    report(results, "a strong identification outranks a weak one",
           out["Acme - SWE"]["who"] == "Fully Named", out["Acme - SWE"]["who"])

    print()
    if all(results):
        print(f"OUTREACH CONTROL: PASSED ({len(results)} controls)")
        return 0
    print(f"OUTREACH CONTROL: FAILED ({results.count(False)} of {len(results)})")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
