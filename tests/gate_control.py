#!/usr/bin/env python3
"""
Controls for the /apply gate in scripts/apply_gate.py.

Same discipline as tests/negative_control.py: each refusal is demonstrated on a
deliberately broken run, and a clean run is demonstrated to pass, so a gate that
refuses everything is distinguishable from a gate that works.

Every control saves and restores the files it dirties.

    .venv/bin/python tests/gate_control.py
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PY = sys.executable
GATE = os.path.join(ROOT, "scripts", "apply_gate.py")
# The clean baseline is generated rather than borrowed from a real application:
# a control that starts from whatever happens to be in resumes/ inherits that
# file's defects. RESPEC, the previous baseline, measures 81% fill and now fails
# the floor, which would have made every refusal below unreadable.
RESUME = "resumes/_gate_control.yaml"
# Generated for the same reason as RESUME. This pointed at a real outreach draft and
# overwrote it for the duration of every control, restoring it afterwards. That is
# one failed restore away from destroying a draft holding real contacts, and it made
# the ignored path control depend on a file no control had created.
OUTREACH = "outreach/_gate_control.md"
# A real tailored cut, because the .tex path's whole claim is that what the user
# sends is what was checked. Cutting a fresh one per run would test the cutter.
TEX = "resumes/NVIDIA_Dynamo_SWE_Intern.tex"
EN_DASH, EM_DASH = "\u2013", "\u2014"
# Assembled so this file carries no live pragma of its own.
PRAGMA = "writing-" + "lint:"


def run_gate(extra=()):
    subprocess.run([PY, GATE, "--snapshot"], capture_output=True, text=True, cwd=ROOT)
    return subprocess.run(
        [PY, GATE, "--run", "--resume-data", RESUME, "--outreach", OUTREACH, *extra],
        capture_output=True, text=True, cwd=ROOT)


class Saved:
    """Restore every touched path, whatever happens."""
    def __init__(self, *rels):
        self.rels = rels

    def __enter__(self):
        self.backup = {}
        for rel in self.rels:
            p = os.path.join(ROOT, rel)
            self.backup[rel] = open(p, "rb").read() if os.path.exists(p) else None
        return self

    def __exit__(self, *exc):
        for rel, data in self.backup.items():
            p = os.path.join(ROOT, rel)
            if data is None:
                if os.path.exists(p):
                    os.remove(p)
            else:
                with open(p, "wb") as f:
                    f.write(data)
        return False


def expect(name, proc, want_token, want_refusal=True):
    body = proc.stdout + proc.stderr
    refused = proc.returncode != 0
    hit = want_token in body
    ok = (refused == want_refusal) and hit
    print(f"  {name:<26} {'PASS' if ok else 'FAIL'}  exit={proc.returncode}  "
          f"{'found' if hit else 'MISSING'} {want_token!r}")
    if not ok:
        for line in body.splitlines()[-6:]:
            print(f"        {line}")
    return ok


def build_baseline():
    """A resume data file and an outreach draft that pass every rule."""
    base = open(os.path.join(ROOT, "tests", "fixtures", "pdf", "clean.yaml"),
                encoding="utf-8").read()
    with open(os.path.join(ROOT, RESUME), "w", encoding="utf-8") as f:
        f.write(base.replace("Clean Project", "Gate Control Baseline"))
    with open(os.path.join(ROOT, OUTREACH), "w", encoding="utf-8") as f:
        f.write(
            "# Gate control outreach draft\n"
            "\n"
            "## Email\n"
            "\n"
            "Hi Meagan,\n"
            "\n"
            "I built an LLM inference compiler in C++17 and benchmarked it end to end.\n"
            "Would you be open to a short conversation about the internship?\n"
            "\n"
            "the user\n"
        )


def main():
    build_baseline()
    results = []
    print("=" * 72)
    print("GATE CONTROL: each refusal demonstrated, then a clean run")
    print("=" * 72)

    # 0. clean run must pass, or every refusal below proves nothing
    results.append(expect("clean run", run_gate(), "GATE: PASSED", want_refusal=False))

    # 1. source refusal: one en dash in a generated outreach draft
    with Saved(OUTREACH):
        p = os.path.join(ROOT, OUTREACH)
        s = open(p, encoding="utf-8").read().replace("Hi Meagan,", f"Hi Meagan {EN_DASH}", 1)
        open(p, "w", encoding="utf-8").write(s)
        results.append(expect("source refusal", run_gate(), "banned-codepoint"))

    # 2. ignored path coverage: that draft is gitignored and was linted anyway
    tracked = subprocess.run(["git", "-C", ROOT, "ls-files", OUTREACH],
                             capture_output=True, text=True).stdout.strip()
    print(f"  {'ignored path coverage':<26} "
          f"{'PASS' if not tracked else 'FAIL'}  {OUTREACH} tracked by git: "
          f"{tracked or 'no'}, linted by the gate: yes")
    results.append(not tracked)

    # 3. rendered refusal, isolated. A pragma suppresses the source finding, so the
    #    PDF check is the only thing left that can catch it.
    with Saved(RESUME):
        p = os.path.join(ROOT, RESUME)
        s = open(p, encoding="utf-8").read().replace(
            "  school: Test University",
            f"  school: Test University {EN_DASH} Main Campus   # {PRAGMA} "
            f'allow=banned-codepoint reason="control: the PDF check is the backstop"',
            1)
        open(p, "w", encoding="utf-8").write(s)
        results.append(expect("rendered refusal", run_gate(), "pdf-banned-codepoint"))

    # 3b. the .tex path renders and its PDF is checked. tex-pdf-unchecked recorded
    #     that it did not, for as long as no engine was installed. A source pragma
    #     suppresses the .tex finding, so the check on the rendered PDF is the only
    #     thing that can catch the shorthand pdfTeX turns into an en dash.
    with Saved(TEX):
        p = os.path.join(ROOT, TEX)
        s = open(p, encoding="utf-8").read().replace(
            "\\item Built a from-scratch GGUF",
            f"\\item Built a from-scratch -- GGUF   % {PRAGMA} "
            f'allow=tex-markup-shorthand reason="control: the PDF check is the backstop"',
            1)
        open(p, "w", encoding="utf-8").write(s)
        results.append(expect("tex rendered refusal", run_gate(["--resume-tex", TEX]),
                              "pdf-banned-codepoint"))

    # 3c. and the clean .tex must pass, or the refusal above proves nothing
    results.append(expect("tex clean run", run_gate(["--resume-tex", TEX]),
                          "GATE: PASSED", want_refusal=False))

    # 4. stale artifact: a previous run's PDF substituted between render and lint
    stale = os.path.join(ROOT, "tests", "fixtures", "pdf", "twopage.pdf")
    results.append(expect("stale artifact", run_gate(["--test-swap-with", stale]),
                          "stale-artifact"))

    # 5. linter exit 2 is a refusal, not a pass. The config stays parseable so the
    #    gate itself starts; the linter then refuses to run because a rule is marked
    #    enforced with no implementation behind it.
    with Saved("writing-rules.toml"):
        with open(os.path.join(ROOT, "writing-rules.toml"), "a") as f:
            f.write('\n[[rules]]\nid = "a-rule-with-no-code"\nstatus = "enforced"\n'
                    'title = "control: enforced with nothing implementing it"\n')
        results.append(expect("linter exit 2", run_gate(), "linter-error-is-refusal"))

    # 5b. the gate's own config being unreadable is exit 2, never a quiet pass
    with Saved("writing-rules.toml"):
        with open(os.path.join(ROOT, "writing-rules.toml"), "w") as f:
            f.write("this is not = valid toml [[[\n")
        proc = run_gate()
        ok = proc.returncode == 2 and "no check can run" in (proc.stdout + proc.stderr)
        print(f"  {'gate config unreadable':<26} {'PASS' if ok else 'FAIL'}  "
              f"exit={proc.returncode} (2 = the gate itself failed)")
        results.append(ok)

    # 6. template identity: content interpolated into .typ source
    with Saved("templates/resume.typ"):
        p = os.path.join(ROOT, "templates", "resume.typ")
        s = open(p, encoding="utf-8").read()
        s += '\n#text[Interpolated bullet: built a Python -- Flask pipeline]\n'
        open(p, "w", encoding="utf-8").write(s)
        results.append(expect("template identity", run_gate(), "template-identity"))

    # 7. unregistered artifact
    with Saved("resumes/notes.txt"):
        with open(os.path.join(ROOT, "resumes", "notes.txt"), "w") as f:
            f.write("a scratch file no registry entry covers\n")
        proc = subprocess.run([PY, GATE, "--snapshot"], capture_output=True, cwd=ROOT)
        with open(os.path.join(ROOT, "resumes", "notes.txt"), "a") as f:
            f.write("written after the snapshot\n")
        proc = subprocess.run(
            [PY, GATE, "--run", "--resume-data", RESUME, "--outreach", OUTREACH],
            capture_output=True, text=True, cwd=ROOT)
        results.append(expect("unregistered artifact", proc, "unregistered-artifact"))

    for junk in (RESUME, RESUME.replace(".yaml", ".pdf"), OUTREACH):
        p = os.path.join(ROOT, junk)
        if os.path.exists(p):
            os.remove(p)
    subprocess.run([PY, GATE, "--snapshot"], capture_output=True, cwd=ROOT)
    print()
    if all(results):
        print(f"GATE CONTROL: PASSED ({len(results)} controls)")
        return 0
    print(f"GATE CONTROL: FAILED ({results.count(False)} of {len(results)})")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
