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
import glob
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import profile_paths  # noqa: E402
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
    "placeholder-marker":   [(["--root", f"{FIX}/placeholder"], 3)],
    # line 4 is the ENTRY marker for the flagged id; the mlcompiler entry above
    # it is written up and must not fire
    "not-ready-entry":      [(["--root", f"{FIX}/not_ready"], 4)],
    "font-floor":           [(["--root", f"{FIX}/font_floor"], 6)],
    "internal-only-tracked": [(["--paths", f"{FIX}/internal_only/content/entry.yaml"], 4)],
    "orphan-rule-file":     [(["--root", f"{FIX}/orphan"], 2)],
    "pdf-banned-codepoint": [(["--paths", f"{FIX}/pdf/dash.pdf"], None)],
    "pdf-unknown-non-ascii": [(["--paths", f"{FIX}/pdf/unknown.pdf"], None)],
    "resume-one-page":      [(["--paths", f"{FIX}/pdf/twopage.pdf"], 1)],
    "resume-page-fill":     [(["--paths", f"{FIX}/pdf/underfill.pdf"], 1)],
    # line 3 is body text and fires; line 1 holds ---- and --root inside a TeX
    # comment and line 2 holds a double hyphen inside an href URL, and neither must
    # fire, which is what makes the comment and URL stripping load bearing
    "tex-markup-shorthand": [(["--root", f"{FIX}/tex_markup"], 3)],
    "stale-citation":       [(["--root", f"{FIX}/stale_citation"], 9)],
    # line 2 reorders the master's words and must pass; line 3 adds Kubernetes,
    # which the Dynamo posting asks for and which the user has never used
    "reframe-vocabulary":   [(["--root", f"{FIX}/reframe"], 3),
                             # line 2 uses a word found only in the posting beside
                             # it and must pass; line 3 names a framework in neither
                             (["--root", f"{FIX}/cover_letter"], 3)],
    # line 2 emits a skill with real provenance and must pass; line 3 emits one
    # whose used_in is empty, which reframe-vocabulary permits and only this catches
    # the good and unsent records must not fire; only the 20-day one does
    "followup-window":      [(["--root", f"{FIX}/followup"], 2)],
    # line 4 is the target with no verification field
    "contact-verification": [(["--root", f"{FIX}/verification"], 4)],
    # line 2 names a skill that IS on the line and must not fire; line 3 names one
    # that is not, which is the Dynamo Docker contradiction reproduced
    "letter-resume-consistency": [(["--root", f"{FIX}/letter_consistency"], 3)],
    # line 2 reproduces AML verbatim and must not fire; line 3 expands it into a
    # phrase the posting never writes; line 4 uses an expansion the posting DOES
    # write and must not fire
    "acronym-expansion":    [(["--root", f"{FIX}/acronym"], 3)],
    # Three classes, one fixture each, and every fixture also holds a message that
    # must NOT fire. line 10 of proform says "send it" with resume stated before it;
    # line 10 of copy says "a copy OF my resume"; line 5 of measure states the
    # measurement the numbers refer to.
    "unstated-antecedent":  [(["--root", f"{FIX}/antecedent_proform"], 22),
                             (["--root", f"{FIX}/antecedent_copy"], 22),
                             (["--root", f"{FIX}/antecedent_measure"], 9)],
    "skill-provenance":     [(["--root", f"{FIX}/skill_provenance"], 3)],
    "cover-letter-length":  [(["--root", f"{FIX}/cover_letter_length"], 1)],
    # Both directions: a draft stamped by older templates, and one written
    # before stamping existed. The stale fixture's prose is deliberately
    # correct and persuasive, because that is the whole point of the rule.
    "outreach-template-version": [(["--root", f"{FIX}/template_stale"], 7),
                                  (["--root", f"{FIX}/template_missing"], 6)],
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


def stamp_outreach_fixtures():
    """Give every outreach fixture the CURRENT template stamp, except the two
    fixtures whose whole purpose is a wrong stamp and a missing one.

    Same reasoning as build_pdf_fixtures: a fixture that has to track the real
    system is built against the real system at test time rather than checked in and
    left to drift. Without this, every fixture carrying a draft trips
    outreach-template-version as collateral, and a rule that fires on fixtures
    testing OTHER rules is a rule that will be silenced to shut it up.
    """
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import outreach
    stamp = outreach.TEMPLATE_STAMP_PREFIX + outreach.template_fingerprint() + " -->"
    exempt = {"template_stale", "template_missing"}
    for path in glob.glob(os.path.join(FIX, "*", "job-content", "*", "outreach.md")):
        if os.path.basename(os.path.dirname(os.path.dirname(
                os.path.dirname(path)))) in exempt:
            continue
        with open(path, encoding="utf-8") as f:
            lines = [l for l in f.read().splitlines()
                     if not l.startswith(outreach.TEMPLATE_STAMP_PREFIX)]
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines + ["", stamp, ""]) + "\n")


def build_pdf_fixtures():
    """Render the PDF fixtures through the real engine, not a separate path."""
    import shutil
    if not shutil.which("pdflatex"):
        raise RuntimeError("pdflatex is not installed, so no PDF fixture can be built")
    out_dir = os.path.join(FIX, "pdf")
    for name in PDF_FIXTURES:
        src = os.path.join(out_dir, f"{name}.tex")
        proc = subprocess.run(
            ["pdflatex", "-interaction=nonstopmode", "-halt-on-error",
             "-output-directory", out_dir, src],
            capture_output=True, text=True,
        )
        if proc.returncode != 0 or not os.path.exists(os.path.join(out_dir, f"{name}.pdf")):
            raise RuntimeError(f"could not build {name}.pdf:\n{proc.stdout[-1200:]}")


def check_no_ligatures():
    """The renderer emits no fi or fl ligature today, so words like profile and
    workflow extract as plain ASCII. Nothing enforces that; a font change could
    introduce U+FB01. This makes that surface as a named failure, not a mystery."""
    import pdf_text
    pdf = os.path.join(FIX, "tex", "characterize.pdf")
    if not os.path.exists(pdf):
        return "SKIP (run tests/characterize_tex.py first)"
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
    pdf = os.path.join(FIX, "tex", "characterize.pdf")
    if not os.path.exists(pdf):
        return "SKIP (run tests/characterize_tex.py first)"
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
    for probe in ("->", "<-", "!=", "1st"):
        if probe not in text:
            return f"FAIL ({probe!r} no longer survives as ASCII)"
    return "PASS (-> <- and != stay ASCII, 1st stays 1st, no arrows or multiplication sign)"


def render_master_pdf():
    """Compile templates/master-resume.tex once, for the checks that need a PDF from
    the engine that actually renders resumes. Returns None if pdflatex is absent."""
    import shutil
    if not shutil.which("pdflatex"):
        return None
    out_dir = os.path.join(FIX, "tex")
    os.makedirs(out_dir, exist_ok=True)
    master = profile_paths.profile_path("templates", "master-resume.tex")
    proc = subprocess.run(
        ["pdflatex", "-interaction=nonstopmode", "-halt-on-error",
         "-output-directory", out_dir, master],
        capture_output=True, text=True)
    pdf = os.path.join(out_dir, "master-resume.pdf")
    if proc.returncode != 0 or not os.path.exists(pdf):
        raise RuntimeError(f"master-resume.tex did not compile:\n{proc.stdout[-1200:]}")
    return pdf


def _repack_object_stream(data, old, new):
    """Rewrite bytes inside the compressed object stream and repack it.

    Same length in and out, so every offset in the stream's own header stays valid
    and the only thing that changes is the byte the control means to change.
    """
    import zlib
    if len(old) != len(new):
        raise RuntimeError("object stream patch must preserve length")
    m = re.search(rb"(\d+)\s+0\s+obj\b((?:(?!\bendobj\b).)*?/Type\s*/ObjStm.*?)\bendobj",
                  data, re.S)
    if not m:
        raise RuntimeError("no object stream to patch")
    body = m.group(2)
    sm = re.search(rb"stream\r?\n(.*?)\r?\nendstream", body, re.S)
    raw = zlib.decompress(sm.group(1))
    if old not in raw:
        raise RuntimeError(f"{old!r} is not in the object stream")
    packed = zlib.compress(raw.replace(old, new))
    head = body[: sm.start()]
    lm = re.search(rb"/Length\s+(\d+)(\s*)", head)
    width = len(lm.group(1)) + len(lm.group(2))
    head = head[: lm.start(1)] + str(len(packed)).encode().ljust(width) + head[lm.end(2):]
    return data[: m.start(2)] + head + b"stream\n" + packed + b"\nendstream\n" + data[m.end(2):]


def _overrun_length(data):
    """Make the first real stream claim more bytes than it has."""
    m = re.search(rb"/Length\s+(\d+)([^0-9])", data)
    if not m:
        raise RuntimeError("no direct /Length in the render to mutate")
    bigger = str(int(m.group(1)) + 6000).encode()
    return data[:m.start(1)] + bigger + data[m.end(1):]


def _miscount_objstm(data):
    """Make the object stream declare one fewer object than its header holds."""
    m = re.search(rb"/Type\s*/ObjStm(.{0,120}?)/N\s+(\d+)", data, re.S)
    if not m:
        m = re.search(rb"/N\s+(\d+)(.{0,120}?)/Type\s*/ObjStm", data, re.S)
        if not m:
            raise RuntimeError("no object stream in the render to mutate")
        grp = 1
    else:
        grp = 2
    fewer = str(int(m.group(grp)) - 1).encode().rjust(len(m.group(grp)))
    return data[:m.start(grp)] + fewer + data[m.end(grp):]


def check_extractor_refusals(master_pdf):
    """Every refusal in scripts/pdf_text.py demonstrated capable of firing.

    Each case mutates a real rendered PDF, the same technique the truncation control
    uses, because a hand built PDF would prove the reader rejects a file no engine
    produces. The first case is the one that was live: while the page tree sat in an
    object stream this reader could not open, page_count answered zero for every
    pdfTeX PDF, and zero passes a one page limit silently.
    """
    import pdf_text
    if master_pdf is None:
        return "SKIP (pdflatex not installed)"
    data = open(master_pdf, "rb").read()
    work = os.path.join(FIX, "tex")
    cases = [
        ("page objects invisible", "page_count",
         lambda d: _repack_object_stream(d, b"/Type /Page\n", b"/Type /Pgae\n"),
         "no page objects found"),
        ("page tree disagrees with the scan", "page_count",
         lambda d: _repack_object_stream(d, b"/Pages 21 0 R", b"/Pages 91 0 R"),
         "cannot be trusted"),
        # Computed from the file rather than hardcoded. These were literal byte
        # patterns until the master's typography changed and the content stream
        # stopped being 3007 bytes, at which point the control silently stopped
        # mutating anything and reported the reader as broken.
        ("stream overruns its /Length", "extract_text", _overrun_length,
         "does not reach an endstream"),
        ("stream never closes", "extract_text",
         lambda d: d.replace(b"endstream", b"endstreaX", 1),
         "truncated"),
        ("object stream miscounts itself", "extract_text", _miscount_objstm,
         "pairs"),
    ]
    lines, failed = [], 0
    for label, fname, mutate, want in cases:
        path = os.path.join(work, "refusal.pdf")
        try:
            with open(path, "wb") as f:
                f.write(mutate(data))
        except RuntimeError as e:
            lines.append(f"      FAIL {label:<34} could not build the case: {e}")
            failed += 1
            continue
        try:
            got = getattr(pdf_text, fname)(path)
            lines.append(f"      FAIL {label:<34} {fname} returned {str(got)[:60]!r}... instead of refusing")
            failed += 1
        except pdf_text.PdfTextError as e:
            if want in str(e):
                lines.append(f"      ok   {label:<34} {fname} refused: {want}")
            else:
                lines.append(f"      FAIL {label:<34} refused for the wrong reason: {e}")
                failed += 1
    os.path.exists(os.path.join(work, "refusal.pdf")) and os.remove(
        os.path.join(work, "refusal.pdf"))
    # The mutations must not be the only thing that fails: the unmutated render has
    # to pass every one of them, or the cases prove nothing about the mutation.
    try:
        pages = pdf_text.page_count(master_pdf)
        pdf_text.page_fill(master_pdf)
        pdf_text.extract_text(master_pdf)
        lines.append(f"      ok   {'unmutated render reads clean':<34} {pages} page(s)")
    except pdf_text.PdfTextError as e:
        lines.append(f"      FAIL {'unmutated render reads clean':<34} {e}")
        failed += 1
    head = "PASS" if not failed else f"FAILED ({failed})"
    return head + "\n" + "\n".join(lines)


def check_pdf_allowlist_live(cfg, master_pdf):
    """A codepoint that is banned in source and allowlisted in rendered output must
    pass the PDF check.

    All four entries that mattered were dead. check_pdf tested the ban before the
    allowlist, so the four curly quotes could never reach it, while the generated
    manifest listed them as active allowlist entries. Nothing caught it because no
    rendered artifact had held one: Typst does not smartquote text arriving as a
    data value, which is the Phase 3 finding, so an apostrophe in a bullet stayed
    ASCII all the way to the PDF. Under pdfTeX the bullet IS markup and the same
    apostrophe renders as U+2019, which is how it surfaced.
    """
    import lint_writing
    import pdf_text
    if master_pdf is None:
        return "SKIP (pdflatex not installed)"
    banned = {chr(int(cp, 16)) for cp in cfg.get("codepoints", {}).get("banned", [])}
    allowed = {chr(int(e["cp"], 16))
               for e in cfg.get("codepoints", {}).get("pdf_allow", [])}
    both = banned & allowed
    if not both:
        return "SKIP (no codepoint is both banned in source and allowed in a PDF)"
    text = pdf_text.extract_text(master_pdf)
    present = sorted(both & set(text))
    if not present:
        names = ", ".join(f"U+{ord(c):04X}" for c in sorted(both))
        return (f"FAIL (the rendered master holds none of {names}, so this control "
                f"asserts nothing; it needs an artifact that exercises the allowlist)")
    findings = lint_writing.check_pdf(master_pdf, cfg)
    wrong = [f for f in findings
             if f.rule == "pdf-banned-codepoint"
             and any(f"U+{ord(c):04X}" in f.message for c in present)]
    shown = ", ".join(f"U+{ord(c):04X}" for c in present)
    if wrong:
        return (f"FAIL ({shown} present in rendered output and reported banned "
                f"anyway, so the PDF allowlist is not consulted)")
    # And the ban must still bite for a codepoint that is NOT allowlisted.
    dash = os.path.join(FIX, "pdf", "dash.pdf")
    still = [f for f in lint_writing.check_pdf(dash, cfg)
             if f.rule == "pdf-banned-codepoint"] if os.path.exists(dash) else []
    if not still:
        return "FAIL (nothing is banned in rendered output any more, the fix went too far)"
    return (f"PASS ({shown} allowed in rendered output, and the en dash in dash.pdf "
            f"is still refused)")


def check_extractor_against_poppler(cfg, master_pdf=None):
    """Cross validate the stdlib extractor across the whole fixture corpus."""
    import shutil
    if not shutil.which("pdftotext"):
        return "SKIP (pdftotext not installed)"
    import pdf_text
    pdfs = [os.path.join(FIX, "pdf", f"{n}.pdf") for n in PDF_FIXTURES]
    pdfs += [os.path.join(FIX, "tex", "characterize.pdf")]
    # The RESPEC render used to sit here as the one real resume in the corpus. It
    # was deleted with the Typst path that produced it; the pdfTeX render below is
    # the real resume now.
    # The pdfTeX render is the case the object stream reader exists for. Without it
    # in this corpus, the whole ObjStm path would be exercised by nothing.
    if master_pdf:
        pdfs.append(master_pdf)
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
        stamp_outreach_fixtures()
        master_pdf = render_master_pdf()
        # The transform characterization doubles as the ligature and negative result
        # fixture, so it is rebuilt here rather than left to a separate manual run.
        subprocess.run([PY, os.path.join(HERE, "characterize_tex.py")],
                       capture_output=True, text=True)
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

    # These four report a verdict in their first word. It was printed and nothing
    # read it, so a FAILED cross check still exited 0, which is the same shape of
    # defect as a linter whose checks never ran reporting success.
    print()
    for label, result in (
        ("pdf extractor refusals:   ", check_extractor_refusals(master_pdf)),
        ("pdf allowlist is live:    ", check_pdf_allowlist_live(cfg, master_pdf)),
        ("pdf extractor cross check:", check_extractor_against_poppler(cfg, master_pdf)),
        ("ligature regression guard:", check_no_ligatures()),
        ("negative result guard:    ", check_negative_results()),
    ):
        print(f"  {label} {result}")
        verdict = result.split("\n")[0].split()[0]
        if verdict not in ("PASS", "SKIP"):
            failures.append(f"{label.strip(':')} {verdict}")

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
