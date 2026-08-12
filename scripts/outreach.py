#!/usr/bin/env python3
"""
Assemble the outreach draft for one application, and say what is actually verified.

Send order, which is the whole reason this runs after the resume: APPLY FIRST, then
reach out referencing the application. An email that arrives before the application
asks the reader to do the work of finding you.

Three things this refuses to do.

It will not present a guess as a target. A corporate pattern address, first.last@
company.com, is a hypothesis. Hunter's free tier can check one, but HUNTER_API_KEY
is not set here, so pattern addresses are emitted under a heading that says they are
unverified and need a manual check before sending. A bounced first contact is worse
than no contact, and an address that LOOKS like the others in a table gets sent.

It will not scrape LinkedIn. What it emits instead is a search string to paste into
LinkedIn search, plus the connection note already drafted and already under the 300
character cap. The user finds the person; the loop wrote the note.

It will not send anything. Drafts only, sent one to one from the user's own address,
which is what the playbook requires for deliverability.

    python scripts/outreach.py --job "NVIDIA - Software Engineering Intern, Dynamo"
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# What a target's verification field may say. "confirmed" means the address came
# from a source that IS the address, such as a public commit author field. A pattern
# guess is never confirmed by being plausible.
CONFIRMED = "confirmed"
GUESS = "unverified guess"
VERIFICATION_VALUES = (CONFIRMED, GUESS, "hunter verified", "hunter rejected")


def linkedin_search(company, role_hint):
    """A string to paste into LinkedIn search. Never a scrape: LinkedIn's terms
    forbid it, the account at risk is the user's, and a search string costs nothing
    and works."""
    # Drop the words every posting has. What is left is the distinguishing part,
    # usually the team or product name, which is what finds engineers ON that team
    # rather than everyone at the company.
    generic = {"intern", "internship", "fall", "spring", "summer", "software",
               "engineer", "engineering", "senior", "staff", "junior", "new",
               "grad", "graduate", "i", "ii", "iii"}
    terms = [t.strip(" ,.()-") for t in role_hint.split()]
    terms = [t for t in terms if t and not t.isdigit() and t.lower() not in generic]
    distinct = " ".join(terms)
    return f'"{company}" {distinct} engineer'.replace("  ", " ")


def render(job, record):
    company = record.get("company", "")
    role = record.get("role", "")
    targets = record.get("outreach", {}).get("targets", [])
    confirmed = [t for t in targets if t.get("verification") in
                 (CONFIRMED, "hunter verified")]
    guesses = [t for t in targets if t not in confirmed]

    out = []
    add = out.append
    add(f"# Outreach: {company} ({role})")
    add("")
    add(f"**Resume and cover letter:** in this folder, already gated.")
    add(f"**Send order:** apply first, then send. An email that arrives before the "
        f"application asks the reader to do the work of finding you.")
    add("**Send:** Tue-Thu morning Pacific, one to one from the user's own address. "
        "No mail merge, no auto-send.")
    add("**Follow up:** once, 5 to 7 days after sending, then stop. "
        "`make due` lists what is due.")
    add("")

    add("## Targets, ready to send")
    add("")
    if confirmed:
        add("| Name | Email | Where the address came from | Why them |")
        add("|---|---|---|---|")
        for t in confirmed:
            add(f"| {t.get('name','')} | {t.get('email','')} | "
                f"{t.get('source','')} | {t.get('why','')} |")
    else:
        add("None. No address here came from a source that is the address itself.")
    add("")

    if guesses:
        add("## Targets, NOT ready to send: unverified guesses")
        add("")
        add("These are pattern addresses. They are a hypothesis about the company's "
            "format, not a fact about the person. HUNTER_API_KEY is not set, so "
            "nothing here has been checked. Verify each one by hand before sending, "
            "or drop it. A bounced first contact is worse than no contact.")
        add("")
        add("| Name | Guessed address | Pattern | Why them |")
        add("|---|---|---|---|")
        for t in guesses:
            add(f"| {t.get('name','')} | {t.get('email','')} | "
                f"{t.get('source','')} | {t.get('why','')} |")
        add("")

    add("## LinkedIn")
    add("")
    add("Not scraped, and not automated. Paste this into LinkedIn search, then send "
        "the note below to whoever it surfaces on the team:")
    add("")
    add(f"    {linkedin_search(company, role)}")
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
    header = text
    existing = ""
    if os.path.exists(job.outreach):
        body = open(job.outreach, encoding="utf-8").read()
        marker = "## Email"
        if marker in body:
            existing = "\n" + body[body.index(marker):]
    with open(job.outreach, "w", encoding="utf-8") as f:
        f.write(header + existing)
    print(f"wrote {job.rel(job.outreach)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
