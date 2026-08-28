#!/usr/bin/env python3
"""
Path safety control: drive the whole loop against a job name built to break it.

The recipient facing filenames hold a space and an apostrophe, and real company and
role names hold commas, ampersands, periods, and parentheses. Every one of those is
a shell metacharacter or a quoting hazard, and the failure mode is silent: a name
that word splits produces a run that checked a file which does not exist and
reported clean.

So this does not test quoting in the abstract. It runs the real cutter, the real
renderer, the real linter, the real gate, and the pre-commit hook against:

    Acme Robotics & Co. - Software Engineer, Systems (Fall 2026), Example Team

and asserts each one produced or read the file it claimed to.

    .venv/bin/python tests/path_control.py

Exit codes: 0 all controls passed, 1 a control failed, 2 the runner itself failed.
"""
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PY = sys.executable
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NAME_FILE = os.path.join(HERE, "fixtures", "job_paths", "name.txt")


def job_name():
    with open(NAME_FILE, encoding="utf-8") as f:
        return f.read().strip()


def report(results, label, ok, detail=""):
    print(f"  {label:<34} {'PASS' if ok else 'FAIL'}  {detail}")
    results.append(ok)
    return ok


def main():
    import application

    name = job_name()
    print("=" * 78)
    print("PATH CONTROL: the whole loop against a hostile job name")
    print("=" * 78)
    print(f"  name: {name}")
    print()

    results = []
    job = application.Job(name)
    if os.path.isdir(job.dir):
        shutil.rmtree(job.dir)
    job.ensure()

    try:
        # A posting, so skill selection can run. A cut that skips selection carries
        # the master's full superset, which includes the bank entries whose used_in
        # is empty, and skill-provenance refuses it. That is the rule working: an
        # unselected cut is not a shippable resume.
        with open(job.jd, "w", encoding="utf-8") as f:
            f.write("We need Python, C++, and Docker for distributed inference "
                    "serving with vLLM.\n")
        skills = subprocess.run(
            [PY, os.path.join(ROOT, "scripts", "select_skills.py"),
             "--job", name,
             # The line is fitted by rendering against the cut, so the selector has
             # to be told which entries the cut keeps.
             "--keep", "rite,satven,mlcompiler,hackmarket,technologies",
             "--prefer", "systems_ml,languages,infrastructure,data"],
            capture_output=True, text=True, cwd=ROOT).stdout.strip()

        # 1. the cutter writes to a path holding a space, a comma, an apostrophe,
        #    parentheses, and an ampersand
        proc = subprocess.run(
            [PY, os.path.join(ROOT, "scripts", "cut_resume.py"),
             # The set --fit chooses for a real posting, so the fixture clears the
             # fill floor. A thinner cut fails on fill and buries the path result.
             "--keep", "rite,satven,mlcompiler,hackmarket,technologies",
             "--skills", skills,
             "--out", job.resume_tex],
            capture_output=True, text=True, cwd=ROOT)
        wrote = os.path.exists(job.resume_tex) and os.path.getsize(job.resume_tex) > 0
        report(results, "cutter wrote the .tex", proc.returncode == 0 and wrote,
               f"{os.path.getsize(job.resume_tex) if wrote else 0} bytes")

        # 2. the renderer produces a PDF under the apostrophe bearing name. TeX
        #    mishandles spaces in its own file parsing, which quoting cannot fix,
        #    so this is the control for the copy-to-a-safe-name workaround.
        pdf, err = application.render_pdf(job.resume_tex)
        rendered = pdf is not None and os.path.exists(job.resume_pdf)
        report(results, "renderer produced the PDF", rendered,
               os.path.basename(job.resume_pdf) if rendered else f"error: {err}")

        # 3. the PDF reader opens it and measures it, rather than reading a
        #    truncated path and refusing
        if rendered:
            import pdf_text
            pages = pdf_text.page_count(job.resume_pdf)
            fill = pdf_text.page_fill(job.resume_pdf)
            report(results, "reader measured the PDF", pages >= 1,
                   f"{pages} page(s), fill {fill * 100:.1f}%")
        else:
            report(results, "reader measured the PDF", False, "no PDF to read")

        # 4. the linter accepts the path as a single argument
        proc = subprocess.run(
            [PY, os.path.join(ROOT, "scripts", "lint_writing.py"),
             "--paths", job.resume_tex, job.resume_pdf],
            capture_output=True, text=True, cwd=ROOT)
        report(results, "linter read both paths", proc.returncode == 0,
               (proc.stderr or proc.stdout).strip().splitlines()[-1][:60])

        # 5. a linter run that is handed a path it cannot open must FAIL, not pass.
        #    Without this the control above proves only that the linter is quiet.
        proc = subprocess.run(
            [PY, os.path.join(ROOT, "scripts", "lint_writing.py"),
             "--paths", job.resume_tex + " (no such file)"],
            capture_output=True, text=True, cwd=ROOT)
        report(results, "linter refuses a bad path", proc.returncode == 2,
               f"exit {proc.returncode}, which is the linter itself failing")

        # 6. the gate runs over the folder end to end
        record = application.new_record(
            company="Acme Robotics & Co.",
            role="Software Engineer, Systems (Fall 2026), Example Team")
        job.write_record(record)
        subprocess.run([PY, os.path.join(ROOT, "scripts", "apply_gate.py"),
                        "--snapshot"], capture_output=True, cwd=ROOT)
        proc = subprocess.run(
            [PY, os.path.join(ROOT, "scripts", "apply_gate.py"),
             "--run", "--job", name],
            capture_output=True, text=True, cwd=ROOT)
        passed = "GATE: PASSED" in proc.stdout
        report(results, "gate passed the folder", passed,
               "exit 0" if passed else proc.stdout.strip().splitlines()[-1][:60])

        # 7. the gate wrote its verdict back into the record at that path
        after = job.read_record()
        report(results, "gate recorded its verdict",
               after.get("gate", {}).get("result") == "passed",
               f"gate.result = {after.get('gate', {}).get('result')!r}, "
               f"pages {after.get('resume', {}).get('pages')}")

        # 8. the pre-commit hook, which is shell and is where word splitting bites
        # The hook moved into a TRACKED hooks/ directory, so a clone gets it.
        # Looking only in .git/hooks would have found nothing and reported SKIP,
        # which is a control quietly switching itself off.
        configured = subprocess.run(["git", "-C", ROOT, "config", "core.hooksPath"],
                                    capture_output=True, text=True).stdout.strip()
        hook = os.path.join(ROOT, configured or os.path.join(".git", "hooks"),
                            "pre-commit")
        if os.path.exists(hook):
            subprocess.run(["git", "-C", ROOT, "add", "--intent-to-add",
                            job.resume_tex], capture_output=True)
            proc = subprocess.run(["sh", hook], capture_output=True, text=True,
                                  cwd=ROOT)
            subprocess.run(["git", "-C", ROOT, "reset", "--", job.resume_tex],
                           capture_output=True)
            ok = proc.returncode == 0 and "no such path" not in (
                proc.stdout + proc.stderr)
            report(results, "pre-commit hook read the path", ok,
                   f"exit {proc.returncode}")
        else:
            report(results, "pre-commit hook read the path", True, "SKIP, no hook")

    finally:
        shutil.rmtree(job.dir, ignore_errors=True)
        subprocess.run([PY, os.path.join(ROOT, "scripts", "apply_gate.py"),
                        "--snapshot"], capture_output=True, cwd=ROOT)

    print()
    if all(results):
        print(f"PATH CONTROL: PASSED ({len(results)} controls)")
        return 0
    print(f"PATH CONTROL: FAILED ({results.count(False)} of {len(results)})")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
