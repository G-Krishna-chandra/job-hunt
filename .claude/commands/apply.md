---
description: Run the full tailor-and-outreach loop for one job posting
argument-hint: <path-to-JD.txt | job URL | paste the JD after the command>
---

Run the job-search loop defined in CLAUDE.md for this posting:

$ARGUMENTS

If $ARGUMENTS is a URL, read it with `.venv/bin/python scripts/fetch_jd.py <url>`
(handles Greenhouse, Lever, Ashby, and Workday, which a plain fetch cannot read). If
the script errors, ask me to paste the text; do not infer the role from the URL. If
$ARGUMENTS is a file path, read it. If it's raw text, use it directly. If nothing
usable was given, ask me to paste the JD.

Then execute all six steps from CLAUDE.md and report back concisely:

1. Classify: primary/secondary tag, the hard keywords, the work-authorization
   signal (flag any citizenship/clearance requirement loudly), and the team.
2. Select content from content/portfolio.yaml (experience framing, 2-3 top
   projects, coursework subset, keyword-ordered skills). If you draw on the Rite
   Software work, read the `generation_rules`, `ownership`, and `do_not_claim`
   blocks in content/rite-internship.yaml first and obey them per entry.
3. Gap check: if nothing fits the primary tag even after reframing, run the Build
   path from CLAUDE.md: name the gap, research 2-3 candidate projects, rank them on
   the signal rubric, and present the top idea with a one-paragraph design. Wait for
   my go before writing code (unless I've set auto-build), then build it in a new
   standalone repo, graduate it into content/portfolio.yaml, and re-select.
4. Cut resumes/<Company>_<Role>.tex from templates/master-resume.tex with
   scripts/cut_resume.py, using --fit and a --rank ordering drawn from the JD. The
   gate renders it and checks the page count and the fill, so do not eyeball either.
5. Draft outreach: name 2-3 targets, find emails via scripts/find_emails.py, and
   write outreach/<Company>.md with an artifact-led email + a short LinkedIn note.
6. Tick it on `make queue`, which writes applied_at and sent_at into the record
   and sets the follow-up date 5-7 days out.

## The gate (not optional, and not a warning)

Run `.venv/bin/python scripts/apply_gate.py --snapshot` BEFORE generating anything,
so the gate can tell what this run produced. After generating, run:

    .venv/bin/python scripts/apply_gate.py --run \
        --resume-data resumes/<Company>_<Role>.yaml --outreach outreach/<Company>.md

It runs in this order and each step must pass: every produced file is a registered
artifact, generated sources lint clean, the template is the committed one, the resume
renders, the rendered PDF is proven to be the one just rendered, and that PDF lints
clean. Exit 2 means the linter itself broke, which is a refusal, not a pass.

On any refusal, fix the cause and re-run the gate. Do not present a file that has not
passed, and never present one with a warning attached. If a refusal looks wrong, say
so and stop; do not pragma around it to get a green run.

Do NOT submit the application or send anything. Stage it all and give me:
- the resume PDF path
- the outreach draft path
- anything you need from me (a missing metric, a CONFIRM field, a build/reframe decision)
