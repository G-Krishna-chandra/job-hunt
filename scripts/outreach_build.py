#!/usr/bin/env python3
"""
Build the outreach for one cohort: contacts, notes, LinkedIn URLs, InMail shortlist.

    python scripts/outreach_build.py --cohort 0 --cache /tmp/listings.json

ONE CONTACT PER COMPANY PER COHORT. Cohort 0d is five ByteDance roles out of seven;
five separate approaches to one company is not five times the signal, it is one
person receiving five emails. The strongest-fit role carries the approach and the
outreach file names the other applications it covers.

Addresses. Commit author extraction first, which is the only method here that returns
a fact: a public commit's author field IS the address. It works only where a company
has public repos. Corporate pattern generation covers the rest and returns a
hypothesis, never a target; contact-verification enforces the labelling.

LinkedIn is never scraped. What is emitted is a people search URL, filtered to the
company and to engineering titles, which the user clicks and reads himself.
Constructing a URL a human opens is not scraping; fetching its results would be.

Two note variants per application, both under the 300 character cap that char-cap
enforces:

  1. person-specific, with a name placeholder, for when the user finds someone whose
     work he can name. This is the one that earns an accept.
  2. company and role level, for when nobody identifiable turns up. Weaker, and
     labelled weaker. Public reporting is consistent that a forced compliment
     underperforms no note at all, so this one references the team's actual problem
     or it says less.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# owner/repo, not an org: find_emails reads a repository's commit authors. Absence
# here is not a judgment about the company, only about whether this method can work
# on it. A company with no public code cannot be mined and gets a pattern guess.
#
# The repo picked matters. It should be one the TEAM being applied to actually works
# in, or the addresses belong to engineers with no connection to the role. Where no
# such repo is obvious, a company-wide flagship is better than nothing but the "why"
# on each contact has to say so.
GITHUB_ORGS = {
    "ByteDance": "bytedance/monoio", "TikTok": "bytedance/monoio",
    "Sentry": "getsentry/sentry",
    "Axon": None, "Citadel": None, "Atoms": None,
    "Kimley-Horn": None, "RTX": None, "Booz Allen": "booz-allen-hamilton",
    "LPL Financial Holdings": None, "McKesson": None, "Truist Bank": None,
    "Regions Bank": None, "Ameren": None, "HNTB": None, "Montenson": None,
    "DV Trading": None, "Belvedere Trading": None, "Trillium": None,
    "The Nuclear Company": None, "Gulfstream": None, "Sargent & Lundy": None,
    "Altamira Technologies": None, "Royal Bank of Canada": None,
    "General Dynamics Information Technology": None, "Deloitte": None,
    "Quantbot Technologies": None, "NVIDIA": "ai-dynamo/dynamo",
}


def load_profiles():
    import yaml
    path = os.path.join(ROOT, "content", "linkedin-profiles.yaml")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def slug(company):
    return re.sub(r"[^a-z0-9]+", "-", company.lower()).strip("-")


def linkedin_people_url(company, role_title):
    """A people search URL, filtered to the company and to engineering titles.

    Never fetched. the user opens it, reads it, and decides who the person is; that
    judgment is the part a scraper would be replacing and the part that matters.
    """
    generic = {"intern", "internship", "summer", "fall", "spring", "software",
               "engineer", "engineering", "senior", "staff", "junior", "2027", "2026"}
    terms = [t.strip(" ,.()-") for t in role_title.split()]
    team = " ".join(t for t in terms if t and t.lower() not in generic)
    keywords = " ".join(f"{company} {team} engineer".split())
    return ("https://www.linkedin.com/search/results/people/?"
            + urllib.parse.urlencode({"keywords": keywords, "origin": "GLOBAL_SEARCH_HEADER"}))


def github_contacts(org, limit=3):
    """Commit author emails from a public org. -> [{name, email, source, ...}]"""
    if not org:
        return []
    finder = os.path.join(ROOT, "scripts", "find_emails.py")
    try:
        proc = subprocess.run([sys.executable, finder, "github", "--repo", org],
                              capture_output=True, text=True, timeout=90)
    except subprocess.TimeoutExpired:
        return []
    out, corporate_domain = [], org.split("/")[0].lower()
    for line in proc.stdout.splitlines():
        if "\t" not in line:
            continue
        email, _, name = line.partition("\t")
        email, name = email.strip(), name.strip()
        if "@" not in email or "noreply" in email:
            continue
        # A corporate address is worth far more than a personal one: it proves the
        # person works there now, and it is the address they read at work.
        corporate = corporate_domain in email.split("@")[-1].lower()
        # A personal address with a handle for a name is a weaker cold target than a
        # corporate one on the same repo, and it was dropped once by hand already.
        # Dropping it here stops it coming back on the next rebuild.
        # An open-source repo takes commits from outside the company. One contributor
        # committed to bytedance/monoio and does not work at ByteDance,
        # so a non-corporate address proves contribution rather than employment.
        if not corporate:
            continue
        # find_emails prints "Real Name (handle)". A commit author's name can hold
        # anything, including emoji and non-Latin scripts, and an outreach draft is a
        # linted source artifact. Mangling a person's name to satisfy a checker is the
        # wrong trade, so the ASCII handle becomes the display name when the real one
        # is not ASCII, and the real one is kept verbatim on the record.
        handle_m = re.search(r"\(([^)]*)\)\s*$", name)
        handle = (handle_m.group(1) if handle_m else "").strip()
        real = re.sub(r"\s*\(.*?\)\s*$", "", name).strip()
        display = real if real.isascii() and real else (handle or email.split("@")[0])
        out.append({"name": display, "name_as_committed": real or None,
                    "github": handle or None,
                    "email": email, "source": f"github commit author, {org}",
                    "verification": "confirmed",
                    "corporate_address": corporate})
    out.sort(key=lambda c: not c["corporate_address"])
    return out[:limit]


def pattern_contact(company):
    domain = slug(company).replace("-", "") + ".com"
    return {"name": "CONFIRM: a named engineer on the team",
            "email": f"first.last@{domain}",
            "source": f"corporate pattern first.last@{domain}",
            "verification": "unverified guess",
            "why": "no public repository to mine, so this is a format hypothesis"}


def notes(company, role, strongest_hook):
    """Two variants, both under the cap. Variant 1 earns the accept."""
    v1 = (f"Hi [NAME], I saw your work on [THEIR PROJECT] at {company}. "
          f"I just applied to the {role} role. {strongest_hook} "
          f"Would value your read on it.")
    v2 = (f"Hi, I applied to the {role} role at {company}. {strongest_hook} "
          f"Happy to share the repo if useful.")
    return v1[:300], v2[:300]


HOOKS = {
    "ai_ml": "I benchmarked a serving deployment from 11.1 to 172.7 tok/s and found "
             "the ceiling was slot bound, not memory bound.",
    "systems": "I built an LLM inference stack in C++17 with a paged KV cache, "
               "parity checked against llama.cpp.",
    "fullstack": "I shipped an API gateway on FastAPI that rate limits per key and "
                 "logs usage asynchronously.",
}


RECRUITER_WORDS = ("recruit", "talent", "program manager", "university relations",
                   "campus", "people ops", "sourcer")


def classify_kind(profile):
    """engineer or recruiter, from the headline. Declared kind wins when present.

    A recruiter gets the light touch the playbook prescribes. Sending an
    artifact-led engineer email to an Intern Program Manager is the wrong register
    for the reader and buries the one thing she needs, which is that an application
    exists.
    """
    if profile.get("kind"):
        return profile["kind"]
    text = (profile.get("headline") or "").lower()
    return "recruiter" if any(w in text for w in RECRUITER_WORDS) else "engineer"


def assign_contacts(company, entries, profiles, emails):
    """One person per application, nobody approached twice. -> {folder: assignment}

    A company with five applications gets five different people rather than one
    person five times, and the mix is deliberate: engineers first for the
    highest-fit roles, recruiters and university relations for the rest, so a single
    company sees one coherent set of approaches instead of five identical ones.

    The hard rule is the second one. Nobody receives more than one approach no matter
    how many roles were applied to there, so a person assigned to a folder is spent.
    """
    pool = []
    for e in emails:
        if e.get("verification") != "confirmed":
            continue          # a format hypothesis is not a person to assign
        pool.append({"who": e.get("name"), "channel": "email", "email": e.get("email"),
                     "kind": "engineer", "identification": "strong",
                     "source": e.get("source"), "why": e.get("why"),
                     "url": e.get("linkedin_url")})
    for pr in profiles:
        if any(p["who"] == pr["name"] for p in pool):
            continue
        pool.append({"who": pr["name"], "channel": "linkedin", "email": None,
                     "kind": classify_kind(pr),
                     "identification": pr.get("identification", "weak"),
                     "weak_reason": pr.get("weak_reason"),
                     "headline": pr.get("headline"), "url": pr.get("url")})
    # Interleaved, not engineers-then-recruiters. Exhausting the engineers first gave
    # one company seven engineer approaches and left both its recruiters unused; a
    # company that sees a mix of channels reads as a person applying rather than as a
    # script working through a list. Engineers still lead, and inside each kind a
    # strong identification outranks a weak one.
    eng = sorted([p for p in pool if p["kind"] == "engineer"],
                 key=lambda p: p.get("identification") != "strong")
    rec = sorted([p for p in pool if p["kind"] != "engineer"],
                 key=lambda p: p.get("identification") != "strong")
    mixed, e, r = [], 0, 0
    while e < len(eng) or r < len(rec):
        for _ in range(2):                     # two engineers, then one recruiter
            if e < len(eng):
                mixed.append(eng[e]); e += 1
        if r < len(rec):
            mixed.append(rec[r]); r += 1
    pool = mixed
    out = {}
    for i, (_row, job) in enumerate(entries):
        out[job.name] = pool[i] if i < len(pool) else None
    short = len(entries) - len(pool)
    if short > 0:
        print(f"      {short} application(s) at {company} have no contact left: the "
              f"pool holds {len(pool)} and nobody is approached twice")
    return out, pool


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--cohort", type=int,
                    help="one cohort only; omit for --all")
    ap.add_argument("--all", action="store_true",
                    help="every application at every company, in one pass. Assignment "
                         "has to be global: run per cohort and the second run "
                         "reassigns people the first already spent, because it cannot "
                         "see the folders outside its own cohort.")
    ap.add_argument("--cache")
    ap.add_argument("--window", type=int, default=5)
    args = ap.parse_args()

    import application
    import batch
    by_company = {}
    if args.all:
        for job in application.all_jobs():
            rec = job.read_record()
            if not rec or rec.get("status") == "closed":
                continue
            row = {"company_name": rec.get("company"), "title": rec.get("role")}
            by_company.setdefault(rec.get("company"), []).append((row, job))
    else:
        listings = batch.fetch_listings(cache=args.cache)
        kept, _ = batch.filter_rows(listings, window_days=args.window)
        rows = [r for r in kept if int(batch.age_days(r)) == args.cohort]
        for row in rows:
            job = application.Job.for_posting(row["company_name"], row["title"])
            if not os.path.exists(job.record):
                continue                              # dropped or not fetched
            by_company.setdefault(row["company_name"], []).append((row, job))
    if not by_company:
        print(f"cohort {args.cohort}d: no generated folders to build outreach for")
        return 0

    for company, entries in sorted(by_company.items()):
        # Strongest fit carries the approach. Ordered by the record's own primary tag
        # first, then by title length as a proxy for specificity.
        entries.sort(key=lambda e: (
            0 if (e[1].read_record().get("classification") or {}).get("primary")
                 in ("ai_ml", "systems") else 1, len(e[0]["title"])))
        lead_row, lead_job = entries[0]
        record = lead_job.read_record()
        primary = (record.get("classification") or {}).get("primary", "systems")
        # Reuse contacts already on a record before asking GitHub again. A repo's
        # recent commit list changes between runs, so re-fetching every time swaps
        # the people out from under an assignment that was already made.
        contacts = []
        for _r, j in entries:
            existing = (j.read_record().get("outreach") or {}).get("targets") or []
            for c in existing:
                if c.get("verification") == "confirmed" and not any(
                        x.get("email") == c.get("email") for x in contacts):
                    contacts.append(c)
        if not contacts:
            contacts = github_contacts(GITHUB_ORGS.get(company))
        if not contacts:
            contacts = [pattern_contact(company)]
        for c in contacts:
            src = c.get("source", "")
            if "github commit author" in src:
                c.setdefault("why", f"commits on {src.split(',')[-1].strip()}")
            else:
                c.setdefault("why", "no public repository to read commit authors from")
        profiles = load_profiles().get(company, []) or []
        assignments, pool = assign_contacts(company, entries, profiles, contacts)
        v1, v2 = notes(company, lead_row["title"][:48],
                       HOOKS.get(primary, HOOKS["systems"]))

        covers = [j.name for _r, j in entries]
        record.setdefault("outreach", {})
        record["outreach"]["targets"] = contacts
        record["outreach"]["linkedin_search_url"] = linkedin_people_url(
            company, lead_row["title"])
        record["outreach"]["note_person_specific"] = v1
        record["outreach"]["note_company_level"] = v2
        record["outreach"]["covers_applications"] = covers
        record["outreach"]["is_lead_for_company"] = True
        lead_job.write_record(record)
        subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "outreach.py"),
                        "--job", lead_job.name], capture_output=True, cwd=ROOT)

        # Every folder records who it was assigned and who else at this company is
        # already spoken for, so the split is visible from any one of them.
        roster = [{"who": p["who"], "channel": p["channel"], "kind": p["kind"],
                   "assigned_to": next((f for f, a in assignments.items()
                                        if a and a["who"] == p["who"]), None)}
                  for p in pool]
        for _r, other in entries:
            rec = other.read_record()
            rec.setdefault("outreach", {})
            rec["outreach"]["assigned_contact"] = assignments.get(other.name)
            rec["outreach"]["company_roster"] = roster
            if other.name != lead_job.name:
                rec["outreach"]["targets"] = []
                rec["outreach"]["is_lead_for_company"] = False
                rec["outreach"]["covered_by"] = lead_job.name
            other.write_record(rec)
            subprocess.run([sys.executable,
                            os.path.join(ROOT, "scripts", "outreach.py"),
                            "--job", other.name], capture_output=True, cwd=ROOT)

        kind = contacts[0]["verification"]
        print(f"  {company:<28} lead: {lead_row['title'][:38]:<40} "
              f"{len(contacts)} contact(s), {kind}")
        if len(entries) > 1:
            print(f"      covers {len(entries)} applications at this company")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
