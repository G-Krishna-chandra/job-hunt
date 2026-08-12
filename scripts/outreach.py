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

CONFIRMED = ("confirmed", "hunter verified")
NOTE_CAP = 300

# Written out per tag rather than assembled from fragments, so the rhythm is a
# person's. Every figure carries the condition it was measured under.
#
# `recruiter_line` is the same work said plainly. An Intern Program Manager does not
# need to know the ceiling was the sequence slot count; she needs one sentence that
# places the candidate. Sending her the engineer's paragraph buries the only thing
# she can act on, which is that an application exists.
HOOKS = {
    "ai_ml": {
        "subject": "took an 8B serving tier from 11.1 to 172.7 tok/s",
        "note": "I took an 8B serving tier from 11.1 to 172.7 tok/s at 16-way "
                "concurrency. The wall turned out to be the sequence slot count.",
        "short_note": "I took an 8B serving tier from 11.1 to 172.7 tok/s at 16-way concurrency.",
        "recruiter_line": "I work on LLM inference; the last thing I did took an 8B "
                          "serving tier from 11.1 to 172.7 tokens a second.",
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
        "short_note": "I wrote a GGUF inference runtime in C++17, checked against llama.cpp.",
        "recruiter_line": "I work close to the metal. I wrote an LLM inference "
                          "runtime in C++17 and checked it against llama.cpp layer "
                          "by layer.",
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
        "short_note": "I shipped a FastAPI gateway where one key authenticates every call behind it.",
        "recruiter_line": "I build backends. The last one was a FastAPI gateway "
                          "where a single key authenticates every call behind it.",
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
    return re.sub(r"[^a-z0-9]+", "-", company.lower()).strip("-")


def first_name(person):
    """What to open with.

    The first token is not always the given name: a three token name is addressed as Jing
    Wen. A profile that needs a different salutation declares one, because guessing
    name order from a string is how a first contact opens with the wrong name.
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
    title = plain_title(role)
    url = (f"https://www.linkedin.com/company/{company_slug(company)}/people/?"
           + urllib.parse.urlencode({"keywords": title}))
    return url, f'"{company}" {title}'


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


def applied_line(company, role):
    """The sentence that says why this arrived.

    "Internship" only where the posting is one. Regions Bank is hiring a Program
    Associate, and calling that an internship in the first sentence tells the reader
    the note was generated rather than written.
    """
    kind = "internship" if "intern" in role.lower() else "position"
    return f"I applied for the {plain_title(role)} {kind} at {company} this week."


def with_evidence(head, hook, tail, cap):
    """Assemble a note that keeps the proof in it.

    The evidence sentence is the whole reason a stranger reads past the greeting, and
    it was the part the cap dropped: a long opening left one contact a note saying
    only that the user had applied. So the short form is tried before the sentence is
    given up on.
    """
    for evidence in (hook["note"], hook["short_note"]):
        out = assemble(head + [evidence] + tail, cap)
        if evidence in out:
            return out
    return assemble(head + tail, cap)


def engineer_note(company, role, person, hook, cap=NOTE_CAP):
    """A LinkedIn note to one named engineer, finished.

    The opening names what the profile actually showed, written as a phrase by hand
    in content/linkedin-profiles.yaml. Splicing the raw headline in produced "I came
    across your profile and the talent acquisition in tech at bytedance", which is a
    template slot with a job title dropped into it.
    """
    mention = (person.get("mention") or "").strip()
    if not mention:
        raise Unfinished(
            f"{person.get('who') or person.get('name')} has no `mention` in "
            f"content/linkedin-profiles.yaml, so there is nothing true to open with. "
            f"Write one, or take the profile out of the file.")
    opener = (f"Hi {first_name(person)}, your profile came up while I was reading "
              f"about {mention}.")
    return with_evidence([opener, applied_line(company, role)], hook,
                         ["Happy to send the repo over."], cap)


def recruiter_note(company, role, person, hook, cap=NOTE_CAP):
    """A LinkedIn note to a recruiter. It never names their work.

    A recruiter's headline says what they hire for. Complimenting it reads as a mail
    merge that found a field, and it spends the note's only 300 characters on
    something the reader already knows. What she can act on is that an application
    exists, roughly who sent it, and an offer that saves her a step.
    """
    return assemble([
        f"Hi {first_name(person)}, {applied_line(company, role)}",
        hook["recruiter_line"],
        "If a copy in your inbox is easier than the portal, I can send one.",
    ], cap)


def recruiter_email(company, role, person, hook):
    """Short, and no artifact dump. A recruiter is not the audience for a benchmark."""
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
        f"If it is useful I can send a resume straight over. Thanks for your time.\n"
        f"\n"
        f"Your Full Name\n"
        f"you@example.edu\n"
    )


def engineer_email(company, role, person, hook):
    """A finished email to one engineer, with nothing left to fill in but judgment."""
    source = person.get("source", "")
    if "github commit author" in source:
        repo = source.split(",")[-1].strip()
        opener = (f"Your name came up in the {repo} commit log while I was reading "
                  f"how the runtime side of it is put together.")
    elif person.get("mention"):
        opener = (f"Your profile came up while I was reading about "
                  f"{person['mention']}.")
    else:
        raise Unfinished(
            f"{person.get('who') or person.get('name')} has neither a commit log to "
            f"cite nor a `mention`, so the opening sentence would be invented.")
    return (
        f"Subject: {role[:58]} applicant, {hook['subject']}\n"
        f"\n"
        f"Hi {first_name(person)},\n"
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


def message_for(record):
    """The assigned person's finished message as one string, or "". For the workbook,
    which links to this file rather than carrying a body in a cell."""
    assigned = (record.get("outreach") or {}).get("assigned_contact")
    if not assigned:
        return ""
    primary = (record.get("classification") or {}).get("primary") or "systems"
    _h, body, _f = build_message(record.get("company", ""), record.get("role", ""),
                                 assigned, HOOKS.get(primary, HOOKS["systems"]))
    return body


def render(job, record):
    company = record.get("company", "")
    role = record.get("role", "")
    primary = (record.get("classification") or {}).get("primary") or "systems"
    hook = HOOKS.get(primary, HOOKS["systems"])
    url, paste = linkedin_links(company, role)
    assigned = (record.get("outreach") or {}).get("assigned_contact")
    roster = (record.get("outreach") or {}).get("company_roster") or []

    out = []
    add = out.append
    add(f"# Outreach: {company} ({role})")
    add("")

    if not assigned:
        add("## No contact assigned")
        add("")
        add(f"Everyone found at {company} is already spoken for by another "
            f"application, and nobody receives a second approach. Either find one "
            f"more person and record them in `content/linkedin-profiles.yaml`, or "
            f"apply here without outreach.")
        add("")
    else:
        who = assigned.get("who")
        kind = assigned.get("kind", "engineer")
        chan = assigned.get("channel")
        add(f"## Write to {who}")
        add("")
        add(f"**{kind}**, reach on **{chan}**. {who} receives this one approach and "
            f"no other, whatever else you applied to at {company}.")
        if assigned.get("url"):
            add(f"Profile: {assigned['url']}")
        if assigned.get("email"):
            add(f"Address: {assigned['email']} ({assigned.get('why', '')})")
        if assigned.get("identification") == "weak":
            add("")
            add(f"**Confirm this is the right person before you send.** "
                f"{assigned.get('weak_reason', '')} Open the profile and check they "
                f"still list {company}.")
        add("")

    add("**Send order:** apply first, then send. An email that arrives before the "
        "application asks the reader to do the work of finding you.")
    add("**Send:** Tue-Thu morning Pacific, one to one from the user's own address. "
        "No mail merge, no auto-send.")
    add("**Follow up:** once, 5 to 7 days after sending, then stop. `make due` lists "
        "what is due.")
    add("")

    if assigned:
        heading, body, fenced = build_message(company, role, assigned, hook)
        add(f"## {heading}")
        add("")
        if fenced:
            add("```")
            add(body)
            add("```")
        else:
            add(body)
        add("")

    others = [r for r in roster if r.get("who") != (assigned or {}).get("who")]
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

    add("## If the assignment does not work out")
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
    add("Record whoever you find in `content/linkedin-profiles.yaml` with a `mention` "
        "phrase, then re-run `scripts/outreach_build.py --all`. A profile with no "
        "mention fails the build instead of shipping a note with a blank in it.")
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
