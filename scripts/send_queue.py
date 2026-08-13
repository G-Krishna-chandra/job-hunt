#!/usr/bin/env python3
"""
What to send, in what order, at what pace. Computed, never written to a file.

    served as the send queue tab on `make queue`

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
sending reputation and that is unrecoverable. Verified addresses go in the earliest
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


def batches(daily=None, weekly=None):
    """The send queue, computed rather than written to a file. -> dict

    A markdown file was a second view that went stale between regenerations, which
    is the same drift the workbook had. Read-only does not exempt a view from
    drifting; it only means the drift is silent.

    Email first: a verified address costs none of the weekly invite budget and lands
    somewhere the reader controls. VERIFIED ONLY, whatever the provenance, because
    three commit-sourced addresses bounced and a bounce costs sender reputation on
    every later send.
    """
    import application
    import outreach
    cfg = application.load_config()
    limits = cfg.get("outreach", {})
    daily = daily or limits.get("linkedin_daily_invites", 20)
    weekly = weekly or limits.get("linkedin_weekly_invites", 100)

    email, linkedin, unproved = [], [], []
    for job in application.all_jobs():
        rec = job.read_record()
        if not rec or rec.get("status") == "closed":
            continue
        if (rec.get("gate") or {}).get("result") != "passed":
            continue
        score, why = fit_score(rec)
        for p in (rec.get("outreach") or {}).get("assigned_contacts") or []:
            row = {"folder": job.name, "company": rec.get("company"),
                   "role": rec.get("role"), "fit": score, "why": why,
                   "who": p.get("who"), "kind": p.get("kind"),
                   "channel": p.get("channel"),
                   "reach": p.get("email") or p.get("url") or "",
                   "verification": p.get("verification"),
                   "identification": p.get("identification"),
                   "weak_reason": p.get("weak_reason"),
                   "location_note": p.get("location_note"),
                   "sent_at": p.get("sent_at"), "replied_at": p.get("replied_at"),
                   "draft": os.path.relpath(job.outreach, ROOT)}
            if p.get("channel") == "email":
                (email if p.get("verification") in outreach.SEND_READY
                 else unproved).append(row)
            else:
                linkedin.append(row)
    key = lambda r: (r["sent_at"] is not None, -r["fit"], r["company"], r["who"] or "")
    email.sort(key=key); linkedin.sort(key=key); unproved.sort(key=key)

    # Pacing. About `weekly` invitations a week and `daily` a day are the working
    # ceilings, from public reporting rather than published limits, and acceptance
    # under roughly 30 percent throttles the account, so a weak target costs future
    # capacity. Anyone already sent to does not consume a slot again.
    pending_li = [r for r in linkedin if not r["sent_at"]]
    for i, r in enumerate(pending_li):
        r["day"] = i // daily + 1
    return {"email": email, "linkedin": linkedin, "unproved": unproved,
            "daily": daily, "weekly": weekly,
            "days": (len(pending_li) + daily - 1) // daily}
