#!/usr/bin/env python3
"""
Control for the outreach drafts: three per application, nobody twice, no blanks.

    .venv/bin/python tests/outreach_control.py

Checked against the files that were actually written, then the refusals that enforce
them, then the ranking rules no current company exercises. A rule proved only where
it happens to hold today is not proved.

  1. At least three people per application, mixing engineers with a recruiter or a
     university relations contact, and nobody approached twice across the whole run.
  2. One message per assigned person, and no other person's body in the folder. A
     folder that printed every contact at the company let one person be written to
     from two folders.
  3. No message ships a placeholder. [NAME] is homework, not a draft.
  4. A recruiter never gets the engineer's message, never gets a grounded technical
     question, and the template never names their work back to them.
  5. A weak identification, an unproved address, and a location that does not match
     the posting each reach the draft. An unproved address is never called
     send-ready.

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
    print("OUTREACH CONTROL: three per application, nobody twice, no blanks")
    print("=" * 78)
    results = []

    # application.is_done is the ONE definition of a record being out of the working
    # set. This control kept its own copy, "status != closed", and the day dismissal
    # was added it started demanding contacts and finished drafts from rows the user
    # had ruled out. A second copy of a rule is a rule that will disagree with itself.
    live = [j for j in application.all_jobs()
            if j.read_record() and not application.is_done(j.read_record())]
    assigned = {j.name: ((j.read_record().get("outreach") or {})
                         .get("assigned_contacts") or []) for j in live}
    people = [p["who"] for got in assigned.values() for p in got]

    # 1. nobody is approached twice, whatever they applied to at that company
    dupes = {w for w in people if people.count(w) > 1}
    report(results, "nobody is assigned to two applications", not dupes,
           f"{len(people)} person(s), {len(set(people))} distinct")

    # 2. at least three per application, which is what makes a company answer.
    #    A folder with NO contacts at all is unstaffed rather than under-staffed:
    #    the floor gates outreach and applying does not wait on it, so a gated
    #    folder with nobody assigned is ready to submit and is counted separately.
    unstaffed = [n for n, got in assigned.items() if not got]
    # A shortfall is only a DEFECT when the company had the people and the dealer
    # failed to spread them. Quantbot is one small firm with six requisitions: no
    # distribution of eleven people gives all six three each, and asserting it
    # would be asserting that the world contains more Quantbot employees.
    import outreach_build
    supply = {co: len(v) for co, v in outreach_build.load_contacts().items()}
    per_co = {}
    for j in live:
        per_co.setdefault(j.read_record().get("company"), []).append(j.name)
    starved = {n for co, names in per_co.items()
               for n in names if supply.get(co, 0) < 3 * len(names)}
    thin = {n: len(got) for n, got in assigned.items()
            if 0 < len(got) < 3 and n not in starved}
    report(results, "every staffed application has at least three contacts",
           not thin,
           "; ".join(f"{n[:20]}={c}" for n, c in thin.items())[:44]
           or f"{len(unstaffed)} unstaffed, {len(starved)} short of supply")

    # 3. engineers and a recruiter, not three of one kind
    # Same rule for the mix: a company with one recruiter and six requisitions
    # cannot give each of them one, and that is a fact about the company.
    recruiters = {co: sum(1 for p in v
                          if outreach_build.classify_kind(p) != "engineer")
                  for co, v in outreach_build.load_contacts().items()}
    onekind = [n for n, got in assigned.items()
               if got and not any(p["kind"] != "engineer" for p in got)]
    unavoidable = {n for co, names in per_co.items()
                   for n in names if recruiters.get(co, 0) < len(names)}
    avoidable = [n for n in onekind if n not in unavoidable]
    report(results, "each application mixes engineers with a recruiter",
           not avoidable,
           f"{len(onekind)} without one, {len(onekind) - len(avoidable)} because "
           f"the company has too few recruiters")

    # 4. one message per assigned person, and nobody else's body in the folder
    stray, unnamed = [], []
    for job in live:
        rec = job.read_record()
        got = assigned[job.name]
        if not got or not os.path.exists(job.outreach):
            continue
        text = open(job.outreach, encoding="utf-8").read()
        heads = re.findall(r"^## (?:Email to|LinkedIn) .*$", text, re.M)
        if len(heads) != len(got):
            stray.append(f"{job.name[:22]}: {len(heads)} block(s) for {len(got)}")
        mine = {p["who"] for p in got}
        others = [r["who"] for r in (rec.get("outreach") or {}).get(
            "company_roster") or [] if r["who"] not in mine]
        body = text.split("## Already spoken for")[0]
        for other in others:
            if other in body:
                stray.append(f"{job.name[:20]}: {other} in the message half")
        for p in got:
            if p["who"] not in text:
                unnamed.append(f"{job.name[:20]}/{p['who']}")
    report(results, "one message per assigned person, nobody else's",
           not stray, "; ".join(stray)[:44] or f"{len(people)} message(s)")
    report(results, "every assigned person is named in their own file", not unnamed,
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
        for person in assigned[job.name]:
            if person.get("kind") != "recruiter":
                continue
            primary = (rec.get("classification") or {}).get("primary") or "systems"
            hook = outreach.HOOKS.get(primary, outreach.HOOKS["systems"])
            _h, body, _f = outreach.build_message(rec["company"], rec["role"],
                                                  person, hook)
            if hook["body"] in body or hook["note"] in body:
                wrong.append(f"{person['who']}: got the engineer message")
            if person.get("question") and person["question"] in body:
                wrong.append(f"{person['who']}: got a grounded question")
            # the headline is what a recruiter recruits for. Naming it back to them
            # is the mail merge tell this template exists to avoid.
            # The employer's own name is not "their work". Every note names the
            # company, and a headline that repeats it, "at LPL Financial", made
            # this fire on the word Financial. Derived from the record rather
            # than from a hardcoded list, which went stale the moment a new
            # employer arrived.
            # The company's own name and the ROLE's words are not "their work".
            # Every note names both, and a recruiter headline that repeats either,
            # "Senior Recruiter, Quantitative Trading" against a Quantitative
            # Trading Intern req, made this fire on the word it shares with the job
            # it is recruiting for.
            # Words the TEMPLATE already contains are ours, not theirs. "I applied
            # for the ..." shares "applied" with a headline reading "Applied
            # Machine Learning", and the overlap said we had named her work when
            # what we had done was conjugate a verb. Computed from a note rendered
            # for a person with no headline at all, so it is the fixed scaffolding
            # and nothing else, plus the company and role every note states.
            blank = dict(person, headline=None, mention=None)
            _h, template, _f = outreach.build_message(rec["company"], rec["role"],
                                                      blank, hook)
            company_words = set(re.split(r"\W+", template.lower()))
            company_words |= set(re.split(r"\W+", rec["company"].lower()))
            company_words |= set(re.split(r"\W+", rec["role"].lower()))
            headline_words = {w for w in re.split(r"\W+",
                              (person.get("headline") or "").lower())
                              if len(w) > 4} - company_words
            hit = headline_words & set(re.split(r"\W+", body.lower()))
            if hit:
                wrong.append(f"{person['who']}: names their work ({', '.join(hit)})")
    recruiters = sum(1 for got in assigned.values() for p in got
                     if p.get("kind") == "recruiter")
    report(results, "a recruiter gets the light touch, not the benchmark",
           not wrong, "; ".join(wrong)[:40] or f"{recruiters} recruiter(s)")

    # 6. a weak identification, an unproved address, and a location that does not
    #    match are each called out where they will be read
    missing, weak, guesses, moved = [], 0, 0, 0
    for job in live:
        text = open(job.outreach, encoding="utf-8").read()
        for person in assigned[job.name]:
            if person.get("identification") == "weak":
                weak += 1
                if "confirm this is the right person" not in text.lower():
                    missing.append(f"{person['who']}: weak, unflagged")
            if (person.get("channel") == "email"
                    and person.get("verification") not in outreach.SEND_READY):
                guesses += 1
                if "address is a guess" not in text:
                    missing.append(f"{person['who']}: guess, unflagged")
            if person.get("location_note"):
                moved += 1
                if person["location_note"][:30] not in text:
                    missing.append(f"{person['who']}: location, unflagged")
    report(results, "weak, unproved and relocated contacts are flagged",
           not missing, f"{weak} weak, {guesses} guess, {moved} elsewhere")

    # 7. an unproved address is never called send-ready
    lied = []
    for job in live:
        text = open(job.outreach, encoding="utf-8").read()
        for person in assigned[job.name]:
            if (person.get("channel") == "email"
                    and person.get("verification") not in outreach.SEND_READY
                    and f"| {person['who']} |" in text
                    and re.search(rf"\| {re.escape(person['who'])} \|[^\n]*send-ready",
                                  text)):
                lied.append(person["who"])
    report(results, "an unproved address is never labelled send-ready", not lied,
           "; ".join(lied)[:40])

    # ------------------------------------------------------------------
    # REFUSALS. Each of the rules above is enforced by something that has to be
    # seen failing, or it is a rule that happens to hold rather than one that holds.
    # ------------------------------------------------------------------

    # 7b. THE MENTION CAP. A long mention pushes the metric out of the note,
    #     because the closing is budgeted first and the evidence is what the cap
    #     eats. One engineer's note shipped at 227 characters with no number in it.
    long_mention = {"who": "Long Mention", "channel": "linkedin", "kind": "engineer",
                    "mention": "how the engineering teams at this company are put "
                               "together across three offices"}
    try:
        outreach.engineer_note("Acme", "Software Engineer Intern", long_mention,
                               outreach.HOOKS["systems"])
        report(results, "a mention over the cap refuses to render", False,
               "it rendered")
    except outreach.Unfinished as exc:
        report(results, "a mention over the cap refuses to render", True,
               f"{len(long_mention['mention'])} chars")

    # 7c. and every note now carries its metric, which is the point of the cap
    naked = []
    for job in live:
        text = open(job.outreach, encoding="utf-8").read()
        for block in re.findall(r"^## LinkedIn note for .*?\n\n(.+)$", text, re.M):
            if not re.search(r"\d", block):
                naked.append(block[:40])
    report(results, "every engineer note still carries a number", not naked,
           "; ".join(naked)[:44] or "all notes carry their metric")

    # 8. an engineer profile with no mention cannot produce a note
    try:
        outreach.engineer_note("Acme", "Software Engineer Intern",
                               {"who": "Nobody Recorded", "channel": "linkedin",
                                "kind": "engineer"}, outreach.HOOKS["systems"])
        report(results, "a profile with no mention refuses to render", False,
               "it rendered")
    except outreach.Unfinished as exc:
        report(results, "a profile with no mention refuses to render", True,
               str(exc)[:40])

    # 9. an engineer email with no question cannot render either
    try:
        outreach.engineer_email("Acme", "Software Engineer Intern",
                                {"who": "No Question", "channel": "email",
                                 "kind": "engineer", "contribution": "the runtime"},
                                outreach.HOOKS["systems"])
        report(results, "an engineer email with no question refuses", False,
               "it rendered")
    except outreach.Unfinished as exc:
        report(results, "an engineer email with no question refuses", True,
               str(exc)[:40])

    # 10. and the refusal reaches the caller rather than being swallowed
    probe = application.Job(live[0].name)
    rec = probe.read_record()
    keep = rec["outreach"].get("assigned_contacts")
    rec["outreach"]["assigned_contacts"] = [{"who": "Nobody Recorded",
                                             "channel": "linkedin",
                                             "kind": "engineer",
                                             "identification": "strong"}]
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
        rec["outreach"]["assigned_contacts"] = keep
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
    # four applications, one contact each: the recruiter must be dealt out rather
    # than left behind once the engineers run out.
    entries = [({"title": f"Role {i}"}, FakeJob(f"Acme - Role {i}", f"Role {i}"))
               for i in range(4)]
    entries = [({"title": f"Role {i}"}, FakeJob(f"Acme - Role {i}", f"Role {i}"))
               for i in range(3)]
    out, _pool = outreach_build.assign_contacts("Acme", entries, pool_profiles,
                                                per_app=1)
    kinds = [p["kind"] for got in out.values() for p in got]
    report(results, "the pool is spread rather than dealt engineers first",
           kinds.count("recruiter") == 1 and kinds.count("engineer") == 3,
           ", ".join(kinds))

    # 10. team match beats channel: a LinkedIn profile that names the team outranks
    #     an email address belonging to a stranger.
    entries = [({"title": "AML Engine Orchestration Intern"},
                FakeJob("Acme - AML", "AML Engine Orchestration Intern"))]
    out, _pool = outreach_build.assign_contacts(
        "Acme", entries,
        [{"name": "Has An Address", "kind": "engineer", "email": "a@acme.com",
          "identification": "strong", "verification": "confirmed",
          "contribution": "acme/repo", "question": "?"},
         {"name": "On The Team", "kind": "engineer", "identification": "strong",
          "mention": "the orchestration team",
          "headline": "AML Engine Orchestration platform"}],
        per_app=1)
    pick = out["Acme - AML"][0]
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
          "mention": "x", "headline": "y"}], per_app=1)
    report(results, "a strong identification outranks a weak one",
           out["Acme - SWE"][0]["who"] == "Fully Named", out["Acme - SWE"][0]["who"])

    # A declared LinkedIn slug, and the derived one still deriving. The fallback
    # search is what the user falls back to when a first contact does not answer, so an
    # ambiguous name pointing at the wrong employer sends him to a competitor.
    url_rho, paste_rho = outreach.linkedin_links("Rho", "Quantitative Analyst Intern")
    report(results, "a declared company slug overrides the derived one",
           "/company/rhobusiness/" in url_rho and "/company/rho/" not in url_rho,
           url_rho.split("?")[0])
    url_nm, _ = outreach.linkedin_links("Northwestern Mutual", "Quant Analyst Intern")
    report(results, "an undeclared company still derives its slug",
           "/company/northwestern-mutual/" in url_nm, url_nm.split("?")[0])
    report(results, "an ambiguous name carries its disambiguating words",
           "business banking startups" in paste_rho, paste_rho)
    # And the negative: strip the declaration and the wrong slug comes back, which is
    # what proves the override is doing the work rather than the name happening to
    # derive correctly.
    import application as _app
    _real = _app.load_config
    _app.load_config = lambda *a, **k: {"outreach": {}}
    try:
        bare, bare_paste = outreach.linkedin_links("Rho", "Quantitative Analyst Intern")
    finally:
        _app.load_config = _real
    report(results, "without the declaration the slug is wrong, so it is load-bearing",
           "/company/rho/" in bare and "business banking" not in bare_paste,
           bare.split("?")[0])

    print()
    if all(results):
        print(f"OUTREACH CONTROL: PASSED ({len(results)} controls)")
        return 0
    print(f"OUTREACH CONTROL: FAILED ({results.count(False)} of {len(results)})")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
