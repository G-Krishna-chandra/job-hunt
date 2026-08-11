#!/usr/bin/env python3
"""
The /apply gate. Nothing is presented as ready to send until this exits 0.

Order of operations, which is the whole point:

    snapshot -> generate -> lint sources -> render -> lint the FRESH artifacts -> present

Run it in two steps, around generation:

    python scripts/apply_gate.py --snapshot
    ...generate the resume data, the outreach draft, the tracker row...
    python scripts/apply_gate.py --run --resume-data resumes/X.yaml --outreach outreach/X.md

What it refuses on:

  unregistered-artifact    a file was written that writing-rules.toml does not register
  template-identity        the .typ handed to the renderer is not the committed template
  stale-artifact           the PDF linted is not the one this run rendered
  linter-error-is-refusal  the linter exited 2, so its checks never ran
  any lint violation       in a generated source file or in the rendered PDF

Exit codes: 0 ready to present, 1 refused, 2 the gate itself failed.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINTER = os.path.join(ROOT, "scripts", "lint_writing.py")
BUILDER = os.path.join(ROOT, "scripts", "build_resume.py")
TEMPLATE = os.path.join(ROOT, "templates", "resume.typ")
SNAPSHOT = os.path.join(ROOT, ".apply-snapshot.json")
SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", "tests"}


class GateError(Exception):
    """The gate could not do its job. Exit 2, never a silent pass."""


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_config():
    import tomllib
    try:
        with open(os.path.join(ROOT, "writing-rules.toml"), "rb") as f:
            return tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise GateError(f"cannot read writing-rules.toml, so no check can run: {e}")


def walk(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            path = os.path.join(dirpath, fn)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            if rel.startswith(".apply-snapshot"):
                continue
            yield rel, path


def take_snapshot():
    snap = {rel: sha(path) for rel, path in walk(ROOT)}
    with open(SNAPSHOT, "w") as f:
        json.dump(snap, f, indent=0, sort_keys=True)
    return snap


def changed_since_snapshot():
    if not os.path.exists(SNAPSHOT):
        raise GateError(
            "no snapshot: run `python scripts/apply_gate.py --snapshot` before "
            "generating, so the gate can tell what this run produced"
        )
    with open(SNAPSHOT) as f:
        before = json.load(f)
    now = {rel: sha(path) for rel, path in walk(ROOT)}
    return sorted([rel for rel, digest in now.items() if before.get(rel) != digest])


# --- checks ---------------------------------------------------------------

def check_registry(cfg, produced):
    """Fail closed: anything this run wrote must be a registered artifact."""
    registry = cfg.get("artifacts", {}).get("registry", [])
    findings, scoped = [], {}
    for rel in produced:
        match = next((e for e in registry if fnmatch.fnmatch(rel, e["pattern"])), None)
        if match is None:
            findings.append(
                f"unregistered-artifact  {rel}\n"
                f"      this run wrote it and writing-rules.toml does not register it.\n"
                f"      Add an [[artifacts.registry]] entry naming its lint scope, or "
                f"do not write it."
            )
        else:
            scoped[rel] = match["scope"]
    return findings, scoped


def check_template_identity():
    """The Phase 3 measurement says a data value is never parsed as markup, so a
    resume bullet cannot acquire a dash at render time. That holds only while the
    renderer is handed the committed template and content arrives through the data
    input. A build that interpolates a value into .typ source breaks it, and the
    .typ scoped source gate would not see it, because the generated file is not
    the committed template."""
    proc = subprocess.run(["git", "-C", ROOT, "show", "HEAD:templates/resume.typ"],
                          capture_output=True)
    if proc.returncode != 0:
        return [f"template-identity  cannot read the committed template from git: "
                f"{proc.stderr.decode().strip()}"]
    committed = hashlib.sha256(proc.stdout).hexdigest()
    if committed != sha(TEMPLATE):
        return [
            "template-identity  templates/resume.typ differs from the committed copy.\n"
            "      The renderer must be handed the committed template unchanged. If the\n"
            "      edit is deliberate, commit it and re-run; if a build step generated\n"
            "      it by interpolating content, that reintroduces every markup transform."
        ]
    return []


def run_linter(paths, label):
    """Exit 2 means the checks never ran. That is a refusal, not a pass."""
    proc = subprocess.run([sys.executable, LINTER, "--paths", *paths],
                          capture_output=True, text=True)
    if proc.returncode == 2:
        return [f"linter-error-is-refusal  the linter exited 2 while linting {label}, "
                f"so its checks never ran:\n      {proc.stderr.strip()}"], proc.returncode
    return [l for l in proc.stdout.splitlines() if l.strip()], proc.returncode


def gate(args):
    cfg = load_config()
    produced = changed_since_snapshot()
    refusals = []

    print("gate: files this run produced")
    for rel in produced:
        print(f"  {rel}")
    if not produced:
        print("  (none)")

    reg_findings, scoped = check_registry(cfg, produced)
    refusals += reg_findings

    # 1. lint the generated sources, including deliberately gitignored ones
    sources = [os.path.join(ROOT, r) for r, s in scoped.items() if s == "source"]
    if args.outreach and os.path.abspath(args.outreach) not in sources:
        sources.append(os.path.abspath(args.outreach))
    if sources:
        out, code = run_linter(sources, "generated sources")
        if code != 0:
            refusals += out
        print(f"gate: linted {len(sources)} generated source file(s), "
              f"{'refused' if code else 'clean'}")

    # 1b. the .tex path stops at source. Say what is therefore unchecked, every run.
    if args.resume_tex:
        out, code = run_linter([os.path.abspath(args.resume_tex)], "the tailored .tex")
        if code != 0:
            refusals += out
        print(f"gate: linted {os.path.relpath(args.resume_tex, ROOT)}, "
              f"{'refused' if code else 'clean'}")
        print("gate: NOT CHECKED on this path, because no TeX engine is installed:")
        for rule in ("pdf-banned-codepoint", "pdf-unknown-non-ascii",
                     "resume-one-page", "placeholder-marker on rendered output"):
            print(f"        {rule}")
        print("      Compile in Overleaf under pdfLaTeX and check the page count by "
              "hand.\n      See tex-pdf-unchecked in WRITING-RULES.md.")

    # 2. the template must be the committed one before anything is rendered
    refusals += check_template_identity()

    # 3. render, and remember exactly what was produced
    rendered = None
    if args.resume_data:
        out_pdf = os.path.splitext(args.resume_data)[0] + ".pdf"
        proc = subprocess.run(
            [sys.executable, BUILDER, "--data", args.resume_data, "--out", out_pdf],
            capture_output=True, text=True)
        if proc.returncode != 0:
            refusals.append(f"render failed:\n      {proc.stderr.strip()}")
        else:
            rendered = (out_pdf, sha(out_pdf))
            if args.test_swap_with:
                # Test only. Simulates the subtle failure this check exists for:
                # a previous run's PDF sitting where the fresh one should be.
                import shutil
                shutil.copyfile(args.test_swap_with, out_pdf)
            print(f"gate: rendered {os.path.relpath(out_pdf, ROOT)} "
                  f"sha {rendered[1][:12]}")

    # 4. lint the FRESH artifact, and prove it is the one just rendered
    if rendered:
        path, at_render = rendered
        if not os.path.exists(path):
            refusals.append(f"stale-artifact  {path} vanished between render and lint")
        else:
            at_lint = sha(path)
            if at_lint != at_render:
                refusals.append(
                    f"stale-artifact  {os.path.relpath(path, ROOT)} changed between "
                    f"render and lint\n"
                    f"      rendered sha {at_render[:12]}, linted sha {at_lint[:12]}.\n"
                    f"      The file checked is not the file this run produced."
                )
            else:
                print(f"gate: artifact identity confirmed, sha {at_lint[:12]} "
                      f"unchanged from render to lint")
                out, code = run_linter([path], "the rendered PDF")
                if code != 0:
                    refusals += out
                print(f"gate: linted the rendered PDF, "
                      f"{'refused' if code else 'clean'}")

    print()
    if refusals:
        print("=" * 72)
        print(f"GATE: REFUSED ({len(refusals)} reason(s)). Nothing is ready to send.")
        print("=" * 72)
        for r in refusals:
            print(f"  {r}")
        return 1
    print("=" * 72)
    print("GATE: PASSED. Artifacts are staged and ready for review.")
    print("=" * 72)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--snapshot", action="store_true",
                    help="record repo state before generation")
    ap.add_argument("--run", action="store_true", help="gate what was generated")
    ap.add_argument("--resume-data", help="tailored resume data to render and check")
    ap.add_argument("--resume-tex",
                    help="tailored .tex from scripts/cut_resume.py; linted as source, "
                         "not rendered, because no TeX engine is installed")
    ap.add_argument("--outreach", help="outreach draft to lint, gitignored or not")
    ap.add_argument("--test-swap-with", help=argparse.SUPPRESS)  # control only
    args = ap.parse_args()

    try:
        if args.snapshot:
            snap = take_snapshot()
            print(f"snapshot: {len(snap)} files recorded")
            return 0
        if not args.run:
            ap.error("pass --snapshot or --run")
        return gate(args)
    except GateError as e:
        print(f"apply_gate: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
