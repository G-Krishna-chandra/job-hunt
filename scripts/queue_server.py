#!/usr/bin/env python3
"""
The work queue, served locally: a view over the records and a control surface.

    make queue                      # http://127.0.0.1:8765
    python scripts/queue_server.py --port 8765 --rebuild-pending

WHY THIS REPLACED A SPREADSHEET. The workbook was a generated artifact, so it went
stale the moment a record changed, and it was lossy in the other direction too:
Numbers imports .xlsx rather than editing it, so a morning of ticks was saved into a
.numbers document the loop could not read and was lost. Two views of one truth, one
of them lossy, is worse than one view. There is no import step here and no export
step: a tick is a POST that lands in job-content/<folder>/application.json, which
stays the only store. No SQLite, no second copy.

WHAT IT WILL NOT DO. It never sends. There is no SMTP client, no mail library, no
outbound request of any kind in this file, and no endpoint that could reach a person:
the routes generate and stage, and the drafts still wait for the user to send them by
hand. It binds 127.0.0.1 only, so nothing off this machine can reach it even on a
shared network.

CONCURRENCY: A FILE LOCK, NOT A SINGLE WRITER RULE. Two writers genuinely exist now,
a batch script in a terminal and this server answering a tick, and "only run one at a
time" is a convention that cannot be made to fail in a control. Every record change
here goes through application.Job.update_record, which holds an exclusive flock on
the record across read, mutate and write, so a lost update is impossible rather than
unlikely. tests/server_control.py proves it by racing two writers at one record.

Generation runs one job at a time on a single worker thread, because apply_gate's
snapshot is global state and two concurrent gate runs would each see the other's
files as unregistered writes. A queued row says so while it waits.

A record whose folder has a job running is not tickable, and the page says why. The
lock protects a write; it cannot protect a tick made in the middle of a thirty second
generation that is going to rewrite the same document from its own copy.
"""
import argparse
import html
import json
import mimetypes
import os
import queue
import re
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import profile_paths

PENDING = profile_paths.profile_path("job-content", "_pending.json",
                                     required=False)
PY = sys.executable

# The selection a generate run needs. The server does not invent these: choosing
# which entries survive a cut is the judgment this loop exists to support, so the
# paste form carries them as editable defaults and the row records what was used.
DEFAULTS = {
    "rank": "hackmarket,technologies,homeability,mlcompiler,cris",
    "prefer": "languages,infrastructure,data,systems_ml",
    "coursework": ("Data Structures \\& Algorithms, Advanced Programming, "
                   "Discrete Mathematics, Probability \\& Statistics, Linear Algebra"),
    "primary": "fullstack",
    "secondary": "ai_ml",
}

JOBS = {}                      # id -> {step, state, error, folder, gate}
JOBS_LOCK = threading.Lock()
WORK = queue.Queue()
RUNNING_FOLDERS = set()

# The per-job assistant. Its own queue and its own worker, because a question
# asked while a form is open must not wait behind a thirty second render, and a
# render must not wait behind a question.
CHAT = {}                      # id -> {state, reply, error, folder}
CHAT_LOCK = threading.Lock()
CHAT_WORK = queue.Queue()

# Scope, stated to the assistant rather than enforced by a sandbox, and this file
# says so instead of implying otherwise. What IS enforced is the tool list below:
# without Bash it cannot run a mailer, a curl, or one of this repo's own scripts,
# which is what keeps "it never sends" true of the assistant as well as the server.
CHAT_TOOLS = "Read,Edit,Write,Grep,Glob"
CHAT_SCOPE = """You are helping with ONE job application in this repo.

  folder: {folder}
  company: {company}
  role: {role}
  its files: {dir}

Work on that application only. Read and edit the files in that folder and its
application.json record when asked. Do not touch another application's folder, the
master resume, or the content library: a tailored cut is made by deleting whole
entries from the master, never by editing the master itself.

You cannot send anything and must not try to. There is no mail path here and the
send controls are the user's, by hand. Drafting, rewriting and judging are yours.

The repo's writing rules apply to anything a recruiter will read: no em dashes or
en dashes, no invented numbers, and a tailored file's vocabulary stays a subset of
the master's. If a claim needs a figure that is not already recorded, say so rather
than supplying one.
"""


# --------------------------------------------------------------------------
# rows
# --------------------------------------------------------------------------

def rebuild_pending():
    """Every row a cohort run could not turn into a folder. -> count written.

    Read out of the cohort fetch logs, which already record why each row stopped.
    A fetch failure is the actionable one: the posting exists and a human can copy
    it. Ineligible and capped rows are listed too, so the page accounts for every
    row in the batch rather than quietly dropping the ones nothing can be done
    about.
    """
    import glob
    import application
    rows, seen = [], set()
    was = {r["folder"].lower(): r for r in load_pending()}
    for path in sorted(glob.glob(profile_paths.profile_path("job-content",
                                              "_cohort-*d-fetch.json"))):
        cohort = os.path.basename(path).split("-")[1].rstrip("d")
        for row in json.load(open(path, encoding="utf-8")):
            if row["state"] in ("fetched", "already generated"):
                continue
            job = application.Job.for_posting(row["company"], row["title"])
            if os.path.exists(job.record):
                continue                      # it has a folder now
            key = job.name.lower()
            if key in seen:
                continue
            seen.add(key)
            entry = {"company": row["company"], "title": row["title"],
                     "url": row["url"], "state": row["state"],
                     "detail": row["detail"], "cohort": int(cohort),
                     "folder": job.name}
            # A dismissal is a decision, and a rebuild reads the cohort logs, which
            # know nothing about it. Carry it across or every rebuild resurrects
            # every row the user has already ruled out.
            prior = was.get(key) or {}
            if prior.get("dismissed"):
                entry["dismissed"] = True
                entry["dismissed_reason"] = prior.get("dismissed_reason")
            rows.append(entry)
    with open(PENDING, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2)
        f.write("\n")
    return len(rows)


def load_pending():
    if not os.path.exists(PENDING):
        return []
    with open(PENDING, encoding="utf-8") as f:
        return json.load(f)


def _letter_words(job):
    """-1 when this folder wants no letter, otherwise the body's word count."""
    import cover_letter
    if not os.path.exists(job.cover_tex):
        return -1
    try:
        return cover_letter.word_count(job.cover_tex)
    except Exception:                                  # noqa: BLE001
        return 0


# What the page opens on. Everything else is one filter click away, because a page
# worked from daily should open on the work rather than on the archive. `generated`
# is in here because a generated folder still has to be applied to.
DEFAULT_STATUS = ("generated", "staged", "refused", "no JD")

# Every status a row can carry, in the order the filter bar offers them.
ALL_STATUS = ("generated", "staged", "refused", "no JD", "closed", "dismissed",
              "ineligible", "capped")

PROGRESS = ("applied", "not applied", "opened", "emailed", "not emailed",
            "linkedin sent", "not sent", "follow-up due")


def _letter_paragraphs(job):
    """What is in the letter's body now, split back into boxes. The page edits what
    generate drafted rather than opening five empty fields."""
    import re
    import cover_letter
    if not os.path.exists(job.cover_tex):
        return []
    text = open(job.cover_tex, encoding="utf-8").read()
    m = re.search(re.escape(cover_letter.BODY_START) + r"(.*?)"
                  + re.escape(cover_letter.BODY_END), text, re.S)
    if not m:
        return []
    out = []
    for block in re.findall(r"\\begin\{onecolentry\}(.*?)\\end\{onecolentry\}",
                            m.group(1), re.S):
        out.append(re.sub(r"\s+", " ", block).strip())
    return out


def _days_since(stamp):
    """-> whole days between an ISO stamp and now, or None.

    Tolerates both shapes on purpose: applied_at and sent_at are dates, opened_at is
    a full timestamp, and a record written by an older version has neither.
    """
    if not stamp:
        return None
    import datetime
    try:
        when = datetime.datetime.fromisoformat(stamp)
    except ValueError:
        return None
    return (datetime.datetime.now() - when).days


def outstanding_why(r, today):
    """What is still owed on this row. -> [reason], empty when nothing is.

    The default view is this rather than a list of statuses, because "generated"
    stopped meaning "to do" the moment applying and emailing became ticks: nine
    finished applications were filling a page meant for work.

    A ticked emailed box is not proof the mail arrived. Two ByteDance rows read as
    done while three of their messages had bounced and the four verified
    replacements sat assigned and unwritten, so a bounce on the record and a
    contact with a route and no send date both put a row back on the list.
    """
    if r["kind"] == "pending":
        # Only a row that can be pasted is outstanding. Capped and ineligible rows
        # are accounted for, not owed: nothing the user does today changes them.
        return ["no JD"] if r["status"] == "no JD" and not r.get("dismissed") else []
    if r.get("dismissed"):
        return []
    why = []
    # An open the user started and never closed. Independent of status on purpose:
    # the button only appears on generated rows, but a record can carry an open
    # through a later status change, and the loop is still his to close.
    unresolved_open = bool(r.get("opened_at")) and not r["applied"]

    def open_reason():
        days = r.get("opened_days")
        if days is None or days < 1:
            return "opened today, no decision yet"
        return f"opened {days} day(s) ago, no decision yet"

    if r["status"] in ("no JD", "refused", "staged"):
        why.append(r["status"])
    elif r["status"] == "generated":
        if not r["applied"]:
            why.append(open_reason() if unresolved_open else "not applied")
        elif not r["emailed"] and not r["linkedin"]:
            why.append("applied, not written to")
    if unresolved_open and not any("no decision yet" in w for w in why):
        why.append(open_reason())
    if r.get("bounced"):
        why.append(f"{r['bounced']} address bounced")
    if r.get("unsent"):
        why.append(f"{r['unsent']} contact(s) not written to")
    # Outreach state only counts once a folder HAS contacts. An unstaffed folder is
    # ready to submit and waiting on a later staffing pass, not on the user, and
    # listing it as owed every day would bury the rows that are.
    if r["kind"] == "folder" and r["contacts"] and not r["sendable"]:
        why.append("no verified address")
    if r["kind"] == "folder" and r["contacts"] and r["profiles"] < 5:
        why.append(f"{r['profiles']} of 5 profiles")
    if (r.get("followup_date") and not r["followed_up"]
            and r["followup_date"] <= today):
        why.append("follow-up due")
    return why


def row_status(rec, job):
    """The REASON, not the fact of being out of the way.

    "dismissed" was doing two jobs: it said a row had left the working set, and it
    replaced whatever had actually put it there. A capped row and a row ruled out by
    hand are not the same thing, and rendering both as the same word pushed the real
    reason into small text underneath. The flag says a row is out; the status says
    why it is out.
    """
    if rec.get("status") == "closed":
        return "closed"
    if rec.get("status") == "dismissed":
        return (rec.get("dismissed_reason") or "dismissed").strip()
    if not os.path.exists(job.jd):
        return "no JD"
    gate = (rec.get("gate") or {}).get("result")
    if gate == "passed":
        return "generated"
    return "refused" if gate == "refused" else "staged"


def rows():
    """Every row the queue knows about: real folders first, then pending."""
    import application
    import send_queue
    out = []
    for job in application.all_jobs():
        rec = job.read_record()
        if not rec:
            continue
        fit, why = send_queue.fit_score(rec)
        res = rec.get("resume") or {}
        people = (rec.get("outreach") or {}).get("assigned_contacts") or []
        out.append({
            "kind": "folder", "folder": job.name,
            "company": rec.get("company", ""), "role": rec.get("role", ""),
            "status": row_status(rec, job),
            "closed_reason": rec.get("closed_reason") or rec.get("dismissed_reason"),
            "cohort": (rec.get("listing") or {}).get("age_days_at_fetch"),
            "fit": fit, "fit_why": why,
            "pages": res.get("pages"), "fill": res.get("fill"),
            "gate": (rec.get("gate") or {}).get("result"),
            "gate_at": (rec.get("gate") or {}).get("at"),
            "url": rec.get("source_url") or "",
            "contacts": len(people),
            "verified": sum(1 for p in people
                            if p.get("channel") != "email"
                            or p.get("verification") == "verified"),
            "sendable": sum(1 for p in people
                            if p.get("channel") == "email"
                            and p.get("verification") == "verified"),
            "applied": bool(rec.get("applied_at")), "applied_at": rec.get("applied_at"),
            "opened_at": rec.get("opened_at"),
            "opened_days": _days_since(rec.get("opened_at")),
            "emailed": "email" in ((rec.get("outreach") or {}).get("sent_channels") or []),
            "linkedin": "linkedin" in ((rec.get("outreach") or {}).get("sent_channels") or []),
            "followed_up": bool(rec.get("followed_up_at")),
            "followup_date": (rec.get("outreach") or {}).get("followup_date"),
            "files": {k: os.path.relpath(v, ROOT) for k, v in (
                ("resume", job.resume_pdf), ("letter", job.cover_pdf),
                ("questions", job.questions), ("outreach", job.outreach))
                if os.path.exists(v)},
            "running": job.name in RUNNING_FOLDERS,
            "dismissed": rec.get("status") in ("closed", "dismissed"),
            "bounced": len((rec.get("outreach") or {}).get("bounced") or []),
            "profiles": sum(1 for p in people if p.get("url")),
            "unsent": sum(1 for p in people
                          if (p.get("email") or p.get("url"))
                          and not p.get("sent_at")),
            "letter_words": _letter_words(job),
            "letter_paragraphs": _letter_paragraphs(job),
            "letter_wanted": (rec.get("cover_letter") or {}).get("accepted_by_form"),
            # For ordering the worklist. There is no posted date on a record, so
            # the posting's age is reconstructed from when it was fetched and how
            # old the feed said it was then. It is a derivation, not a stamp, and
            # worklist.py says so where it uses it.
            "generated_at": rec.get("generated_at"),
            "age_at_fetch": (rec.get("listing") or {}).get("age_days_at_fetch"),
            "sent_at": rec.get("sent_at"),
        })
    have = {j.name.lower() for j in application.all_jobs()
            if os.path.exists(j.record)}
    for p in load_pending():
        # A pasted row has a folder now. _pending.json is only pruned on rebuild,
        # so without this the row the user just generated is still offered for
        # pasting, under both statuses at once.
        if p["folder"].lower() in have:
            continue
        out.append({
            "kind": "pending", "folder": p["folder"], "company": p["company"],
            "role": p["title"],
            # A dismissed capped row is still capped. Only a row with no state of
            # its own falls back to the reason the user gave.
            "status": ({"fetch failed": "no JD", "not fetched": "no JD"}.get(
                           p["state"], p["state"])
                       if p["state"] not in ("fetch failed", "not fetched")
                       or not p.get("dismissed")
                       else (p.get("dismissed_reason") or "dismissed").strip()),
            "dismissed": bool(p.get("dismissed")),
            "detail": p.get("detail", ""),
            "cohort": p.get("cohort"),
            "url": p.get("url", ""), "fit": None, "contacts": 0, "verified": 0,
            "sendable": 0, "files": {}, "running": p["folder"] in RUNNING_FOLDERS,
        })
    out.sort(key=lambda r: ((0, r["cohort"]) if r.get("cohort") is not None else (1, 0),
                            -(r.get("fit") or 0), r["company"], r["role"]))
    # Numbered over the WHOLE list, not the filtered view, so "row 12" means the
    # same row after a filter changes and can be said out loud in a conversation.
    import datetime
    today = datetime.date.today().isoformat()
    for i, r in enumerate(out, 1):
        r["n"] = i
        r["why"] = outstanding_why(r, today)
        r["outstanding"] = bool(r["why"])
    return out


# --------------------------------------------------------------------------
# one job, everything about it
# --------------------------------------------------------------------------

def _read_text(path, limit=400000):
    if not path or not os.path.exists(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()[:limit]


def _messages_by_person(text, people):
    """The block of outreach.md written for each assigned person.

    The drafts are one markdown file with a section per person, because that is
    what the user reads before sending. The focus view needs them the other way
    round, beside the person they are addressed to, so the file is split rather
    than a second copy of every message being written somewhere.
    """
    if not text:
        return {}
    out = {}
    for block in re.split(r"(?m)^## ", text)[1:]:
        head = block.splitlines()[0] if block.splitlines() else ""
        for p in people:
            who = (p.get("who") or "").strip()
            if who and who in head:
                out.setdefault(who, []).append("## " + block.rstrip())
    return {k: "\n\n".join(v) for k, v in out.items()}


def focus_payload(folder):
    """Everything needed to work one application without leaving the page."""
    import application
    job = application.Job(folder)
    rec = job.read_record()
    if not rec:
        raise ValueError(f"no record for {folder!r}")
    people = (rec.get("outreach") or {}).get("assigned_contacts") or []
    bodies = _messages_by_person(_read_text(job.outreach), people)
    files = {k: os.path.relpath(v, ROOT) for k, v in
             (("resume", job.resume_pdf), ("letter", job.cover_pdf))
             if os.path.exists(v)}
    chat = rec.get("assistant") or {}
    return {
        "folder": folder,
        "company": rec.get("company", ""), "role": rec.get("role", ""),
        "url": rec.get("source_url") or "",
        "status": row_status(rec, job),
        "running": folder in RUNNING_FOLDERS,
        "jd": _read_text(job.jd),
        "questions": _read_text(job.questions),
        "outreach": _read_text(job.outreach),
        "files": files,
        "fit_read": rec.get("fit_read"),
        "listing_category": (rec.get("listing") or {}).get("category"),
        "gate": (rec.get("gate") or {}).get("result"),
        "pages": (rec.get("resume") or {}).get("pages"),
        "fill": (rec.get("resume") or {}).get("fill"),
        "letter_wanted": (rec.get("cover_letter") or {}).get("accepted_by_form"),
        "applied": bool(rec.get("applied_at")), "applied_at": rec.get("applied_at"),
        "opened_at": rec.get("opened_at"),
        "emailed": "email" in ((rec.get("outreach") or {}).get("sent_channels") or []),
        "linkedin": "linkedin" in ((rec.get("outreach") or {}).get("sent_channels") or []),
        "followed_up": bool(rec.get("followed_up_at")),
        "contacts": [{
            "who": p.get("who"), "kind": p.get("kind"), "channel": p.get("channel"),
            "email": p.get("email"), "url": p.get("url"),
            "headline": p.get("headline"), "identification": p.get("identification"),
            "verification": p.get("verification"), "sent_at": p.get("sent_at"),
            "replied_at": p.get("replied_at"),
            "message": bodies.get((p.get("who") or "").strip()),
        } for p in people],
        "chat": {"session_id": chat.get("session_id"),
                 "turns": chat.get("turns") or []},
        # The verb this job currently owes. The panes open on whatever it is
        # about, so the thing being worked is the thing already on screen.
        "task": _task_for_folder(folder),
        "outcome": rec.get("outcome") or {},
    }


def _task_for_folder(folder):
    import worklist
    for t in worklist.tasks(rows()):
        if t["folder"] == folder:
            return {"kind": t["kind"], "verb": t["verb"], "chips": t["chips"]}
    return None


# --------------------------------------------------------------------------
# the per-job assistant, shelled out to the CLI the user already signs in to
# --------------------------------------------------------------------------

def chat_worker():
    while True:
        cid, folder, message = CHAT_WORK.get()
        try:
            chat_run(cid, folder, message)
        except Exception as exc:                      # noqa: BLE001
            with CHAT_LOCK:
                CHAT.setdefault(cid, {}).update(
                    state="failed", error=f"{type(exc).__name__}: {exc}")
        finally:
            CHAT_WORK.task_done()


def chat_run(cid, folder, message):
    """One turn, through `claude -p`.

    THE CLI, NOT AN API. It runs as the user, on the login they already have, and
    it starts in the repo root so CLAUDE.md and the rest of the operating context
    load exactly as they do in a terminal. There is no key to hold here and no
    second place for one to leak from.

    THE SESSION ID IS THE THREAD. The first turn returns one in its JSON and it is
    written to the record; every later turn passes --resume, so a job keeps its own
    conversation across page reloads and across restarts of this server. Storing it
    on the record rather than in memory is the whole reason it survives either.
    """
    import application
    job = application.Job(folder)
    rec = job.read_record()
    if not rec:
        raise ValueError(f"no record for {folder!r}")
    sid = (rec.get("assistant") or {}).get("session_id")

    scope = CHAT_SCOPE.format(folder=folder, company=rec.get("company", ""),
                              role=rec.get("role", ""), dir=job.rel(job.dir))
    argv = ["claude", "-p", message, "--output-format", "json",
            "--permission-mode", "acceptEdits",
            "--allowedTools", CHAT_TOOLS,
            "--append-system-prompt", scope]
    if sid:
        argv += ["--resume", sid]
    with CHAT_LOCK:
        CHAT.setdefault(cid, {}).update(state="running", folder=folder)
    proc = subprocess.run(argv, capture_output=True, text=True, cwd=ROOT,
                          timeout=900)
    blob = (proc.stdout or "").strip()
    if proc.returncode != 0 and not blob:
        with CHAT_LOCK:
            CHAT[cid].update(state="failed",
                             error=(proc.stderr or "claude exited "
                                    f"{proc.returncode}").strip()[:600])
        return
    try:
        data = json.loads(blob)
    except json.JSONDecodeError:
        with CHAT_LOCK:
            CHAT[cid].update(state="failed",
                             error=f"claude did not return JSON: {blob[:400]}")
        return
    # `result` is where the CLI puts the text; the rest of the envelope is
    # accounting. Read defensively: a field that moves should degrade to showing
    # something rather than to a blank panel.
    reply = (data.get("result") or data.get("text")
             or "(no text in the reply)")
    new_sid = data.get("session_id") or sid
    if data.get("is_error"):
        with CHAT_LOCK:
            CHAT[cid].update(state="failed", error=str(reply)[:600])
        return

    import datetime
    stamp = datetime.datetime.now().isoformat(timespec="seconds")

    def mutate(r):
        a = r.setdefault("assistant", {})
        a["session_id"] = new_sid
        a.setdefault("turns", []).append(
            {"at": stamp, "you": message, "claude": reply})
        a["cost_usd"] = round(float(a.get("cost_usd") or 0)
                              + float(data.get("total_cost_usd") or 0), 4)

    job.update_record(mutate)
    with CHAT_LOCK:
        CHAT[cid].update(state="done", reply=reply, session_id=new_sid, at=stamp)


# --------------------------------------------------------------------------
# the paste pipeline, run on existing scripts
# --------------------------------------------------------------------------

def set_job(jid, **kw):
    with JOBS_LOCK:
        JOBS.setdefault(jid, {}).update(kw)


def worker():
    """One job at a time. apply_gate's snapshot is global, so two gate runs would
    each see the other's output as an unregistered write."""
    while True:
        jid, payload = WORK.get()
        folder = payload["folder"]
        RUNNING_FOLDERS.add(folder)
        try:
            run_pipeline(jid, payload)
        except Exception as exc:                      # noqa: BLE001
            set_job(jid, state="failed", error=f"{type(exc).__name__}: {exc}")
        finally:
            RUNNING_FOLDERS.discard(folder)
            WORK.task_done()


def run_pipeline(jid, p):
    """paste_jd, then generate, then apply_gate. Every step is an existing script
    invoked as it would be by hand; nothing here reimplements one of them."""
    folder = p["folder"]

    set_job(jid, step="paste_jd", state="running")
    argv = [PY, os.path.join(ROOT, "scripts", "paste_jd.py"), "--job", folder,
            "--company", p["company"], "--role", p["role"], "--url", p.get("url", "")]
    if p.get("cohort") not in (None, ""):
        argv += ["--cohort", str(p["cohort"])]
    proc = subprocess.run(argv, input=p["text"], capture_output=True, text=True,
                          cwd=ROOT)
    if proc.returncode != 0:
        return set_job(jid, state="failed",
                       error=(proc.stderr or proc.stdout).strip()[:600])

    set_job(jid, step="generate", state="running")
    proc = subprocess.run(
        [PY, os.path.join(ROOT, "scripts", "generate.py"), "--job", folder,
         "--rank", p.get("rank") or DEFAULTS["rank"],
         "--prefer", p.get("prefer") or DEFAULTS["prefer"],
         "--coursework", p.get("coursework") or DEFAULTS["coursework"],
         "--primary", p.get("primary") or DEFAULTS["primary"],
         "--secondary", p.get("secondary") or DEFAULTS["secondary"]],
        capture_output=True, text=True, cwd=ROOT)
    if proc.returncode != 0:
        return set_job(jid, state="failed",
                       error=(proc.stderr or proc.stdout).strip()[:600])

    set_job(jid, step="apply_gate", state="running")
    subprocess.run([PY, os.path.join(ROOT, "scripts", "apply_gate.py"), "--snapshot"],
                   capture_output=True, cwd=ROOT)
    proc = subprocess.run(
        [PY, os.path.join(ROOT, "scripts", "apply_gate.py"), "--run", "--job", folder],
        capture_output=True, text=True, cwd=ROOT)
    blob = proc.stdout + proc.stderr
    if proc.returncode != 0:
        # A gate refusal is a result, not a crash. The letter is a scaffold until
        # it is written, and that is the usual reason a fresh folder does not pass.
        tail = [l for l in blob.splitlines() if l.strip()][-6:]
        return set_job(jid, step="apply_gate", state="gate-failed",
                       error="\n".join(tail)[:600])
    set_job(jid, step="done", state="passed", gate="passed")


# --------------------------------------------------------------------------
# http
# --------------------------------------------------------------------------

def dismiss(folder, reason):
    """Rule a posting out, with the reason, and keep the record.

    The case this exists for is a hard stop the filter could not see: a citizenship
    line in the body of a posting nobody could fetch until it was pasted. Deleting
    the folder would only mean the next cohort run rediscovers it, so the row stays
    with its reason and leaves the working set.
    """
    import application
    if not reason.strip():
        raise ValueError("a dismissal needs a reason; that is the whole point of it")
    job = application.Job(folder)
    if os.path.exists(job.record):
        def mutate(d):
            d["status"] = "dismissed"
            d["dismissed_reason"] = reason.strip()
            d.setdefault("outreach", {})["assigned_contacts"] = []
            d["outreach"]["targets"] = []
        return job.update_record(mutate)
    rows = load_pending()
    hit = next((r for r in rows if r["folder"] == folder), None)
    if hit is None:
        raise ValueError(f"{folder!r} is neither a record nor a pending row")
    hit["dismissed"] = True
    hit["dismissed_reason"] = reason.strip()
    with open(PENDING, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2)
        f.write("\n")
    return hit


def write_letter(payload):
    """Put a written letter into a folder, lint it, and re-gate. -> (code, body)

    THE PROSE IS NOT GENERATED HERE. This writes what the user typed into the body
    span, runs the same linter the gate runs, and re-gates on the same script. It
    exists because the paste flow otherwise ends at a refused folder every time:
    the letter is the one step that needs judgment, and without somewhere to supply
    it the page could stage twelve folders and pass none of them.

    The linter runs FIRST and its findings come back to the row, so a banned word
    or a vocabulary superset is seen in the box where the sentence still is, rather
    than as a gate refusal after a render.
    """
    import application
    import cover_letter
    folder = payload.get("folder") or ""
    job = application.Job(folder)
    if not os.path.exists(job.record):
        return 404, {"error": f"no application record in {folder}"}
    if folder in RUNNING_FOLDERS:
        return 409, {"error": "a generation job is running on this folder"}
    paras = [p for p in (payload.get("paragraphs") or []) if p and p.strip()]
    if not paras:
        return 400, {"error": "no paragraphs given"}
    cover_letter.write_body(job, paras)

    proc = subprocess.run(
        [PY, os.path.join(ROOT, "scripts", "lint_writing.py"), "--paths",
         job.cover_tex], capture_output=True, text=True, cwd=ROOT)
    if proc.returncode == 2:
        return 500, {"error": "the linter itself failed:\n" + proc.stderr[:400]}
    if proc.returncode != 0:
        findings = [l.split(": ", 1)[-1] for l in proc.stdout.splitlines()
                    if ".tex:" in l]
        return 200, {"ok": False, "words": cover_letter.word_count(job.cover_tex),
                     "lint": findings or [proc.stdout.strip()[:400]]}

    subprocess.run([PY, os.path.join(ROOT, "scripts", "apply_gate.py"), "--snapshot"],
                   capture_output=True, cwd=ROOT)
    proc = subprocess.run(
        [PY, os.path.join(ROOT, "scripts", "apply_gate.py"), "--run", "--job", folder],
        capture_output=True, text=True, cwd=ROOT)
    if proc.returncode != 0:
        tail = [l for l in (proc.stdout + proc.stderr).splitlines() if l.strip()][-6:]
        return 200, {"ok": False, "words": cover_letter.word_count(job.cover_tex),
                     "gate": "refused", "lint": tail}
    return 200, {"ok": True, "gate": "passed",
                 "words": cover_letter.word_count(job.cover_tex)}


def contact_tick(folder, who, field, value):
    """Mark one PERSON sent or replied, inside the record that holds them.

    The send queue rows are people rather than applications, so they need their own
    state; without it the page could only say the application had been written to,
    not which of its three contacts had. Setting the first contact send also sets
    the application's sent_at, because followup-window is enforced against that and
    a follow-up is owed from the first approach rather than the last.
    """
    import application
    import datetime
    if folder in RUNNING_FOLDERS:
        raise ValueError("a generation job is running on this folder; try again "
                         "when it finishes")
    if field not in ("sent", "replied"):
        raise ValueError(f"unknown field {field!r}")
    today = datetime.date.today().isoformat()
    due = (datetime.date.today() + datetime.timedelta(days=6)).isoformat()
    due2 = (datetime.date.today() + datetime.timedelta(days=12)).isoformat()

    def mutate(d):
        out = d.setdefault("outreach", {})
        people = out.get("assigned_contacts") or []
        hit = next((p for p in people if p.get("who") == who), None)
        if hit is None:
            raise ValueError(f"{who!r} is not assigned to this application")
        hit[f"{field}_at"] = today if value else None
        if field == "sent":
            chans = set(out.get("sent_channels") or [])
            if value:
                chans.add(hit.get("channel") or "email")
                d["sent_at"] = d.get("sent_at") or today
                out["followup_date"] = out.get("followup_date") or due
                out["followup2_date"] = out.get("followup2_date") or due2
            elif not any(p.get("sent_at") for p in people):
                chans.clear()
                d["sent_at"] = None
                out["followup_date"] = None
                out["followup2_date"] = None
            out["sent_channels"] = sorted(chans)

    return application.Job(folder).update_record(mutate)


def set_outcome(folder, status, at=None):
    """What became of an application. Effort without this measures typing.

    Ghosted is set by hand and never inferred from silence: a timeout would write
    an outcome nobody observed, and an application that goes quiet for a month and
    then schedules a screen is not ghosted, it was slow.
    """
    import application
    import datetime
    import metrics
    if status not in metrics.OUTCOMES and status not in (None, ""):
        raise ValueError(f"unknown outcome {status!r}; "
                         f"one of {', '.join(metrics.OUTCOMES)}")
    when = at or datetime.date.today().isoformat()

    def mutate(d):
        if not status:
            d.pop("outcome", None)
        else:
            d["outcome"] = {"status": status, "at": when}

    return application.Job(folder).update_record(mutate)


def tick(folder, field, value):
    """A tick IS the data. applied_at and sent_at come from here and nowhere else,
    and followup-window is enforced against sent_at."""
    import application
    import datetime
    if folder in RUNNING_FOLDERS:
        raise ValueError("a generation job is running on this folder; try again "
                         "when it finishes")
    today = datetime.date.today().isoformat()
    now = datetime.datetime.now().isoformat(timespec="seconds")
    due = (datetime.date.today() + datetime.timedelta(days=6)).isoformat()
    due2 = (datetime.date.today() + datetime.timedelta(days=12)).isoformat()

    def mutate(d):
        out = d.setdefault("outreach", {})
        chans = set(out.get("sent_channels") or [])
        if field == "applied":
            d["applied_at"] = today if value else None
        elif field == "opened":
            # Opening the employer's form is not applying. A posting can be closed,
            # or the form can want a profile the user has no time to build right now,
            # and a tick would then record something that did not happen. So the open
            # is recorded as an open, with the moment it happened, and the row keeps
            # asking to be resolved until he applies or dismisses it.
            d["opened_at"] = now if value else None
        elif field in ("emailed", "linkedin"):
            chans.add(field) if value else chans.discard(field)
            out["sent_channels"] = sorted(chans)
            if chans:
                d["sent_at"] = d.get("sent_at") or today
                out["followup_date"] = out.get("followup_date") or due
                out["followup2_date"] = out.get("followup2_date") or due2
            else:
                d["sent_at"] = None
                out["followup_date"] = None
                out["followup2_date"] = None
        elif field == "followed_up":
            d["followed_up_at"] = today if value else None
        else:
            raise ValueError(f"unknown field {field!r}")

    return application.Job(folder).update_record(mutate)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parts = urllib.parse.urlparse(self.path)
        if parts.path == "/":
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if parts.path == "/api/rows":
            import cover_letter
            import worklist
            rs = rows()
            return self._send(200, {"rows": rs, "defaults": DEFAULTS,
                                    "tasks": worklist.tasks(rs),
                                    "kinds": list(worklist.KINDS),
                                    "verbs": worklist.VERB,
                                    "briefs": cover_letter.PARAGRAPH_BRIEFS,
                                    "status_all": list(ALL_STATUS),
                                    "status_default": list(DEFAULT_STATUS),
                                    "progress_all": list(PROGRESS)})
        if parts.path == "/api/metrics":
            import metrics
            return self._send(200, metrics.collect())
        if parts.path == "/api/queue":
            import send_queue
            return self._send(200, send_queue.batches())
        if parts.path == "/api/tracker":
            import application
            return self._send(200, {"rows": application.tracker_rows()})
        if parts.path == "/api/focus":
            folder = urllib.parse.parse_qs(parts.query).get("folder", [""])[0]
            try:
                return self._send(200, focus_payload(folder))
            except ValueError as exc:
                return self._send(404, {"error": str(exc)})
        if parts.path.startswith("/api/chat/"):
            cid = parts.path.rsplit("/", 1)[-1]
            with CHAT_LOCK:
                return self._send(200, CHAT.get(cid, {"state": "unknown"}))
        if parts.path.startswith("/api/job/"):
            jid = parts.path.rsplit("/", 1)[-1]
            with JOBS_LOCK:
                return self._send(200, JOBS.get(jid, {"state": "unknown"}))
        if parts.path == "/file":
            rel = urllib.parse.parse_qs(parts.query).get("path", [""])[0]
            full = os.path.realpath(os.path.join(ROOT, rel))
            base = os.path.realpath(profile_paths.profile_path("job-content"))
            # Anything outside job-content is not this server's to hand out, and
            # ".." in a query string is the oldest trick there is.
            if not full.startswith(base + os.sep) or not os.path.isfile(full):
                return self._send(404, {"error": "no such file under job-content"})
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            with open(full, "rb") as f:
                return self._send(200, f.read(), ctype)
        return self._send(404, {"error": "no such route"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._send(400, {"error": "body is not JSON"})
        parts = urllib.parse.urlparse(self.path)
        if parts.path == "/api/tick":
            try:
                tick(payload["folder"], payload["field"], bool(payload["value"]))
            except (ValueError, KeyError) as exc:
                return self._send(409, {"error": str(exc)})
            return self._send(200, {"ok": True})
        if parts.path == "/api/dismiss":
            try:
                dismiss(payload["folder"], payload.get("reason") or "")
            except (ValueError, KeyError) as exc:
                return self._send(409, {"error": str(exc)})
            return self._send(200, {"ok": True})
        if parts.path == "/api/letter":
            return self._send(*write_letter(payload))
        if parts.path == "/api/contact-tick":
            try:
                contact_tick(payload["folder"], payload["who"], payload["field"],
                             bool(payload["value"]))
            except (ValueError, KeyError) as exc:
                return self._send(409, {"error": str(exc)})
            return self._send(200, {"ok": True})
        if parts.path == "/api/beat":
            # One stamp on a single server side timeline, so two open tabs
            # extend the same interval instead of each counting the hour.
            import activity
            d, extended = activity.beat()
            return self._send(200, {"ok": True, "extended": extended,
                                    "seconds": activity.seconds(d)})
        if parts.path == "/api/outcome":
            try:
                set_outcome(payload["folder"], payload.get("status"),
                            payload.get("at"))
            except (ValueError, KeyError) as exc:
                return self._send(409, {"error": str(exc)})
            return self._send(200, {"ok": True})
        if parts.path == "/api/chat":
            folder = (payload.get("folder") or "").strip()
            message = (payload.get("message") or "").strip()
            if not folder or not message:
                return self._send(400, {"error": "folder and message are required"})
            if folder in RUNNING_FOLDERS:
                # The same rule a tick follows. A generation rewrites this folder's
                # files from its own copy, and an edit made underneath it is lost
                # without either side erroring.
                return self._send(409, {"error": (
                    "a generation is running on this folder; ask again when it "
                    "finishes, or the edit lands under a file being rewritten")})
            cid = f"c{int(time.time()*1000)}"
            with CHAT_LOCK:
                CHAT[cid] = {"state": "queued", "folder": folder}
            CHAT_WORK.put((cid, folder, message))
            return self._send(200, {"chat": cid})
        if parts.path == "/api/paste":
            text = payload.get("text") or ""
            if len(text.split()) < 250:
                return self._send(400, {"error": (
                    f"{len(text.split())} words, below the 250 word floor. That is "
                    f"page chrome rather than a posting; the floor is the fetcher's "
                    f"and it is not lowered for a paste.")})
            jid = f"j{int(time.time()*1000)}"
            set_job(jid, step="queued", state="queued", folder=payload["folder"])
            WORK.put((jid, payload))
            return self._send(200, {"job": jid})
        return self._send(404, {"error": "no such route"})


PAGE = r"""<!doctype html><html><head><meta charset="utf-8">
<title>job queue</title><style>
/* Light, and only light. One accent for the verb, one for anything overdue,
   grey for the rest. The dark theme plus dense orange reason text could not be
   scanned in daylight, which is what a page worked from every morning has to do. */
:root{--bg:#fdfdfc;--fg:#1c1c1a;--mut:#71716b;--line:#e4e4df;--accent:#0f52a8;
  --over:#b4331f;--chipbg:#f1f1ee;--ok:#0f52a8;--bad:#b4331f;--warn:#71716b}
*{box-sizing:border-box}body{margin:0;padding:18px;background:var(--bg);color:var(--fg);
font:13px/1.45 ui-monospace,SFMono-Regular,Menlo,monospace}
h1{font-size:15px;margin:0 0 4px}p.sub{color:var(--mut);margin:0 0 14px}
table{border-collapse:collapse;width:100%}th{text-align:left;font-weight:600;
border-bottom:1px solid var(--line);padding:6px 8px;color:var(--mut);font-size:11px;
text-transform:uppercase;letter-spacing:.04em}
td{border-bottom:1px solid var(--line);padding:6px 8px;vertical-align:top}
tr.pending td{background:color-mix(in srgb,var(--warn) 7%,transparent)}
/* Opened and not resolved. The row is louder than a pending one because it is
   a loop the user opened themselves and only they can close. */
tr.opened td{background:color-mix(in srgb,var(--warn) 16%,transparent)}
tr.opened td:first-child{border-left:3px solid var(--warn)}
.openedtag{color:var(--warn);font-size:11px;white-space:nowrap}
.role{font-weight:600}.mut{color:var(--mut)}
.pill{display:inline-block;padding:1px 6px;border-radius:9px;font-size:11px;border:1px solid var(--line)}
.generated{color:var(--ok);border-color:var(--ok)}.nojd{color:var(--warn);border-color:var(--warn)}
.closed{color:var(--mut)}.ineligible,.capped{color:var(--bad);border-color:var(--bad)}
a{color:inherit}button{font:inherit;cursor:pointer}
textarea{width:100%;height:90px;font:12px ui-monospace,Menlo,monospace}
input[type=text]{width:100%;font:12px ui-monospace,Menlo,monospace}
.paste{padding:8px;border:1px dashed var(--line);margin-top:6px}
.err{color:var(--bad);white-space:pre-wrap}
.run{color:var(--warn)}
nav{margin:0 0 12px}nav button{background:none;border:1px solid var(--line);color:var(--mut);
padding:4px 10px;margin-right:4px;border-radius:4px}
nav button.on{color:var(--fg);border-color:var(--fg)}
#filters{margin:0 0 12px;font-size:11px}
#filters .grp{margin:3px 0}
#filters b{color:var(--mut);text-transform:uppercase;letter-spacing:.04em;
margin-right:6px;font-weight:600}
#filters label{margin-right:8px;color:var(--mut);white-space:nowrap}
#filters label.on{color:var(--fg)}
#count{color:var(--fg);font-weight:600;margin-left:6px}
td.n{color:var(--mut);text-align:right;width:34px}
.apply{background:none;border:1px solid var(--ok);color:var(--ok);padding:1px 8px;
border-radius:4px;font-size:11px}
tr.done td{opacity:.55}
.dismiss{background:none;border:1px solid var(--line);color:var(--mut);
padding:1px 6px;border-radius:4px;font-size:11px}
h2{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--mut);
margin:18px 0 6px}
.day{margin:14px 0 4px;font-weight:600}
.warn{color:var(--warn)}.bad{color:var(--bad)}

/* worklist cards */
#title{font:600 13px/1.5 ui-monospace,monospace;color:var(--mut);margin:0 0 12px}
.list{display:flex;flex-direction:column;gap:8px;max-width:960px}
.card{border:1px solid var(--line);background:#fff;padding:10px 12px;cursor:pointer}
.card:hover{border-color:var(--accent)}
.card .top{display:flex;justify-content:space-between;align-items:baseline;gap:12px}
.verb{color:var(--accent);font-weight:600}
.verb.over{color:var(--over)}
.when{color:var(--mut);font-size:12px}
.who{margin:3px 0 7px}
.who .role{color:var(--mut)}
.foot{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.chip{background:var(--chipbg);color:var(--mut);padding:1px 7px;border-radius:2px;
  font-size:12px}
.chip.over{color:var(--over)}
.foot a{color:var(--fg);font-size:12px;margin-left:4px}
.tabs{display:flex;flex-wrap:wrap;gap:14px;margin:0 0 16px;padding-bottom:10px;
  border-bottom:1px solid var(--line);color:var(--mut);align-items:center}
.tabs b{color:var(--fg)}
.tabs .kind{cursor:pointer}
.tabs .kind.on{color:var(--accent)}
.tabs .right{margin-left:auto}
/* focus panes */
.pane{border:1px solid var(--line);background:#fff;min-width:0}
.pane.wide{grid-column:1 / -1}
.pane>h3{font:600 11px/1.5 ui-monospace,monospace;text-transform:uppercase;
  letter-spacing:.06em;color:var(--mut);margin:0;padding:8px 12px;cursor:pointer;
  display:flex;justify-content:space-between;align-items:center;gap:10px;
  user-select:none}
.pane>h3:hover{color:var(--fg)}
.pane>h3 .mark{color:var(--mut);font-weight:400}
.pane.shut>.body{display:none}
.pane.empty>h3{cursor:default;opacity:.6}
.pane>.body{padding:0 12px 12px}
.pane img,.pane iframe{width:100%;border:1px solid var(--line);display:block;background:#fff}
.pane iframe{height:520px}
.pane pre{white-space:pre-wrap;word-break:break-word;margin:0;
  font:12px/1.5 ui-monospace,monospace;max-height:320px;overflow:auto}
.person{border-top:1px solid var(--line);padding:8px 0}
.person:first-of-type{border-top:0}
.person pre{background:var(--chipbg);padding:8px;margin-top:6px;max-height:180px}
.person .chip{margin-left:6px}
.turn{border-top:1px solid var(--line);padding:8px 0}
.turn:first-child{border-top:0}
.turn .you{font-weight:600;margin-bottom:4px;white-space:pre-wrap}
.turn div:last-child{white-space:pre-wrap;word-break:break-word}

table.m{border-collapse:collapse;width:100%}
table.m td,table.m th{padding:3px 8px 3px 0;text-align:left;font-weight:400}
table.m th{color:var(--mut);font-size:11px;text-transform:uppercase;letter-spacing:.05em}
table.m .num{text-align:right;font-variant-numeric:tabular-nums}
.ticks2{margin-left:10px}
label.ct{margin-left:8px;color:var(--mut);font-size:12px;cursor:pointer}
.outcome{margin-left:auto;color:var(--mut)}
.outcome select{font:inherit;background:#fff;color:var(--fg);border:1px solid var(--line);
  padding:2px 4px;margin-left:6px}
.ticks{flex-wrap:wrap}

/* focus view: one job, everything about it, no leaving the page */
.fhead{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;
  border-bottom:1px solid var(--line);padding-bottom:10px;margin-bottom:10px;flex-wrap:wrap}
.frole{font-size:15px;font-weight:600}
.fnav{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.fnav button{font:inherit;padding:4px 10px;cursor:pointer}
.ticks{display:flex;gap:16px;align-items:center;flex-wrap:wrap;margin-bottom:12px}
.ticks label{cursor:pointer}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.pane{border:1px solid var(--line);padding:10px;min-width:0}
.pane.wide{grid-column:1 / -1}
.pane h3{font-size:12px;margin:0 0 8px;color:var(--mut);text-transform:uppercase;
  letter-spacing:.04em;font-weight:600}
.pane pre{white-space:pre-wrap;word-break:break-word;max-height:340px;overflow:auto;
  margin:0;font:12px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace}
.pane iframe{width:100%;height:520px;border:1px solid var(--line);background:#fff}
.contact{border-top:1px solid var(--line);padding:8px 0}
.contact:first-of-type{border-top:0}
pre.msg{background:rgba(127,127,127,.08);padding:8px;margin:6px 0 0;max-height:220px}
#chatlog{max-height:420px;overflow:auto;margin-bottom:8px}
.turn{border-top:1px solid var(--line);padding:8px 0}
.turn .you{white-space:pre-wrap;font-weight:600;margin-bottom:6px}
.turn .claude{white-space:pre-wrap;word-break:break-word}
#chatbox{width:100%;font:inherit;padding:6px;background:var(--bg);color:var(--fg);
  border:1px solid var(--line)}
#chatsend{font:inherit;padding:4px 12px;margin-top:6px;cursor:pointer}
button.focus{font:inherit;padding:2px 8px;cursor:pointer}
@media (max-width:900px){.grid{grid-template-columns:1fr}}
</style></head><body>
<h1 id="title">job queue</h1>
<nav id="tabs">
  <button data-tab="apps" class="on" onclick="go('apps')">worklist</button>
  <button data-tab="send" onclick="go('send')">send queue</button>
  <button data-tab="track" onclick="go('track')">tracker</button>
  <button data-tab="focus" onclick="go('focus')">focus</button>
  <button data-tab="metrics" onclick="go('metrics')">metrics</button>
</nav>
<div id="filters"></div>
<div id="root">loading</div>
<script>
let INIT=false,OUT=true; let DEF={},BRIEFS=[],STATUS_ALL=[],PROGRESS_ALL=[];
let FILTERED=[], FOCUS=null, FOCUSED=null, CHATTING=false;
let TASKS=[], VERBS={}, KINDS=[], fKind=null;
// The table is the archive; the worklist is the work. The toggle is remembered so
// whichever one you work from is the one that comes back.
let TABLE=localStorage.getItem('jq.table')==='1';
// Pane open state, per pane rather than per job: closing the resume once keeps it
// closed for all forty-three apply cards. An explicit choice outranks the default
// the task kind would give, which is why the two are stored apart.
// THE CLOCK. Any interaction stamps it, throttled so a scroll is one beat and
// not four hundred. Nothing here watches visibility: tabbing to LinkedIn to send
// the outreach is the work, and pausing for it would discard exactly those
// minutes. The server holds the timeline and applies the idle rule.
let LASTBEAT=0;
function beat(){
  const now=Date.now();
  if(now-LASTBEAT<20000)return;          // one stamp per 20s is enough to draw a gap
  LASTBEAT=now;
  fetch('/api/beat',{method:'POST',headers:{'Content-Type':'application/json'},
    body:'{}'}).catch(()=>{});
}
for(const ev of ['click','keydown','scroll','mousemove','touchstart'])
  window.addEventListener(ev,beat,{passive:true});
let PANES={};
try{PANES=JSON.parse(localStorage.getItem('jq.panes')||'{}')}catch(e){PANES={}}
function paneSet(k,open){PANES[k]=open?1:0;
  try{localStorage.setItem('jq.panes',JSON.stringify(PANES))}catch(e){}}
// What each verb is about. The pane the task names opens; the rest start shut.
const PANE_DEFAULT={
  paste:['posting'], letter:['letter'], decide:['posting','questions'],
  apply:['posting','questions'], contacts:['people'], reach:['people'],
  follow:['people','ask'], running:['posting'], none:['posting'],
};
let fStatus=new Set(), fProgress=new Set();
// Status filters OR together: a row has one status, so asking for two means either.
// Progress filters AND together, which is what makes "applied but not emailed" a
// question you can ask. Asking for both halves of a pair returns nothing, correctly.
const PRED={
 'applied':r=>r.applied, 'not applied':r=>r.kind==='folder'&&!r.applied,
 'opened':r=>!!r.opened_at,
 'emailed':r=>r.emailed, 'not emailed':r=>r.kind==='folder'&&!r.emailed,
 'linkedin sent':r=>r.linkedin, 'not sent':r=>r.kind==='folder'&&!r.linkedin,
 'follow-up due':r=>!!r.followup_date&&!r.followed_up&&
   r.followup_date<=new Date().toISOString().slice(0,10),
};
function matches(r){
  if(OUT&&!r.outstanding)return false;
  if(fStatus.size&&!fStatus.has(r.status)&&!(fStatus.has('dismissed')&&r.dismissed))return false;
  for(const p of fProgress) if(!PRED[p](r)) return false;
  return true;
}
function esc(s){return (s==null?'':String(s)).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function pill(s){const c={'generated':'generated','no JD':'nojd','refused':'nojd',
  'ineligible':'ineligible','capped':'capped','closed':'closed'}[s]||'closed';
  const short=s.length>34?s.slice(0,32)+'..':s;
  return `<span class="pill ${c}" title="${esc(s)}">${esc(short)}</span>`}
async function load(){
  const d=await (await fetch('/api/rows')).json(); DEF=d.defaults; BRIEFS=d.briefs||[]; STATUS_ALL=d.status_all||[]; PROGRESS_ALL=d.progress_all||[];
  TASKS=d.tasks||[]; VERBS=d.verbs||{}; KINDS=d.kinds||[];
  if(!INIT){INIT=true}
  // The worklist is the default view. The filters and the table are one click
  // away for when the question is "show me everything" rather than "what next".
  if(!TABLE){
    FILTERED=TASKS.map(t=>t.folder);
    const seen={}; for(const t of TASKS) seen[t.kind]=(seen[t.kind]||0)+1;
    const shown=fKind?TASKS.filter(t=>t.kind===fKind):TASKS;
    document.getElementById('filters').innerHTML='';
    document.getElementById('title').textContent=
      `${shown.length} task${shown.length===1?'':'s'}`;
    document.getElementById('root').innerHTML=
      `<div class="tabs">`+KINDS.filter(k=>seen[k]).map(k=>
        `<span class="kind${fKind===k?' on':''}" onclick="togKind('${k}')">${esc(VERBS[k]||k)}
          <b>${seen[k]}</b></span>`).join('')+
       `<span class="right"><a href="#" onclick="setTable(true);return false">table</a></span></div>
       <div class="list">${shown.map(taskCard).join('')}</div>`+
      (shown.length?'':'<p class="mut">nothing owed</p>');
    return;
  }
  document.getElementById('title').textContent='job queue';
  // The eight named statuses only. A dismissal reason is free text and belongs in
  // the row, not as a filter chip per phrase; "dismissed" catches all of them
  // through the flag, whatever reason each one carries.
  const count=x=>d.rows.filter(r=>x==='dismissed'?r.dismissed:r.status===x).length;
  const opts=STATUS_ALL.filter(x=>count(x)>0||fStatus.has(x));
  const rs=d.rows.filter(matches);
  // The filtered order IS the working order. next and previous walk this, so a
  // filter of "applied but not emailed" becomes a list to work down rather than a
  // table to keep coming back to.
  FILTERED=rs.filter(r=>r.kind==='folder').map(r=>r.folder);
  document.getElementById('filters').innerHTML=
    `<div class="grp"><b>view</b><label class="${OUT?'on':''}">
       <input type="checkbox" ${OUT?'checked':''} onchange="OUT=this.checked;load()">
       outstanding only</label>
       <span class="mut">no JD, refused, not applied, not written to, unsent
       contacts, bounced, no verified address, follow-up due</span></div>
     <div class="grp"><b>status</b>`+opts.map(x=>
      `<label class="${fStatus.has(x)?'on':''}"><input type="checkbox" ${fStatus.has(x)?'checked':''}
        onchange="tog(fStatus,'${esc(x)}')"> ${esc(x)} <span class="mut">${count(x)}</span></label>`).join('')+
    `<a href="#" onclick="fStatus.clear();load();return false">clear</a></div>
     <div class="grp"><b>progress</b>`+PROGRESS_ALL.map(x=>
      `<label class="${fProgress.has(x)?'on':''}"><input type="checkbox" ${fProgress.has(x)?'checked':''}
        onchange="tog(fProgress,'${esc(x)}')"> ${esc(x)}</label>`).join('')+
    `<a href="#" onclick="fProgress.clear();load();return false">clear</a>
     <span id="count">${rs.length} of ${d.rows.length} row(s)</span>
     <a href="#" onclick="setTable(false);return false">worklist</a></div>`;
  // HEADERS AND CELLS ARE ONE LIST. They were written twice and drifted by two: the
  // row grew a number at the front and an action button at the end, the header row
  // did not, and every label from APPLIED rightwards sat above the wrong column.
  const COLS=['#','status','role','coh','fit','pages/fill','gate','files','contacts',
              'applied','emailed','li','f/u','actions'];
  let h=`<table><thead><tr>${COLS.map(c=>`<th>${c}</th>`).join('')}</tr></thead><tbody>`;
  for(const r of rs){
    const f=r.files||{};
    const links=Object.keys(f).map(k=>`<a href="/file?path=${encodeURIComponent(f[k])}" target="_blank">${k}</a>`).join(' ');
    const cn=r.kind==='folder'?`${r.contacts} <span class="mut">(${r.sendable} sendable)</span>`:'';
    const tick=(fld,on)=>r.kind!=='folder'?'':
      `<input type="checkbox" ${on?'checked':''} ${r.running?'disabled':''} onchange="tick('${esc(r.folder)}','${fld}',this.checked,this)">`;
    const rowcls=[r.kind==='pending'?'pending':'',
                  (r.opened_at&&!r.applied&&!r.dismissed)?'opened':''].filter(Boolean).join(' ');
    h+=`<tr class="${rowcls}" id="row-${esc(r.folder)}">
      <td class="n">${r.n}</td>
      <td>${pill(r.status)}${r.running?' <span class="run">running</span>':''}${
        (r.opened_at&&!r.applied&&!r.dismissed)?`<div class="openedtag" title="opened ${esc(r.opened_at)}">opened${r.opened_days>=1?', '+r.opened_days+'d':''}, undecided</div>`:''}</td>
      <td><div class="role">${esc(r.role)}</div><div class="mut">${esc(r.company)}</div>
          ${r.closed_reason?`<div class="mut">${esc(r.closed_reason)}</div>`:''}
          ${(r.why||[]).length?`<div class="warn">${(r.why||[]).map(esc).join(' &middot; ')}</div>`:''}
          ${r.detail?`<div class="mut">${esc(r.detail)}</div>`:''}
          ${r.status==='no JD'&&r.url?pasteBox(r):''}
          ${r.kind==='folder'&&['staged','refused'].includes(r.status)?letterBox(r):''}
          ${r.letter_words===-1&&r.kind==='folder'?'<div class="mut">no letter: the form does not take one</div>':''}
          <div class="err" id="err-${esc(r.folder)}"></div></td>
      <td>${r.cohort==null?'':r.cohort+'d'}</td><td>${r.fit==null?'':r.fit}</td>
      <td>${r.pages==null?'':r.pages+' / '+(r.fill==null?'':r.fill)}</td>
      <td>${esc(r.gate||'')}</td><td>${links}</td><td>${cn}</td>
      <td>${tick('applied',r.applied)}</td><td>${tick('emailed',r.emailed)}</td>
      <td>${tick('linkedin',r.linkedin)}</td><td>${tick('followed_up',r.followed_up)}</td>
      <td>${r.status==='generated'&&r.url&&!r.applied?`<button class="apply" onclick="openPosting('${esc(r.folder)}','${esc(r.url)}')" title="opens the posting and marks the row opened; it does not tick applied">${r.opened_at?'reopen':'open'}</button> `:''}
          ${r.kind==='folder'?`<button class="focus" onclick="openFocus('${esc(r.folder)}')" title="work this one end to end">focus</button> `:''}
          ${r.dismissed?'':`<button class="dismiss" onclick="dismiss('${esc(r.folder)}')">dismiss</button>`}</td>
    </tr>`;
  }
  document.getElementById('root').innerHTML=h+'</tbody></table>';
  // Counted from the DOM after render, so a cell added to the row template without
  // a header is a visible error rather than a silent shift of every label after it.
  const nh=document.querySelectorAll('#root thead th').length;
  const nd=document.querySelector('#root tbody tr')?.children.length;
  if(nd&&nh!==nd) document.getElementById('root').insertAdjacentHTML('afterbegin',
    `<p class="bad">column mismatch: ${nh} headers, ${nd} cells per row.</p>`);
}
function tog(set,v){set.has(v)?set.delete(v):set.add(v);load()}
function setTable(on){TABLE=on;localStorage.setItem('jq.table',on?'1':'0');load()}
function togKind(k){fKind=fKind===k?null:k;load()}
function taskCard(t){
  const over=t.kind==='follow'||t.kind==='decide';
  const chips=(t.chips||[]).map((c,i)=>
    `<span class="chip${over&&i===0?' over':''}">${esc(c)}</span>`).join('');
  const f=t.files||{};
  const links=[];
  if(t.url)links.push(`<a href="${esc(t.url)}" target="_blank"
    onclick="event.stopPropagation()">form</a>`);
  for(const k of ['resume','letter','questions','outreach'])
    if(f[k])links.push(`<a href="/file?path=${encodeURIComponent(f[k])}" target="_blank"
      onclick="event.stopPropagation()">${k}</a>`);
  return `<article class="card" onclick="openFocus('${esc(t.folder)}')">
    <div class="top"><span class="verb${over?' over':''}">${esc(t.verb)}</span>
      <span class="when">${esc(t.posted||'')}</span></div>
    <div class="who"><b>${esc(t.company)}</b> <span class="role">${esc(t.role)}</span></div>
    <div class="foot">${chips}${links.join('')}</div></article>`;
}
async function openPosting(folder,url){
  // Opens the employer's form in a tab and records that it was OPENED, with the
  // moment. It does not tick applied: the posting may be closed, or the form may
  // want a profile that is not worth building today, and a tick would then record
  // an application that never happened. The row stays highlighted until the user
  // either ticks applied or dismisses it with a reason.
  window.open(url,'_blank');
  await fetch('/api/tick',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({folder,field:'opened',value:true})});
  load();
}
async function dismiss(folder){
  const reason=prompt('Why is this one out? The reason is recorded on the row.');
  if(!reason||!reason.trim())return;
  const res=await fetch('/api/dismiss',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({folder,reason})});
  if(!res.ok){const e=await res.json();alert(e.error);return}
  load();
}
function pasteBox(r){
  return `<div class="paste">
   <a href="${esc(r.url)}" target="_blank">open the posting</a>
   <div class="mut">copy the text, paste it below, then submit</div>
   <textarea id="t-${esc(r.folder)}" placeholder="paste the posting here"></textarea>
   <div class="mut">rank</div><input type="text" id="rank-${esc(r.folder)}" value="${esc(DEF.rank)}">
   <div class="mut">prefer</div><input type="text" id="pref-${esc(r.folder)}" value="${esc(DEF.prefer)}">
   <div class="mut">coursework</div><input type="text" id="cw-${esc(r.folder)}" value="${esc(DEF.coursework)}">
   <div class="mut">primary</div><input type="text" id="pri-${esc(r.folder)}" value="${esc(DEF.primary)}">
   <button onclick="submitPaste('${esc(r.folder)}','${esc(r.company)}','${esc(r.role)}','${esc(r.url)}',${r.cohort==null?'null':r.cohort})">generate</button>
  </div>`;
}
function letterBox(r){
  const w=r.letter_words||0;
  return `<div class="paste">
   <b>edit the drafted letter</b>
   <div class="mut">generate wrote a ${w} word draft from the entries this cut kept.
     Edit it and submit: this lints the file and re-gates the folder. Leave a box
     empty to drop that paragraph. Nothing is sent.</div>
   ${BRIEFS.map((b,i)=>`<div class="mut">${i+1}. ${esc(b)}</div>
     <textarea id="p${i}-${esc(r.folder)}">${esc((r.letter_paragraphs||[])[i]||'')}</textarea>`).join('')}
   <button onclick="submitLetter('${esc(r.folder)}')">lint and gate</button>
   <div id="lerr-${esc(r.folder)}"></div>
  </div>`;
}
async function submitLetter(folder){
  const box=document.getElementById('lerr-'+folder);
  box.innerHTML='<span class="run">linting</span>';
  const paragraphs=BRIEFS.map((_b,i)=>document.getElementById(`p${i}-`+folder).value);
  const res=await fetch('/api/letter',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({folder,paragraphs})});
  const d=await res.json();
  if(d.error){box.innerHTML=`<span class="bad">${esc(d.error)}</span>`;return}
  if(d.ok){box.innerHTML=`<span style="color:var(--ok)">gate passed, ${d.words} words</span>`;
    setTimeout(load,800);return}
  box.innerHTML=`<span class="bad">${d.gate==='refused'?'gate refused':'lint'} (${d.words} words)</span>`
    +'<div class="err">'+(d.lint||[]).map(esc).join('\n')+'</div>';
}
async function tick(folder,field,value,el){
  const res=await fetch('/api/tick',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({folder,field,value})});
  if(!res.ok){const e=await res.json();el.checked=!value;
    document.getElementById('err-'+folder).textContent=e.error;return}
  load();
}
async function submitPaste(folder,company,role,url,cohort){
  const g=id=>document.getElementById(id+'-'+folder).value;
  const err=document.getElementById('err-'+folder); err.textContent='';
  const res=await fetch('/api/paste',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({folder,company,role,url,cohort,text:g('t'),rank:g('rank'),
      prefer:g('pref'),coursework:g('cw'),primary:g('pri')})});
  const d=await res.json();
  if(!res.ok){err.textContent=d.error;return}
  poll(d.job,folder);
}
async function poll(jid,folder){
  const err=document.getElementById('err-'+folder);
  const s=await (await fetch('/api/job/'+jid)).json();
  err.innerHTML=`<span class="run">${esc(s.step||s.state)}</span>`;
  if(s.state==='queued'||s.state==='running'){setTimeout(()=>poll(jid,folder),1200);return}
  if(s.state==='passed'){err.textContent='';load();return}
  err.textContent=(s.state==='gate-failed'?'gate refused:\n':'failed:\n')+(s.error||'');
  load();
}
let TAB='apps';
function go(t){TAB=t;for(const b of document.querySelectorAll('nav button'))
  b.className=b.dataset.tab===t?'on':'';load()}
async function loadSend(){
  const d=await (await fetch('/api/queue')).json();
  const tick=(r,f,on)=>`<input type="checkbox" ${on?'checked':''} onchange="ctick('${esc(r.folder)}','${esc(r.who)}','${f}',this.checked,this)">`;
  const flags=r=>[r.identification==='weak'?`<div class="warn">confirm first: ${esc(r.weak_reason||'')}</div>`:'',
                  r.location_note?`<div class="warn">${esc(r.location_note)}</div>`:''].join('');
  const tbl=(rows,cols)=>`<table><thead><tr>${cols}</tr></thead><tbody>`+rows.map(r=>
    `<tr><td>${esc(r.who)}<div class="mut">${esc(r.kind)}</div></td>
     <td>${esc(r.reach)}${flags(r)}<div class="err" id="cerr-${esc(r.folder)}-${esc(r.who)}"></div></td>
     <td>${esc(r.company)}<div class="mut">${esc(r.role).slice(0,44)}</div></td>
     <td>${r.fit}</td>
     <td><a href="/file?path=${encodeURIComponent(r.draft)}" target="_blank">draft</a></td>
     <td>${tick(r,'sent',!!r.sent_at)}</td><td>${tick(r,'replied',!!r.replied_at)}</td></tr>`
   ).join('')+'</tbody></table>';
  const cols=`<th>person</th><th>reach at</th><th>application</th><th>fit</th><th></th><th>sent</th><th>replied</th>`;
  let h=`<h2>email first, verified addresses only (${d.email.length})</h2>
    <p class="sub">An email costs none of the weekly invite budget and lands somewhere
    the reader controls. Only Hunter-verified addresses appear here: a commit author
    field is provenance, not a mailbox, and three of those bounced.</p>`;
  h+=d.email.length?tbl(d.email,cols):'<p class="mut">none verified yet</p>';
  h+=`<h2>linkedin, ${d.daily} a day, ${d.weekly} a week</h2>
    <p class="sub">Best fit first, paced across ${d.days} day(s). Those ceilings are
    from public reporting rather than published limits, and acceptance under roughly
    30 percent throttles the account, so a weak target costs future capacity.</p>`;
  let day=0;
  for(const r of d.linkedin){
    if(!r.sent_at && r.day!==day){day=r.day;h+=`<div class="day">day ${day}</div>`+tbl([r],cols);}
    else h+=tbl([r],cols);
  }
  if(d.unproved.length){
    h+=`<h2 class="bad">not ready: ${d.unproved.length} address(es) unproved</h2>
    <p class="sub">Built from an employer's pattern and never proved. Four of these
    domains answer accept_all, which takes any address, so a positive check would say
    nothing about the person. Confirm by hand or reach them another way.</p>`;
    h+=tbl(d.unproved,cols);
  }
  document.getElementById('root').innerHTML=h;
}
async function loadTrack(){
  const d=await (await fetch('/api/tracker')).json();
  const keys=['company','role','generated_at','sent_at','pages','fill','gate','followup_date','source_url'];
  let h=`<table><thead><tr>${keys.map(k=>`<th>${k}</th>`).join('')}</tr></thead><tbody>`;
  for(const r of d.rows) h+=`<tr>${keys.map(k=>k==='source_url'
    ?`<td>${r[k]?`<a href="${esc(r[k])}" target="_blank">open</a>`:''}</td>`
    :`<td>${esc(r[k])}</td>`).join('')}</tr>`;
  document.getElementById('root').innerHTML=h+'</tbody></table>';
}
async function ctick(folder,who,field,value,el){
  const res=await fetch('/api/contact-tick',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({folder,who,field,value})});
  if(!res.ok){const e=await res.json();el.checked=!value;
    document.getElementById(`cerr-${folder}-${who}`).textContent=e.error;return}
  loadSend();
}
const loadApps=load;
load=async()=>{if(TAB==='apps')return loadApps();if(TAB==='send')return loadSend();
  if(TAB==='focus')return loadFocus();if(TAB==='metrics')return loadMetrics();
  return loadTrack()};

function hms(s){s=Math.round(s||0);const h=Math.floor(s/3600),m=Math.round(s%3600/60);
  return h?`${h}h ${String(m).padStart(2,'0')}m`:`${m}m`}
async function loadMetrics(){
  const m=await (await fetch('/api/metrics')).json();
  document.getElementById('filters').innerHTML='';
  document.getElementById('title').textContent='metrics';
  const rowsOf=[['folders gated','gated'],['applied','applied'],
    ['reached out','reached'],['followed up','followed'],
    ['contacts staffed','contacts'],['messages sent','messages'],['replies','replies']];
  const a=m.activity;
  const fun=m.funnel.map(([stage,n],i)=>{
    const prev=i?m.funnel[i-1][1]:null;
    const drop=prev===null?'':`<span class="chip${n<prev?' over':''}">${n-prev}</span>`;
    return `<tr><td>${esc(stage)}</td><td class="num">${n}</td><td>${drop}</td></tr>`}).join('');
  const outs=Object.entries(m.outcomes).filter(([,v])=>v)
    .map(([k,v])=>`<span class="chip">${esc(k)} ${v}</span>`).join(' ');
  document.getElementById('root').innerHTML=`
    <div class="grid">
      <section class="pane"><h3>counts</h3><div class="body">
        <table class="m"><tr><th></th><th class="num">total</th><th class="num">week</th></tr>
        ${rowsOf.map(([l,k])=>`<tr><td>${l}</td><td class="num">${m.totals[k]}</td>
          <td class="num">${m.week[k]}</td></tr>`).join('')}</table>
        <p class="mut">week from ${esc(m.week_starts)}</p></div></section>
      <section class="pane"><h3>funnel</h3><div class="body">
        <table class="m">${fun}</table></div></section>
      <section class="pane"><h3>outcomes</h3><div class="body">
        ${outs||'<p class="mut">none recorded</p>'}
        <p>reply rate ${m.reply_rate==null?'<span class="mut">no messages sent</span>'
          :`<b>${(m.reply_rate*100).toFixed(1)}%</b> of ${m.totals.messages}`}</p>
        </div></section>
      <section class="pane"><h3>active time</h3><div class="body">
        ${a.started_at?`<table class="m">
          <tr><td>today</td><td class="num">${hms(a.seconds_today)}</td></tr>
          <tr><td>this week</td><td class="num">${hms(a.seconds_week)}</td></tr>
          <tr><td>total</td><td class="num">${hms(a.seconds_total)}</td></tr>
          <tr><td>per application</td><td class="num">${m.per_application_seconds
            ?hms(m.per_application_seconds):'&mdash;'}</td></tr>
          <tr><td>per message</td><td class="num">${m.per_message_seconds
            ?hms(m.per_message_seconds):'&mdash;'}</td></tr></table>
          <p class="mut">since ${esc(a.started_at)}, ${a.intervals} interval(s),
            ${Math.round(a.idle_seconds/60)}m idle rule. Rates divide by the
            ${m.since_tracking.applied} applied and ${m.since_tracking.messages}
            sent since then.</p>`
        :'<p class="mut">starts on the first interaction</p>'}
      </div></section>
    </div>`;
}
async function setOutcome(folder,status){
  const res=await fetch('/api/outcome',{method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({folder,status})});
  if(!res.ok){const e=await res.json();alert(e.error);return}
  loadFocus();
}

// ---------------------------------------------------------------- focus
async function openFocus(folder){FOCUS=folder;go('focus')}
function focusStep(d){
  // next and previous walk the FILTERED list, so fifty folders are worked down in
  // place. If the current one has dropped out of the filter (it just got ticked
  // applied, say) the index falls back to the start rather than to nothing.
  if(!FILTERED.length)return;
  let i=FILTERED.indexOf(FOCUS); if(i<0)i=0; else i=(i+d+FILTERED.length)%FILTERED.length;
  FOCUS=FILTERED[i]; loadFocus();
}
async function loadFocus(){
  const root=document.getElementById('root');
  document.getElementById('filters').innerHTML='';
  if(!FOCUS){document.getElementById('title').textContent='focus';
    root.innerHTML='<p class="mut">pick a card</p>';return}
  if(!TASKS.length){const d0=await (await fetch('/api/rows')).json();
    TASKS=d0.tasks||[];VERBS=d0.verbs||{};KINDS=d0.kinds||[];
    if(!TABLE)FILTERED=TASKS.map(t=>t.folder);}
  let d;
  try{const res=await fetch('/api/focus?folder='+encodeURIComponent(FOCUS));
      if(!res.ok){const e=await res.json();root.innerHTML=`<p class="bad">${esc(e.error)}</p>`;return}
      d=await res.json()}
  catch(e){root.innerHTML=`<p class="bad">${esc(String(e))}</p>`;return}
  FOCUSED=d;
  const kind=(d.task&&d.task.kind)||'none';
  const open=PANE_DEFAULT[kind]||PANE_DEFAULT.none;
  const i=FILTERED.indexOf(FOCUS);
  const f=d.files||{};
  document.getElementById('title').textContent=d.company+' '+String.fromCharCode(183)+' '+d.role;

  // An empty pane is shut and says so. Showing an empty box for every pane a job
  // has not reached yet is what made a fresh folder read as broken.
  function pane(key,label,inner,empty,wide){
    const shut = empty ? true
      : (PANES[key]!==undefined ? !PANES[key] : !open.includes(key));
    return `<section class="pane${wide?' wide':''}${shut?' shut':''}${empty?' empty':''}"
        id="pane-${key}">
      <h3 onclick="${empty?'':`togglePane('${key}')`}">${esc(label)}
        <span class="mark">${empty?'empty':(shut?'+':String.fromCharCode(8722))}</span></h3>
      <div class="body">${inner}</div></section>`;
  }
  const frame=k=>f[k]?`<iframe src="/file?path=${encodeURIComponent(f[k])}"></iframe>`:'';
  const people=(d.contacts||[]).map(c=>{
    const chips=[c.kind,c.channel,c.identification==='weak'?'confirm first':null,
                 c.sent_at?null:'unsent'].filter(Boolean);
    const ct=(f,on)=>`<label class="ct"><input type="checkbox" ${on?'checked':''}
      onchange="ctick('${esc(d.folder)}','${esc(c.who)}','${f}',this.checked,this)"> ${f}</label>`;
    return `<div class="person"><div><b>${esc(c.who||'')}</b>`+
      chips.map(x=>`<span class="chip${['unsent','confirm first'].includes(x)?' over':''}">${esc(x)}</span>`).join('')+
      `<span class="ticks2">${ct('sent',!!c.sent_at)}${ct('replied',!!c.replied_at)}</span>`+
      `</div><div class="mut">${esc(c.headline||'')}</div>`+
      (c.message?`<pre>${esc(c.message)}</pre>`:'<p class="mut">no draft</p>')+`</div>`;
  }).join('');
  const turns=(d.chat.turns||[]).map(t=>
    `<div class="turn"><div class="you">${esc(t.you)}</div><div>${esc(t.claude)}</div></div>`).join('');
  const hc=[];
  if(d.task)hc.push(d.task.verb);
  if(d.pages!=null)hc.push(d.pages+'p '+d.fill);
  if(d.fit_read)hc.push(d.fit_read.verdict);
  const tick=(fld,on)=>`<label><input type="checkbox" ${on?'checked':''} ${d.running?'disabled':''}
     onchange="ftick('${esc(d.folder)}','${fld}',this.checked)"> ${fld}</label>`;
  root.innerHTML=`
   <div class="fhead">
     <div><div class="frole">${esc(d.role)}</div>
       <div class="mut">${esc(d.company)}
         ${hc.map(c=>`<span class="chip">${esc(c)}</span>`).join('')}</div></div>
     <div class="fnav">
       <button onclick="focusStep(-1)">&larr;</button>
       <button onclick="focusStep(1)">&rarr;</button>
       <span class="mut">${i<0?'off list':(i+1)+' of '+FILTERED.length}</span>
       ${d.url?`<button class="apply" onclick="openPosting('${esc(d.folder)}','${esc(d.url)}')">${d.opened_at?'reopen':'open form'}</button>`:''}
     </div>
   </div>
   <div class="ticks">${tick('applied',d.applied)}${tick('emailed',d.emailed)}
     ${tick('linkedin',d.linkedin)}${tick('followed_up',d.followed_up)}
     <span class="outcome">outcome
       <select onchange="setOutcome('${esc(d.folder)}',this.value)">
         ${['','screening','interview','offer','rejected','ghosted'].map(o=>
           `<option value="${o}" ${(d.outcome.status||'')===o?'selected':''}>${o||'none'}</option>`).join('')}
       </select>${d.outcome.at?`<span class="chip">${esc(d.outcome.at)}</span>`:''}</span>
   </div>
   <div class="grid">
     ${pane('resume','resume',frame('resume'),!f.resume)}
     ${pane('letter','cover letter',frame('letter'),!f.letter)}
     ${pane('posting','posting',`<pre>${esc(d.jd||'')}</pre>`,!d.jd)}
     ${pane('questions','questions',`<pre>${esc(d.questions||'')}</pre>`,!d.questions)}
     ${pane('people','people',people,!people,true)}
     ${pane('ask','ask',`<div id="chatlog">${turns}</div><div id="chatpend"></div>
        <textarea id="chatbox" rows="2"></textarea>
        <button onclick="sendChat()" id="chatsend">ask</button>`,false,true)}
   </div>`;
}
function togglePane(key){
  const el=document.getElementById('pane-'+key); if(!el)return;
  const shut=el.classList.toggle('shut');
  el.querySelector('.mark').textContent=shut?'+':String.fromCharCode(8722);
  paneSet(key,!shut);
}
async function ftick(folder,field,value){
  const res=await fetch('/api/tick',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({folder,field,value})});
  if(!res.ok){const e=await res.json();alert(e.error)}
  loadFocus();
}
async function sendChat(){
  if(CHATTING)return;
  const box=document.getElementById('chatbox'); const msg=(box.value||'').trim();
  if(!msg)return;
  CHATTING=true; document.getElementById('chatsend').disabled=true;
  document.getElementById('chatpend').innerHTML=
    `<div class="turn"><div class="you">${esc(msg)}</div><div class="mut">thinking</div></div>`;
  const res=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({folder:FOCUS,message:msg})});
  if(!res.ok){const e=await res.json();
    document.getElementById('chatpend').innerHTML=`<p class="bad">${esc(e.error)}</p>`;
    CHATTING=false; document.getElementById('chatsend').disabled=false; return}
  const {chat}=await res.json(); box.value='';
  pollChat(chat);
}
async function pollChat(cid){
  const s=await (await fetch('/api/chat/'+cid)).json();
  if(s.state==='done'){CHATTING=false;document.getElementById('chatsend').disabled=false;
    document.getElementById('chatpend').innerHTML=''; return loadFocus()}
  if(s.state==='failed'){CHATTING=false;document.getElementById('chatsend').disabled=false;
    document.getElementById('chatpend').innerHTML=`<p class="bad">${esc(s.error||'failed')}</p>`;return}
  setTimeout(()=>pollChat(cid),1200);
}
load(); setInterval(()=>load(), 15000);
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--rebuild-pending", action="store_true")
    ap.add_argument("--once", action="store_true", help="print the rows and exit")
    args = ap.parse_args()

    if args.rebuild_pending:
        print(f"wrote {os.path.relpath(PENDING, ROOT)}: {rebuild_pending()} row(s)")
    if args.once:
        for r in rows():
            print(f"  {r['status']:<10} {str(r.get('fit')):<4} "
                  f"{r['company'][:18]:<19} {r['role'][:44]}")
        return 0

    threading.Thread(target=worker, daemon=True).start()
    # Two assistant turns at once, so a question about one job does not block a
    # question about the next while the user works down the list. Record writes
    # are serialised by the flock, not by this number.
    for _ in range(2):
        threading.Thread(target=chat_worker, daemon=True).start()
    # 127.0.0.1, never 0.0.0.0. Binding the wildcard would put a control surface for
    # the user's applications on every interface of whatever network they are on.
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"queue on http://127.0.0.1:{args.port}  (127.0.0.1 only; ctrl-c to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
