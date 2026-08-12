#!/usr/bin/env python3
"""
Build job-content/_send-queue.md: what to send, in what order, at what pace.

    python scripts/send_queue.py

Accumulates rather than being rewritten. It reads every application record, so a new
cohort's applications join the queue in fit order instead of being appended at the
end where the freshest postings would sit behind older ones.

Two tracks, paced separately because they throttle separately.

LinkedIn. Roughly 100 invitations a week and 20 to 25 a day are the working ceilings,
from public reporting rather than published limits, so they are treated as estimates.
Premium removes the monthly cap on personalised notes, so every request carries one.
The reason the queue is ordered by fit rather than by convenience is that acceptance
below roughly 30 percent throttles an account: a weak target is not free, it costs
future capacity.

Email. Tuesday through Thursday morning, one to one from the user's own address, in
batches rather than dumped, because volume from a personal address wrecks its
sending reputation and that is unrecoverable. Confirmed addresses go in the earliest
batches; a pattern guess waits until it is verified or is dropped.

InMail is a THIRD channel and is deliberately scarce. Premium carries a small monthly
allowance, they reach someone with no connection request, and they allow far more
than 300 characters. Spending one is a decision per application, not a default, so
this lists the few worth it and why rather than drafting one for every row.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# Fit is scored from what the record already knows, not from a fresh judgment, so the
# order is reproducible and arguable rather than a feeling.
def fit_score(record):
    score, why = 0, []
    primary = (record.get("classification") or {}).get("primary")
    if primary == "ai_ml":
        score += 3; why.append("ai_ml primary")
    elif primary == "systems":
        score += 3; why.append("systems primary")
    elif primary == "fullstack":
        score += 1; why.append("fullstack primary")
    skills = record.get("resume", {}).get("skills_line", "") or ""
    for kw in ("vLLM", "PagedAttention", "paged KV cache", "continuous batching"):
        if kw in skills:
            score += 1
    matched = record.get("resume", {}).get("skills_selected", {}).get("jd_matched")
    if matched:
        score += len(matched)
        why.append(f"{len(matched)} JD keyword(s) matched")
    if record.get("cover_letter", {}).get("included"):
        score += 1; why.append("letter written")
    return score, ", ".join(why) or "no signal recorded"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--out", default="job-content/_send-queue.md")
    args = ap.parse_args()

    import application
    cfg = application.load_config()
    limits = cfg.get("outreach", {})
    daily = limits.get("linkedin_daily_invites", 20)
    weekly = limits.get("linkedin_weekly_invites", 100)

    rows = []
    for job in application.all_jobs():
        r = job.read_record()
        if not r or r.get("gate", {}).get("result") != "passed":
            continue
        score, why = fit_score(r)
        rows.append((score, why, job, r))
    rows.sort(key=lambda t: -t[0])

    leads = [t for t in rows if t[3].get("outreach", {}).get("is_lead_for_company")]
    covered = [t for t in rows if not t[3].get("outreach", {}).get("is_lead_for_company")]

    out = []
    add = out.append
    add("# Send queue")
    add("")
    add(f"{len(rows)} gated application(s). {len(leads)} carry an outreach approach; "
        f"{len(covered)} are covered by another application at the same company.")
    add("")
    add("Nothing here is sent by the loop. the user sends, one to one, and runs "
        "`scripts/application.py --sent \"<folder>\"` afterwards, which stamps "
        "`sent_at` and sets the follow-up date that `followup-window` enforces.")
    add("")
    add("## Track 1: LinkedIn")
    add("")
    add(f"Batches of {daily} a day, about {weekly} a week. Those are rules of thumb "
        f"from public reporting, not published limits. Best fit first, because "
        f"acceptance below roughly 30 percent throttles the account: a weak target "
        f"costs future capacity rather than being free.")
    add("")
    add("Use note 1 when the search surfaces someone whose work is nameable. Use "
        "note 2 only when it does not. A forced compliment underperforms no note.")
    add("")
    add("| # | Company | Role | Fit | Search URL |")
    add("|---|---|---|---|---|")
    for i, (score, _why, job, r) in enumerate(leads, 1):
        url = r.get("outreach", {}).get("linkedin_search_url", "")
        add(f"| {i} | {r.get('company')} | {r.get('role', '')[:44]} | {score} | "
            f"[search]({url}) |")
    add("")
    add("## Track 2: email")
    add("")
    add("Tuesday to Thursday morning Pacific, from the user's own address, one to one. "
        "Confirmed addresses first; a pattern guess waits for verification or is "
        "dropped. HUNTER_API_KEY is not set, so nothing pattern derived is verified.")
    add("")
    confirmed = [t for t in leads if any(
        c.get("verification") in ("confirmed", "hunter verified")
        for c in t[3].get("outreach", {}).get("targets", []))]
    guesses = [t for t in leads if t not in confirmed]
    add(f"### Batch 1, confirmed addresses ({len(confirmed)})")
    add("")
    for score, _why, job, r in confirmed:
        targets = r.get("outreach", {}).get("targets", [])
        names = ", ".join(f"{c['name']} <{c['email']}>" for c in targets[:3])
        add(f"- **{r.get('company')}**, fit {score}. {names}")
        add(f"  Draft: `{job.rel(job.outreach)}`")
    add("")
    add(f"### Held, unverified guesses ({len(guesses)})")
    add("")
    if guesses:
        add("Not send-ready. Each is a hypothesis about the company's address format. "
            "Verify by hand or drop.")
        for score, _why, job, r in guesses:
            targets = r.get("outreach", {}).get("targets", [])
            add(f"- **{r.get('company')}**, fit {score}. "
                f"{targets[0]['email'] if targets else 'none found'} "
                f"({targets[0]['source'] if targets else ''})")
    else:
        add("None.")
    add("")
    add("## Track 3: InMail, spend sparingly")
    add("")
    add("Premium carries a small monthly allowance. They reach someone with no "
        "connection request and allow far more than 300 characters, which is worth "
        "spending only where the fit is highest AND the target is senior enough that "
        "a connection request may not land.")
    add("")
    top = [t for t in leads if t[0] >= 6][:3]
    if top:
        for score, why, job, r in top:
            add(f"- **{r.get('company')}, {r.get('role','')[:48]}** (fit {score}: {why})")
            add(f"  Worth an InMail because the resume and the posting overlap on the "
                f"specific system, not on the job family.")
    else:
        add("- None in the queue yet clears the bar. Spend none.")
    add("")
    add("## Covered by another application")
    add("")
    add("One approach per company. These carry no separate outreach.")
    add("")
    for _score, _why, job, r in covered:
        add(f"- {job.name}  ->  covered by `{r.get('outreach', {}).get('covered_by', '?')}`")
    add("")

    path = os.path.join(ROOT, args.out)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print(f"wrote {os.path.relpath(path, ROOT)}: {len(leads)} approach(es), "
          f"{len(covered)} covered")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
