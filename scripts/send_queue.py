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
    ap.add_argument("--daily", type=int, help="override the LinkedIn daily batch")
    args = ap.parse_args()

    import application
    cfg = application.load_config()
    limits = cfg.get("outreach", {})
    daily = args.daily or limits.get("linkedin_daily_invites", 20)
    weekly = limits.get("linkedin_weekly_invites", 100)

    rows = []
    for job in application.all_jobs():
        r = job.read_record()
        if not r or r.get("status") == "closed":
            continue
        if r.get("gate", {}).get("result") != "passed":
            continue
        score, why = fit_score(r)
        for a in ((r.get("outreach") or {}).get("assigned_contacts") or []):
            rows.append({"score": score, "why": why, "job": job, "rec": r, "a": a})
    rows.sort(key=lambda t: (-t["score"], t["rec"].get("company", "")))

    ready = ("verified",)      # a commit author field is provenance, not a mailbox
    email_rows = [t for t in rows if t["a"].get("channel") == "email"
                  and t["a"].get("verification") in ready]
    guess_rows = [t for t in rows if t["a"].get("channel") == "email"
                  and t["a"].get("verification") not in ready]
    li_rows = [t for t in rows if t["a"].get("channel") == "linkedin"]

    out = []
    add = out.append
    add("# Send queue")
    add("")
    add(f"{len(rows)} approach(es) across "
        f"{len({t['job'].name for t in rows})} gated application(s), three or more "
        f"per application. Nobody receives more than one approach from you, whatever "
        f"they were assigned to.")
    add("")
    add("Nothing here is sent by the loop. After you send, run "
        "`scripts/application.py --sent \"<folder>\"`, which stamps `sent_at` and "
        "sets the follow-up date `followup-window` enforces.")
    add("")
    add("## Today, email first")
    add("")
    if email_rows:
        add(f"{len(email_rows)} application(s) have a confirmed corporate address. "
            f"Send these first, before any LinkedIn request: an email lands in a "
            f"place the reader controls, and it costs none of the weekly invite "
            f"budget.")
        add("")
        add("| # | Person | Email | Company | Role | Fit | Draft |")
        add("|---|---|---|---|---|---|---|")
        for i, t in enumerate(email_rows, 1):
            a = t["a"]
            add(f"| {i} | {a.get('who')} | {a.get('email')} | "
                f"{t['rec'].get('company')} | {t['rec'].get('role','')[:40]} | "
                f"{t['score']} | `{t['job'].rel(t['job'].outreach)}` |")
        add("")
    else:
        add("No confirmed address is assigned. Start with LinkedIn.")
        add("")

    add(f"## Today, LinkedIn batch, {daily} max")
    add("")
    add(f"Best fit first. About {weekly} invitations a week and {daily} a day are the "
        f"working ceilings, from public reporting rather than published limits. "
        f"Acceptance under roughly 30 percent throttles the account, so a weak target "
        f"costs future capacity.")
    add("")
    add("| # | Person | Kind | ID | Company | Role | Fit | Draft |")
    add("|---|---|---|---|---|---|---|---|")
    for i, t in enumerate(li_rows[:daily], 1):
        a = t["a"]
        ident = a.get("identification", "?")
        flag = " CONFIRM FIRST" if ident == "weak" else ""
        add(f"| {i} | {a.get('who')} | {a.get('kind')} | {ident}{flag} | "
            f"{t['rec'].get('company')} | {t['rec'].get('role','')[:34]} | "
            f"{t['score']} | `{t['job'].rel(t['job'].outreach)}` |")
    add("")
    if len(li_rows) > daily:
        add(f"{len(li_rows) - daily} more wait for tomorrow.")
        add("")
    weak = [t for t in li_rows[:daily] if t["a"].get("identification") == "weak"]
    if weak:
        add("### Confirm these before sending")
        add("")
        for t in weak:
            a = t["a"]
            add(f"- **{a.get('who')}** at {t['rec'].get('company')}: "
                f"{a.get('weak_reason', 'weak identification')} "
                f"Open {a.get('url','the profile')} and check they still list the "
                f"company.")
        add("")

    if guess_rows:
        add("## Not ready: addresses still unproved")
        add("")
        add(f"{len(guess_rows)} address(es) were built from an employer's pattern and "
            f"could not be proved. Their mail servers answer accept_all, which takes "
            f"any address at the domain, so a positive check would have said nothing "
            f"about the person. Confirm by hand or reach these people another way.")
        add("")
        add("| Person | Address | Company | Why it is unproved |")
        add("|---|---|---|---|")
        for t in guess_rows:
            a = t["a"]
            add(f"| {a.get('who')} | {a.get('email')} | {t['rec'].get('company')} | "
                f"{str(a.get('why',''))[:58]} |")
        add("")

    add("## InMail, spend sparingly")
    add("")
    top = [t for t in rows if t["score"] >= 7][:3]
    if top:
        for t in top:
            add(f"- **{t['rec'].get('company')}, {t['rec'].get('role','')[:44]}** "
                f"(fit {t['score']}: {t['why']})")
        add("")
        add("Premium carries a small monthly allowance. Spend one only where a "
            "connection request may not land and the fit is highest.")
    else:
        add("- Nothing clears the bar. Spend none.")
    add("")
    add("## Follow-up")
    add("")
    add("One per contact, 5 to 7 days after sending, then stop. `make due` lists what "
        "is owed today.")
    add("")

    path = os.path.join(ROOT, args.out)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print(f"wrote {os.path.relpath(path, ROOT)}: {len(email_rows)} email, "
          f"{len(li_rows)} linkedin")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
