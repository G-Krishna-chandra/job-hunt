# Session brief

Read this before doing anything. It carries the working rules, the decisions already
made, and the open items. It exists because the reasoning behind this repo used to live
in a chat window, which meant every new session started blind. Last brought current:
2026-08-20.

## How to work here

- No em dashes and no en dashes, anywhere, including in your own reports and commit
  messages. `scripts/lint_writing.py` enforces this. Use a comma, a colon, or a full
  stop. ASCII hyphens in ranges are fine.
- No invented metrics. If you did not measure it, do not print a number for it. Mark
  anything uncertain as uncertain rather than stating it flatly.
- Diagnose before fixing. Report what you found before you change behaviour on the
  strength of it.
- Every check you write must be demonstrated capable of failing before you claim it
  passes. The negative control result prints before the main result. A rule that never
  fires during the control run fails the run and names itself.
- One violation per fixture. A fixture holding two violations proves neither.
- Fix defects rather than reporting them back, unless a genuine product decision is
  required. Do not stop mid session to ask which of two approaches to take: pick one,
  implement it, and say which you picked and why.
- Do not relax a threshold, widen an allowlist, or extend an exemption because your own
  change tripped it. If a threshold genuinely needs to move, say so with the measurement
  behind it and let the user decide.
- Rule declarations get inline pragmas with a required reason, never file level
  exemptions. File exemptions rot.
- Commit per task with the task named. Do not push. There is no remote and there should
  not be one until the sensitive content questions below are closed.
- When the user has to verify something by hand, give exact step by step instructions.
  Never just name the scenario.
- Cite pre-rewrite history by description, never by hash. The history was rewritten to
  purge personal data, and every hash from before the rewrite is dangling.

## What this repo is

A job application loop, split into an engine and a profile. The engine is `scripts/`,
`tests/`, the `Makefile` and the docs, shared and committed. The person lives in
`profile/`, which is gitignored in full: their master resume, content library,
contacts, applications and keys. `profile.example/` is the committed structure with a
filled-in dummy. `scripts/profile_paths.py` resolves every personal path, and
`JOB_HUNT_PROFILE` points the suites at a throwaway profile.

The user submits a PDF resume, so the LaTeX master in `profile/templates/` is the
source of truth and `pdflatex` is the renderer, pinned and characterised on this
machine. Given a job description, the loop tailors the resume to one page, drafts
outreach to real named engineers, and records everything in the job folder's
`application.json`. Everything it emits passes a gate before being presented as ready
to send. Nothing auto-submits and nothing auto-sends; the person does both by hand.

The user hand edits typography in Overleaf. The repo copy is canonical. If they
diverge, the repo wins.

## What exists and is verified

- `profile/writing-rules.toml`, the single canonical rule set. The prose copies in
  `CLAUDE.md` and `outreach/playbook.md` were collapsed into pointers at it. Do not
  restate a rule in prose; three copies of one rule with three scopes is the defect
  that started this work.
- `scripts/lint_writing.py`. `profile/WRITING-RULES.md` is generated from the config by
  `--manifest` and says what is enforced and what is declared; read counts there
  rather than repeating them here. Never hand edit it. Citations are
  `{file, line, quote}` triples and `stale-citation` asserts the cited line still
  carries the quote. Exit 0 clean, 1 violation, 2 the linter itself broke, and 2 is a
  refusal, never a pass.
- `scripts/apply_gate.py`, the gate. Order is: snapshot, generate, lint sources,
  render, lint the fresh artifacts, then present. The artifact registry fails closed
  on an unregistered output. A stale artifact check hashes the render and the lint to
  prove they are the same file. `--lock-master` records the master a cut must come
  from.
- `scripts/cut_resume.py`. Tailoring is deleting whole entry blocks by id and never
  editing wording. A section heading whose entries were all cut goes with them, and
  the inter entry `\vspace` commands sit outside both blocks and accumulate.
  `--verify-each` compiles each single-entry cut rather than checking balance alone.
- `profile/templates/master-resume.tex`, seven entries: `rite`, `satven`,
  `mlcompiler`, `hackmarket`, `cris`, `homeability`, `technologies`. Fill is measured
  as the last baseline on the final page against the text block; `[cut] target_fill`
  is calibrated against every one page cut of this master.
- `profile/content/rite-internship.yaml` and `profile/content/portfolio.yaml` as the
  selection library; `profile/content/internal/` holds the sensitive sidecars.
- `make onboard`, the seven step flow that builds a profile from a person's existing
  resume: identity, master with entry markers, portfolio and skills bank, rules,
  renderer pin, a measured fill floor, and a gated demo application.
- The suites, all green as of 2026-08-20: `make lint`, `make controls`, `make paths`,
  `make queue-control`, `make cap-control`, `make outreach-control`,
  `make onboard-control`, and `tests/gate_control.py`. Pre commit hook, sweep like,
  honours exclusions; explicit path mode ignores exclusions so the gate can reach
  gitignored outreach drafts.
- `make queue`, the served work queue on 127.0.0.1:8765. Ticks write the record.

## Decisions already made. Do not relitigate.

- The `.tex` is the resume source. `profile/content/portfolio.yaml` is a selection
  library only. The Typst path is retired: no `.typ` remains and no script references
  one.
- Jobs are pinned by section and never cut. Real employment outranks any project.
  Tailoring cuts projects.
- Fit and fill are both requirements. One page is a ceiling; a page a quarter empty
  reads as thin experience whatever is on it. The floor is measured, never guessed.
- Reframing bullets per posting is allowed and bounded. Reorder clauses, lead with
  what the posting cares about, drop dead weight, adjust emphasis. Introduce no fact,
  figure, technology, framework, or capability that is not already in the master or
  the content library. The vocabulary of a tailored file is a subset of the master's,
  never a superset. `reframe-vocabulary` enforces this. `--diff` prints the word level
  diff so the user approves wording rather than discovering it.
- U+00D7 is allowlisted in source and PDF scopes, dated, deliberate in final copy.
- U+2022 is allowlisted in PDF scope only, it is the list marker.
- Curly quotes are allowlisted in PDF scope only, as renderer output. Source curly
  quotes stay banned.
- Tectonic is not an acceptable substitute for `pdflatex`. Font resolution differs.
  The pin is characterised on the machine that renders, never inherited.
- The ML load predictor, the heuristic writing checks, and a synthetic fixture to
  exercise an unexercised path were all considered and rejected. Do not revive them.
- The work queue is SERVED, not generated. A workbook was a second copy of the truth
  that went stale on every record change, and it was lossy in the other direction
  too: Numbers imports .xlsx rather than editing it, so a morning of ticks was saved
  into a document the loop could not read. There is no second store and no import
  step. Every view is a tab on the server, never a file on disk.
- Concurrency is a FILE LOCK, not a single-writer rule. Two writers genuinely exist,
  a batch script and the server; "only run one at a time" is a convention and this
  repo does not accept a rule that cannot be demonstrated failing.
- The server generates and stages. It has no mail client and no outbound call, and
  the control asserts their absence rather than trusting the reading.
- An employer's application cap is a fact about the employer, not a preference.
  ByteDance takes two; five more were deleted rather than left open. The cap lives in
  `[applications]` and is enforced where folders are created and where they are
  generated from, so a later cohort cannot recreate what a run removed.
- Three or more people per application, mixed engineers and a recruiter or
  university relations contact. One person receives one approach whatever they were
  assigned to, so a company hears from three people rather than one person hearing
  about three roles. Each folder prints a message per assigned person and nobody
  else's; everyone else at that company appears as a name.
- An engineer email ends on one question they can answer in two sentences, and that
  is the only ask in it. A yes-or-no favour has one good outcome and one dead end; a
  question about their own work has a reason to reply. Recruiters get no question of
  that kind, because they have no public work to ground one in.
- Hunter's allowance is READ, not assumed. The account endpoint says 100
  verifications and 50 searches on this plan. A run stops at the reserve rather than
  exhausting the month silently, and every call is logged to
  `profile/content/hunter-ledger.json`.
- `accept_all` is not a verification. dvtrading.co and gulfstream.com accept any
  address at the domain, so a positive answer says nothing about the person and
  those addresses stay labelled guesses however high the score.
- A recruiter gets the light touch and it never names their work. A profile whose
  headline says recruiter, talent, program manager, university relations, campus,
  people ops, or sourcer is a recruiter.
- A person recorded with no message written for them is deleted from
  `profile/content/contacts.yaml`, not parked there. That file replaced the older
  linkedin-profiles file on 2026-08-13, which held only the LinkedIn half of each
  company and let one human sit in two places under two channels.
- A profile whose location cannot answer the posting is dropped unless there is a
  stated reason to keep it, and where one is kept the reason prints in the draft.
- Assignment ranks by strength of identification, then team match, then how many
  independent sources agree on the person, then engineer over recruiter, then a
  confirmed address over a connection request. A LinkedIn profile that names the team
  outranks an email address belonging to a stranger.
- `profile/content/rite-internship.yaml` contains a
  `capabilities_added_after_the_dossier` block. Those capabilities are claimable as
  the approved bullets state them. State no mechanism, figure, or architecture for
  them, because none is recorded.
- Onboarding proposes and the person confirms. Entry boundaries out of an imported
  resume are guesses shown with their confidence; which entries are jobs is asked,
  never inferred, because pinning decides what a cut may delete. `used_in` provenance
  is asked per skill, "nowhere" removes the skill, and the fill floor is measured by
  rendering the person's own subsets rather than copied from anyone else's template.
- A purge is not verified by a literal search. Source and prose wrap, and a
  wrapped term is invisible to one: an address split as `name@` / `# domain.tld`
  across two comment lines survived a purge that had declared zero and reached a
  published clone. `scripts/purge_check.py` searches each term as written, joined
  with nothing, and joined with one space, across the tree, every history blob and
  every commit message, and reports a normalised-only hit as HIDDEN.
  `make purge-control` proves the literal search misses what the normalised one
  catches. Terms come from the live profile rather than a checked-in list, and are
  matched on word boundaries so a name inside a longer word is not a finding.
  Ruled 2026-08-22.
- The role a posting is FOR is read from the posting, never taken from the listing
  feed's label. The feed called a reservoir engineering post AI/ML/Data and seven
  folders were tailored, gated and filed before anyone noticed. `scripts/fit_check.py`
  reads the fetched text; off-target stops the row before the cut, and both readings
  are recorded so disagreement is visible. The veto is domain dominance, not a
  technical floor, and a posting under the fetcher's 250 word floor is reported
  unclear rather than refused. Measured: six of the seven are caught, and three of
  92 real postings are refused. Ruled 2026-08-26. No employer cap was added.
- The queue has a FOCUS view: one job, its posting, rendered artifacts, question
  sheet, people and their drafts, apply link and status ticks, with next and
  previous walking the filtered list. Each job carries its own assistant thread,
  shelled out to `claude -p` so it runs on the user's own login and inherits the
  repo as context; the session id lives on the record, so the thread survives a
  reload. It may read and edit that job's files and has no shell and no network
  tool, which is what keeps "never sends" true of it. Ruled 2026-08-26.
- The engine's scope is software and adjacent technical roles, and it says so: at
  the top of `make onboard`, before any question, and in the README. A tag outside
  systems, ai_ml, fullstack, infra refuses and names the set rather than quietly
  becoming fullstack; an unanswered tag question refuses rather than defaulting; a
  recorded choice() answer gets the same validation the interactive prompt applies.
  Ruled 2026-08-20. A per-profile tag set and feed list stay unbuilt for now.

## Current state, 2026-08-20

The purge is done: history rewritten to remove personal data, engine and profile
split, `profile/` gitignored in full, docs written for someone who did not build
this. Onboarding is built and controlled: `make onboard` runs the seven steps and
`make onboard-control` proves the refusals fire and a scripted run from a clean
clone produces a working profile. All suites pass.

The application pipeline, from the records: 79 job folders, 32 dismissed by cap or
eligibility, 20 applied, 27 generated and gated but waiting on the person to submit,
8 applied but their outreach not yet sent, 7 follow-ups due (sent 2026-08-13).
`make queue` opens on exactly this outstanding work.

## Outstanding

- Candidate-side, not the operator's: submit the 27 staged applications, send the
  staged outreach for the 8 applied folders, send the 7 follow-ups `make due` lists.
  The loop stages; the person sends.
- The user needs to revoke a Hugging Face token that was exposed in an earlier chat,
  and to decide what happens to client material sitting in a private repo on a
  personal account. Both are theirs. Do not act on either, and do not add a remote to
  this repo until the second is closed.

## What not to do

Do not ship a line count heuristic as a substitute for measuring fill. Do not edit
bullet wording outside the bounded reframing rule. Do not delete or weaken a check to
make a run green. Do not fake or backdate anything, timelines included. Do not push.
Do not add a remote.
