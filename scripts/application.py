#!/usr/bin/env python3
"""
The per job folder: where its files live, and the record that describes it.

Every artifact for one application sits in job-content/<Company> - <Role>/, and the
recipient facing filenames are the same for every application. That is deliberate:
a resume named after the company it is being sent to reads as mass applied, and the
folder name, which does vary, is never seen by anyone outside.

application.json is the machine readable record and the only store. The work queue
serves every view over it, so there is no generated copy to go stale: a view written
to disk drifts the moment a record changes, and read-only does not exempt it, it only
makes the drift silent.

    python scripts/application.py --list
    python scripts/application.py --due              # follow-ups due today
    python scripts/application.py --sent "NVIDIA - Software Engineering Intern, Dynamo"

Folder names carry commas, apostrophes, ampersands, and parentheses, because real
company and role names do. Nothing here builds a shell string out of one; paths are
passed to subprocess as list arguments and to open() as they are. The one place that
cannot be trusted is TeX, which mishandles spaces in filenames, so rendering copies
the source to a safe name inside a scratch directory first. See render_pdf below.
"""
import argparse
import contextlib
import csv
import datetime
import fcntl
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Characters a filesystem or a shell would rather not see. Everything else in a
# company or role name is kept, including the comma and the apostrophe, because
# stripping them would make the folder stop matching the posting.
UNSAFE = re.compile(r'[/\\:\x00-\x1f]')


def load_config():
    """The active profile's rules. Not the engine's: they are one person's
    preferences, and a second person edits their own copy."""
    import tomllib
    import profile_paths
    with open(profile_paths.config_path(), "rb") as f:
        return tomllib.load(f)


def folder_name(company, role):
    """`<Company> - <Role>`, with only the characters a path cannot hold removed."""
    name = f"{company.strip()} - {role.strip()}"
    name = UNSAFE.sub(" ", name)
    name = re.sub(r"\s+", " ", name).strip().rstrip(".")
    if not name:
        raise SystemExit("a job folder needs a company and a role")
    return name


class Job:
    """The paths for one application. Every attribute is an absolute path."""

    def __init__(self, name, cfg=None):
        cfg = cfg or load_config()
        jf = cfg.get("job_folder", {})
        self.name = name
        import profile_paths
        # Personal paths in the config are relative to the PROFILE, not the engine.
        self.dir = profile_paths.profile_path(jf.get("root", "job-content"), name)
        self.resume_tex = os.path.join(self.dir, jf["resume_tex"])
        self.resume_pdf = os.path.join(self.dir, jf["resume_pdf"])
        self.cover_tex = os.path.join(self.dir, jf["cover_tex"])
        self.cover_pdf = os.path.join(self.dir, jf["cover_pdf"])
        self.outreach = os.path.join(self.dir, jf["outreach"])
        self.jd = os.path.join(self.dir, jf["jd"])
        self.record = os.path.join(self.dir, jf["record"])
        self.questions = os.path.join(self.dir, jf.get(
            "questions", "application-questions.md"))

    @classmethod
    def for_posting(cls, company, role, cfg=None):
        return cls(folder_name(company, role), cfg)

    def rel(self, path):
        return os.path.relpath(path, ROOT)

    def ensure(self):
        os.makedirs(self.dir, exist_ok=True)
        return self

    def read_record(self):
        if not os.path.exists(self.record):
            return {}
        with open(self.record, encoding="utf-8") as f:
            body = f.read()
        if not body.strip():
            return {}          # locked into existence, not yet written
        return json.loads(body)

    @contextlib.contextmanager
    def lock(self):
        """Exclusive advisory lock on THIS record, for the whole read-modify-write.

        Two writers now exist: a batch script in a terminal, and the queue server
        answering a tick. Without a lock the loser's change is not corrupted, it is
        silently discarded, which is the failure mode that already cost four live
        records once.

        The lock is taken on the job FOLDER, which is stable, rather than on the
        record, which write_record replaces. flock is advisory and per open file
        description, which is exactly the scope wanted: it binds every writer that
        goes through this class, and this class is the only way anything in this
        repo writes a record.
        """
        self.ensure()
        # THE LOCK IS ON THE FOLDER, NOT THE RECORD. write_record replaces the
        # record through os.replace, which swaps the inode: a lock taken on the old
        # file keeps excluding nothing, because the next writer opens the path and
        # gets a different inode to lock. Two racing writers then both proceed and
        # the loser's field is written back out of a stale copy. The folder is never
        # replaced, so a lock on it holds for the whole read-modify-write.
        # tests/server_control.py caught exactly this by racing two fields.
        fd = os.open(self.dir, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield self
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def write_record(self, data):
        """Atomic. A reader never sees a half written record, and a crash mid-write
        leaves the previous one rather than a truncated one."""
        self.ensure()
        fd, tmp = tempfile.mkstemp(dir=self.dir, prefix=".record-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, sort_keys=False)
                f.write("\n")
            os.replace(tmp, self.record)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
        return self.record

    def update_record(self, mutate):
        """Read, mutate, write, with the lock held across all three. -> the record.

        This is the only safe way to change one field of a record that something
        else may also be writing. write_record alone is atomic but still loses an
        update: two writers each read the old copy and the second overwrites the
        first's change with a document that never contained it.
        """
        with self.lock():
            data = self.read_record()
            mutate(data)
            self.write_record(data)
            return data


# A record is out of the working set when it is closed (applied elsewhere, taken
# down) or dismissed (the user read the posting and ruled it out). Both keep their
# record: the reason is the point, and a folder deleted is a folder rediscovered by
# the next cohort run.
DONE = ("closed", "dismissed")


def is_done(rec):
    return (rec or {}).get("status") in DONE


def all_jobs(cfg=None):
    cfg = cfg or load_config()
    import profile_paths
    root = profile_paths.profile_path(
        cfg.get("job_folder", {}).get("root", "job-content"))
    if not os.path.isdir(root):
        return []
    return [Job(n, cfg) for n in sorted(os.listdir(root))
            if os.path.isdir(os.path.join(root, n))]


def company_cap(company, cfg=None):
    """How many applications this employer accepts open at once, or None.

    Matched case insensitively, because a batch row's company name and the config's
    are typed by different people. 0 in the config means the employer states no
    limit, which is not the same as a limit of zero.
    """
    cfg = cfg or load_config()
    section = cfg.get("applications", {})
    for name, cap in (section.get("per_company") or {}).items():
        if name.strip().lower() == (company or "").strip().lower():
            return cap
    return section.get("default_cap", 0) or None


def company_folders(company, cfg=None, exclude=None):
    """Live job folders for this employer. A closed record is history, not an
    application, so it does not consume a slot."""
    out = []
    for job in all_jobs(cfg):
        if job.name == exclude:
            continue
        rec = job.read_record()
        if not rec or is_done(rec):
            continue
        if (rec.get("company") or "").strip().lower() == (company or "").strip().lower():
            out.append(job.name)
    return out


def cap_refusal(company, cfg=None, folder=None):
    """-> the reason this application exceeds the employer's cap, or None.

    `folder` is the application being generated, which is inside the count and must
    not be counted against itself. Absent, the question is whether a NEW one fits.
    """
    cap = company_cap(company, cfg)
    if not cap:
        return None
    held = company_folders(company, cfg, exclude=folder)
    if len(held) < cap:
        return None
    return (f"{company} caps applications at {cap} and {len(held)} are already open: "
            + "; ".join(sorted(held)))


def new_record(company, role, req_id=None, source_url=None, today=None):
    # A feed's company name arrives with whatever whitespace the board had in it,
    # and " CCC Intelligent Solutions" is a different dict key from "CCC
    # Intelligent Solutions": one company became two, one of them with no contacts
    # at all. The folder name has always been stripped; the record was not.
    company = " ".join((company or "").split())
    role = " ".join((role or "").split())
    """The shape every application record has. Absent facts are null, never omitted,
    so a reader can tell "not yet" from "this field was never part of the schema"."""
    return {
        "company": company,
        "role": role,
        "req_id": req_id,
        "source_url": source_url,
        "generated_at": today or datetime.date.today().isoformat(),
        # Set only when the user confirms sending. followup-window is enforced
        # against this field, which is the whole reason it exists: the rule was
        # declared and unenforceable while nothing recorded a send date.
        "sent_at": None,
        "resume": {"kept": [], "cut": [], "pages": None, "fill": None},
        "cover_letter": {"included": None, "reason": None, "words": None},
        "gate": {"result": None, "at": None},
        "outreach": {"targets": [], "followup_date": None,
                     "followup2_date": None},
    }


# --------------------------------------------------------------------------
# rendering
# --------------------------------------------------------------------------

def render_pdf(tex_path, out_pdf=None):
    """Compile a .tex whose name contains spaces and an apostrophe. -> (pdf, error).

    TeX mishandles spaces in filenames, and quoting does not fix it because the
    problem is inside TeX's own file parsing rather than in the shell. So the source
    is copied to a plain name in a scratch directory, compiled there, and the result
    copied back out under the name the recipient sees. Nothing is ever interpolated
    into a shell string.
    """
    import tempfile
    engine = shutil.which("pdflatex")
    if not engine:
        return None, "no pdflatex on PATH"
    src = os.path.abspath(tex_path)
    out_pdf = out_pdf or os.path.splitext(src)[0] + ".pdf"
    work = tempfile.mkdtemp(prefix="job-render-")
    try:
        safe = os.path.join(work, "document.tex")
        shutil.copyfile(src, safe)
        proc = subprocess.run(
            [engine, "-interaction=nonstopmode", "-halt-on-error",
             "-output-directory", work, safe],
            capture_output=True, text=True)
        built = os.path.join(work, "document.pdf")
        if proc.returncode != 0 or not os.path.exists(built):
            return None, "\n".join(proc.stdout.splitlines()[-15:])
        os.makedirs(os.path.dirname(out_pdf), exist_ok=True)
        shutil.copyfile(built, out_pdf)
        return out_pdf, None
    finally:
        shutil.rmtree(work, ignore_errors=True)


# --------------------------------------------------------------------------
# views over the records
# --------------------------------------------------------------------------

TRACKER_COLUMNS = [
    "folder", "company", "role", "req_id", "source_url", "generated_at",
    "sent_at", "pages", "fill", "gate", "cover_letter", "outreach_targets",
    "followup_date",
]


def tracker_rows(cfg=None):
    rows = []
    for job in all_jobs(cfg):
        r = job.read_record()
        if not r:
            continue
        targets = r.get("outreach", {}).get("targets", [])
        fill = r.get("resume", {}).get("fill")
        rows.append({
            "folder": job.name,
            "company": r.get("company", ""),
            "role": r.get("role", ""),
            "req_id": r.get("req_id") or "",
            "source_url": r.get("source_url") or "",
            "generated_at": r.get("generated_at") or "",
            "sent_at": r.get("sent_at") or "",
            "pages": r.get("resume", {}).get("pages") or "",
            "fill": f"{fill * 100:.2f}%" if isinstance(fill, (int, float)) else "",
            "gate": r.get("gate", {}).get("result") or "",
            "cover_letter": ("yes" if r.get("cover_letter", {}).get("included")
                             else (r.get("cover_letter", {}).get("reason") or "")),
            # A LinkedIn contact has no address. Joining None into a CSV cell is how the
        # tracker died the day contacts stopped all being email.
        "outreach_targets": "; ".join(
            t.get("email") or t.get("url") or t.get("who") or ""
            for t in targets),
            "followup_date": r.get("outreach", {}).get("followup_date") or "",
        })
    return rows



def due_followups(cfg=None, today=None):
    """Applications sent, not yet followed up, whose follow-up date has arrived."""
    today = today or datetime.date.today().isoformat()
    out = []
    for job in all_jobs(cfg):
        r = job.read_record()
        if not r or not r.get("sent_at"):
            continue
        due = r.get("outreach", {}).get("followup_date")
        if due and due <= today:
            out.append((job, r, due))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--list", action="store_true", help="list job folders")
    ap.add_argument("--due", action="store_true", help="follow-ups due today")
    ap.add_argument("--sent", metavar="FOLDER",
                    help="record that this application was sent today")
    ap.add_argument("--today", help="override today, for tests")
    args = ap.parse_args()

    if args.list:
        for job in all_jobs():
            r = job.read_record()
            print(f"  {job.name}")
            print(f"      generated {r.get('generated_at', '?')}, "
                  f"sent {r.get('sent_at') or 'not yet'}, "
                  f"gate {r.get('gate', {}).get('result') or '?'}")
        return 0


    if args.sent:
        job = Job(args.sent)
        r = job.read_record()
        if not r:
            raise SystemExit(f"no application record in {job.rel(job.dir)}")
        today = args.today or datetime.date.today().isoformat()
        r["sent_at"] = today
        due = (datetime.date.fromisoformat(today) + datetime.timedelta(days=6)).isoformat()
        due2 = (datetime.date.fromisoformat(today) + datetime.timedelta(days=12)).isoformat()
        r.setdefault("outreach", {})["followup_date"] = due
        r["outreach"]["followup2_date"] = due2
        job.write_record(r)
        print(f"{job.name}: sent_at {today}, follow up on {due}")
        return 0

    if args.due:
        rows = due_followups(today=args.today)
        if not rows:
            print("no follow-ups due")
            return 0
        print(f"{len(rows)} follow-up(s) due:")
        for job, r, due in rows:
            targets = ", ".join(t.get("who") or t.get("name") or t.get("email") or "?"
                                for t in r.get("outreach", {}).get("targets", []))
            print(f"  {job.name}")
            print(f"      sent {r['sent_at']}, due {due}, targets: {targets or 'none'}")
            print(f"      draft: {job.rel(job.outreach)}")
        print("\nOne follow-up, then stop. See outreach/playbook.md.")
        return 0

    ap.error("pass --list, --due, or --sent")


if __name__ == "__main__":
    raise SystemExit(main())
