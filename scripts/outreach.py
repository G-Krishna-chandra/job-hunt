#!/usr/bin/env python3
"""
Write the outreach draft for one application: ONE finished message to ONE person.

    python scripts/outreach.py --job "NVIDIA - Software Engineering Intern, Dynamo"

Each folder carries the message for the person assigned to it and nobody else. A
folder that printed a full email for every contact at the company invited exactly
the mistake the assignment exists to prevent: two applications at ByteDance both
showed Guangming's and Harsha's addresses, so either could be written to twice.
Others at the company appear as names in a roster table, with no body to copy.

Nothing here is a template with a slot left in it. A note that ships with [NAME] in
it is not a finished message, it is homework; the message is built from the profile
this repo actually recorded, and an engineer profile with no recorded hook fails the
build rather than emitting a bracket.

A recruiter gets a different message from an engineer, and it does not try to name
their work. A recruiter's public headline says what they recruit for, not what they
built, so a sentence complimenting it reads as a mail merge that found a field.

The messages are held to the standard the cover letters are, and the humanizer skill
at ~/.claude/skills/humanizer/SKILL.md was run over each template's draft: no
negative parallelism, no rule of three, no closing aphorism, no promotional
adjectives, no em dashes, and sentence lengths that vary.

Send order: apply first, then send. An email that arrives before the application asks
the reader to do the work of finding you.

Two refusals. A pattern address is a hypothesis about a company's format and is never
presented as a target; HUNTER_API_KEY is not set, so nothing pattern derived is
verified. And LinkedIn is never fetched: what is emitted is a URL the user opens and a
string he can paste.
"""
import argparse
import os
import re
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import profile_paths

CONFIRMED = ("confirmed", "hunter verified")
NOTE_CAP = 300

# Written out per tag rather than assembled from fragments, so the rhythm is a
# person's. Every figure carries the condition it was measured under.
#
# `recruiter_line` is the same work said plainly. An Intern Program Manager does not
# need to know the ceiling was the sequence slot count; she needs one sentence that
# places the candidate. Sending her the engineer's paragraph buries the only thing
# she can act on, which is that an application exists.
# Two sentences of evidence: what was measured, and the one thing that was not
# expected. The long version was a credential dump, and the detail it dumped is in
# the repo anyway, where a reader who cares can go at their own speed.
#
# `note` and `short_note` are the LinkedIn forms, which live under a 300 character
# cap. `recruiter_line` is the same work said plainly, because an Intern Program
# Manager does not need the sequence slot count; she needs one sentence that places
# the candidate.
HOOKS = {
    "ai_ml": {
        "subject": "serving an 8B next to a 35B MoE on one GPU",
        "note": "I took an 8B serving tier from 11.1 to 172.7 tok/s at 16-way "
                "concurrency. The wall turned out to be the sequence slot count.",
        "short_note": "I took an 8B serving tier from 11.1 to 172.7 tok/s at 16-way "
                      "concurrency.",
        "recruiter_line": "I work on LLM inference; the last thing I did took an 8B "
                          "serving tier from 11.1 to 172.7 tokens a second.",
        # Named as the internship because that is what it was: the vLLM benchmark
        # sits under the Rite Software entry, June 2026 to now. The C++17 runtime
        # below does NOT say so, because that one is his own project.
        "body": ("Benchmarked an 8B serving tier from 11.1 to 172.7 tok/s on a "
                 "DGX Spark during my internship this summer, and the ceiling "
                 "turned out to be sequence slots rather than memory."),
    },
    "systems": {
        "subject": "a GGUF runtime in C++17, and what profiling said",
        "note": "I built a GGUF inference runtime in C++17 with Metal kernels and a "
                "paged KV cache, checked layer by layer against llama.cpp.",
        "short_note": "I wrote a GGUF inference runtime in C++17, checked against "
                      "llama.cpp.",
        "recruiter_line": "I work close to the metal. I wrote an LLM inference "
                          "runtime in C++17 and checked it against llama.cpp layer "
                          "by layer.",
        "body": ("Profiled my own C++17 inference runtime and found fusion and "
                 "dispatch reduction both negligible, with batching the only lever "
                 "that moved anything, 2.4x to batch 32."),
    },
    "fullstack": {
        "subject": "an API gateway where logging stays off the response path",
        # Both carry the figure. A note whose evidence is qualitative gives
        # the reader nothing to weigh, and every other tag's does.
        "note": "I built a system that turns ERP requirement matrices into "
                "1,778 addressable units of work, each traceable to its "
                "source row.",
        "short_note": "I turned ERP requirement matrices into 1,778 "
                      "addressable units of work.",
        "recruiter_line": "I build backends. The last one was a FastAPI gateway "
                          "where a single key authenticates every call behind it.",
        "body": ("Built a system during my internship this summer that turns ERP "
                 "requirement matrices into 1,778 addressable units of work, and "
                 "keeping each one traceable to its source row was harder than the "
                 "parsing."),
    },
}
TEMPLATE_STAMP_PREFIX = "<!-- outreach-template "


def template_fingerprint():
    """-> a short hash of everything that decides the prose.

    A draft on disk is not regenerated when a template changes; it just sits there
    reading fine. That is the failure this exists to catch, and it is the hardest
    kind to notice by eye, because stale prose is still good prose. Hashing the
    source of the message builders means a template edit invalidates every draft
    without anyone having to remember to bump a number.

    Scoped to what produces the words: the hooks and the six functions that assemble
    a message. A change to the roster table or the search-again footer does not
    invalidate a draft, because neither is prose the user sends.
    """
    import hashlib
    import inspect
    parts = [repr(sorted((k, sorted(v.items())) for k, v in HOOKS.items()))]
    for fn in (engineer_email, recruiter_email, engineer_note, recruiter_note,
               build_message, applied_line, applied_line_note, assemble,
               with_evidence):
        parts.append(inspect.getsource(fn))
    return hashlib.sha256("".join(parts).encode("utf-8")).hexdigest()[:12]


def _who():
    """The person this profile is for. A hardcoded name here signed one person's
    letters with another person's identity."""
    import profile_paths
    return (profile_paths.load_facts().get("person") or {})


def _signature():
    """Name then address, or just the name when no address is recorded."""
    who = _who()
    name = who.get("full_name") or "Me"
    return name + (f"\n{who['email']}" if who.get("email") else "")


def _first_name():
    return (_who().get("full_name") or "Me").split()[0]


def _proof():
    repo = (_who().get("github") or "").rstrip("/").replace("https://", "")
    return f"Repo is {repo}." if repo else ""

GENERIC_TITLE = {"intern", "internship", "summer", "fall", "spring", "winter",
                 "2026", "2027", "co-op", "coop", "associate", "program", "new",
                 "grad", "graduate", "i", "ii", "iii", "senior", "staff", "junior"}


class Unfinished(Exception):
    """A message could not be finished from what the repo records.

    Raised rather than papered over with a bracket. The two cures are both cheap:
    write the person's hook into content/linkedin-profiles.yaml, or take them out of
    it. Emitting [NAME] is neither.
    """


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
    """-> the LinkedIn company slug, declared where the derived one is wrong.

    Deriving it from the name is right for most employers and actively wrong for the
    ambiguous ones, which are exactly the ones a fallback search is needed for. "Rho"
    derives to /company/rho, which is a different organisation; this employer is
    /company/rhobusiness. Sending the user to a competitor's people page when their
    first contact does not answer is worse than sending him nowhere.
    """
    import application
    declared = (application.load_config().get("outreach", {})
                .get("company_slugs") or {})
    if company in declared:
        return declared[company]
    return re.sub(r"[^a-z0-9]+", "-", company.lower()).strip("-")


def first_name(person):
    """What to open with.

    The first token is not always the given name: in many naming orders the family
    name comes first and the person is addressed by the tokens after it. A profile
    that needs a different salutation declares one, because guessing name order
    from a string is how a first contact opens with the wrong name.
    """
    said = person.get("salutation")
    if said:
        return said
    name = person.get("who") or person.get("name") or ""
    return name.split()[0] if name.split() else "there"


def linkedin_links(company, role):
    """-> (company people URL, paste string)

    The company people page filters to that employer without the numeric company id a
    facet search needs, and its keyword box takes the plain title. The slug is derived
    from the name and is therefore a guess, so the paste string comes too: if the URL
    misses, the search box always works.
    """
    import application
    title = plain_title(role)
    url = (f"https://www.linkedin.com/company/{company_slug(company)}/people/?"
           + urllib.parse.urlencode({"keywords": title}))
    # A bare company name is not always a search. "Rho" returns a Greek letter, a
    # surname and a clinical research firm, so an employer whose name collides
    # declares the words that pin the search to it.
    hint = (application.load_config().get("outreach", {})
            .get("search_hints") or {}).get(company)
    paste = f'"{company}" {hint} {title}' if hint else f'"{company}" {title}'
    return url, paste


def assemble(parts, cap=NOTE_CAP):
    """Join what fits, dropping whole parts from the end.

    Slicing produced a note that stopped mid-word at exactly 300 characters, which is
    worse than a shorter note. Parts are ordered by priority, so the closer goes
    before the metric does and the greeting never goes at all.
    """
    out = ""
    for part in parts:
        candidate = (out + " " + part).strip()
        if len(candidate) > cap:
            break
        out = candidate
    return out


def applied_line_note(role):
    """The applied sentence for a NOTE, with the employer left out.

    A connection note goes to someone who works there, so naming the company back
    to them buys nothing and costs the evidence: "at Royal Bank of Canada" is
    twenty-five characters out of three hundred, and it was the difference between
    a note that carries a number and one that does not.
    """
    kind = "internship" if "intern" in role.lower() else "position"
    return f"I applied for the {plain_title(role)} {kind} this week."


def applied_line(company, role):
    """The sentence that says why this arrived.

    "Internship" only where the posting is one. Regions Bank is hiring a Program
    Associate, and calling that an internship in the first sentence tells the reader
    the note was generated rather than written.
    """
    kind = "internship" if "intern" in role.lower() else "position"
    return f"I applied for the {plain_title(role)} {kind} at {company} this week."


def with_evidence(head, closing, hook, cap, closing_without_evidence=None):
    """Assemble a note that ends on the closing, whatever else has to go.

    THE CLOSING IS BUDGETED FIRST. Assembling front to back spent the cap on the
    evidence and dropped the last part, which left notes ending on a throughput
    figure with nothing to accept: a stranger read a number and had no reason to
    click. So the closing's length is reserved, the evidence is fitted into what is
    left, and the long form gives way to the short one before it gives way to
    nothing.
    """
    # The closing is chosen by what the note ENDS UP SAYING, not by which branch
    # produced it. "I can send the numbers" is only true if a number survived, and
    # two things can remove one: the cap dropping the evidence sentence, and an
    # evidence sentence that carries no figure in the first place. Both were live,
    # and unstated-antecedent caught both.
    fallback = closing_without_evidence or closing
    for evidence in (hook["note"], hook["short_note"], None):
        for close in (closing, fallback):
            room = cap - len(close) - 1
            out = assemble(head + ([evidence] if evidence else []), room)
            if evidence is not None and evidence not in out:
                continue
            return f"{out} {close}".strip()
    return f"{assemble(head, cap - len(fallback) - 1)} {fallback}".strip()


def _mention_cap():
    import tomllib
    with open(profile_paths.config_path(), "rb") as f:
        return tomllib.load(f).get("outreach", {}).get("max_mention_chars", 40)


def engineer_note(company, role, person, hook, cap=NOTE_CAP):
    """A LinkedIn note to one named engineer, finished, ending on a reason to accept.

    The opening names what the profile actually showed, written as a phrase by hand
    in content/contacts.yaml. Splicing the raw headline in produced "I came across
    your profile and the talent acquisition in tech at bytedance", which is a
    template slot with a job title dropped into it.
    """
    mention = (person.get("mention") or "").strip()
    cap_chars = _mention_cap()
    if mention and len(mention) > cap_chars:
        raise Unfinished(
            f"{person.get('who') or person.get('name')} has a {len(mention)} "
            f"character mention, over the {cap_chars} character cap. The mention "
            f"proves the profile was read; the metric is what earns the accept, and "
            f"a long mention is what pushes the metric out of the note. Shorten it "
            f"or move the detail into the email.")
    if not mention:
        raise Unfinished(
            f"{person.get('who') or person.get('name')} has no `mention` in "
            f"content/contacts.yaml, so there is nothing true to open with. "
            f"Write one, or take the person out of the file.")
    head = [f"Hi {first_name(person)}, your profile came up while I was reading "
            f"about {mention}.",
            applied_line_note(role)]
    # A note that ends on a throughput figure leaves the reader with a fact and no
    # move. What earns an accept is a small, specific thing to say yes to.
    return with_evidence(head, "Would you be open to a short conversation?",
                         hook, cap,
                         "Would you be open to a short conversation?")


def recruiter_note(company, role, person, hook, cap=NOTE_CAP):
    """A LinkedIn note to a recruiter. It never names their work.

    A recruiter's headline says what they hire for. Complimenting it reads as a mail
    merge that found a field, and it spends the note's only 300 characters on
    something the reader already knows. What she can act on is that an application
    exists, roughly who sent it, and an offer that saves her a step.
    """
    head = [f"Hi {first_name(person)}, {applied_line_note(role)}",
            hook["recruiter_line"]]
    # "a copy ... I can send one" never said a copy of WHAT. The reader had to infer
    # resume from context, and a sentence whose object has to be guessed is not an
    # offer. Both halves name the thing now.
    # A reason to accept, not a fact left hanging. The offer alone gave her nothing
    # to say yes to; the question does, and the resume stays attached to it so a yes
    # costs her one line.
    closing = ("Would a short conversation be useful? I can send my resume over "
               "either way.")
    room = cap - len(closing) - 1
    return f"{assemble(head, room)} {closing}".strip()


def recruiter_email(company, role, person, hook):
    """Short, no benchmark, and no grounded question.

    The engineer template ends on a question about the reader's own work. A recruiter
    has no public work to ground one in, and a kernel question sent to University
    Recruiting reads as a mistake, so this ends on the thing a recruiter can actually
    answer: who is running the hiring. One ask, with the offer attached to it rather
    than stacked beside it.

    The full name signs a recruiter's copy, because she reads it next to an
    application that carries the full name.
    """
    return (
        f"Subject: Applied for {role[:56]}\n"
        f"\n"
        f"Hi {first_name(person)},\n"
        f"\n"
        f"I applied for the {role} position at {company} this week and wanted to "
        f"flag it in case that helps it get looked at.\n"
        f"\n"
        f"{hook['recruiter_line']}\n"
        f"\n"
        f"Who is running hiring for this req on your side? I can send my resume "
        f"to the right person, and I would welcome a short conversation if that is "
        f"useful to you.\n"
        f"\n"
        f"{_signature()}\n"
    )


def engineer_email(company, role, person, hook):
    """A finished email to one engineer, ending on one answerable question.

    Four things this template refuses to do, each of them something the previous one
    did. It does not say a name "came up in the commit log" without saying what the
    person worked on, because naming a repo and not a contribution is a form letter
    with a variable in it. It does not dump the whole benchmark. It does not stack a
    meeting request on top of a referral request and escalate between them. And it
    does not close on "assuming the work looks solid to you", which hands the reader
    a job they did not take.

    What is left is one ask, and it is a question they can answer in two sentences.
    """
    who = person.get("who") or person.get("name")
    contribution = (person.get("contribution") or "").strip()
    question = (person.get("question") or "").strip()
    if not contribution:
        raise Unfinished(
            f"{who} has no `contribution` in content/contacts.yaml. Naming the repo "
            f"without naming what they did is the line this template dropped; write "
            f"the contribution or take the person out of the file.")
    # Not everyone has public code. A quant fund's engineers have none at all, and
    # claiming to have read something that does not exist is worse than saying
    # plainly how their name was found.
    applied = applied_line(company, role)
    # Joined rather than stacked: "I have been reading X." then "I applied for Y."
    # opens two sentences running on the same word, and the paragraph after it used
    # to start on a third.
    tail = applied[0].lower() + applied[1:]
    tail = tail.replace("i applied for", "after applying for", 1)
    opener = (f"I have been reading {contribution}, {tail}"
              if person.get("read")
              else f"Your name came up while I was looking for who works on "
                   f"{contribution}, {tail}")
    if not question:
        raise Unfinished(
            f"{who} has no `question` in content/contacts.yaml. Every email ends on "
            f"one question the reader can answer in two sentences, and a generated "
            f"question would be a guess about their work.")
    hinge = ("One thing I could not tell from the code:" if person.get("read")
             else "One thing the posting left me wondering:")
    return (
        f"Subject: {person.get('subject') or hook['subject']}\n"
        f"\n"
        f"Hi {first_name(person)},\n"
        f"\n"
        f"{opener}\n"
        f"\n"
        f"{hook['body']}\n"
        f"\n"
        f"{hinge} {question} A short call works too, if that is easier than "
        f"typing it out.\n"
        f"\n"
        f"{_first_name()}\n"
        f"{_who().get('email', '')}\n"
    )


def build_message(company, role, person, hook):
    """The one message for the one assigned person. -> (heading, body, fenced)

    Four combinations, and the kind decides the register before the channel decides
    the length. `fenced` says whether the body is a block to copy whole.
    """
    recruiter = person.get("kind") == "recruiter"
    if person.get("channel") == "email":
        body = (recruiter_email if recruiter else engineer_email)(
            company, role, person, hook)
        return (f"Email to {person.get('who')} <{person.get('email')}>",
                body.rstrip(), True)
    note = (recruiter_note if recruiter else engineer_note)(
        company, role, person, hook)
    label = "recruiter note" if recruiter else "note"
    return (f"LinkedIn {label} for {person.get('who')} "
            f"({len(note)} of {NOTE_CAP} char cap)", note, False)


# ONLY a Hunter-verified address. A commit author field proves a string was
# configured in git, not that the mailbox exists now; three addresses that carried
# the old label bounced, and a bounce costs sender reputation on every later send.
SEND_READY = ("verified",)


def render(job, record):
    company = record.get("company", "")
    role = record.get("role", "")
    primary = (record.get("classification") or {}).get("primary") or "systems"
    hook = HOOKS.get(primary, HOOKS["systems"])
    url, paste = linkedin_links(company, role)
    out_rec = record.get("outreach") or {}
    people = out_rec.get("assigned_contacts") or []
    roster = out_rec.get("company_roster") or []
    mine = {p.get("who") for p in people}

    out = []
    add = out.append
    add(f"# Outreach: {company} ({role})")
    add("")

    if not people:
        add("## Nobody assigned")
        add("")
        add(f"Everyone recorded for {company} is spoken for by another application, "
            f"and nobody receives a second approach. Add people to "
            f"`content/contacts.yaml` and re-run `scripts/outreach_build.py --all`, "
            f"or apply here without outreach.")
        add("")
    else:
        add(f"## Your {len(people)} contacts for this application")
        add("")
        add("| Person | Kind | Reach at | Status |")
        add("|---|---|---|---|")
        for p in people:
            reach = p.get("email") or p.get("url") or "no route recorded"
            if p.get("channel") == "email":
                status = ("send-ready" if p.get("verification") in SEND_READY
                          else "GUESS, do not send yet")
            else:
                status = "LinkedIn note"
            add(f"| {p.get('who')} | {p.get('kind')} | {reach} | {status} |")
        add("")
        warn = [p for p in people if p.get("identification") == "weak"
                or p.get("location_note")
                or (p.get("channel") == "email"
                    and p.get("verification") not in SEND_READY)]
        if warn:
            add("Before you send:")
            add("")
            for p in warn:
                if p.get("identification") == "weak":
                    add(f"- **{p['who']}, confirm this is the right person.** "
                        f"{p.get('weak_reason','')} Open the profile and check they "
                        f"still list {company}.")
                if p.get("location_note"):
                    add(f"- **{p['who']} is in {p.get('location')}, and this posting "
                        f"is not.** {p['location_note']}")
                if (p.get("channel") == "email"
                        and p.get("verification") not in SEND_READY):
                    add(f"- **{p['who']}'s address is a guess.** {p.get('why','')} "
                        f"Confirm it by hand or reach them another way; a bounced "
                        f"first contact is worse than no contact.")
            add("")

    add("**Send order:** apply first, then send. An email that arrives before the "
        "application asks the reader to do the work of finding you.")
    add("**Send:** Tue-Thu morning Pacific, one to one from the user's own address. "
        "No mail merge, no auto-send.")
    add("**One approach each.** Nobody in this file hears from you twice, and nobody "
        "here appears in another folder.")
    add("**Follow up:** twice, 5 to 7 days after sending and again 10 to 14 days "
        "after, both replying into the same thread so the original sits under it, "
        "then stop. Roughly 42 percent of replies come after a first email rather "
        "than to it, which is why the second exists; a third is not persistence. "
        "`make due` lists what is owed.")
    add("")

    for p in people:
        heading, body, fenced = build_message(company, role, p, hook)
        add(f"## {heading}")
        add("")
        if fenced:
            add("```")
            add(body)
            add("```")
        else:
            add(body)
        add("")

    others = [r for r in roster if r.get("who") not in mine]
    if others:
        add(f"## Already spoken for at {company}")
        add("")
        add("Names only. Each message lives in the folder it was written for, so "
            "there is nothing here to copy by mistake.")
        add("")
        add("| Person | Kind | Channel | Assigned to |")
        add("|---|---|---|---|")
        for r in others:
            add(f"| {r['who']} | {r['kind']} | {r['channel']} | "
                f"{r.get('assigned_to') or 'nobody'} |")
        add("")

    add("## If one of these does not work out")
    add("")
    add(f"Search again rather than writing to someone in the table above. Nothing "
        f"here fetched linkedin.com; these are a URL to open and a string to paste. "
        f"An indexed snippet goes stale, so confirm the person still lists {company}, "
        f"and a search hit is not a team assignment.")
    add("")
    add(f"    {url}")
    add("")
    add(f"    {paste}")
    add("")
    add("Record whoever you find in `content/contacts.yaml`, then re-run "
        "`scripts/outreach_build.py --all`. An engineer with no `contribution` and "
        "`question`, or no `mention`, fails the build instead of shipping a blank.")
    add("")
    add(TEMPLATE_STAMP_PREFIX + template_fingerprint() + " -->")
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
    try:
        text = render(job, record)
    except Unfinished as exc:
        raise SystemExit(f"unfinished-message: {exc}")
    if args.print:
        sys.stdout.write(text)
        return 0
    with open(job.outreach, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"wrote {job.rel(job.outreach)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
