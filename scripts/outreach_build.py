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

ONE FINISHED MESSAGE PER PERSON. There are no variants and no placeholders. The
message is written for whoever this folder was assigned, from what the repo actually
recorded about them, and scripts/outreach.py refuses to emit one it cannot finish.
A note that ships with [NAME] in it is homework, not a draft.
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


def corporate(company, email):
    """Does this address belong to the employer rather than to the person?

    Read narrowly: the domain's first label must BE the company token, so
    a corporate address counts for Sentry and a personal one does not. A
    company whose token does not appear in its mail domain simply fails this and
    keeps its address off the confirmed pile, which is the safe direction to miss in.
    """
    token = max(slug(company).split("-"), key=len)
    domain = (email or "").split("@")[-1].lower()
    return len(token) >= 4 and domain.split(".")[0] == token


def merge_profiles(company, contacts, profiles):
    """Fold a profile and a commit address for the same person into one contact.

    A profile that records a corporate address IS a confirmed contact: the address
    came from a commit author field, and the profile says where that person works.
    Left unmerged, the same human sits in the pool twice under two channels, and the
    stronger half of the evidence never reaches the draft.
    """
    for pr in profiles:
        addr = pr.get("email_match")
        if not addr or not corporate(company, addr):
            continue
        hit = next((c for c in contacts if c.get("email") == addr), None)
        if hit is None:
            source = pr.get("email_source") or "web search profile carrying a "\
                                               "corporate address"
            hit = {"name": pr["name"], "email": addr, "verification": "confirmed",
                   "source": source,
                   "why": f"profile and address agree: {pr['headline']}"}
            contacts.append(hit)
        hit.setdefault("linkedin_url", pr.get("url"))
        hit.setdefault("linkedin_headline", pr.get("headline"))
        if pr.get("mention"):
            hit.setdefault("mention", pr["mention"])
        if pr.get("salutation"):
            hit.setdefault("salutation", pr["salutation"])


GENERIC_ROLE = {"intern", "internship", "summer", "fall", "spring", "winter", "the",
                "and", "of", "for", "at", "in", "a", "an", "software", "engineer",
                "engineering", "senior", "staff", "junior", "2026", "2027", "new",
                "grad", "graduate", "program", "associate", "research", "team",
                "technologies", "technology", "development", "developer", "i", "ii"}


def distinctive(text):
    """The words in a string that could identify a team. -> set

    Job families and seniority words match everyone, so they carry no signal about
    WHICH team a person is on; what is left is the team name, the product, and the
    stack.
    """
    words = re.split(r"[^a-z0-9+#]+", (text or "").lower())
    return {w for w in words if w and len(w) > 1 and w not in GENERIC_ROLE}


def relevance(person, role):
    """How much of the posting's title the person's headline actually shares.

    A three token name's profile named an AML Engine Orchestration opening, and both
    surviving ByteDance applications are for that team. A commit author on an
    unrelated public repo shares nothing. Team match beats channel: a LinkedIn note
    to someone on the team is worth more than an email to someone who is not.
    """
    return len(distinctive(person.get("headline")) & distinctive(role))


def assign_contacts(company, entries, profiles, emails):
    """One person per application, nobody approached twice. -> ({folder: person}, pool)

    Each application gets the best remaining match for ITS role rather than the next
    name off a list. Ranking, in order: a strong identification beats a weak one, a
    shared team beats a stranger, an engineer leads, and a confirmed address beats a
    connection request.

    The hard rule is the last one. Nobody receives more than one approach no matter
    how many roles were applied to there, so a person assigned to a folder is spent.
    """
    pool = []
    for e in emails:
        if e.get("verification") != "confirmed":
            continue          # a format hypothesis is not a person to assign
        pool.append({"who": e.get("name"), "channel": "email", "email": e.get("email"),
                     "kind": "engineer", "identification": "strong",
                     "source": e.get("source"), "why": e.get("why"),
                     "headline": e.get("linkedin_headline"),
                     "mention": e.get("mention"), "salutation": e.get("salutation"),
                     "url": e.get("linkedin_url")})
    for pr in profiles:
        if any(p["who"] == pr["name"] for p in pool):
            continue
        pool.append({"who": pr["name"], "channel": "linkedin", "email": None,
                     "kind": classify_kind(pr),
                     "identification": pr.get("identification", "weak"),
                     "weak_reason": pr.get("weak_reason"),
                     "mention": pr.get("mention"),
                     "salutation": pr.get("salutation"),
                     "headline": pr.get("headline"), "url": pr.get("url")})

    # The role with the most distinctive match claims its person first. Taking the
    # applications in fit order let a generic title take the one profile that named
    # a specific team, and left the role that team actually posts for with a
    # stranger.
    ordered = sorted(entries, key=lambda e: -max(
        [relevance(p, e[1].read_record().get("role", "")) for p in pool] or [0]))

    out, spent = {}, set()
    for _row, job in ordered:
        role = job.read_record().get("role", "")
        free = [(i, p) for i, p in enumerate(pool) if i not in spent]
        if not free:
            out[job.name] = None
            continue
        # Two engineers in a row, then a recruiter. Exhausting the engineers first
        # gave one company seven engineer approaches and left both its recruiters
        # unused; a company that sees a mix reads as a person applying rather than a
        # script working through a list.
        assigned = [p for p in out.values() if p]
        engineers = sum(1 for p in assigned if p["kind"] == "engineer")
        want_recruiter = (engineers >= 2
                          and not any(p["kind"] != "engineer" for p in assigned)
                          and any(p["kind"] != "engineer" for _i, p in free))
        i, pick = min(free, key=lambda ip: (
            0 if ip[1].get("identification") == "strong" else 1,
            -relevance(ip[1], role),
            # Two independent sources agreeing on one person outrank one. A profile
            # and a commit address for the same human confirm each other: the
            # address is real and the profile says where they work today.
            -sum(1 for k in ("url", "email") if ip[1].get(k)),
            (ip[1]["kind"] == "engineer") if want_recruiter
            else (ip[1]["kind"] != "engineer"),
            ip[1].get("channel") != "email",
            ip[0]))
        spent.add(i)
        out[job.name] = pick
    short = len(entries) - len(spent)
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

    failures, unassigned = [], []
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
        merge_profiles(company, contacts, profiles)
        assignments, pool = assign_contacts(company, entries, profiles, contacts)

        covers = [j.name for _r, j in entries]
        record.setdefault("outreach", {})
        record["outreach"]["targets"] = contacts
        record["outreach"]["linkedin_search_url"] = linkedin_people_url(
            company, lead_row["title"])
        record["outreach"]["covers_applications"] = covers
        record["outreach"]["is_lead_for_company"] = True
        lead_job.write_record(record)

        # The roster is who is SPOKEN FOR, not everyone found. A name printed beside
        # the word "unassigned" is a person with no message written for them, which
        # is the state this repo now refuses to ship.
        roster = [{"who": p["who"], "channel": p["channel"], "kind": p["kind"],
                   "assigned_to": folder}
                  for folder, p in sorted(assignments.items()) if p]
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
            # A draft that could not be finished is a failure, not a quiet skip. The
            # return code was being discarded, so an unwritable message looked
            # exactly like a written one.
            proc = subprocess.run([sys.executable,
                                   os.path.join(ROOT, "scripts", "outreach.py"),
                                   "--job", other.name],
                                  capture_output=True, text=True, cwd=ROOT)
            if proc.returncode != 0:
                print(f"  FAILED  {other.name}\n      "
                      f"{(proc.stderr or proc.stdout).strip()[:300]}")
                failures.append(other.name)

        kind = contacts[0]["verification"]
        print(f"  {company:<28} lead: {lead_row['title'][:38]:<40} "
              f"{len(contacts)} contact(s), {kind}")
        if len(entries) > 1:
            print(f"      covers {len(entries)} applications at this company")
        idle = [p["who"] for p in pool
                if not any(a and a["who"] == p["who"] for a in assignments.values())]
        if idle:
            print(f"      no application left for {', '.join(idle)}; write them a "
                  f"message or take them out of content/linkedin-profiles.yaml")
            unassigned.extend((company, w) for w in idle)

    if unassigned:
        print(f"\n{len(unassigned)} person(s) recorded with nothing written for them:")
        for company, who in unassigned:
            print(f"  {company:<24} {who}")
    if failures:
        print(f"\n{len(failures)} draft(s) could not be finished")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
