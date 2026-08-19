# Session brief

Read this before doing anything. It carries the working rules, the decisions already
made, and the open items. It exists because the reasoning behind this repo used to live
in a chat window, which meant every new session started blind.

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
  not be one until the sensitive content question below is closed.
- When the user has to verify something by hand, give exact step by step instructions.
  Never just name the scenario.

## What this repo is

A job application loop. The user submits a PDF resume, so the LaTeX master resume is the
source of truth and `pdflatex` is the renderer. Given a job description, the loop tailors
the resume to one page, drafts outreach to real named engineers, and records a tracker
row. Everything it emits passes a gate before being presented as ready to send.

The user hand edits typography in Overleaf. The repo copy is canonical. If they diverge,
the repo wins.

## What exists and is verified

- `writing-rules.toml`, the single canonical rule set. The prose copies in `CLAUDE.md`
  and `outreach/playbook.md` were collapsed into pointers at it. Do not restate a rule
  in prose; three copies of one rule with three scopes is the defect that started this
  work.
- `scripts/lint_writing.py`, currently 21 enforced rules and 16 declared but not
  enforced. Exit 0 clean, 1 violation, 2 the linter itself broke.
- `WRITING-RULES.md`, generated from the config by `--manifest`. Never hand edit it.
  Citations are `{file, line, quote}` triples and `stale-citation` asserts the cited line
  still contains the quote.
- `tests/fixtures/` with `make_fixtures.py` and the negative control runner.
- `scripts/apply_gate.py`, the gate. Order is: generate, lint sources, render, lint the
  fresh artifacts, then present. Exit 2 from the linter is a refusal, not a pass. The
  artifact registry fails closed on an unregistered output. A stale artifact check hashes
  the render and the lint to prove they are the same file.
- Pre commit hook, sweep like, honours exclusions. Explicit path mode ignores exclusions
  so the gate can reach gitignored outreach drafts.
- `Makefile` with `lint`, `controls`, `characterize`, `manifest`.
- `scripts/cut_resume.py`. Tailoring is deleting whole entry blocks by id and never
  editing wording. Handles two structural traps: a section heading whose entries were all
  cut must go with them, and the inter entry `\vspace` commands sit outside both blocks
  and accumulate.
- Fill measurement, last baseline on the final page as a fraction of the text block.
- `templates/master-resume.tex`, seven entries: `rite`, `satven`, `mlcompiler`,
  `hackmarket`, `cris`, `homeability`, `technologies`. Every block is brace and
  environment balanced, so a cut by id is structurally clean.
- `content/rite-internship.yaml` and `portfolio.yaml` as the selection library.
  `content/internal/*.internal.yaml` hold the sensitive fields and are gitignored.

## Decisions already made. Do not relitigate.

- The `.tex` is the resume source. `portfolio.yaml` is a selection library only. The
  Typst path is being retired.
- Jobs are pinned by section and never cut. Real employment outranks any project.
  Tailoring cuts projects.
- Fit and fill are both requirements. One page is a ceiling; a page a quarter empty reads
  as thin experience whatever is on it.
- Reframing bullets per posting is allowed and bounded. Reorder clauses, lead with what
  the posting cares about, drop dead weight, adjust emphasis. Introduce no fact, figure,
  technology, framework, or capability that is not already in the master or the content
  library. The vocabulary of a tailored file is a subset of the master's, never a
  superset. `reframe-vocabulary` enforces this. `--diff` prints the word level diff so
  the user approves wording rather than discovering it.
- U+00D7 is allowlisted in source and PDF scopes, dated, deliberate in final copy.
- U+2022 is allowlisted in PDF scope only, it is the list marker.
- Curly quotes are allowlisted in PDF scope only, as renderer output. Source curly quotes
  stay banned.
- Smart quote substitution stays on in the Typst template. Prevention beats detection
  only for characters that are defects in the output, and curly quotes are not.
- Tectonic is not an acceptable substitute for `pdflatex`. Font resolution differs.
- The ML load predictor, the heuristic writing checks, and a synthetic fixture to
  exercise an unexercised path were all considered and rejected. Do not revive them.
- The work queue is SERVED, not generated. A workbook was a second copy of the
  truth that went stale on every record change, and it was lossy in the other
  direction too: Numbers imports .xlsx rather than editing it, so a morning of ticks
  was saved into a .numbers document the loop could not read. Two views with one of
  them lossy is worse than one view. There is no second store and no import step.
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
- Hunter's allowance is READ, not assumed. The free plan was believed to be 25 to 50
  verifications a month; the account endpoint says 100 verifications and 50 searches.
  A run stops at the reserve rather than exhausting the month silently, and every
  call is logged to content/hunter-ledger.json.
- `accept_all` is not a verification. dvtrading.co and gulfstream.com accept any
  address at the domain, so a positive answer says nothing about the person and
  those addresses stay labelled guesses however high the score.
- A recruiter gets the light touch and it never names their work. A profile whose
  headline says recruiter, talent, program manager, university relations, campus,
  people ops, or sourcer is a recruiter.
- A person recorded with no message written for them is deleted from
  `content/contacts.yaml`, not parked there. That file replaced
  content/linkedin-profiles.yaml on 2026-08-13, which held only the LinkedIn half of
  each company and let one human sit in two places under two channels.
- A profile whose location cannot answer the posting is dropped unless there is a
  stated reason to keep it. A three token name came off an NUS profile against Seattle and
  San Jose reqs and was dropped; one contact is Riverside against Cary and was kept
  because the firm is multi-office and the address verified. Where one is kept, the
  reason prints in the draft.
- Assignment ranks by strength of identification, then team match, then how many
  independent sources agree on the person, then engineer over recruiter, then a
  confirmed address over a connection request. A LinkedIn profile that names the team
  outranks an email address belonging to a stranger.
- `content/rite-internship.yaml` contains a `capabilities_added_after_the_dossier` block.
  Those capabilities are claimable as the approved bullets state them. State no mechanism,
  figure, or architecture for them, because none is recorded.

## What the compiler just unblocked

`pdflatex` is now installed and on PATH. Several items were declared and not enforced
purely because nothing could compile. They are now reachable:

- `tex-pdf-unchecked`. The PDF checks on the `.tex` path: banned codepoints, unknown non
  ASCII, one page, placeholder markers on rendered output.
- `tex-markup-shorthand`. TeX is expected to convert a double hyphen to an en dash and a
  triple to an em dash in body text, the same transform class already characterized for
  Typst. It was never shipped because the premise was unmeasured. Measure it with a
  fixture now, then scope the rule to `.tex` body text with comments stripped, exactly as
  was done for `.typ`. The master has zero occurrences today, so adoption starts clean.
- Per block compile verification. `--verify-each` currently proves brace and environment
  balance only, which is a weaker claim than compiling. Upgrade it.
- `--fit`, which is written and unexercised.

## Tasks this session, in order

1. Confirm `pdflatex --version` answers, then run the full suites and report the baseline.
2. Calibrate the fill floor from real measurements. The RESPEC resume measures 81 percent
   and the measurement is known to read low, so its true fill is higher, and it is a
   document the user would have sent. The 90 percent figure was a guess made before
   anyone had a number. Measure the Dynamo cut and the master's first page, then propose a
   floor with the measurements behind it. A floor that fails known good documents is a
   false positive.
3. Delete the RESPEC artifact rather than padding it. It came from the retired Typst path
   and was never sent. Say in the commit message that this is removing an obsolete
   artifact, not suppressing a finding.
4. Run `--fit` on the NVIDIA Dynamo cut. Report the entry ids kept, the ids cut with a
   reason each, the page count, and the fill.
5. Reframe one bullet in that cut so the feature is exercised on real copy. Lead with the
   fact the posting cares about. Print the word level diff against the master.
6. Take `Leveraged` to `Combined` in the `homeability` entry. <!-- writing-lint: allow=banned-word reason="names the banned word in order to ask for its removal; the removal landed in a later commit, cited by description rather than by hash because the history was rewritten to purge personal data and every hash from before that rewrite is dangling" -->
7. Close out `tex-markup-shorthand` and `tex-pdf-unchecked` per the section above.
8. Retire the Typst resume path properly now that the `.tex` path renders. Do not leave
   two live renderers.

## Stop condition

Paste the baseline suites, the fill calibration with its measurements, the Dynamo cut with
page count and fill, the reframe diff, and the regenerated manifest. Then stop. The user
decides whether the application goes out.

## What not to do

Do not add a rule beyond the tasks above. Do not ship a line count heuristic as a
substitute for measuring fill. Do not edit bullet wording outside the bounded reframing
rule. Do not delete or weaken a check to make a run green. Do not push. Do not add a
remote.

## Outstanding, and not yours to fix

The user needs to revoke a Hugging Face token that was exposed in an earlier chat, and to
decide what happens to client material sitting in a private repo on a personal account.
Both are theirs. Do not act on either, and do not add a remote to this repo until the
second is closed.
