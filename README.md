# job-hunt

A Claude Code-native engine that turns one job posting into a tailored resume plus
staged outreach, and logs it. You chat with it; it edits your materials and runs the
loop. It stops short of hitting submit so every application still gets a human glance.

## How it works
Open this folder in Claude Code (or the desktop app's Code tab). CLAUDE.md is the
operating brain. For any job, run:

    /apply <path to JD.txt, or a job URL, or paste the JD text>

Claude will classify the role, choose which entries of templates/master-resume.tex to
keep, render and check a one-page PDF, write a cover letter, draft artifact-led
outreach, and record the application. Everything for one job lands in one folder,
`job-content/<Company> - <Role>/`. Then you review and send.

content/portfolio.yaml is NOT a resume source. templates/master-resume.tex holds
every entry at final wording and a tailored resume is that file with whole entries
deleted. The library is what selection reasons over, plus the skills bank behind the
Technologies line.

If a job needs a skill no existing project can show even after reframing, the loop
runs the Build path: it names the gap, researches 2-3 candidate projects, ranks them
on a signal rubric, and proposes the top one with a short design. On your go it builds
it in a new standalone repo, then graduates it into portfolio.yaml so the gap closes
for every future role in that category. You can also trigger this directly:

    /build-project <a missing skill, a JD, or a domain>

The strongest use is proactive: build one project for each recurring gap on your own
time, ahead of need, so on-demand builds stay rare.

## One-time setup
1. Check the TeX engine. It is installed:
       pdflatex --version
   The version must match `[renderer] version` in writing-rules.toml or the gate
   refuses to render, because the character transforms pdfTeX applies were measured
   against one version and are only true of that version. If you are setting this up
   fresh: `brew install --cask basictex` then `sudo tlmgr install lastpage`.
2. Keep content/portfolio.yaml accurate. Every line marked CONFIRM needs a real
   value, and `placeholder-marker` now BLOCKS a CONFIRM from rendering, so an
   unfilled field fails the run rather than shipping on a resume. The skills bank
   additionally needs `used_in` on every entry: a skill no portfolio entry evidences
   cannot be emitted at all. Five entries sit at `used_in: []` today.
3. Optional keys (both have free tiers):
       export GITHUB_TOKEN=...    # raises GitHub API rate limits for email finding
       export HUNTER_API_KEY=...  # verifies guessed emails before you send

## One page is a ceiling, and there is a floor
`resume-one-page` catches overflow. `[cut] target_fill` catches the other end: a cut
that leaves the page a fifth empty reads as thin experience and wastes space an entry
could have occupied. Both are enforced on the rendered PDF, so neither is eyeballed.
The floor is calibrated by rendering every one-page cut of the master, not chosen.

## Layout
    CLAUDE.md                 operating rules + the per-job loop + autonomy boundary
    docs/SESSION-BRIEF.md     decisions already made, and why; read before changing one
    content/portfolio.yaml    selection library + skills bank with used_in provenance
    content/rite-internship.yaml  the Rite dossier: metrics, conditions, do_not_claim
    content/internal/         gitignored sidecars; internal_only never enters an artifact
    templates/master-resume.tex  every entry at final wording, two pages by design
    job-content/<job>/        one folder per application, constant filenames inside
    scripts/fetch_jd.py       posting URL -> plain-text JD (via each board's JSON API)
    scripts/cut_resume.py     master -> tailored one-page .tex, by deleting entries
    scripts/select_skills.py  the Technologies line, selected and ordered per posting
    scripts/cover_letter.py   letter scaffold and word count (the prose is yours)
    scripts/outreach.py       outreach draft, with verification status per target
    scripts/application.py    the application record, the tracker view, follow-ups
    scripts/find_emails.py    GitHub commit-email finder + pattern/verify
    outreach/playbook.md      who to contact, what to send, message templates
    make queue                every view over the records, served, never a file

### The enforcement layer
    writing-rules.toml        the canonical rules. The only place a rule is stated
    WRITING-RULES.md          generated from it. Never hand edit
    scripts/lint_writing.py   the checker. Exit 2 means the checks never ran
    scripts/apply_gate.py     the gate. Nothing is send-ready until it exits 0
    tests/negative_control.py every rule demonstrated capable of failing
    tests/gate_control.py     every gate refusal demonstrated
    tests/path_control.py     the loop against a job name built to break quoting
    Makefile                  make lint / controls / paths / tracker / due / gate

## Daily flow
- Pull fresh roles from the fast-updating lists (SimplifyJobs, and the zshah101 RSS
  feed for early drops). Star/subscribe so new postings come to you.
- For each promising one: `/apply <url>`, review the staged folder, send.
- After sending: `scripts/application.py --sent "<folder>"`, then `make due` tells you
  when the single follow-up is owed.
- Before committing anything: `make lint` and `make controls`.
- Batch the warm-referral asks weekly; they outperform cold outreach.

## What it will not do
Auto-submit applications or auto-send emails. It stages everything ready to go; you
approve. There is also no candidate-side apply API to build against: the job board
read endpoints are public, but Greenhouse's apply endpoint takes the employer's key
and Workday's is OAuth scoped to the employer tenant. Browser automation against a
careers form is the only route left, and it violates most sites' terms and risks the
candidacy. See the autonomy boundary section in CLAUDE.md.

It also will not scrape LinkedIn, and will not present an unverified pattern address
as a target ready to send.
