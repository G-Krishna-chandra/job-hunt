# ARCHITECTURE

The parts that are not obvious from reading the code, and the reasons behind them.
Each of these was arrived at by something going wrong; the failure is recorded with
the decision because the decision is hard to argue with once you know the failure.

## The record is the only store

`profile/job-content/<Company> - <Role>/application.json` is the single source of
truth for an application. There is no database, no spreadsheet, no export.

There was a spreadsheet. It went stale between regenerations, and so did the CSV
tracker and the markdown send queue that replaced parts of it. All three are gone.
The queue server serves views computed from the records at request time, and ticking
a box POSTs into the record. A view on disk drifts the moment a record changes, and
being read-only does not exempt it: it only makes the drift silent.

If you add a view, serve it. Do not write it.

## Two writers, one lock

A batch script in a terminal and the queue server can both write the same record.
Without a lock the loser's change is not corrupted, it is silently discarded. That
cost four live records once: applications already sent lost their `applied_at` and
`sent_at`.

Every record change goes through `Job.update_record(mutate)`, which holds an
exclusive `flock` across read, mutate and write.

The lock is taken on the job **folder**, not on the record file. This is the subtle
part: `write_record` replaces the file via `os.replace`, which swaps the inode, so a
lock held on the old file protects nothing. The folder is stable.

A single-writer convention was considered and rejected. A convention cannot be
demonstrated capable of failing, and this one had already failed.

## The gate, and its order

`scripts/apply_gate.py` is what decides an application is ready. The order is not
arbitrary:

```
snapshot  ->  generate  ->  lint sources  ->  render  ->  lint FRESH artifacts  ->  present
```

- **Snapshot first.** The gate works out what a run produced by diffing against the
  snapshot. A snapshot taken after generating makes the run invisible. A snapshot
  taken once at the top of a batch makes every folder after the first look like an
  unregistered write, and the whole batch refuses.
- **Lint the artifacts the run just rendered**, not artifacts found lying around.
  The gate hashes the PDF at render and again at lint and refuses if they differ
  (`stale-artifact`). Otherwise it would happily bless yesterday's PDF.
- **Exit 2 is a refusal, not a pass.** If the linter itself failed, the checks never
  ran, and "no findings" means nothing. This is `linter-error-is-refusal`.

Everything a run writes must match an `[[artifacts.registry]]` pattern. An
unregistered file refuses the run. Fail closed: a file nobody declared is a file
nobody checked.

## The negative control rule

**Every check ships with a fixture proving it can fail.** A rule with no fixture
fails `make controls` by name.

This is the most important convention here and the easiest to skip. The repo has
produced inert checks more than once:

- `contact-verification` read its config from a `[outreach]` section that did not
  exist, so it returned no findings and passed everything. It sat green for a phase.
- A file lock was taken on a file that `os.replace` swaps, so it excluded nothing.

Both looked like working code and both were caught by a control, not by review. The
rule follows: a check you have not watched fail is a check you have not tested.

Controls also run in the other direction. `verify_register` compares the enforced
rules in the config against the `IMPLEMENTED` set in the linter, both ways: a rule
marked enforced with no code, and code with no register entry, are each a hole.

Fixtures that must track the real system are BUILT at test time rather than checked
in. See `build_pdf_fixtures()` and `stamp_outreach_fixtures()`. A checked-in
fixture that mirrors live behaviour drifts, and then gets silenced for being noisy.

## The template fingerprint

Every outreach draft ends with a stamp: a hash of the message hooks and the six
functions that assemble a message.

This exists because of the one defect in the outreach path that reads as correct. A
stale resume overflows a page and the page-count check catches it. A stale draft is
fluent, on-message English that was approved once, and nothing about reading it says
which version it is. Templates were rewritten four times in one session with drafts
regenerated per affected folder each round, which is not the same as regenerating
all of them.

The obvious check for this is silently empty: `job-content/*/outreach.md` is
gitignored, so `git diff` reports no change however stale a draft is.

A missing stamp fails exactly like a wrong one, because a draft written before
stamping existed is the one most likely to be stale. The hash covers what produces
the words and not the roster table or the footer, so editing furniture does not
invalidate every draft.

## The profile split

The engine is shared. One person's data is not. `scripts/profile_paths.py` resolves
the profile: `JOB_HUNT_PROFILE`, then `[profile] dir` in `engine.toml`, then
`profile/`.

The profile lives **inside** the checkout. The linter walks the filesystem rather
than asking git what is tracked, so a gitignored directory here is still linted; a
profile parked outside the tree would silently stop being checked.

Config patterns for personal artifacts are **profile-relative**, the way
`[job_folder] root` always was. This relativity is the whole risk of the split, and
it bit once in the direction hardest to notice: the `[cover_letter] pdf_glob`
exemption stopped matching, so every cover letter began failing `resume-page-fill`,
a floor that exists because an underfilled *resume* wastes a cut entry and that a
letter is supposed to sit under. A check that starts firing where it was exempted is
as wrong as one that stops firing.

`template-identity` used to read the master from git HEAD. It cannot: the master
holds a real resume and is deliberately untracked, so asking git would fail for
everyone forever. It compares against `profile/.master-lock.json`, written by
`make lock-master`, which keeps the property it existed for: a cut from an
unrecorded master cannot be reproduced.

## Thresholds are measured, not chosen

`target_fill` is calibrated against every one-page cut of a real master, and the
measurement is recorded in the config next to the number. `max_mention_chars`,
follow-up windows and the letter length range each carry their reasoning.

The example profile ships `target_fill` explicitly marked PROVISIONAL, because no
measurement exists for a master that does not exist yet. Shipping a calibrated
number for someone else's content would be presenting a guess as a measurement.

If a threshold needs to move, move it with the measurement behind it. Do not relax
one because your change tripped it.

## Eligibility is checked before anything is generated

Three bars, each with tests in both directions: closed applicant pools, advanced
degree requirements, and non-US locations. The last one exists because eleven gated
postings turned out to be in London, Toronto and Montreal, which F-1 CPT and OPT do
not authorise. A posting listing both Toronto and Seattle is kept: one eligible site
is enough.

Company plus role is the identity of an application. An existing record is added to,
never rewritten. `run_cohort` once overwrote four live records because its duplicate
check only skipped when the URL also matched.
