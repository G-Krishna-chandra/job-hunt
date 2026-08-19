#!/usr/bin/env python3
"""
Fetch the application form's questions and draft answers for them.

The questions the user currently answers by improvising into a browser form get
drafted here instead, against the same content library and the same writing rules as
everything else. He pastes. Nothing is submitted, and nothing is filled in for him
that he has not already decided.

    python scripts/application_questions.py --job "NVIDIA - ..."

What each board actually exposes, measured 2026-08-12 rather than assumed:

  Greenhouse  YES. boards-api.greenhouse.io/v1/boards/<token>/jobs/<id>?questions=true
              returns every question with its label, required flag, field type, and
              the answer options for a select. Unauthenticated read.
  Lever       NO. api.lever.co/v0/postings/<token>/<id>?mode=json returns the posting
              and its lists, and carries no form or questions key. The apply form is
              rendered client side. Checked against a live posting.
  Ashby       NO. The posting API returns the posting only.
  Workday     NO. The recruiting API is OAuth scoped to the employer tenant.

Where the board does not expose them, this says so and names the endpoint checked,
rather than emitting an empty section that reads like a form with no questions.

An answer that needs a judgment the user has not made is left as an explicit
unanswered item carrying CONFIRM, which placeholder-marker already refuses to let
render into a resume, so an unresolved one cannot travel further by accident.
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import profile_paths

UA = {"User-Agent": "job-hunt-application-questions"}

# Boards whose apply form is not readable, and the endpoint that was checked, so the
# claim in the emitted file is falsifiable rather than a shrug.
NOT_EXPOSED = {
    "lever": ("api.lever.co/v0/postings/<token>/<id>?mode=json",
              "returns the posting and its lists, with no form or questions key; "
              "the apply form is rendered client side"),
    "ashby": ("api.ashbyhq.com/posting-api/job-board/<org>",
              "returns the posting only"),
    "workday": ("the Workday recruiting API",
                "is OAuth scoped to the employer tenant, so a candidate cannot read it"),
}


def _get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read().decode())


def board_from_posting(job):
    """The board fetch_jd recorded in the posting's own header. -> (board, token)

    A company careers page that embeds Greenhouse never says greenhouse.io in its
    URL, so detecting the board from the host alone answers "unknown" and the form
    goes unread. fetch_jd already had to find the token to fetch the posting at all,
    and it writes it into the header, so the answer is on disk rather than guessable.
    """
    if not os.path.exists(job.jd):
        return None, None
    for line in open(job.jd, encoding="utf-8").read().splitlines()[:12]:
        m = re.match(r"BOARD:\s*(\S+)", line.strip())
        if m:
            return "greenhouse", m.group(1)
    return None, None


def detect_board(url):
    host = urllib.parse.urlparse(url or "").netloc.lower()
    if "greenhouse.io" in host:
        return "greenhouse"
    if "lever.co" in host:
        return "lever"
    if "ashbyhq.com" in host:
        return "ashby"
    if "myworkdayjobs.com" in host:
        return "workday"
    return "unknown"


# An employer's form carries an employer's typography: narrow no-break spaces, curly
# quotes, en dashes. The question sheet is OUR artifact and is linted as one, unlike
# job-description.md which is registered as evidence and deliberately not linted. So
# the text is folded to ASCII on the way in, rather than the checker being widened
# to accept whatever a form happens to contain.
ASCII_FOLD = {
    "\u202f": " ", "\u00a0": " ", "\u2009": " ", "\u2007": " ",
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": ", ", "\u2026": "...", "\u00b7": "-",
    "\u2022": "-", "\u200b": "", "\ufeff": "", "\u00ad": "",
}


def fold(text):
    """Employer typography to ASCII. Anything left non-ASCII is dropped and named."""
    if not text:
        return text
    for bad, good in ASCII_FOLD.items():
        text = text.replace(bad, good)
    return "".join(c if c.isascii() else " " for c in text)


def greenhouse_questions(url, token=None):
    """-> (questions, error). Greenhouse exposes these unauthenticated."""
    if not token:
        parts = urllib.parse.urlparse(url).path.strip("/").split("/")
        token = next((p for p in parts
                      if p and p not in ("embed", "job_app", "jobs")), None)
    m = re.search(r"(?:gh_jid=|/jobs/)(\d+)", url)
    if not (token and m):
        return [], f"could not read a board token and job id out of {url}"
    api = (f"https://boards-api.greenhouse.io/v1/boards/{token}"
           f"/jobs/{m.group(1)}?questions=true")
    try:
        data = _get(api)
    except (urllib.error.URLError, urllib.error.HTTPError, ValueError) as e:
        return [], f"{api} did not answer: {e}"
    out = []
    for q in data.get("questions", []) or []:
        field = (q.get("fields") or [{}])[0]
        out.append({
            "label": fold(q.get("label", "").strip()),
            "required": bool(q.get("required")),
            "type": fold(field.get("type", "unknown")),
            "options": [fold(v.get("label")) for v in (field.get("values") or [])],
        })
    return out, None


# --------------------------------------------------------------------------
# drafting
# --------------------------------------------------------------------------

def load_portfolio():
    import yaml
    with open(profile_paths.profile_path("content", "portfolio.yaml"),
              encoding="utf-8") as f:
        return yaml.safe_load(f)


def draft(label, portfolio, record):
    """An answer drawn from the library, or None to leave it explicitly unanswered.

    Deliberately narrow. Everything here is a fact already recorded somewhere in the
    repo. Anything needing a judgment the user has not made returns None and is
    emitted as an unanswered item, because inventing an answer to "why do you want to
    work here" is exactly the failure this whole repo is built against.
    """
    ident = portfolio.get("identity", {})
    contact = ident.get("contact", {})
    edu = portfolio.get("education", {})
    low = label.lower()

    table = [
        (("first name",), ident.get("name", "").split()[0] if ident.get("name") else None),
        (("last name", "surname", "family name"),
         " ".join(ident.get("name", "").split()[1:]) or None),
        (("full name", "your name", "legal name"), ident.get("name")),
        (("email",), contact.get("email")),
        (("phone", "mobile"), contact.get("phone")),
        (("linkedin",), contact.get("linkedin")),
        (("github", "portfolio", "personal site", "website"), contact.get("github")),
        (("school", "university", "college", "institution"), edu.get("school")),
        (("degree",), edu.get("degree")),
        (("graduation", "grad date", "expected graduation"), edu.get("grad")),
        (("location", "city", "where are you based"), contact.get("location")),
    ]
    for keys, value in table:
        if any(k in low for k in keys) and value:
            return value, "content/portfolio.yaml"

    # Work authorisation. Both halves are recorded and both are always asked.
    if "sponsorship" in low or "require sponsorship" in low:
        return ("Yes, now or in the future. F-1 student; CPT or OPT covers an "
                "internship, and an H-1B or equivalent would be needed later.",
                "F-1 status, recorded in CLAUDE.md")
    if "authorized to work" in low or "work authorization" in low or "legally authorized" in low:
        return ("Yes, for an internship under F-1 CPT or OPT.",
                "F-1 status, recorded in CLAUDE.md")
    if "citizen" in low or "clearance" in low:
        return None, None                      # a hard stop, not something to draft
    return None, None


UNANSWERED = ("CONFIRM: needs a decision the user has not made. Draft it with them "
              "rather than inventing one.")


def render(job, record, board, questions, error):
    company = record.get("company", "")
    role = record.get("role", "")
    portfolio = load_portfolio()

    out = []
    add = out.append
    add(f"# Application questions: {company} ({role})")
    add("")
    add(f"Board: **{board}**. Nothing here is submitted. Paste the answers into the "
        f"form yourself.")
    add("")

    if board in NOT_EXPOSED:
        endpoint, why = NOT_EXPOSED[board]
        add("## The form's questions are not readable")
        add("")
        add(f"`{endpoint}` {why}. So this file cannot list the questions this "
            f"particular posting asks, and it does not pretend to. Open the form and "
            f"answer from the section below, which covers what every application "
            f"asks and is drawn from the library.")
        add("")
    elif error:
        add("## Could not read the questions")
        add("")
        add(f"{error}")
        add("")
        add("Answer from the section below and add anything the form asks that is "
            "not covered.")
        add("")
    elif not questions:
        add("## This posting's form has no custom questions")
        add("")
        add("The board exposes the form and it carries none beyond the standard "
            "fields below.")
        add("")

    if questions:
        add(f"## The {len(questions)} questions this form asks")
        add("")
        unanswered = 0
        for i, q in enumerate(questions, 1):
            req = "required" if q["required"] else "optional"
            add(f"### {i}. {q['label']}")
            add("")
            opts = [o for o in q["options"] if o]
            # A country or state dropdown carries hundreds of options and is not
            # something to draft against. Long lists are counted rather than
            # reproduced, which also keeps the employer's own accented option strings
            # out of a file that is otherwise the user's prose and is linted as such.
            if not opts:
                shown = ""
            elif len(opts) > 12:
                shown = f", {len(opts)} options in the form, pick one there"
            else:
                shown = f", options: {', '.join(opts)}"
            add(f"*{q['type']}, {req}*{shown}")
            add("")
            answer, source = draft(q["label"], portfolio, record)
            if answer:
                add(f"> {answer}")
                add("")
                add(f"Source: {source}")
            else:
                unanswered += 1
                add(f"> {UNANSWERED}")
            add("")
        if unanswered:
            add(f"**{unanswered} of {len(questions)} left unanswered on purpose.** "
                f"Each carries CONFIRM, which placeholder-marker refuses to let "
                f"render, so an unresolved one cannot travel further by accident.")
            add("")

    add("## Standing answers, asked by nearly every form")
    add("")
    add("Drawn from content/portfolio.yaml and the work authorisation ruling in "
        "CLAUDE.md. These do not change per posting.")
    add("")
    for label in ("Full name", "Email", "Phone", "LinkedIn", "GitHub", "Location",
                  "School", "Degree", "Expected graduation",
                  "Are you legally authorized to work in the US?",
                  "Will you now or in the future require sponsorship?"):
        answer, _source = draft(label, portfolio, record)
        add(f"- **{label}:** {answer if answer else UNANSWERED}")
    add("")
    add("## What this file will not do")
    add("")
    add("It will not answer a question that needs a judgment the user has not made, "
        "and it will not submit anything. There is no candidate-side apply API: "
        "Greenhouse's apply endpoint takes the employer's key and Workday's is OAuth "
        "scoped to the employer tenant. Browser automation against the form is the "
        "only route left and it risks the candidacy.")
    add("")
    return "\n".join(out)


COVER_FIELD = re.compile(r"cover\s*letter", re.I)


def cover_letter_accepted(board, questions, error):
    """-> (accepted, reason). Read from the form where the form is readable.

    Three answers, not two. Where the board exposes its questions, the presence of a
    cover letter field is a FACT and a letter for a form with no such field is work
    nobody asked for. Where it is not exposed, that is unknown rather than absent,
    and the default is to write one, because a missing letter costs more than an
    unused one.
    """
    if board in NOT_EXPOSED:
        endpoint, _why = NOT_EXPOSED[board]
        return None, (f"the {board} form is not readable ({endpoint}), so whether it "
                      f"takes a letter is unknown; defaulting to writing one")
    if error:
        return None, f"could not read the form ({error}); defaulting to writing one"
    for q in questions:
        if COVER_FIELD.search(q.get("label", "")):
            return True, (f'the form has a "{q["label"]}" field'
                          f'{" and it is required" if q["required"] else ""}')
    if questions:
        return False, (f"the form exposes {len(questions)} questions and none of them "
                       f"is a cover letter field")
    return None, "the form exposes no questions at all; defaulting to writing one"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--job", required=True, help="job folder name under job-content/")
    args = ap.parse_args()

    import application
    job = application.Job(args.job)
    record = job.read_record()
    if not record:
        raise SystemExit(f"no application record in {job.rel(job.dir)}")

    url = record.get("source_url") or ""
    board = detect_board(url)
    token = None
    if board == "unknown":
        board, token = board_from_posting(job)
        board = board or "unknown"
    questions, error = [], None
    if board == "greenhouse":
        questions, error = greenhouse_questions(url, token)

    path = os.path.join(job.dir, "application-questions.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(render(job, record, board, questions, error))

    accepted, reason = cover_letter_accepted(board, questions, error)
    record.setdefault("cover_letter", {})
    record["cover_letter"]["accepted_by_form"] = accepted
    record["cover_letter"]["form_evidence"] = reason
    if accepted is False:
        record["cover_letter"]["included"] = False
        record["cover_letter"]["reason"] = reason
    job.write_record(record)

    print(f"wrote {job.rel(path)}")
    print(f"  board {board}, {len(questions)} question(s) read from the form")
    verdict = {True: "accepted, write one",
               False: "NOT accepted by this form, skip it",
               None: "unknown, defaulting to writing one"}[accepted]
    print(f"  cover letter: {verdict}")
    print(f"      {reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
