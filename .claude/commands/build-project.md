---
description: Research, rank, and build a high-signal project to fill a resume gap
argument-hint: <missing skill, a JD path/URL, or a domain e.g. "distributed systems">
---

Run the Build path from CLAUDE.md to fill this gap:

$ARGUMENTS

If $ARGUMENTS is a JD, extract the specific missing skill from its hard requirements
first. If it's already a skill or domain, use it directly.

Then:
1. Name the gap precisely (the exact missing thing, not the broad category).
2. Research with web search + the relevant stack: what small artifact most
   convincingly demonstrates this skill in this domain? Propose 2-3 candidate ideas,
   one sentence each.
3. Score each on the signal rubric (gap fit, defensibility, scope realism,
   reusability, differentiation) and rank them. Show the scores briefly.
4. Present the top idea with a one-paragraph design: what it does, the core design
   decision, the stack, what "done" means, and the single metric to report. Then
   STOP and get my go before writing code (skip this only if I've told you to
   auto-build the top idea).
5. On go: build it in a NEW standalone repo (ask where, or default to `../<name>`).
   Implement the core, write real tests, write an honest README with the why + the
   result. Real incremental commits only; never fake or backdate history.
6. Graduate it into profile/content/portfolio.yaml with correct tags, signal, stack, link,
   and per-category bullets (real metrics only). If this was triggered by a specific
   job, re-select and rebuild that resume so the new project is used.

Keep me in the loop at the design checkpoint. Everything after that go can run
autonomously. Report the repo path and the portfolio.yaml diff when done.
