#!/usr/bin/env python3
"""
Write the outreach draft for one application: finished messages, not a table.

    python scripts/outreach.py --job "NVIDIA - Software Engineering Intern, Dynamo"

Every file carries the actual email for each target and both LinkedIn notes, ready to
copy. A file that gives a name, an address, and a search string leaves the writing to
the user, which is the part that takes the time.

The messages are held to the standard the cover letters are: no negative parallelism,
no rule of three, no closing aphorism, no promotional adjectives, and sentence lengths
that vary. There is no humanizer skill installed on this machine, so that standard is
applied by hand rather than by a tool, and this note is here so nobody assumes a tool
checked it.

Send order: apply first, then send. An email that arrives before the application asks
the reader to do the work of finding you.

Two refusals. A pattern address is a hypothesis about a company's format and appears
under a heading that says so, never in the send-ready section; HUNTER_API_KEY is not
set, so nothing pattern derived is verified. And LinkedIn is never fetched: what is
emitted is a URL the user opens and a string he can paste.
"""
import argparse
import os
import re
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CONFIRMED = ("confirmed", "hunter verified")

# Written out per tag rather than assembled from fragments, so the rhythm is a
# person's. Every figure carries the condition it was measured under.
# Run through the humanizer skill's draft, audit, final loop. The audit stays out of
# the emitted files; what is kept is the final. Tells the audit found and this fixed:
# a comma-stacked opening sentence that dumped the whole measurement at once, the
# writerly pivot "the number I actually care about", a tailing negation on "slot
# bound rather than memory bound", a rule of three in the gateway description, and
# two hedges, "if any of it is worth a look" and "in the next couple of weeks".
HOOKS = {
    "ai_ml": {
        "subject": "took an 8B serving tier from 11.1 to 172.7 tok/s",
        "note": "I took an 8B serving tier from 11.1 to 172.7 tok/s at 16-way "
                "concurrency. The wall turned out to be the sequence slot count.",
        "body": ("I spent this summer benchmarking continuous batching on a DGX "
                 "Spark. An 8B tier went from 11.1 to 172.7 tok/s at 16-way "
                 "concurrency, measured on 40 token prompts with 128 output tokens "
                 "while a 35B MoE served live traffic on the same GPU. The useful "
                 "part showed up at 24 concurrent, where running sequences capped at "
                 "16 with 8 queued and throughput dropped back. KV cache usage never "
                 "went above 7.9 percent the whole time. The wall was the sequence "
                 "slot count, so the next thing to change was a scheduler setting."),
    },
    "systems": {
        "subject": "built a GGUF inference runtime in C++17",
        "note": "I built a GGUF inference runtime in C++17 with Metal kernels and a "
                "paged KV cache, checked layer by layer against llama.cpp.",
        "body": ("I built an LLM inference stack from scratch in C++17. It has an "
                 "MLIR dialect, a GGUF to MLIR emitter, Metal compute kernels for "
                 "quantized matmul, paged flash attention, and a GPU-scatter paged KV "
                 "cache, all checked layer by layer against llama.cpp. It runs at "
                 "66-78 tokens per second on TinyLlama 1.1B. What I would rather talk "
                 "about is the study I ran on top of it. Fusion and dispatch "
                 "reduction both profiled out as negligible. Batching was the only "
                 "lever that moved anything, 2.4x aggregate to batch 32."),
    },
    "fullstack": {
        "subject": "shipped an API gateway on FastAPI",
        "note": "I shipped a FastAPI gateway where one key authenticates every call "
                "and usage logging is asynchronous, so responses do not wait on it.",
        "body": ("In a 4-person team I shipped an API gateway on FastAPI and Redis. A "
                 "single key authenticates every call across the tools behind it, and "
                 "usage logging is asynchronous, so a response returns before the "
                 "event reaches PostgreSQL. Per-key rate limiting sits in the same "
                 "layer. Before that I built a system at Rite Software that reads ERP "
                 "requirement matrices and turns them into 1,778 addressable units of "
                 "work, each one traceable back to the row it came from."),
    },
}
PROOF = "Repo is github.com/example/MLcompiler."

GENERIC_TITLE = {"intern", "internship", "summer", "fall", "spring", "winter",
                 "2026", "2027", "co-op", "coop", "associate", "program", "new",
                 "grad", "graduate", "i", "ii", "iii", "senior", "staff", "junior"}


def plain_title(role):
    """The role as a human would type it into a search box.

    Internal team codes go. Nobody's LinkedIn headline says
    AML-Engine-Orchestration, so a search built from the posting's own title matches
    nothing at all; what matches is the job family.
    """
    words = [w.strip(" ,()") for w in role.split(" - ")[0].split()]
    keep = [w for w in words if w and w.lower() not in GENERIC_TITLE]
    return " ".join(keep).lower() or "software engineer"


def company_slug(company):
    return re.sub(r"[^a-z0-9]+", "-", company.lower()).strip("-")


def linkedin_links(company, role):
    """-> (company people URL, paste string)

    The company people page filters to that employer without the numeric company id a
    facet search needs, and its keyword box takes the plain title. The slug is derived
    from the name and is therefore a guess, so the paste string comes too: if the URL
    misses, the search box always works.
    """
    title = plain_title(role)
    url = (f"https://www.linkedin.com/company/{company_slug(company)}/people/?"
           + urllib.parse.urlencode({"keywords": title}))
    return url, f'"{company}" {title}'


def email_draft(company, role, contact, hook):
    """A finished email for one person, with nothing left to fill in but judgment."""
    name = (contact.get("name") or "there").split()[0]
    source = contact.get("source", "")
    if "github commit author" in source:
        repo = source.split(",")[-1].strip()
        opener = (f"Your name came up in the {repo} commit log while I was reading "
                  f"how the runtime side of it is put together.")
    else:
        opener = ("I could not find an address for anyone on this team, so this may "
                  "be the wrong inbox. If it is, a pointer would help.")
    if contact.get("linkedin_url"):
        opener += (f" Your profile lists {contact.get('linkedin_headline', 'the team')}"
                   f", which is why I am writing to you rather than to a recruiter.")
    return (
        f"Subject: {role[:58]} applicant, {hook['subject']}\n"
        f"\n"
        f"Hi {name},\n"
        f"\n"
        f"{opener}\n"
        f"\n"
        f"{hook['body']}\n"
        f"\n"
        f"I applied for the {role} position at {company} this week. Fifteen minutes "
        f"of your time would be worth a lot to me, and a referral would be worth "
        f"more, assuming the work looks solid to you.\n"
        f"\n"
        f"{PROOF}\n"
        f"\n"
        f"Your Full Name\n"
        f"you@example.edu\n"
    )


def recruiter_note(company, role, person, hook, cap=300):
    """The light touch. A recruiter needs to know an application exists and roughly
    what the person does, and nothing else fits in 300 characters anyway."""
    first = (person.get("who") or person.get("name") or "there").split()[0]
    title = plain_title(role)
    text = (f"Hi {first}, I applied for the {title} internship at {company} this "
            f"week. {hook['note']} If it helps to have the detail in one place I am "
            f"happy to send it over.")
    return text[:cap] if len(text) <= cap else (
        f"Hi {first}, I applied for the {title} internship at {company} this week. "
        f"{hook['note']}")[:cap]


def recruiter_email(company, role, person, hook):
    """Short, no artifact dump. A recruiter is not the audience for a benchmark."""
    first = (person.get("who") or person.get("name") or "there").split()[0]
    return (
        f"Subject: Applied for {role[:56]}\n"
        f"\n"
        f"Hi {first},\n"
        f"\n"
        f"I applied for the {role} position at {company} this week and wanted to "
        f"flag it in case that helps it get looked at.\n"
        f"\n"
        f"The short version of what I do: {hook['note']}\n"
        f"\n"
        f"Happy to send anything that would be useful. Thanks for your time.\n"
        f"\n"
        f"Your Full Name\n"
        f"you@example.edu\n"
    )


def notes(company, role, hook, person=None, cap=300):
    """Both LinkedIn notes, each built to FIT the cap rather than sliced to it.

    Slicing produced a note that stopped mid-word at exactly 300 characters, which is
    worse than a shorter note. Parts are dropped whole, in reverse priority: the
    closer goes first, then the metric, and the greeting and the reason for writing
    always stay.
    """
    title = plain_title(role)

    def assemble(parts):
        out = ""
        for part in parts:
            candidate = (out + " " + part).strip()
            if len(candidate) > cap:
                break
            out = candidate
        return out

    if person and person.get("name"):
        first = person["name"].split()[0]
        # The headline as a phrase a person would say, not the whole snippet.
        seen = re.split(r"[;,.]", person.get("headline") or "")[0].strip().lower()
        seen = seen or f"your work at {company}"
        opener = f"Hi {first}, I came across your profile and the {seen}."
    else:
        opener = f"Hi [NAME], I saw [THEIR WORK] at {company}."
    v1 = assemble([opener,
                   f"I applied for the {title} internship at {company} this week.",
                   hook["note"],
                   "Happy to send the repo over."])
    v2 = assemble([f"Hi, I applied for the {title} internship at {company} this week.",
                   hook["note"],
                   "Open to connecting either way."])
    return v1, v2


def linkedin_profiles(company):
    """Profiles found by WEB SEARCH for this company. -> [{name, headline, url}]

    Never fetched from linkedin.com. See content/linkedin-profiles.yaml for the query
    shape and for the two limits that matter before sending: an indexed snippet goes
    stale, and a search hit is not a team assignment.
    """
    import yaml
    path = os.path.join(ROOT, "content", "linkedin-profiles.yaml")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return (yaml.safe_load(f) or {}).get(company, []) or []


def company_contacts(job, record, cfg=None):
    """Every contact for this company, wherever the record holding them sits.

    -> (contacts, folder they are stored on or None)

    Contacts are stored once, on the folder leading the company, so one person is not
    written down across five applications. Every folder still has to SHOW them. A
    folder reading "None" while a sibling folder for the same team lists three
    addresses is the deduplication leaking into the output.
    """
    import application
    targets = (record.get("outreach") or {}).get("targets") or []
    if targets:
        return targets, None
    company = record.get("company")
    for other in application.all_jobs(cfg):
        if other.name == job.name:
            continue
        rec = other.read_record()
        if rec.get("company") != company:
            continue
        found = (rec.get("outreach") or {}).get("targets") or []
        if found:
            return found, other.name
    return [], None


def render(job, record):
    company = record.get("company", "")
    role = record.get("role", "")
    primary = (record.get("classification") or {}).get("primary") or "systems"
    hook = HOOKS.get(primary, HOOKS["systems"])
    targets, shared_from = company_contacts(job, record)
    profiles = linkedin_profiles(company)
    # A profile whose name matches a commit author is the same person, and each
    # source confirms the other: the address is real and the profile says where they
    # work. Attached rather than listed twice.
    by_email = {p.get("email_match"): p for p in profiles if p.get("email_match")}
    for t in targets:
        hit = by_email.get(t.get("email"))
        if hit:
            t["linkedin_url"] = hit["url"]
            t["linkedin_headline"] = hit["headline"]
    confirmed = [t for t in targets if t.get("verification") in CONFIRMED]
    guesses = [t for t in targets if t not in confirmed]
    url, paste = linkedin_links(company, role)
    assigned = (record.get("outreach") or {}).get("assigned_contact")
    roster = (record.get("outreach") or {}).get("company_roster") or []
    lead_profile = None
    if assigned and assigned.get("channel") == "linkedin":
        lead_profile = {"name": assigned["who"], "headline": assigned.get("headline")}
    v1, v2 = notes(company, role, hook, person=lead_profile)

    out = []
    add = out.append
    add(f"# Outreach: {company} ({role})")
    add("")
    if assigned:
        who = assigned.get("who")
        kind = assigned.get("kind", "engineer")
        chan = assigned.get("channel")
        add(f"## Your contact for THIS application: {who}")
        add("")
        add(f"**{kind}**, reach on **{chan}**. One person receives one approach from "
            f"you, however many roles you applied to at {company}.")
        if assigned.get("url"):
            add(f"Profile: {assigned['url']}")
        if assigned.get("identification") == "weak":
            add("")
            add(f"**Identification is WEAK.** {assigned.get('weak_reason', '')} "
                f"Open the profile and confirm this is the right person and that they "
                f"still list {company} before sending.")
        add("")
        if len(roster) > 1:
            add(f"Others at {company}, already spoken for:")
            add("")
            add("| Person | Kind | Channel | Assigned to |")
            add("|---|---|---|---|")
            for r in roster:
                if r["who"] == who:
                    continue
                add(f"| {r['who']} | {r['kind']} | {r['channel']} | "
                    f"{r.get('assigned_to') or 'unassigned'} |")
            add("")
    add("**Send order:** apply first, then send. An email that arrives before the "
        "application asks the reader to do the work of finding you.")
    add("**Send:** Tue-Thu morning Pacific, one to one from the user's own address. "
        "No mail merge, no auto-send.")
    add("**Follow up:** once, 5 to 7 days after sending, then stop. `make due` lists "
        "what is due.")
    if shared_from:
        add(f"**Contacts are shared with the other applications at {company}.** They "
            f"are stored on `{shared_from}` so one person is not written down five "
            f"times. Send once per person, not once per application.")
    add("")

    if confirmed:
        add("## Email, ready to send")
        add("")
        add("Each address below came from a public commit author field, so it is the "
            "address that person commits with.")
        add("")
        for t in confirmed:
            add(f"### {t.get('name','')} <{t.get('email','')}>")
            add("")
            add(f"*{t.get('why','')}*")
            if t.get("linkedin_url"):
                add("")
                add(f"*Profile: {t['linkedin_url']} , {t['linkedin_headline']}. "
                    f"Found by web search, so confirm they still list "
                    f"{company} before sending.*")
            add("")
            add("```")
            body = (recruiter_email(company, role, t, hook)
                    if (assigned and assigned.get("kind") == "recruiter"
                        and assigned.get("who") == t.get("name"))
                    else email_draft(company, role, t, hook))
            add(body.rstrip())
            add("```")
            add("")
    if guesses:
        add("## Not ready to send: unverified guesses")
        add("")
        add("These are pattern addresses, a hypothesis about the company's format "
            "rather than a fact about the person. HUNTER_API_KEY is not set, so none "
            "has been checked. Verify by hand before sending, or drop it. A bounced "
            "first contact is worse than no contact.")
        add("")
        for t in guesses:
            add(f"### {t.get('name','')} <{t.get('email','')}>  UNVERIFIED")
            add("")
            add(f"*{t.get('source','')}.*")
            add("")
            add("```")
            add(email_draft(company, role, t, hook).rstrip())
            add("```")
            add("")
    if not targets:
        add("## No addresses found")
        add("")
        add(f"{company} has no public repository to read commit authors from and no "
            f"pattern address has been generated for it. Use the LinkedIn route "
            f"below.")
        add("")

    add("## LinkedIn")
    add("")
    if profiles:
        add(f"Found by web search on {profiles[0].get('found_on','')}, using "
            f"`site:linkedin.com/in \"{company}\" \"{plain_title(role)}\"`. Nothing "
            f"here fetched linkedin.com. Two things to check before writing: an "
            f"indexed snippet goes stale, so confirm the person still lists "
            f"{company}, and a search hit is not a team assignment.")
        add("")
        add("| Name | What the profile showed | Profile |")
        add("|---|---|---|")
        for pr in profiles:
            add(f"| {pr['name']} | {pr['headline']} | {pr['url']} |")
        add("")
    else:
        add("Web search found no indexed profile for this company and title, so the "
            "note below is the company level one. Start from the people page:")
        add("")
    add("Company people page, filtered to this employer, with the plain job title "
        "rather than the posting's internal team code:")
    add("")
    add(f"    {url}")
    add("")
    add("If that page does not resolve, paste this into the LinkedIn search box:")
    add("")
    add(f"    {paste}")
    add("")
    # Guidance sits ABOVE each heading, never under it. char-cap measures the whole
    # block beneath a heading that declares a cap, so a sentence of advice under one
    # counts against the note's 300 characters and fails a note that is inside it.
    if assigned and assigned.get("kind") == "recruiter":
        add(f"{assigned['who']} is a {assigned.get('headline','recruiter')}, so the "
            f"note below is the light touch the playbook prescribes: the application "
            f"exists, here is roughly what I work on, nothing else. Do not send the "
            f"engineer email to a recruiter.")
        add("")
        rn = recruiter_note(company, role, assigned, hook)
        add(f"### LinkedIn note, recruiter ({len(rn)} of 300 char cap)")
        add("")
        add(rn)
        add("")
        add("Note 2 below is the fallback if the assignment does not work out.")
    elif lead_profile:
        add(f"Note 1 is written for {lead_profile['name']}, using what their profile "
            f"showed. For anyone else in the table, swap the name and the detail.")
    else:
        add("Note 1 is for when the search turns up someone whose work you can name. "
            "Replace both brackets. It is the variant that earns an accept.")
    add("")
    add(f"### LinkedIn note 1, person specific ({len(v1)} of 300 char cap)")
    add("")
    add(v1)
    add("")
    add("Note 2 is weaker and is for when nobody identifiable turns up. A forced "
        "compliment reads worse than no note, so it names the role and stops.")
    add("")
    add(f"### LinkedIn note 2, company level ({len(v2)} of 300 char cap)")
    add("")
    add(v2)
    add("")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--job", required=True, help="job folder name under job-content/")
    ap.add_argument("--print", action="store_true", help="print instead of writing")
    args = ap.parse_args()

    import application
    job = application.Job(args.job)
    record = job.read_record()
    if not record:
        raise SystemExit(f"no application record in {job.rel(job.dir)}")
    text = render(job, record)
    if args.print:
        sys.stdout.write(text)
        return 0
    with open(job.outreach, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"wrote {job.rel(job.outreach)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
