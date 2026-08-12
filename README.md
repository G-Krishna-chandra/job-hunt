# job-hunt

A Claude Code-native engine that turns one job posting into a tailored resume plus
staged outreach, and logs it. You chat with it; it edits your materials and runs the
loop. It stops short of hitting submit so every application still gets a human glance.

## How it works
Open this folder in Claude Code (or the desktop app's Code tab). CLAUDE.md is the
operating brain. For any job, run:

    /apply <path to JD.txt, or a job URL, or paste the JD text>

Claude will classify the role, select your highest-signal projects from
content/portfolio.yaml, render a one-page PDF, draft artifact-led outreach, and log
the row. Then you review and send.

If a job needs a skill no existing project can show even after reframing, the loop
runs the Build path: it names the gap, researches 2-3 candidate projects, ranks them
on a signal rubric, and proposes the top one with a short design. On your go it builds
it in a new standalone repo, then graduates it into portfolio.yaml so the gap closes
for every future role in that category. You can also trigger this directly:

    /build-project <a missing skill, a JD, or a domain>

The strongest use is proactive: build one project for each recurring gap on your own
time, ahead of need, so on-demand builds stay rare.

## One-time setup
1. Install a TeX engine (for rendering resumes):
       brew install --cask basictex     # then: sudo tlmgr install lastpage
   pdflatex is pinned in writing-rules.toml, because the character transforms it
   applies were measured against one version and are only true of that version.
2. Fill in content/portfolio.yaml. It's pre-populated with your real projects, but
   every line marked CONFIRM needs a real value (contact info, exact titles/dates,
   GPA if >=3.6, real CS coursework, and trimming skills to what's actually true).
   This file is the whole system's fuel; spend 20 minutes making it accurate once.
3. Optional keys (both have free tiers):
       export GITHUB_TOKEN=...    # raises GitHub API rate limits for email finding
       export HUNTER_API_KEY=...  # verifies guessed emails before you send

## Layout
    CLAUDE.md                 operating rules + the per-job loop + autonomy boundary
    content/portfolio.yaml    master content library (superset, tagged by category)
    templates/master-resume.tex  every entry at final wording, two pages by design
    scripts/fetch_jd.py       posting URL -> plain-text JD (via each board's JSON API)
    scripts/cut_resume.py     master -> tailored one-page .tex, by deleting entries
    scripts/find_emails.py    GitHub commit-email finder + pattern/verify
    outreach/playbook.md      who to contact, what to send, message templates
    jobs/tracker.csv          application + outreach tracker
    .claude/commands/apply.md the /apply slash command
    .claude/commands/build-project.md  the /build-project slash command

## Daily flow
- Pull fresh roles from the fast-updating lists (SimplifyJobs, and the zshah101 RSS
  feed for early drops). Star/subscribe so new postings come to you.
- For each promising one: `/apply <url>`, review the staged resume + outreach, send.
- Batch the warm-referral asks weekly; they outperform cold outreach.

## What it will not do
Auto-submit applications or auto-send emails. It stages everything ready to go; you
approve. See the autonomy boundary section in CLAUDE.md for why.
