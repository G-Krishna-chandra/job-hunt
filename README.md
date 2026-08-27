# job-hunt

A tailoring and outreach engine for internship applications. Given a job posting, it
classifies the role, cuts a one-page resume from your master, drafts a cover letter
and outreach, records the application, and refuses to call any of it ready until a
gate has checked the rendered artifacts.

It stops at the point of submission. Deliberately.

## What it will not do

Read this before deciding whether it is the tool you want.

- **It is built for software and adjacent technical roles, and only those.** The
  tag vocabulary it classifies and selects by (systems, ai_ml, fullstack, infra)
  and both listing feeds it sources from are software internship lists. If you are
  applying for design, mechanical, bio, finance-not-quant-dev, or anything else,
  the loop itself will run, but the sourcing will surface nothing you want and the
  tags will mean nothing on your content. The onboarding says this before it asks
  you anything, and it refuses a tag outside that set rather than guessing.
- **It does not submit applications.** There is no candidate-side apply API to build
  against. Greenhouse's job board READ endpoints are public, which is what the
  fetcher uses; its apply endpoint authenticates with the employer's own key, and
  Workday's recruiting API is OAuth-scoped to the employer's tenant. Browser
  automation against a careers form is the only remaining route: it violates most
  sites' terms, it risks the candidacy, and it cannot be tested without submitting
  real applications to real employers. Please do not open an issue asking for it.
- **It does not send email or LinkedIn requests.** It writes messages and stages
  them. You press send.
- **It does not scrape LinkedIn.** What it emits is a URL to open and a search string
  to paste. Profiles are recorded by hand, after a human looks at them.
- **It does not invent numbers.** Every metric in a bullet has to trace to something
  you can show. A bullet that needs a figure you do not have stays qualitative.

## Setup

Needs Python 3.11+ and a TeX distribution providing `pdflatex`.

```
git clone <this repo> && cd job-hunt
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
make onboard RESUME=path/to/your-resume.pdf
```

`make onboard` builds the profile from the resume you already have. It is the
supported path in; everything below it is what it does, in case you would rather do
a step by hand.

Seven steps, each re-runnable on its own with `make onboard REDO=<step>`:

| step | what it produces |
|---|---|
| `identity` | `profile.toml`: name, contact, school, graduation, work authorisation |
| `master` | `templates/master-resume.tex` with `%% ENTRY` markers, from your resume |
| `portfolio` | `content/portfolio.yaml`: tags, signal, and per-skill `used_in` |
| `rules` | `writing-rules.toml`, defaults shown and yours to change |
| `renderer` | your TeX version pinned, and characterised on YOUR engine |
| `floor` | `target_fill`, measured by rendering every subset of YOUR entries |
| `demo` | one tailored resume from a sample posting, run through the gate |

It asks rather than guesses wherever extraction cannot be certain, and any question
that fell back to a default is listed at the end so you can check it.

Two things it will tell you and that are worth reading twice. Your master resume is
**two pages by design**: one page is the ceiling for a tailored *cut*, not for the
master. And you **never edit an entry's wording to make a cut fit**: tailoring
deletes whole entries and nothing else, because otherwise the words a recruiter
reads are not the words you approved.

`make setup` still exists and copies `profile.example/` if you would rather start
from a worked dummy and fill it in yourself. `make doctor` reports what is
configured either way.

## Where your data lives

Everything personal is under `profile/`, which is gitignored whole:

```
profile/
  profile.toml              you: name, school, graduation, authorisation
  writing-rules.toml        your rules, and the artifact registry
  templates/master-resume.tex
  content/portfolio.yaml    the tagged content library and skills bank
  content/contacts.yaml     real people. NEVER COMMITTED. See below.
  job-content/<Company> - <Role>/    one folder per application
  .env                      API keys
```

`profile.example/` is committed and holds the structure with worked dummy content.
It is what `make setup` copies.

Point at a different directory with `JOB_HUNT_PROFILE=/path`, or `[profile] dir` in
`engine.toml`. One checkout can serve two people.

### contacts.yaml stays on your machine

`profile/content/contacts.yaml` holds real people's names, corporate email addresses
and profile URLs. Every one of them was gathered from public sources, and none of
them volunteered their details for this purpose. Public is not the same as
volunteered.

It is gitignored, it has no counterpart in `profile.example/`, and `make setup`
creates it empty. Do not commit it, paste it into an issue, or hand it to a
collaborator.

## The daily flow

```
make queue        # serves the work queue on 127.0.0.1:8765
```

Four tabs, all views over `profile/job-content/*/application.json`, which is the
only store. Nothing is written to disk as a second copy, because a view on disk
drifts the moment a record changes and read-only does not exempt it.

- **applications**: every posting, filterable by status and progress. Defaults to
  rows with something outstanding rather than everything.
- **send queue**: the daily LinkedIn batch and the email batch, best fit first,
  verified addresses only.
- **tracker**: the whole table.
- **focus**: one job, worked end to end. The posting, the rendered resume and
  letter, the question sheet, the people and the drafts written for them, the apply
  link and the status ticks, plus a chat scoped to that job for the questions a form
  actually asks. Next and previous walk whatever the filters left, so fifty folders
  are worked down in place. The chat runs `claude -p` on your own login, keeps a
  thread per job on the record, can edit that job's files, and has no shell: it
  cannot send, and neither can anything else here.

A row with no JD shows a paste box; submitting runs fetch, generate and gate as
background steps. `open` opens the employer's form in a tab and marks the row
opened, with the time. It does not tick applied and does not submit anything: you
come back and either tick applied or dismiss the row with a reason.

Per job, by hand:

```
.venv/bin/python scripts/fetch_jd.py <url>
.venv/bin/python scripts/generate.py --job "<folder>" --rank <ids> --primary <tag>
.venv/bin/python scripts/apply_gate.py --snapshot
.venv/bin/python scripts/apply_gate.py --run --job "<folder>"
```

The gate renders with pdflatex, proves the PDF it checks is the one it just
rendered, and lints the fresh artifacts. Exit 0 means ready for your review. Exit 2
is the gate itself failing, which is a refusal, never a pass.

## Checks

```
make lint              the rules over every file
make controls          every rule demonstrated capable of failing
make doctor SUITES=1   configuration plus the checks
```

`make controls` is the one to understand. Every enforced rule ships with a fixture
proving it fires; a rule with no fixture fails the run by name. See CONTRIBUTING.md.

## Reading further

- `ARCHITECTURE.md`: the parts that are not obvious from the code
- `CONTRIBUTING.md`: the standard a change is held to
- `CLAUDE.md`: the operating loop, if you drive this with an agent
- `profile/WRITING-RULES.md`: generated from your rules; never edited by hand
