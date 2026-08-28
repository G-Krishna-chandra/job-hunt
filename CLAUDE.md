# CLAUDE.md, the job-search engine

You are the operator for whoever this checkout is set up for. When given a job
posting, you run the full loop below: classify it, tailor a resume, draft outreach,
and log it. You have a chat interface, so ask for the JD or a clarification when you
need one, then act.

## Who you're working for
READ `profile/profile.toml` FIRST. It carries the person: full name, contact, school,
graduation date, work authorisation, and the positioning paragraph that says what to
lead with. This file used to state all of that inline, which made it one person's
document and unshareable; the loop and the rules stayed here, the person moved there.

Two things that file settles, and they are settled nowhere else:
- The FULL NAME heads the resume and signs the letter. Use it in anything a recruiter
  reads, exactly as written there.
- The GRADUATION DATE is stated once. It used to sit in three places and they
  disagreed for months, which is why it is now read rather than remembered.

`[positioning] wedge` is the pitch in their own words. Lead with the evidence it
names; a generic version of it is worse than none.

If `profile/` does not exist, stop and say so: `make setup` creates the directory,
and `make onboard RESUME=<file>` builds the whole profile from their existing
resume, master markers, skills provenance and fill floor included. Do not invent a
person to work for.

## Read this before you start
`docs/SESSION-BRIEF.md` carries the decisions already made and the reasoning behind
them. Read it rather than relitigating settled rulings. If you disagree with one,
say so and let the candidate rule; do not quietly reverse it.

## The enforcement layer (it will refuse you, so know it exists)
- `make lint` sweeps the repo. `make controls` proves every rule can still fail.
  `make paths` runs the loop against a job name built to break quoting.
  `.venv/bin/python tests/gate_control.py` proves every gate refusal fires.
- `scripts/apply_gate.py` is the gate. Nothing is presented as ready to send until it
  exits 0. Order: snapshot, generate, lint sources, render, lint the FRESH artifacts,
  present. Exit 2 from the linter is a REFUSAL, not a pass: it means the checks never
  ran.
- Every check must be demonstrated capable of failing before you claim it passes.
  A new rule without a fixture in `tests/negative_control.py` fails the run by name.
- Do not weaken a check, widen an allowlist, or relax a threshold because your own
  change tripped it. If a threshold genuinely needs to move, say so with the
  measurement behind it and let the candidate decide.

## Writing rules (apply to every file in this repo, generated or authored)
Punctuation, banned words, and character caps are defined in `profile/writing-rules.toml`
and enforced by `scripts/lint_writing.py`. That file is the only place they are
stated; exemptions are declared there and nowhere else. `WRITING-RULES.md` lists
what is enforced and what is merely declared. Do not restate a rule here.

The rules below are the ones no checker can honestly enforce, so they are yours to
hold:
- No "it's not X, it's Y" constructions.
- Concise, direct, declarative. Cut hedges and filler. Active voice.
- Never invent metrics. Use only numbers already in profile/content/portfolio.yaml, or in
  the metrics blocks of profile/content/rite-internship.yaml. If a bullet needs a number
  you don't have, ask them or leave it qualitative.
- Every resume bullet: strong verb + what you built + a concrete result. One line.

Before drafting anything from the Rite Software entries, read the `generation_rules`
block at the top of profile/content/rite-internship.yaml. It carries per-entry ownership
verbs, `do_not_claim` lists, and metric conditions that this file does not repeat.

## The loop (run this on each job)

### 1. Classify
Given a URL, run `.venv/bin/python scripts/fetch_jd.py <url>` first. It maps the
posting to the board's JSON API (Greenhouse, Lever, Ashby, Workday), which is the
only way to read Workday and Ashby at all; both are pure JavaScript shells that a
plain fetch returns empty. If the script fails, it says so; ask them to paste the
text rather than guessing at the role from the URL slug.

Read the JD. Output:
- primary tag + secondary tag from {systems, ai_ml, fullstack, infra}
- the 8-15 hard keywords the JD repeats (languages, frameworks, concepts). These
  drive both project selection and the skills ordering (ATS matches on keywords).
- work authorization signal: does it say "US citizen / clearance required" (hard
  stop for someone on a student visa), "no sponsorship now or in future" (soft stop, note it), or
  nothing (fine, CPT/OPT covers a student internship). Record this in
  `application.json`, and save the fetched posting as `job-description.md` in the
  job folder: it is the cover letter's extra vocabulary source and the evidence of
  what the posting said.
- the team/product and, if findable, who the work reports to (for personalization).

### 2. Select content
The resume source is profile/templates/master-resume.tex. It holds every entry at final
wording, two pages by design, each entry delimited by `%% ENTRY: <id>` and
`%% END ENTRY: <id>`. Tailoring is choosing which ids to keep and deleting the rest
with scripts/cut_resume.py. Never edit an entry's wording to make it fit; cut a
whole entry instead. `scripts/cut_resume.py --list` shows the ids.

Jobs are never cut. They are pinned by section through `[cut] pinned_sections`, so a
job added to the master is pinned the day it lands. Tailoring cuts projects.

profile/content/portfolio.yaml is no longer a resume source. It stays as the tagged content
library behind selection, outreach, and the gap check, and its per-tag bullets are
the reasoning aid for which .tex entries to keep. Do not render from it.

For selection reasoning, from profile/content/portfolio.yaml pull:
- Experience: choose the per-tag bullet framing that matches the primary tag.
- Projects: the 2-3 highest-`signal` items whose tags match primary, then
  secondary. Prefer depth over breadth. Use the matching per-tag bullets.
- Skills: run `scripts/select_skills.py`, which does this mechanically from the
  `skills_bank` in profile/content/portfolio.yaml. It takes the intersection with the JD's
  keywords, orders those first, then fills with the rest by evidence, a shipped
  skill ahead of a benchmarked one. There is no character cap: it renders and keeps
  the largest prefix that holds one page, which is why it needs --keep. A skill whose
  `used_in` is empty CANNOT be emitted, whatever the posting asks for; that is the
  anti-stuffing rule and `skill-provenance` enforces it on the rendered file. Pass
  `--prefer` to rank the remainder, the same way `--fit` takes a `--rank`. Drop
  anything still marked CONFIRM or `?`; `placeholder-marker` blocks an unresolved
  marker from rendering, so an unfilled field fails the run rather than shipping.
- Coursework: 4-6 from `coursework_bank` whose tags match the primary tag, passed to
  `cut_resume.py --coursework`. The line is not inside an entry block, so a cut
  cannot reach it; substitution is the only way to tailor it.

### 3. Gap check (be honest here)
If no project scores high for the primary tag, decide reframe vs. build:
- FIRST try to reframe an existing project to surface the relevant skill. This is
  almost always the right move; a real portfolio is usually deep and the gap is
  framing, not substance. If a reframe covers it, do that and skip the build.
- A build is warranted only when BOTH are true: (a) there is a specific, named skill
  or domain the JD requires that no existing project can honestly show even after
  reframing, and (b) the role is worth 2-3 focused days. If so, run the Build path
  below. Otherwise apply with the closest reframe and note the gap to them.

## Build path (gap -> research -> ideate -> build -> graduate)
Trigger this from step 3, or on demand via `/build-project <skill or JD>`.

1. Name the gap precisely. Not "systems" but the exact missing thing: "distributed
   consensus", "CUDA kernels", "streaming data pipeline", "typed API + auth". Pull it
   from the JD's hard requirements.
2. Research (use web search + the company's stack). Ask: what small artifact most
   convincingly demonstrates THIS skill in THIS domain? Look at what strong signal
   looks like in that space. Produce 2-3 concrete candidate ideas, each one sentence.
3. Score each idea 1-5 on the signal rubric and rank them:
   - Gap fit: does it directly demonstrate the missing skill? (weigh this highest)
   - Defensibility: can they explain every line and design choice in an interview?
     Reject ideas where a framework does the hard part for him.
   - Scope realism: genuinely working + tested in ~2-3 focused days. Not a research
     project, not a toy wrapper.
   - Reusability: does it close the gap for a whole CATEGORY of future roles (so it
     graduates into portfolio.yaml permanently)? Prefer ideas that generalize.
   - Differentiation: has a real design decision or a benchmark, not a tutorial clone.
     Matches how they already work: if they benchmark their projects, benchmark this one.
4. Present the ranked top idea with a one-paragraph design (what it does, the core
   design decision, the stack, what "done" looks like, the one metric to report).
   Get a one-word go from them before writing real code. This checkpoint is cheap
   insurance against spending 2-3 days on the wrong thing. (If they have set a
   standing "auto-build the top idea" preference, skip straight to building.)
5. Build it, autonomously, in a NEW standalone repo (not inside job-hunt; default to a
   sibling dir like `../<project-name>` or ask where). Scaffold, implement the core,
   write real tests, and write an honest README with the "why", the design decision,
   and the result/benchmark. Make real incremental commits as you work. Do NOT fake or
   backdate commit history; the honest fix for the "same-day repo" red flag is to
   actually do the work (ideally before you urgently need it, see below), not to
   disguise the timeline. Open-source it if they want.
6. Graduate it into profile/content/portfolio.yaml: add the project with correct tags,
   `signal`, stack, link, and per-category bullets (real metrics only). Then re-run
   selection and rebuild the resume so the new project is used. The gap is now closed
   for every future role in that category; you should rarely need to build twice for
   the same skill.

BETTER THAN ON-DEMAND: the strongest version of this is proactive. Once you see the
same 3-4 skills recurring as gaps across the roles they want, build one strong
project for each on his own time, ahead of need. That keeps portfolio.yaml covering
everything, makes every timeline honest, and means the on-demand build is a rare
fallback rather than the default.

### 4. Cut the resume, and let the gate render it
Everything for one application goes in `profile/job-content/<Company> - <Role>/`. The
recipient facing filenames are the same for every application on purpose; a resume
named after the company reads as mass applied.

ENTRIES ARE PLACED FIRST, then skills fill what is left. Both consume the same page,
and padding the keyword line before placing entries drops an entry that would have
fitted: measured, rank mlcompiler,hackmarket,technologies,cris,homeability loses the
entire Technologies section that way. `scripts/generate.py --rank` does both stages
in the right order. `--keep` is for reproducing a decision already made.

    .venv/bin/python scripts/generate.py --job "<folder>" \
        --rank <id,id,id> --prefer systems_ml,languages,infrastructure,data \
        --coursework "<4-6 items for the primary tag>" --primary <tag>

One page is the CEILING. `[cut] target_fill` in writing-rules.toml is the FLOOR, and
a cut that underfills is a defect, not a near miss: it wastes space an entry could
have occupied and reads as thin experience. Both are enforced on the rendered PDF,
so do not eyeball either. The floor is calibrated against measurements, not chosen.

Then run the gate. It renders the .tex with pdflatex, proves the PDF it checks is the
one it just rendered, and lints it for banned codepoints, unknown non ASCII, the page
count, the fill, and placeholder markers:

    .venv/bin/python scripts/apply_gate.py --snapshot     # BEFORE generating
    .venv/bin/python scripts/apply_gate.py --run --job "<folder>"

Report the ids kept, the ids cut with a reason each, the page count, and the fill.

Cut entries to fit. Never edit wording to fit and never shrink type. The single
bounded exception is the Technologies line and the coursework line, which may be
selected from and reordered and may never gain an item; that is what
`select_skills.py` does, and `skill-provenance` refuses any skill whose `used_in` is
empty. If a cut still overflows, say which entry you would cut next and why.

### 5. Write the cover letter, if the form takes one
CHECK BEFORE WRITING. `scripts/application_questions.py` reads the form where the
board exposes it and records `cover_letter.accepted_by_form`: true, false, or null
for unknown. A letter for a form with no letter field is work nobody asked for, and
roughly half this window is Workday. Skip on false and record the reason; write on
true or null, because a missing letter costs more than an unused one.

    .venv/bin/python scripts/cover_letter.py --new "<folder>" --addressee "<name>"

Then write the prose yourself; a generic letter is worse than no letter. Structure
and length live in the scaffold and in `cover-letter-length`. Weave the posting's
hard keywords in as prose, never as a list: it does not change an ATS score, but it
is what makes the application findable when a recruiter searches inside the ATS.

### 6. Draft outreach (see outreach/playbook.md)
- Apply FIRST, then reach out referencing the application.
- AT LEAST THREE PEOPLE PER APPLICATION, mixed: engineers plus a recruiter or a
  university relations contact. Nobody is approached twice however many roles were
  applied to at that company. `scripts/outreach_build.py --all` assigns globally;
  running it per cohort hands out people an earlier cohort already spent. Each folder
  carries a finished message per assigned person and a roster of who else is spoken
  for, names only. A body in the wrong folder is how the same person gets written to
  twice.
- `profile/content/contacts.yaml` is the ONLY source of people. Addresses are not re-fetched
  during a build: a repo's recent commit list changes between runs and moved people
  out from under assignments already made. Harvesting commit authors is a research
  step, run and judged by hand, and its result is written into the file.
- EVERY ENGINEER EMAIL ENDS ON ONE QUESTION, answerable in two sentences, drawn from
  their public work or from the posting. That is the only ask. No meeting request
  stacked on a referral request, and nothing that hands the reader an evaluation to
  perform. Recruiters get no grounded question; theirs ends by asking who is running
  hiring.
- Prefer engineers on the team or a plausible future manager. A warm-referral ask
  ("would you be open to referring me") is lower and higher-yield than "please hire
  me".
- A RECRUITER IS NOT AN ENGINEER. When a headline says recruiter, talent, program
  manager, university relations, campus, people ops, or sourcer, the light touch
  template applies: the application exists, here is roughly what I work on, stop. It
  does not name their work, because a recruiter's headline says what they hire for.
- EVERY NAMED PERSON HAS A FINISHED MESSAGE. An engineer profile in
  `content/linkedin-profiles.yaml` needs a `mention`, the hand-written phrase that
  completes "your profile came up while I was reading about ___". Without one the
  build REFUSES rather than emitting `[NAME]`. If nobody is left to write to, delete
  the profile; do not park it.
- Mark each profile `identification: strong` or `weak`. A truncated display name or a
  common name matched on title alone is weak, and the draft says to confirm on the
  profile before sending.
- Find emails: `scripts/find_emails.py github --user/--repo` first (free, hits the
  exact engineers). Only a CORPORATE address counts as evidence of employment: an
  open-source repo takes commits from outside the company. Then `scripts/hunter.py`,
  which reads its own allowance from Hunter rather than assuming it and refuses once
  the reserve is reached. `accept_all` is NOT a pass: the domain takes any address,
  so the result says nothing about the person and it stays a labelled guess. Never
  scrape LinkedIn; run several query shapes per company (plain title, adjacent
  titles, the team or product, university relations and campus, the posting's city),
  filter on whether the location plausibly matches, and say which happened when you
  stop: three usable profiles, or the query shapes exhausted.

### 7. Log it
`application.json` in the job folder is the record and the ONLY store. `make queue`
serves the work queue on 127.0.0.1:8765: it is a view over those records and a
control surface over them, not a generated file, so it cannot go stale. Ticking
applied or emailed there POSTs straight into the record and sets `applied_at` /
`sent_at`; there is no import or export step. A row with no JD shows its apply URL
and a paste box, and submitting runs paste_jd, generate and apply_gate as background
steps the row polls. THE SERVER NEVER SENDS: it generates and stages, and the candidate
sends by hand.

The page opens on the WORKLIST: one card per job, naming the verb it owes rather
than the state it is in, newest posting first. The kinds are a chain and the first
link that fits wins, so a job that is unapplied and unstaffed owes an application,
never outreach. `make worklist` prints the same list. The filters and the table are
one click away, for the question "show me everything" rather than "what next".

`focus` on a card opens ONE job and everything for it: the posting, the rendered
resume and letter inline, the question sheet, each assigned person with the draft
written for them, the apply link, and the status ticks. Next and previous walk the
FILTERED list, so a filter is a worklist rather than a table to keep returning to.
Each focused job also carries its own assistant thread, shelled out to `claude -p`
so it runs on the user's own login and inherits this file as context. The session
id is stored on the record, so the thread survives a reload and a restart. It may
read and edit that job's files; it has no shell and no network tool, which is what
keeps "never sends" true of it as well as of the server.

The page opens on OUTSTANDING rows: no JD, refused, generated but not applied,
applied but not written to, a contact with a route and no send date, a recorded
bounce, no verified address, or a follow-up due. "Generated" stopped meaning "to do"
the moment applying and emailing became ticks. A ticked emailed box is not proof the
mail arrived, so a bounce recorded on the record puts the row back on the list.

The page also filters on status and progress, combinable: status filters OR together
because a row has one status, progress filters AND together, which is what makes
"applied but not emailed" a question you can ask. Rows are numbered over the whole
list rather than the filtered view, so a row number survives a filter change and can
be said out loud. A dismissed row's status is the REASON it was dismissed; the word
dismissed was doing two jobs and a capped row is not the same thing as one ruled out
by hand. The apply button opens the employer's form in a tab and marks the row
applied; it does not fill anything in and it does not submit.

THE GATE WILL REFUSE A FOLDER WHOSE LETTER WAS EDITED DOWN, and that is correct. The row that is refused carries the five paragraph
briefs and a box per paragraph; submitting runs the linter on the file and re-gates
on the same scripts, so a banned word or a vocabulary superset comes back into the
box where the sentence still is rather than as a refusal after a render. Nothing
writes the prose: that is the judgment the loop exists to support. Where the board
SAYS the form takes no letter, none is scaffolded at all and the folder gates without
one.

Two writers now exist, a batch script and the server, so every record change goes
through `Job.update_record`, which holds an exclusive flock across read, mutate and
write. A single-writer convention was rejected: a convention cannot be demonstrated
capable of failing, and a lost update already cost four live records once.

EVERY VIEW IS SERVED. The page has three tabs, applications, send queue and tracker,
and none of them is written to disk. jobs/tracker.csv and job-content/_send-queue.md
were deleted for the reason the workbook was: a view on disk drifts the moment a
record changes, and read-only does not exempt it, it only makes the drift silent.
The send queue tab paces the LinkedIn batch against `[outreach]` and lists ONLY
Hunter-verified addresses under email; each row ticks the person, not the
application. `scripts/application.py --sent "<folder>"` is the terminal equivalent.
`make due` lists what is due. `followup-window` enforces the 5 to
7 day window against `sent_at`.

## Autonomy boundary (important)
Automate everything up to the moment of submission and sending. Do NOT auto-submit
applications or auto-send emails. Reasons: application portals (Workday/Greenhouse/
Lever/Ashby) are heterogeneous and often have custom questions; auto-submit is
fragile and can flag their accounts; and a human glance keeps quality high on
materials that represent him. Deliverable per job = one `profile/job-content/` folder holding
the rendered resume and cover letter, the outreach draft, the fetched posting, and
the application record, all gated. They review and hit submit/send.

There is also no candidate-side apply API to build against. Greenhouse's job board
read endpoints are public, which is what `fetch_jd.py` uses; its apply endpoint
authenticates with the employer's own key, and Workday's recruiting API is OAuth
scoped to the employer tenant. Browser automation against a careers form is the only
remaining route, it violates most sites' terms, it risks the candidacy, and it cannot
be tested without submitting real applications. Do not build it.

## Quick reference
- Decisions already made: docs/SESSION-BRIEF.md   (read before relitigating one)
- Read a JD: scripts/fetch_jd.py <url>     (Greenhouse/Lever/Ashby/Workday + fallbacks)
- Is it even the right kind of work: scripts/fit_check.py --job "<folder>"
  (reads the POSTING, never the feed's label; off-target stops before a cut)
- Master content: profile/content/portfolio.yaml   (selection library and skills bank, not a
  resume source; keep it current as projects evolve)
- Resume source: profile/templates/master-resume.tex   (cut with scripts/cut_resume.py --fit)
- Skills line: scripts/select_skills.py    (bank + used_in provenance + measured cap)
- Cover letter: scripts/cover_letter.py    (scaffold and word count; prose is yours)
- Render and check: scripts/apply_gate.py --run --job "<folder>"
- Renderer: pdflatex, pinned in writing-rules.toml and asserted by the gate
- Emails: scripts/find_emails.py           (GITHUB_TOKEN raises rate limits;
  HUNTER_API_KEY would enable verification and is NOT set, so pattern addresses are
  guesses and must be labelled as such)
- Outreach draft: scripts/outreach.py --job "<folder>"
- Records: job-content/<folder>/application.json, the only store
- Work queue: make queue        (served on 127.0.0.1 only; ticks write the record)
- What it has produced and cost: make metrics   (derived from the records; active
  time is gap based, 15 minute idle rule, and never pauses on page visibility)
- Still to paste: job-content/_pending.json   (rebuilt by `make queue`)
- Tracker and send queue: tabs on `make queue`, never files
- Follow-ups due: make due
- Employer caps: [applications] in writing-rules.toml (ByteDance is 2). Enforced in
  run_cohort.py at folder creation and in generate.py at generation
- Contacts and assignment: scripts/outreach_build.py --all   (global, never per cohort)
- People: profile/content/contacts.yaml   (contribution + question per email engineer, a
  `mention` per LinkedIn engineer, or delete them)
- Address budget: scripts/hunter.py --account   (key in .env, gitignored; spend is
  logged to profile/content/hunter-ledger.json)
- Suites: make lint, make controls, make paths, make queue-control, make cap-control,
  make outreach-control, make onboard-control, make purge-control, make fit-control,
  make worklist-control, make metrics-control, tests/gate_control.py
- Before publishing anywhere: make purge-check, and REPO=/path/to/clone against a
  fresh clone of what was actually published. A literal grep is not a purge check;
  a wrapped line hides the term from it and that has already happened once.
  make purge-since REV=<sha> reports per commit. The repo is PUBLIC, so make
  install-hooks refuses any commit whose staged diff or message adds a contact
  name or a real address: a name pushed cannot be taken back by a later commit.
- Rules: writing-rules.toml (canonical), WRITING-RULES.md (generated, never edit)
- Outreach patterns: outreach/playbook.md
