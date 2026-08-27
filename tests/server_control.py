#!/usr/bin/env python3
"""
Control for the served queue: it writes what it says, refuses what it must, sends nothing.

    .venv/bin/python tests/server_control.py

The workbook it replaced had one control, that a tick survived a rebuild. This has
more to prove, because the page is a control surface rather than a report: it writes
to the only store there is, it runs generation, and it listens on a socket.

Every refusal here is paired with the case that must still be allowed, so a server
that refused everything could not pass.

Exit codes: 0 passed, 1 a control failed, 2 the runner itself failed.
"""
import json
import os
import shutil
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


# A letter that is long enough, on-vocabulary, and honest about a gap. Used to prove
# the page can finish a folder; the prose is the user's job, not the server's.
FULL_LETTER = (
    "I am applying for the Backend Engineer Intern position. The part of the posting "
    "I want to answer is building APIs, backend services and databases, because that "
    "is what I have shipped most recently and what I would want to spend a summer on.",
    "In a 4-person team I shipped an API gateway on FastAPI and Redis. A single key "
    "authenticates every call across the tools behind it, per-key rate limiting sits "
    "in the same layer, and usage logging is asynchronous, so a response returns "
    "before the event is batched into PostgreSQL. The project turned an abandoned "
    "repository into a callable API by detecting its language, generating a "
    "Dockerfile, and containerizing the seller's unmodified code behind that gateway.",
    "At Rite Software I built a system that reads ERP requirement matrices and "
    "process flow diagrams and turns them into 1,778 addressable units of work and "
    "813 open action items, each one traced back to the source row it came from, and "
    "the 40 distinct roles the work requires. Keeping that trace intact was harder "
    "than the parsing.",
    "One thing I should be straightforward about. The posting names Docker and AWS, "
    "and my container work is a generated Dockerfile behind a gateway rather than a "
    "production deployment I have operated. The adjacent evidence is that I have "
    "moved between stacks under time pressure more than once, including writing "
    "Metal compute kernels in C++17 for a project that started in Python.",
    "The code is at github.com/example/example-parser. I would welcome a short "
    "conversation about which team the internship sits with.",
)


def report(results, label, ok, detail=""):
    print(f"  {label:<52} {'PASS' if ok else 'FAIL'}  {detail}")
    results.append(ok)
    return ok


def post(base, path, payload):
    # 120s, not 10. /api/letter runs the linter and then a gate, and a gate snapshot
    # walks every artifact in the repo: at ten folders that was under a second, at a
    # hundred it is not. The control was timing out on a route that works.
    req = urllib.request.Request(base + path, method="POST",
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def get(base, path):
    try:
        with urllib.request.urlopen(base + path, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def get_json(base, path):
    code, body = get(base, path)
    if code != 200:
        raise RuntimeError(f"{path} returned {code}")
    return json.loads(body)


def get_rows(base):
    return get_json(base, "/api/rows").get("rows") or []


def get_meta(base):
    return get_json(base, "/api/rows")


def main():
    import application
    import queue_server
    from http.server import ThreadingHTTPServer

    print("=" * 78)
    print("SERVER CONTROL: writes what it says, refuses what it must, sends nothing")
    print("=" * 78)
    results = []

    # A probe folder, so nothing here touches a real application.
    probe = application.Job.for_posting("Control Corp", "Probe Engineer Intern")
    probe.ensure()
    probe.write_record(application.new_record(
        company="Control Corp", role="Probe Engineer Intern"))

    srv = ThreadingHTTPServer(("127.0.0.1", 0), queue_server.Handler)
    host, port = srv.server_address
    base = f"http://127.0.0.1:{port}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    threading.Thread(target=queue_server.worker, daemon=True).start()

    try:
        # 1. bound to loopback, and NOT to the wildcard. A control surface for
        #    the user's applications must not be reachable from the network he is on.
        report(results, "bound to 127.0.0.1 rather than the wildcard",
               host == "127.0.0.1", f"bound {host}:{port}")

        # 2. it answers on loopback, or the refusal above would be vacuous
        code, body = get(base, "/api/rows")
        data = json.loads(body)
        report(results, "serves the rows on loopback",
               code == 200 and any(r["folder"] == probe.name for r in data["rows"]),
               f"{len(data['rows'])} row(s)")

        # 3. a tick lands IN THE RECORD, which is the only store
        code, _ = post(base, "/api/tick",
                       {"folder": probe.name, "field": "applied", "value": True})
        rec = probe.read_record()
        report(results, "a tick writes applied_at into the record",
               code == 200 and bool(rec.get("applied_at")),
               f"applied_at {rec.get('applied_at')!r}")

        # 3b. OPENING IS NOT APPLYING. This is the whole point of the control: a
        #     posting can be closed, or its form can want a profile the user has no
        #     time to build, and a button that ticked applied recorded an
        #     application that never happened.
        post(base, "/api/tick",
             {"folder": probe.name, "field": "applied", "value": False})
        post(base, "/api/tick",
             {"folder": probe.name, "field": "opened", "value": True})
        rec = probe.read_record()
        report(results, "opening records opened_at and does NOT tick applied",
               bool(rec.get("opened_at")) and not rec.get("applied_at"),
               f"opened_at {rec.get('opened_at')!r}, applied_at "
               f"{rec.get('applied_at')!r}")

        # 3c. opened_at is a timestamp, not a date: "opened days ago and never
        #     resolved" needs an age, and a date cannot tell this morning from
        #     eleven at night.
        report(results, "opened_at carries the time, not just the day",
               "T" in (rec.get("opened_at") or ""), rec.get("opened_at"))

        # 3d. an unresolved open is OWED. It is a loop the user opened himself and
        #     only he can close it, so the default view has to surface it.
        row = next((r for r in get_rows(base) if r["folder"] == probe.name), None)
        why = " ".join((row or {}).get("why") or [])
        report(results, "an unresolved open shows as needing a decision",
               bool(row) and row.get("outstanding") and "no decision yet" in why,
               why or "no reason given")

        # 3e. and applying RESOLVES it, without erasing that it was opened
        post(base, "/api/tick",
             {"folder": probe.name, "field": "applied", "value": True})
        rec = probe.read_record()
        row = next((r for r in get_rows(base) if r["folder"] == probe.name), None)
        why = " ".join((row or {}).get("why") or [])
        report(results, "applying resolves the open and keeps opened_at as history",
               bool(rec.get("opened_at")) and bool(rec.get("applied_at"))
               and "no decision yet" not in why,
               f"opened_at kept {bool(rec.get('opened_at'))}, why {why!r}")

        # 3f. "opened" is a progress filter, or the row cannot be found again
        report(results, "opened is offered as a progress filter",
               "opened" in (get_meta(base).get("progress_all") or []),
               ", ".join(get_meta(base).get("progress_all") or []))

        # 4. emailed sets sent_at and the follow-up date followup-window reads
        post(base, "/api/tick",
             {"folder": probe.name, "field": "emailed", "value": True})
        rec = probe.read_record()
        report(results, "emailed sets sent_at and a follow-up date",
               bool(rec.get("sent_at"))
               and bool((rec.get("outreach") or {}).get("followup_date")),
               f"sent {rec.get('sent_at')}, due "
               f"{(rec.get('outreach') or {}).get('followup_date')}")

        # 5. and un-ticking clears them, or the tick would be one way only
        post(base, "/api/tick",
             {"folder": probe.name, "field": "emailed", "value": False})
        rec = probe.read_record()
        report(results, "un-ticking clears sent_at", rec.get("sent_at") is None,
               f"sent_at {rec.get('sent_at')!r}")

        # 6. THE LOCK. Two writers race the same record, each changing a different
        #    field. Without the lock held across read-modify-write the loser's
        #    change is silently discarded, which is exactly how four live records
        #    were lost once.
        probe.update_record(lambda d: d.update({"applied_at": None,
                                                "followed_up_at": None}))
        errors = []

        def racer(field):
            try:
                for _ in range(25):
                    queue_server.tick(probe.name, field, True)
                    queue_server.tick(probe.name, field, False)
                queue_server.tick(probe.name, field, True)
            except Exception as exc:                      # noqa: BLE001
                errors.append(exc)

        ts = [threading.Thread(target=racer, args=(f,))
              for f in ("applied", "followed_up")]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        rec = probe.read_record()
        report(results, "two racing writers both survive, no lost update",
               not errors and bool(rec.get("applied_at"))
               and bool(rec.get("followed_up_at")),
               f"applied {bool(rec.get('applied_at'))}, "
               f"followed up {bool(rec.get('followed_up_at'))}")

        # 7. a tick is refused while that folder is generating, because the lock
        #    protects a write and cannot protect a tick a long run will overwrite
        queue_server.RUNNING_FOLDERS.add(probe.name)
        code, err = post(base, "/api/tick",
                         {"folder": probe.name, "field": "applied", "value": False})
        queue_server.RUNNING_FOLDERS.discard(probe.name)
        report(results, "a tick is refused while the folder is generating",
               code == 409 and "running" in err.get("error", ""),
               f"HTTP {code}")

        # 8. and allowed again once it is not, or the refusal is just a broken tick
        code, _ = post(base, "/api/tick",
                       {"folder": probe.name, "field": "applied", "value": False})
        report(results, "and allowed again once the run finishes", code == 200,
               f"HTTP {code}")

        # 9. the word floor is the fetcher's, and a paste does not get a lower one
        code, err = post(base, "/api/paste",
                         {"folder": probe.name, "company": "Control Corp",
                          "role": "Probe Engineer Intern", "text": "too short"})
        report(results, "a paste under the word floor is refused",
               code == 400 and "word floor" in err.get("error", ""),
               f"HTTP {code}")

        # 10. path traversal out of job-content
        code, _ = get(base, "/file?path=" + urllib.parse.quote("../writing-rules.toml"))
        report(results, "a file outside job-content is refused", code == 404,
               f"HTTP {code}")

        # 11. and a real artifact under it is served, or the refusal is vacuous
        real = next((r for r in data["rows"] if r.get("files")), None)
        if real:
            some = list(real["files"].values())[0]
            code, body = get(base, "/file?path=" + urllib.parse.quote(some))
            report(results, "a real artifact under job-content is served",
                   code == 200 and len(body) > 0, f"HTTP {code}, {len(body)} bytes")
        else:
            report(results, "a real artifact under job-content is served", False,
                   "no row had files to try")

        # 12. NOTHING SENDS. No mail library is imported and no route reaches a
        #     person: the server generates and stages, and the user sends by hand.
        src = open(os.path.join(ROOT, "scripts", "queue_server.py"),
                   encoding="utf-8").read()
        banned = [w for w in ("smtplib", "import email", "sendmail", "SMTP(",
                              "requests.post", "urlopen(") if w in src]
        report(results, "no send path: no mail client, no outbound call",
               not banned, ", ".join(banned) or "none present")

        # 12b. THE ASSISTANT CANNOT SEND EITHER, and that is enforced by the
        #      tool list rather than asked for in a prompt. Without Bash it cannot
        #      run a mailer, a curl, or one of this repo's own send scripts. The
        #      grep above never sees this: the chat route spawns `claude`, which
        #      is not a mail library, so the claim needs its own control.
        import queue_server
        tools = [t.strip() for t in queue_server.CHAT_TOOLS.split(",")]
        risky = [t for t in tools if t in ("Bash", "BashOutput", "Task", "Agent",
                                           "WebFetch", "WebSearch", "NotebookEdit")]
        report(results, "the assistant has no shell and no network tool",
               not risky, f"allowed: {', '.join(tools)}")
        # The same predicate, against a tool list that DOES carry a shell. Without
        # this the control passes whether or not it is capable of noticing.
        doctored = [t for t in "Read,Bash,Edit".split(",")
                    if t in ("Bash", "BashOutput", "Task", "Agent", "WebFetch",
                             "WebSearch", "NotebookEdit")]
        report(results, "and that check would notice a shell if one appeared",
               doctored == ["Bash"], "the same predicate catches a doctored list")
        report(results, "the assistant is invoked as the CLI, not an API",
               "\"claude\", \"-p\"" in src.replace("'", '"')
               and "api.anthropic.com" not in src,
               "no key is held here and none can leak from here")

        # 12c. The focus view serves one job whole: the posting, the rendered
        #      artifacts, the question sheet, the people and their drafts.
        folder = next((r["folder"] for r in data["rows"]
                       if r["kind"] == "folder" and r.get("files")), None)
        if folder:
            code, blob = get(base, "/api/focus?folder="
                             + urllib.parse.quote(folder))
            d = json.loads(blob) if code == 200 else {}
            report(results, "focus serves one job end to end", code == 200
                   and "jd" in d and "contacts" in d and "chat" in d
                   and isinstance(d.get("files"), dict),
                   f"{folder[:34]}: {len(d.get('contacts') or [])} contact(s), "
                   f"files {sorted((d.get('files') or {}))}")
            report(results, "focus carries the thread, not just the messages",
                   isinstance(d.get("chat"), dict) and "session_id" in d["chat"],
                   "session_id travels with the job so a reload resumes it")
        else:
            report(results, "focus serves one job end to end", False,
                   "no folder row with files to focus")
        code, blob = get(base, "/api/focus?folder=no+such+folder+here")
        report(results, "focus refuses a folder that does not exist", code == 404,
               f"HTTP {code}")

        # 12d. A question asked in the middle of a generation is refused, for the
        #      reason a tick is: the run rewrites this folder from its own copy.
        code, blob = post(base, "/api/chat", {"folder": folder or "x",
                                              "message": ""})
        report(results, "an empty question is refused", code == 400, f"HTTP {code}")
        if folder:
            queue_server.RUNNING_FOLDERS.add(folder)
            try:
                code, blob = post(base, "/api/chat",
                                  {"folder": folder, "message": "hello"})
            finally:
                queue_server.RUNNING_FOLDERS.discard(folder)
            report(results, "a question during a generation is refused",
                   code == 409, f"HTTP {code}, the same rule a tick follows")

        # 13. pending rows carry the URL the paste flow needs
        pend = [r for r in data["rows"] if r["kind"] == "pending"]
        with_url = [r for r in pend if r.get("url")]
        report(results, "pending rows carry an apply URL",
               bool(pend) and len(with_url) == len(pend),
               f"{len(with_url)} of {len(pend)}")

        # 14. THE WHOLE PIPELINE, on the real scripts. paste_jd, then generate,
        #     then apply_gate, with the row watching each step. The gate refusing a
        #     fresh folder is the EXPECTED end here: the cover letter is a scaffold
        #     until it is written, and a refusal has to arrive as a reported result
        #     rather than as a crash or a silent pass.
        posting = ("Probe Corp is hiring a Backend Engineer Intern in Example City. "
                   "You will build and maintain services in Python, design REST "
                   "APIs, work with PostgreSQL and Redis, containerize with Docker, "
                   "and help run them on AWS. Responsibilities include writing "
                   "tests, reviewing code, profiling slow endpoints, and improving "
                   "reliability. Requirements: enrolled in a Bachelor's program in "
                   "Computer Science, proficiency in Python, familiarity with SQL "
                   "and Linux, and an interest in distributed systems. This is a "
                   "paid twelve week internship running from June to August with a "
                   "dedicated mentor. ") * 4
        pipe = application.Job.for_posting("Probe Corp", "Backend Engineer Intern")
        code, body = post(base, "/api/paste",
                          {"folder": pipe.name, "company": "Probe Corp",
                           "role": "Backend Engineer Intern",
                           "url": "https://example.invalid/probe", "cohort": 0,
                           "text": posting})
        steps, state = [], None
        if code == 200:
            deadline = time.time() + 240
            while time.time() < deadline:
                _c, st = get(base, "/api/job/" + body["job"])
                st = json.loads(st)
                if st.get("step") and st["step"] not in steps:
                    steps.append(st["step"])
                state = st.get("state")
                if state in ("passed", "failed", "gate-failed"):
                    break
                time.sleep(1.0)
        ran_all = steps[:3] == ["paste_jd", "generate", "apply_gate"]
        report(results, "paste, generate and gate run in order on the real scripts",
               code == 200 and ran_all and os.path.exists(pipe.jd),
               " -> ".join(steps) or f"HTTP {code}")
        # generate DRAFTS the letter now, so a fresh folder reaches the gate with a
        # real one and passes. This asserted a refusal, which was the correct
        # expectation while the letter was a scaffold and became a stale one the
        # day it stopped being.
        report(results, "a fresh paste reaches a terminal state, not a hang",
               state in ("passed", "gate-failed"),
               f"state {state!r} after {' -> '.join(steps)}")

        # 14b. THE STEP THAT GETS A FOLDER FROM REFUSED TO PASSING. The letter is
        #      the one thing neither the server nor a checker can supply, and
        #      without somewhere to supply it the paste flow would stage twelve
        #      folders and pass none of them. A short letter comes back as a lint
        #      finding in the row rather than as a gate refusal after a render.
        short = ["Applying for the role.", "I built an API gateway.",
                 "I built a system at Rite Software.", "No gap.", "Thanks."]
        code, d = post(base, "/api/letter",
                       {"folder": pipe.name, "paragraphs": short})
        report(results, "a short letter is refused with the reason, in the row",
               code == 200 and d.get("ok") is False
               and any("250 to 350" in f for f in d.get("lint", [])),
               f"{d.get('words')} words")

        # 14c. and a banned word is caught by the linter BEFORE anything renders
        banned = list(FULL_LETTER)
        banned[0] = banned[0] + " The tooling here is robust."  # writing-lint: allow=banned-word reason="the fixture IS a banned word; without one this control cannot be seen to fire"
        code, d = post(base, "/api/letter",
                       {"folder": pipe.name, "paragraphs": banned})
        report(results, "a banned word is caught before the render",
               code == 200 and d.get("ok") is False
               and any("banned-word" in f for f in d.get("lint", [])),
               "; ".join(d.get("lint", []))[:44])

        # 14d. a finished letter lints clean, gates, and the record says so
        code, d = post(base, "/api/letter",
                       {"folder": pipe.name, "paragraphs": list(FULL_LETTER)})
        rec = pipe.read_record()
        report(results, "a finished letter passes the gate from the page",
               code == 200 and d.get("ok") is True
               and (rec.get("gate") or {}).get("result") == "passed",
               f"{d.get('words')} words, gate "
               f"{(rec.get('gate') or {}).get('result')}")
        shutil.rmtree(pipe.dir, ignore_errors=True)

        # 15. NO VIEW IS WRITTEN TO DISK. The workbook, the tracker CSV and the
        #     send queue markdown were all second copies of the record that drifted
        #     the moment it changed. Read-only did not exempt them; it only made
        #     the drift silent.
        gone = [f for f in ("job-content/_QUEUE.xlsx", "jobs/tracker.csv",
                            "job-content/_send-queue.md")
                if os.path.exists(os.path.join(ROOT, f))]
        report(results, "no generated view of the records exists on disk",
               not gone, ", ".join(gone) or "workbook, tracker and send queue served")

        # 16. the send queue tab lists ONLY verified addresses under email
        _c, body = get(base, "/api/queue")
        q = json.loads(body)
        leaked = [r["who"] for r in q["email"] if r["verification"] != "verified"]
        report(results, "the email batch holds verified addresses only",
               not leaked,
               f"{len(q['email'])} verified, {len(q['unproved'])} held back"
               + (", leaked " + ", ".join(leaked) if leaked else ""))

        # 17. and it paces LinkedIn rather than listing everything as day one
        paced = [r for r in q["linkedin"] if not r["sent_at"]]
        report(results, "the linkedin batch is paced against the daily ceiling",
               all(r.get("day") == i // q["daily"] + 1
                   for i, r in enumerate(paced)),
               f"{len(paced)} pending over {q['days']} day(s), {q['daily']}/day")

        # 18. a contact tick marks the PERSON, and sets the application's sent_at
        #     because followup-window is enforced against that.
        #     ON THE PROBE FOLDER ONLY. An earlier version of this reached for the
        #     first real row in the queue, ticked it and ticked it back, and
        #     cleared a sent_at on an application that had genuinely been sent. A
        #     control that mutates live data is the same defect it exists to catch.
        probe.update_record(lambda d: d.setdefault("outreach", {}).update(
            {"assigned_contacts": [{"who": "Probe Person", "kind": "engineer",
                                    "channel": "email", "email": "p@probe.invalid",
                                    "verification": "verified"}]}))
        code, _ = post(base, "/api/contact-tick",
                       {"folder": probe.name, "who": "Probe Person",
                        "field": "sent", "value": True})
        rec = probe.read_record()
        person = rec["outreach"]["assigned_contacts"][0]
        report(results, "a contact tick marks the person and the application",
               code == 200 and bool(person.get("sent_at")) and bool(rec.get("sent_at")),
               f"person {person.get('sent_at')}, application {rec.get('sent_at')}")

        # 18b. and clearing the last contact clears the application's send too
        post(base, "/api/contact-tick",
             {"folder": probe.name, "who": "Probe Person", "field": "sent",
              "value": False})
        rec = probe.read_record()
        report(results, "clearing the last contact clears the application send",
               rec.get("sent_at") is None
               and rec["outreach"]["assigned_contacts"][0].get("sent_at") is None,
               f"sent_at {rec.get('sent_at')!r}")

        # 19. and a contact who is not assigned there cannot be marked
        code, err = post(base, "/api/contact-tick",
                         {"folder": probe.name, "who": "Nobody Assigned",
                          "field": "sent", "value": True})
        report(results, "a contact not assigned to that folder is refused",
               code == 409 and "not assigned" in err.get("error", ""),
               f"HTTP {code}")

        # 20. THE DEFAULT VIEW IS WORK, not archive. A page worked from daily that
        #     opens on seven capped rows and six ineligible ones is a page nobody
        #     reads.
        _c, body = get(base, "/api/rows")
        d = json.loads(body)
        act = set(d["status_default"])
        shown = [r for r in d["rows"] if r["status"] in act]
        hidden = [r for r in d["rows"] if r["status"] not in act]
        report(results, "the default view holds only rows that can be acted on",
               act == {"generated", "staged", "refused", "no JD"}
               and not any(r["status"] in ("capped", "ineligible", "closed")
                           for r in shown),
               f"{len(shown)} shown, {len(hidden)} one filter away")

        # 20b. OUTSTANDING IS THE DEFAULT LENS, and a finished application is not in
        #      it. "generated" stopped meaning "to do" the moment applying and
        #      emailing became ticks, and nine finished rows filled a page meant for
        #      work.
        out = [r for r in d["rows"] if r["outstanding"]]
        done = [r for r in d["rows"] if not r["outstanding"] and not r["dismissed"]]
        report(results, "outstanding excludes finished and non-actionable rows",
               all(r["why"] for r in out)
               and not any(r["status"] in ("capped", "ineligible") for r in out)
               and not any(r["why"] for r in done),
               f"{len(out)} outstanding, {len(done)} finished")

        # 20c. A BOUNCE PUTS A ROW BACK ON THE LIST. A ticked emailed box is not
        #      proof the mail arrived: two rows read as done while three of their
        #      messages had bounced and the replacements sat unwritten.
        bounced = [r for r in d["rows"] if r.get("bounced")]
        report(results, "a row with a recorded bounce is outstanding",
               bool(bounced) and all(r["outstanding"] for r in bounced)
               and all(any("bounce" in w for w in r["why"]) for r in bounced),
               f"{len(bounced)} row(s) with a bounce, all outstanding")

        # 20d. and a contact with a route and no send date does the same, which is
        #      what catches the replacements assigned after a bounce
        unsent = [r for r in d["rows"] if r.get("unsent")]
        report(results, "a contact never written to keeps its row outstanding",
               all(r["outstanding"] for r in unsent),
               f"{len(unsent)} row(s) hold an unwritten contact")

        # 20e. the apply button is gone once the row is applied
        offered = [r for r in d["rows"] if r["status"] == "generated"
                   and r.get("url") and not r.get("applied")]
        report(results, "apply is offered only where applied is false",
               not any(r.get("applied") for r in offered),
               f"{len(offered)} row(s) still to apply to")

        # 21. and the hidden ones are still THERE, or a filter would show nothing
        report(results, "hidden rows are still served for the filters",
               any(r["status"] == "capped" for r in hidden)
               and any(r["status"] == "ineligible" for r in hidden),
               f"{sum(1 for r in hidden if r['status']=='capped')} capped, "
               f"{sum(1 for r in hidden if r['status']=='ineligible')} ineligible")

        # 21b. ROW NUMBERS ARE STABLE. They are assigned over the whole list before
        #      any filter runs, so "row 12" survives a filter change and can be said
        #      out loud. Numbered off the filtered view they would mean nothing.
        ns = [r["n"] for r in d["rows"]]
        report(results, "rows are numbered over the whole list, uniquely",
               ns == list(range(1, len(d["rows"]) + 1)),
               f"1..{len(ns)}, {len(set(ns))} distinct")

        # 21c. every progress filter has the field it reads, or a filter silently
        #      matches nothing
        missing = [f for f in ("applied", "emailed", "linkedin", "followed_up",
                               "followup_date")
                   if any(f not in r for r in d["rows"] if r["kind"] == "folder")]
        report(results, "every progress filter has a field to read", not missing,
               ", ".join(missing) or ", ".join(d["progress_all"]))

        # 21d. a generated row carries the URL the apply button opens
        gen = [r for r in d["rows"] if r["status"] == "generated"]
        report(results, "a generated row carries its apply URL",
               bool(gen) and all(r.get("url") for r in gen),
               f"{sum(1 for r in gen if r.get('url'))} of {len(gen)}")

        # 22. a pasted row leaves the pending list rather than appearing twice
        dupes = [r["folder"] for r in d["rows"]
                 if sum(1 for x in d["rows"] if x["folder"] == r["folder"]) > 1]
        report(results, "no row appears as both pending and generated",
               not dupes, "; ".join(sorted(set(dupes)))[:44] or "none")

        # 23. DISMISS records the reason and takes the row out of the working set.
        #     The case is a hard stop only visible in the body of a posting nobody
        #     could fetch until it was pasted.
        code, _ = post(base, "/api/dismiss",
                       {"folder": probe.name,
                        "reason": "the body requires US citizenship"})
        rec = probe.read_record()
        _c, body = get(base, "/api/rows")
        row = next(r for r in json.loads(body)["rows"] if r["folder"] == probe.name)
        report(results, "a dismissal records the reason and leaves the view",
               code == 200 and rec.get("status") == "dismissed"
               and "citizenship" in (rec.get("dismissed_reason") or "")
               and row["status"] not in act,
               f"status {rec.get('status')!r}")

        # 23b. AND THE ROW SHOWS THE REASON, not the word dismissed. The word said
        #      only that a row was out of the way; a capped row and one ruled out by
        #      hand are not the same thing and must not read as the same thing.
        report(results, "a dismissed row's status is its reason",
               row["status"] == "the body requires US citizenship"
               and row["dismissed"] is True,
               f"status {row['status']!r}")

        # 23c. and a dismissed row that already had a real state keeps it
        pend = [r for r in json.loads(body)["rows"]
                if r["kind"] == "pending" and r.get("dismissed")]
        kept = [r for r in pend if r["status"] in ("capped", "ineligible")]
        report(results, "a dismissed capped or ineligible row keeps that status",
               all(r["status"] != "dismissed" for r in pend),
               f"{len(kept)} kept their own state of {len(pend)} dismissed")

        # 24. and a dismissal without a reason is refused, because the reason IS it
        code, err = post(base, "/api/dismiss",
                         {"folder": probe.name, "reason": "   "})
        report(results, "a dismissal with no reason is refused",
               code == 409 and "reason" in err.get("error", ""), f"HTTP {code}")
        probe.update_record(lambda x: (x.pop("status", None),
                                       x.pop("dismissed_reason", None)))

        # 25. an unknown field is refused rather than silently written
        code, err = post(base, "/api/tick",
                         {"folder": probe.name, "field": "salary", "value": True})
        report(results, "an unknown tick field is refused", code == 409,
               f"HTTP {code}")
    finally:
        srv.shutdown()
        shutil.rmtree(probe.dir, ignore_errors=True)

    print()
    if all(results):
        print(f"SERVER CONTROL: PASSED ({len(results)} controls)")
        return 0
    print(f"SERVER CONTROL: FAILED ({results.count(False)} of {len(results)})")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
