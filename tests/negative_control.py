#!/usr/bin/env python3
"""
Negative control for scripts/lint_writing.py.

A check that has never been seen to fail is not a check. This runner asserts,
per rule, that the rule fires on a fixture built to violate it, with the right
rule id and the right line number, and that clean fixtures pass.

Any enforced rule in writing-rules.toml with no fixture here fails the run and
names itself, so adding a rule without proving it can fail is not possible.

    .venv/bin/python tests/negative_control.py

Exit codes: 0 all controls passed, 1 a control failed, 2 the runner itself failed.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FIX = os.path.join(HERE, "fixtures")
LINTER = os.path.join(ROOT, "scripts", "lint_writing.py")
PY = sys.executable

sys.path.insert(0, os.path.join(ROOT, "scripts"))

# rule id -> list of (argv tail, expected line number)
# Each entry must produce exactly one finding, for that rule, at that line.
CONTROLS = {
    "banned-codepoint":     [(["--paths", f"{FIX}/banned_codepoint.md"], 3)],
    "unknown-non-ascii":    [(["--paths", f"{FIX}/unknown_non_ascii.md"], 3)],
    "banned-word":          [(["--paths", f"{FIX}/banned_word.md"], 3),
                             (["--paths", f"{FIX}/pragma_narrow.md"], 4)],
    "pragma-missing-reason": [(["--paths", f"{FIX}/pragma_missing_reason.md"], 3)],
    "char-cap":             [(["--paths", f"{FIX}/cap_over.md"], 3)],
    "placeholder-marker":   [(["--root", f"{FIX}/placeholder"], 4)],
    "not-ready-entry":      [(["--root", f"{FIX}/not_ready"], 3)],
    "font-floor":           [(["--root", f"{FIX}/font_floor"], 6)],
    "internal-only-tracked": [(["--paths", f"{FIX}/internal_only/content/entry.yaml"], 4)],
    "orphan-rule-file":     [(["--root", f"{FIX}/orphan"], 2)],
    "pdf-banned-codepoint": [(["--paths", f"{FIX}/pdf/dash.pdf"], None)],
    "pdf-unknown-non-ascii": [(["--paths", f"{FIX}/pdf/unknown.pdf"], None)],
    "resume-one-page":      [(["--paths", f"{FIX}/pdf/twopage.pdf"], 1)],
    "resume-page-fill":     [(["--paths", f"{FIX}/pdf/underfill.pdf"], 1)],
    # line 3 is markup and fires; line 1 holds ---- and --root inside a comment
    # and must not, which is what makes the comment stripping load bearing
    "typst-markup-shorthand": [(["--root", f"{FIX}/markup_shorthand"], 3)],
    "stale-citation":       [(["--root", f"{FIX}/stale_citation"], 9)],
    # line 2 reorders the master's words and must pass; line 3 adds Kubernetes,
    # which the Dynamo posting asks for and which the user has never used
    "reframe-vocabulary":   [(["--root", f"{FIX}/reframe"], 3)],
}

# Fixtures that must produce no findings at all.
CLEAN = [
    ["--paths", f"{FIX}/clean.md"],
    ["--paths", f"{FIX}/cap_exact.md"],          # exactly at the cap, must pass
    ["--paths", f"{FIX}/pdf/clean.pdf"],
]

PDF_FIXTURES = ["dash", "unknown", "twopage", "clean", "underfill"]


def run_linter(argv):
    proc = subprocess.run([PY, LINTER] + argv, capture_output=True, text=True)
    if proc.returncode == 2:
        raise RuntimeError(f"linter failed (exit 2): {proc.stderr.strip()}")
    findings = []
    for line in proc.stdout.splitlines():
        parts = line.split(":", 3)
        if len(parts) == 4 and parts[1].isdigit():
            path, lineno, _col, rest = parts
            rule = rest.strip().split(" ", 1)[0]
            findings.append((rule, path, int(lineno)))
    return proc.returncode, findings


def build_pdf_fixtures():
    """Render the PDF fixtures through the real pipeline, not a separate path."""
    builder = os.path.join(ROOT, "scripts", "build_resume.py")
    for name in PDF_FIXTURES:
        data = os.path.join(FIX, "pdf", f"{name}.yaml")
        out = os.path.join(FIX, "pdf", f"{name}.pdf")
        proc = subprocess.run(
            [PY, builder, "--data", data, "--out", out],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"could not build {name}.pdf: {proc.stderr.strip()}")


def check_no_ligatures():
    """The renderer emits no fi or fl ligature today, so words like profile and
    workflow extract as plain ASCII. Nothing enforces that; a font change could
    introduce U+FB01. This makes that surface as a named failure, not a mystery."""
    import pdf_text
    pdf = os.path.join(FIX, "typst", "characterize_content.pdf")
    if not os.path.exists(pdf):
        return "SKIP (run tests/characterize_typst.py first)"
    text = pdf_text.extract_text(pdf)
    ligs = sorted({f"U+{ord(c):04X}" for c in text if 0xFB00 <= ord(c) <= 0xFB06})
    if ligs:
        return (f"FAIL ({', '.join(ligs)} present; the renderer now ligates, so the "
                f"PDF allowlist needs a decision)")
    for word in ("profile", "workflow", "efficient", "final"):
        if word not in text:
            return f"FAIL ({word!r} did not survive extraction intact)"
    return "PASS (profile, workflow, efficient, final all extract as ASCII)"


def compare_extractions(mine, theirs, cfg):
    """Compare class AND quantity.

    Comparing only which characters appear cannot see a truncation that removes no
    new character class, which is exactly how a scanner that stopped at the first
    parenthesis passed this check for two phases while dropping text. So the non
    whitespace character count is compared too, order independently, since poppler
    reads a two column header in a different order.
    """
    cc = cfg.get("crosscheck", {})
    max_surplus = cc.get("max_surplus_chars", 4)
    min_ratio = cc.get("min_token_ratio", 0.75)

    a = "".join(mine.split()).replace("\u00a0", "")
    b = "".join(theirs.split()).replace("\u00a0", "")
    # nbsp is normalized out of both: poppler emits it as a space, the stdlib
    # extractor preserves it, and that difference is characterized, not a defect.
    cls_a = {ch for ch in mine if ord(ch) > 127 and ch != "\u00a0"}
    cls_b = {ch for ch in theirs if ord(ch) > 127 and ch != "\u00a0"}
    if cls_a != cls_b:
        diff = sorted(f"U+{ord(c):04X}" for c in cls_a ^ cls_b)
        return False, f"character classes differ: {', '.join(diff)}"
    deficit = len(b) - len(a)
    if deficit > 0:
        return False, (f"stdlib saw {deficit} FEWER non-whitespace characters than "
                       f"poppler ({len(a)} vs {len(b)}); that is the truncation "
                       f"signature this check exists to catch")
    if -deficit > max_surplus:
        return False, (f"stdlib saw {-deficit} MORE characters than poppler "
                       f"({len(a)} vs {len(b)}), over the {max_surplus} allowed")
    ta, tb = len(mine.split()), len(theirs.split())
    if tb and ta / tb < min_ratio:
        return False, f"token ratio {ta/tb:.2f} below {min_ratio}"
    return True, f"chars {len(a)} vs {len(b)}, tokens {ta} vs {tb}"


def check_negative_results():
    """Phase 3 measured that the renderer produces no arrow form, no superscript
    ordinal, and no multiplication sign. Nothing enforced that, so a renderer or
    font change would turn a useful negative result into a silent new character.
    """
    import pdf_text
    pdf = os.path.join(FIX, "typst", "characterize_markup.pdf")
    if not os.path.exists(pdf):
        return "SKIP (run tests/characterize_typst.py first)"
    text = pdf_text.extract_text(pdf)
    watched = {0x2192: "RIGHTWARDS ARROW", 0x2190: "LEFTWARDS ARROW",
               0x2260: "NOT EQUAL TO", 0x00D7: "MULTIPLICATION SIGN",
               0x00B9: "SUPERSCRIPT ONE", 0x00B2: "SUPERSCRIPT TWO",
               0x00B3: "SUPERSCRIPT THREE"}
    watched.update({cp: "SUPERSCRIPT" for cp in range(0x2070, 0x2080)})
    found = sorted({f"U+{ord(c):04X} {watched[ord(c)]}" for c in text
                    if ord(c) in watched})
    if found:
        return f"FAIL ({', '.join(found)} now emitted; that needs a ruling)"
    for probe in ("->", "!=", "1st"):
        if probe not in text:
            return f"FAIL ({probe!r} no longer survives as ASCII)"
    return "PASS (-> and != stay ASCII, 1st stays 1st, no arrows or multiplication sign)"


def check_extractor_against_poppler(cfg):
    """Cross validate the stdlib extractor across the whole fixture corpus."""
    import shutil
    if not shutil.which("pdftotext"):
        return "SKIP (pdftotext not installed)"
    import pdf_text
    pdfs = [os.path.join(FIX, "pdf", f"{n}.pdf") for n in PDF_FIXTURES]
    pdfs += [os.path.join(FIX, "typst", f"characterize_{n}.pdf")
             for n in ("markup", "content")]
    pdfs += [os.path.join(ROOT, "resumes", "RESPEC_Data_Science_Intern.pdf")]
    lines, failed = [], 0
    for pdf in pdfs:
        if not os.path.exists(pdf):
            continue
        mine = pdf_text.extract_text(pdf)
        theirs = subprocess.run(["pdftotext", "-enc", "UTF-8", pdf, "-"],
                                capture_output=True, text=True).stdout
        ok, msg = compare_extractions(mine, theirs, cfg)
        failed += 0 if ok else 1
        lines.append(f"      {'ok  ' if ok else 'FAIL'} {os.path.basename(pdf):<34} {msg}")

    # Negative control for the cross check itself: a truncated extraction must fail.
    sample = pdf_text.extract_text(os.path.join(FIX, "pdf", "twopage.pdf"))
    ok, msg = compare_extractions(sample[:-40], sample, cfg)
    lines.append(f"      {'FAIL' if ok else 'ok  '} {'<truncation control>':<34} "
                 f"{'truncation NOT detected' if ok else 'truncation detected: ' + msg}")
    if ok:
        failed += 1
    head = "PASS" if not failed else f"FAILED ({failed})"
    return head + "\n" + "\n".join(lines)


def main():
    try:
        import lint_writing
        cfg = lint_writing.load_config(ROOT)
        enforced = lint_writing.enforced_rule_ids(cfg)
        build_pdf_fixtures()
    except Exception as e:                                  # noqa: BLE001
        print(f"negative control could not start: {e}", file=sys.stderr)
        return 2

    print("=" * 72)
    print("NEGATIVE CONTROL: every enforced rule must be seen to fail")
    print("=" * 72)

    failures = []
    fired = set()

    for rule in sorted(CONTROLS):
        for argv, want_line in CONTROLS[rule]:
            label = f"{rule:<24}"
            try:
                code, findings = run_linter(argv)
            except RuntimeError as e:
                failures.append(f"{rule}: {e}")
                print(f"  {label} ERROR  {e}")
                continue
            mine = [f for f in findings if f[0] == rule]
            others = [f for f in findings if f[0] != rule]
            if code != 1 or not mine:
                failures.append(f"{rule}: did not fire (exit {code}, findings {findings})")
                print(f"  {label} DID NOT FIRE  exit={code} findings={findings}")
                continue
            if others:
                failures.append(f"{rule}: fixture also tripped {[o[0] for o in others]}")
                print(f"  {label} IMPURE  also fired {[o[0] for o in others]}")
                continue
            if len(mine) != 1:
                failures.append(f"{rule}: fired {len(mine)} times, fixture must hold one")
                print(f"  {label} MULTIPLE  {len(mine)} findings")
                continue
            got_line = mine[0][2]
            if want_line is not None and got_line != want_line:
                failures.append(f"{rule}: fired at line {got_line}, expected {want_line}")
                print(f"  {label} WRONG LINE  got {got_line}, expected {want_line}")
                continue
            fired.add(rule)
            where = f"line {got_line}" if want_line is not None else f"line {got_line} (any)"
            print(f"  {label} FIRED   exit=1  {where}  {os.path.relpath(mine[0][1], ROOT)}")

    print("\n  clean fixtures (must pass):")
    for argv in CLEAN:
        code, findings = run_linter(argv)
        name = os.path.relpath(argv[-1], ROOT)
        if code != 0 or findings:
            failures.append(f"clean fixture {name} produced {findings}")
            print(f"    {name:<44} FAILED  exit={code} {findings}")
        else:
            print(f"    {name:<44} PASSED  exit=0")

    print(f"\n  pdf extractor cross check: {check_extractor_against_poppler(cfg)}")
    print(f"  ligature regression guard: {check_no_ligatures()}")
    print(f"  negative result guard:     {check_negative_results()}")

    never = sorted(set(enforced) - fired)
    if never:
        print("\n  RULES THAT NEVER FIRED (each needs a fixture):")
        for rule in never:
            print(f"    {rule}")
        failures.append(f"{len(never)} enforced rule(s) never fired: {never}")

    print()
    if failures:
        print(f"NEGATIVE CONTROL: FAILED ({len(failures)} problem(s))")
        for f in failures:
            print(f"  - {f}")
        return 1
    print(f"NEGATIVE CONTROL: PASSED ({len(fired)} enforced rules each seen to fail)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
