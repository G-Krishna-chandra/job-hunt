# CONTRIBUTING

Three standards. They are short, and they are the whole review.

## 1. Every new check ships with a fixture proving it fires

A rule with no fixture in `tests/negative_control.py` fails `make controls` by name.
This is enforced, not encouraged.

Add the rule, then add a fixture root under `tests/fixtures/<name>/` carrying a
deliberate violation, then register it:

```python
"your-rule-id": [(["--root", f"{FIX}/your_fixture"], 12)],   # 12 = the line it fires on
```

Both directions matter. Where a rule has an exemption or an override, prove the
exemption is load-bearing too: strip it and show the finding coming back. The
`outreach-template-version` fixtures do this: one stamped wrong, one not stamped at
all. The company-slug controls do it by removing the declaration and asserting
the wrong slug returns.

**Why this is rule number one.** This repo has shipped inert checks. One read config
from a section that did not exist and passed everything for a phase. A lock was
taken on a file that `os.replace` swaps, so it excluded nothing. Both were plausible
code that a reviewer would sign off. Neither would have survived being watched fail.

A check you have not watched fail is a check you have not tested.

Then register the id in `IMPLEMENTED` in `scripts/lint_writing.py` and declare it in
the profile's `writing-rules.toml`. `verify_register` checks both directions and
will refuse a rule marked enforced with no code, or code with no register entry.

## 2. No rule is stated in two places

Punctuation, banned words, character caps, thresholds: they live in
`writing-rules.toml` and nowhere else. `WRITING-RULES.md` is GENERATED from it
(`make manifest`); never edit it by hand.

If a rule is restated in a doc, the two copies will disagree, and the one that is not
enforced will be the one people read. When you need to reference a rule in prose,
name it and let the config hold the value.

The same applies to facts about a person. Graduation date sat in three places and
they disagreed for months. It is in `profile/profile.toml` now, read rather than
remembered.

## 3. A rule that cannot be checked is declared, not implied

Some standards are real and not mechanically checkable: "no it's-not-X-it's-Y
constructions", "cut hedges", "one line per bullet". These belong in the manifest
with `status = "declared"` and an honest note saying no checker enforces them.

What they must not do is sit in the enforced column with nothing behind them, or
live only in a comment where nobody will find them. A declared rule is a rule
someone holds by hand, and saying so is the point.

## Working on this

```
make doctor SUITES=1     configuration and the checks
make lint                the rules over every file
make controls            every rule demonstrated capable of failing
make paths               the loop against a job name built to break quoting
make queue-control       the server writes, refuses, and never sends
make cap-control         the per-employer application cap
make outreach-control    one message per person, no placeholders
make onboard-control     onboarding refuses before it invents, then builds a profile
make purge-control       a wrapped name is caught where a literal grep misses it
make install-hooks       refuse any commit that adds a contact name or an address
make purge-since REV=..  per commit sweep, for everything after a given commit
make fit-control         an off-target posting is refused before a resume is cut
make worklist-control    the task chain never shows a blocked task
make metrics-control     the idle rule counts a 10m gap and excludes a 20m one
.venv/bin/python tests/gate_control.py     every gate refusal fires
```

Run all of them before proposing a change. They take a few minutes.

## Things that will get a change sent back

- **Weakening a check because your change tripped it.** Widening an allowlist,
  relaxing a threshold, or adding an exemption to make a failure go away. If a
  threshold genuinely needs to move, move it with the measurement behind it and say
  what you measured.
- **Adding a second copy of a view.** Serve it, do not write it. See ARCHITECTURE.md.
- **A number with no provenance.** Every threshold in the config carries how it was
  arrived at. A guess presented as a calibration is worse than an obvious guess.
- **Touching `profile/`.** It is one person's data and it is gitignored. Nothing in
  the engine may assume its contents, and no fixture may be built from it.
- **Anything that sends.** No mail client, no outbound request on a send path, no
  browser automation against a careers form. There is a control asserting the server
  has no send path; keep it true.

## Personal data

`profile/content/contacts.yaml` holds real people gathered from public sources who
never volunteered their details. It is gitignored, absent from `profile.example/`,
and created empty by `make setup`.

Do not add a sample of it, do not use it in a fixture, and do not include it in a bug
report. If you need contact-shaped data for a test, invent it.
