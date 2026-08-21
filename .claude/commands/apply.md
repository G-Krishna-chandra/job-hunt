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

Everything for one application lives in `profile/job-content/<Company> - <Role>/`.
Read `profile/profile.toml` first: it carries the name, the graduation date and the
positioning wedge, and it is the only place they are stated.

Then execute all seven steps from CLAUDE.md and report back concisely:

1. Classify: primary/secondary tag from {systems, ai_ml, fullstack, infra}, the hard
   keywords, the work-authorization signal (flag any citizenship/clearance
   requirement loudly), and the team. Save the posting as `job-description.md` in
   the job folder.
2. Select content from `profile/content/portfolio.yaml` (experience framing, 2-3 top
   projects, coursework subset, keyword-ordered skills). It is a selection library,
   never a resume source. If you draw on the Rite Software work, read the
   `generation_rules`, `ownership`, and `do_not_claim` blocks in
   `profile/content/rite-internship.yaml` first and obey them per entry.
3. Gap check: if nothing fits the primary tag even after reframing, run the Build
   path from CLAUDE.md: name the gap, research 2-3 candidate projects, rank them on
   the signal rubric, and present the top idea with a one-paragraph design. Wait for
   my go before writing code (unless I've set auto-build), then build it in a new
   standalone repo, graduate it into `profile/content/portfolio.yaml`, and re-select.
4. Generate. Entries are placed FIRST and skills fill what is left, which is what
   `generate.py --rank` does in the right order:

       .venv/bin/python scripts/generate.py --job "<folder>" \
           --rank <id,id,id> --prefer systems_ml,languages,infrastructure,data \
           --coursework "<4-6 items for the primary tag>" --primary <tag>

   Cut whole entries to fit; never edit an entry's wording and never shrink type.
   One page is the ceiling and `[cut] target_fill` is the floor, both enforced on
   the rendered PDF, so do not eyeball either.
5. Cover letter, but CHECK FIRST: `scripts/application_questions.py` records
   `cover_letter.accepted_by_form`. Skip on false and record the reason; write on
   true or null. Scaffold with `scripts/cover_letter.py --new "<folder>"`, then
   write the prose yourself.
6. Outreach: apply first, then at least three people per application, mixed
   engineers plus a recruiter or university relations contact. Assignment is global,
   `scripts/outreach_build.py --all`, never per cohort.
   `profile/content/contacts.yaml` is the only source of people. Every engineer
   email ends on one question drawn from their public work; recruiters get the light
   touch and no grounded question.
7. Tick it on `make queue`, which writes applied_at and sent_at into the record and
   sets the follow-up date 5 to 7 days out.

## The gate (not optional, and not a warning)

Run `.venv/bin/python scripts/apply_gate.py --snapshot` BEFORE generating anything,
so the gate can tell what this run produced. After generating, run:

    .venv/bin/python scripts/apply_gate.py --run --job "<folder>"

It runs in this order and each step must pass: every produced file is a registered
artifact, generated sources lint clean, the template is the committed one, the resume
renders, the rendered PDF is proven to be the one just rendered, and that PDF lints
clean. Exit 2 means the linter itself broke, which is a refusal, not a pass.

On any refusal, fix the cause and re-run the gate. Do not present a file that has not
passed, and never present one with a warning attached. If a refusal looks wrong, say
so and stop; do not pragma around it to get a green run.

Report the ids kept, the ids cut with a reason each, the page count, and the fill.

Do NOT submit the application or send anything. Stage it all and give me:
- the resume PDF path
- the outreach draft path
- anything you need from me (a missing metric, a CONFIRM field, a build/reframe decision)
