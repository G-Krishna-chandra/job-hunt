#!/usr/bin/env python3
"""
Assign people to applications, globally, and write every draft.

    python scripts/outreach_build.py --all

AT LEAST THREE PEOPLE PER APPLICATION, mixed: engineers plus a recruiter or a
university relations contact. One approach reaches one person, so three people
across three channels beats one person hearing about three roles.

NOBODY IS APPROACHED TWICE, however many roles were applied to at that employer.
A person assigned to a folder is spent for the whole run, which is why this has to
be global: run it per cohort and the second run hands out people the first already
spent, because it cannot see the folders outside its own cohort.

CONTENT/CONTACTS.YAML IS THE ONLY SOURCE. Addresses used to be re-fetched from
GitHub on every build, and a repo's recent commit list changes between runs, so the
people moved underneath assignments that had already been made. Harvesting commit
authors is a research step now: it is run by hand, judged by hand, and its results
are written into the file with the contribution each person actually made.

LinkedIn is never fetched. Profiles in the file were found by web search, and what a
draft emits is a URL to open and a string to paste.
"""
import argparse
import os
import re
import subprocess
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import profile_paths

CONTACTS = profile_paths.profile_path("content", "contacts.yaml",
                                      required=False)

RECRUITER_WORDS = ("recruit", "talent", "program manager", "university relations",
                   "campus", "people ops", "sourcer", "collegiate")

GENERIC_ROLE = {"intern", "internship", "summer", "fall", "spring", "winter", "the",
                "and", "of", "for", "at", "in", "a", "an", "software", "engineer",
                "engineering", "senior", "staff", "junior", "2026", "2027", "new",
                "grad", "graduate", "program", "associate", "research", "team",
                "technologies", "technology", "development", "developer", "i", "ii"}


def load_contacts():
    import yaml
    if not os.path.exists(CONTACTS):
        return {}
    with open(CONTACTS, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def slug(company):
    return re.sub(r"[^a-z0-9]+", "-", company.lower()).strip("-")


def linkedin_people_url(company, role_title):
    """A people search URL, filtered to the company. Never fetched: the user opens it,
    reads it, and decides who the person is."""
    generic = {"intern", "internship", "summer", "fall", "spring", "software",
               "engineer", "engineering", "senior", "staff", "junior", "2027", "2026"}
    terms = [t.strip(" ,.()-") for t in role_title.split()]
    team = " ".join(t for t in terms if t and t.lower() not in generic)
    keywords = " ".join(f"{company} {team} engineer".split())
    return ("https://www.linkedin.com/search/results/people/?"
            + urllib.parse.urlencode({"keywords": keywords,
                                      "origin": "GLOBAL_SEARCH_HEADER"}))


def classify_kind(person):
    """engineer or recruiter, from the headline. A declared kind wins.

    Sending an artifact-led engineer email to an Intern Program Manager is the wrong
    register for the reader and buries the one thing she needs, which is that an
    application exists.
    """
    if person.get("kind"):
        return person["kind"]
    text = (person.get("headline") or "").lower()
    return "recruiter" if any(w in text for w in RECRUITER_WORDS) else "engineer"


def distinctive(text):
    """The words in a string that could identify a team. Job families and seniority
    words match everyone, so what is left is the team, the product, and the stack."""
    words = re.split(r"[^a-z0-9+#]+", (text or "").lower())
    return {w for w in words if w and len(w) > 1 and w not in GENERIC_ROLE}


def relevance(person, role):
    """How much of the posting's title this person's own words actually share."""
    own = " ".join(str(person.get(k) or "") for k in
                   ("headline", "contribution", "mention"))
    return len(distinctive(own) & distinctive(role))


def as_contact(p):
    """One entry from the file, in the shape a record and a template read."""
    return {"who": p["name"], "kind": classify_kind(p),
            "channel": "email" if p.get("email") else "linkedin",
            "email": p.get("email"), "url": p.get("url"),
            "verification": p.get("verification"),
            "why": p.get("email_source"),
            "identification": p.get("identification", "weak"),
            "weak_reason": p.get("weak_reason"),
            "salutation": p.get("salutation"), "headline": p.get("headline"),
            "mention": p.get("mention"), "contribution": p.get("contribution"),
            "question": p.get("question"), "subject": p.get("subject"),
            "read": bool(p.get("read")),
            "location": p.get("location"), "location_note": p.get("location_note")}


def assign_contacts(company, entries, people, per_app=3):
    """-> ({folder: [person, ...]}, pool). At least `per_app` each, nobody twice.

    Dealt in rounds rather than filling one application at a time, so the first
    application does not take every strong contact and leave the second with
    whoever is left. Inside a round each application takes the best person still
    free FOR ITS OWN ROLE: strongest identification, then team match, then a
    confirmed address over a guessed one, then a name over a truncated one.

    The last of the three is a recruiter where one is still free. That is the mix
    the brief asks for, and it is a real constraint rather than a preference: an
    engineer and a university relations contact fail in different ways, so three
    engineers is one bet placed three times.
    """
    # A dead address with no profile behind it is not a contact, it is a record that
    # this person cannot be reached. Kept in the file so the address is not
    # rediscovered next month, kept OUT of the pool so it is never assigned again.
    import application as _app
    floor = (_app.load_config().get("outreach", {})
             .get("min_profiles_per_posting", 5))
    pool = [c for c in (as_contact(p) for p in people)
            if c.get("url") or c.get("verification") != "dead"]
    unreachable = [p["name"] for p in people
                   if not p.get("url") and p.get("verification") == "dead"]
    if unreachable:
        print(f"      {len(unreachable)} unreachable at {company}, address dead and no "
              f"profile: {', '.join(unreachable)}")
    out = {job.name: [] for _row, job in entries}
    spent = set()

    def _free_recruiters():
        return [i for i, p in enumerate(pool)
                if i not in spent and p["kind"] != "engineer"]

    def _still_need_recruiter():
        return [n for n, got in out.items()
                if not any(p["kind"] != "engineer" for p in got)]

    def pick_for(job, want_recruiter, want_channel=None):
        role = job.read_record().get("role", "")
        # RESERVE THE RECRUITERS. An earlier round does not ask for one, but it
        # does not refuse one either, and a recruiter's identification is almost
        # always strong, so the ranking spent them on whichever application drew
        # first and the last round then had none left. Four recruiters and four
        # requisitions at one employer still left a requisition with an all
        # engineer set. While free recruiters are no more than the applications
        # that still lack one, the earlier rounds take engineers.
        reserving = (not want_recruiter
                     and len(_free_recruiters()) <= len(_still_need_recruiter()))
        free = [(i, p) for i, p in enumerate(pool)
                if i not in spent
                and not (want_recruiter and p["kind"] == "engineer")
                and not (reserving and p["kind"] != "engineer")
                and not (want_channel == "linkedin" and not p.get("url"))]
        if not free:
            free = [(i, p) for i, p in enumerate(pool) if i not in spent]
        if not free:
            return None
        i, person = min(free, key=lambda ip: (
            0 if ip[1].get("identification") == "strong" else 1,
            -relevance(ip[1], role),
            {"verified": 0, "commit-sourced": 1}.get(ip[1].get("verification"), 2),
            ip[0]))
        spent.add(i)
        return person

    # The role with the most distinctive match picks first in every round.
    ordered = sorted(entries, key=lambda e: -max(
        [relevance(p, e[1].read_record().get("role", "")) for p in pool] or [0]))

    for round_i in range(per_app):
        for _row, job in ordered:
            got = out[job.name]
            want_recruiter = (round_i == per_app - 1
                              and not any(p["kind"] != "engineer" for p in got))
            person = pick_for(job, want_recruiter)
            if person:
                got.append(person)

    # Anyone left over goes to the application holding the fewest ADDRESSES, not
    # the fewest people. A LinkedIn-only contact does not give a posting a third
    # address, and ByteDance is meant to have three per posting.
    # Leftovers go where the shortfall is, and the shortfall has two shapes: an
    # application short of ADDRESSES cannot be emailed, one short of PROFILES cannot
    # be reached on LinkedIn. Dealing on addresses alone gave one ByteDance req eight
    # profiles and its sibling one.
    jobs = {job.name: job for _row, job in entries}
    n_li = lambda n: sum(1 for p in out[n] if p.get("url"))
    n_em = lambda n: sum(1 for p in out[n] if p["channel"] == "email")
    while len(spent) < len(pool):
        free_li = any(p["channel"] == "linkedin" for i, p in enumerate(pool)
                      if i not in spent)
        below = [n for n in out if n_li(n) < floor]
        if free_li and below:
            name = min(below, key=lambda n: (n_li(n), len(out[n]), n))
            want = "linkedin"
        else:
            name = min(out, key=lambda n: (n_em(n), len(out[n]), n))
            want = None
        person = pick_for(jobs[name], False, want_channel=want)
        if not person:
            break
        out[name].append(person)

    # The LinkedIn floor is separate from the contact floor: an email address is not
    # a profile, and a posting reached only by mail has nobody to connect to.
    # A profile is a person with a LinkedIn URL, whether or not an address for the
    # same person is also known. Counting only the ones reached BY LinkedIn made a
    # contact with both count as neither.
    thin_li = {n: sum(1 for p in got if p.get("url")) for n, got in out.items()}
    below = {n: c for n, c in thin_li.items() if c < floor}
    if below:
        print(f"      {len(below)} application(s) at {company} are below the "
              f"{floor} profile floor: "
              + ", ".join(f"{n[:28]}={c}" for n, c in sorted(below.items())))

    short = [n for n, got in out.items() if len(got) < per_app]
    if short:
        print(f"      {len(short)} application(s) at {company} have fewer than "
              f"{per_app} contacts; the pool holds {len(pool)} and nobody is "
              f"approached twice")
    thin = [n for n, got in out.items()
            if got and not any(p["kind"] != "engineer" for p in got)]
    if thin:
        print(f"      {len(thin)} application(s) at {company} have no recruiter or "
              f"university relations contact: none is left in the pool")
    return out, pool


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--all", action="store_true", help="every application, one pass")
    ap.add_argument("--per-app", type=int, default=3, help="contacts per application")
    args = ap.parse_args()

    import application
    contacts = load_contacts()
    by_company = {}
    for job in application.all_jobs():
        rec = job.read_record()
        if not rec or application.is_done(rec):
            continue
        by_company.setdefault(rec.get("company"), []).append(
            ({"title": rec.get("role")}, job))

    failures, unassigned, total = [], [], 0
    for company, entries in sorted(by_company.items()):
        people = contacts.get(company) or []
        if not people:
            print(f"  {company:<24} NO CONTACTS in content/contacts.yaml")
            unassigned.append((company, "the whole company"))
            continue
        entries.sort(key=lambda e: len(e[0]["title"]))
        assignments, pool = assign_contacts(company, entries, people, args.per_app)

        roster = [{"who": p["who"], "kind": p["kind"], "channel": p["channel"],
                   "assigned_to": folder}
                  for folder, got in sorted(assignments.items()) for p in got]
        for _r, job in entries:
            rec = job.read_record()
            rec.setdefault("outreach", {})
            got = assignments.get(job.name) or []
            # A rebuild must not forget that somebody was already written to. The
            # per-person send state is set from the queue page and lives on the
            # assignment; carry it across by name so re-running this does not offer
            # the same person up for a second approach.
            was = {p.get("who"): p for p in
                   (rec["outreach"].get("assigned_contacts") or [])}
            for p in got:
                prior = was.get(p.get("who")) or {}
                for k in ("sent_at", "replied_at"):
                    if prior.get(k):
                        p[k] = prior[k]
            rec["outreach"]["assigned_contacts"] = got
            rec["outreach"]["targets"] = got
            rec["outreach"]["company_roster"] = roster
            rec["outreach"]["linkedin_search_url"] = linkedin_people_url(
                company, rec.get("role", ""))
            rec["outreach"].pop("assigned_contact", None)
            rec["outreach"].pop("note_person_specific", None)
            rec["outreach"].pop("note_company_level", None)
            job.write_record(rec)
            proc = subprocess.run([sys.executable,
                                   os.path.join(ROOT, "scripts", "outreach.py"),
                                   "--job", job.name],
                                  capture_output=True, text=True, cwd=ROOT)
            if proc.returncode != 0:
                print(f"  FAILED  {job.name}\n      "
                      f"{(proc.stderr or proc.stdout).strip()[:300]}")
                failures.append(job.name)
            total += len(got)
            emails = sum(1 for p in got if p["channel"] == "email")
            sendable = sum(1 for p in got if p.get("verification") in
                           ("confirmed", "verified"))
            print(f"  {company[:22]:<24} {len(got)} contact(s), {emails} by email, "
                  f"{sendable} send-ready  {job.name[:34]}")
        idle = [p["who"] for p in pool
                if not any(p["who"] == q["who"] for g in assignments.values()
                           for q in g)]
        if idle:
            unassigned.extend((company, w) for w in idle)

    print(f"\n{total} assignment(s) across {sum(len(v) for v in by_company.values())} "
          f"application(s)")
    if unassigned:
        print(f"{len(unassigned)} person(s) in the file with nothing written for them:")
        for company, who in unassigned:
            print(f"  {company:<24} {who}")
    if failures:
        print(f"\n{len(failures)} draft(s) could not be finished")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
