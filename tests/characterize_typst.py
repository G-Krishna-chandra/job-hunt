#!/usr/bin/env python3
"""
Characterize every text transform between a linted source file and the PDF a
recipient opens.

A double hyphen is two legal ASCII hyphens. If the renderer converts it, the PDF
acquires a character the source gate cannot see. This measures what actually
happens, on two paths:

  markup   a .typ fixture, where Typst markup shorthands apply
  content  a data YAML rendered by the real templates/resume.typ, which is the
           path an actual resume bullet travels

Both are rendered through scripts/build_resume.py, and the output is extracted
with both extractors that the negative control cross checks, so a disagreement
between them shows up as a disagreement rather than as a silent choice.

    .venv/bin/python tests/characterize_typst.py
"""
import os
import re
import shutil
import subprocess
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FIX = os.path.join(HERE, "fixtures", "typst")
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# The content path renders each probe as a list item, so the tag is preceded by a
# bullet marker rather than sitting at the start of the line.
TAG_RE = re.compile(r"(R\d\d)\s*(.*)$")
# Probe sources sit at the start of a line; extraction may prefix a bullet marker.
INPUT_RE = re.compile(r"^(R\d\d)\s+(.*)$")


def render(data, out, template=None):
    cmd = [sys.executable, os.path.join(ROOT, "scripts", "build_resume.py"),
           "--data", data, "--out", out]
    if template:
        cmd += ["--template", template]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"render failed: {proc.stderr.strip()}")


def stdlib_text(path):
    import pdf_text
    return pdf_text.extract_text(path)


def poppler_text(path):
    if not shutil.which("pdftotext"):
        return None
    return subprocess.run(["pdftotext", "-enc", "UTF-8", path, "-"],
                          capture_output=True, text=True).stdout


def tagged(text):
    """-> {tag: rendered remainder}"""
    out = {}
    for line in (text or "").splitlines():
        m = TAG_RE.search(line.strip())
        if m and m.group(1) not in out:
            out[m.group(1)] = m.group(2)
    return out


def describe(s):
    if s is None:
        return "(tag not found)"
    if s == "":
        return "(empty)"
    return "".join(ch if 32 <= ord(ch) < 127 else f"[U+{ord(ch):04X}]" for ch in s)


def non_ascii(s):
    seen = []
    for ch in s or "":
        if ord(ch) > 127 and ch not in [c for c, _ in seen]:
            try:
                seen.append((ch, unicodedata.name(ch)))
            except ValueError:
                seen.append((ch, "<unnamed>"))
    return seen


def probe_inputs(typ_path):
    rows = []
    for line in open(typ_path, encoding="utf-8"):
        m = INPUT_RE.match(line.strip())
        if m:
            rows.append((m.group(1), m.group(2)))
    return rows


def report(title, inputs, mine, theirs):
    print(f"\n{'=' * 100}")
    print(title)
    print("=" * 100)
    print("agree: yes = identical, seg = same characters but different line "
          "segmentation, NO = different characters")
    print(f"{'tag':<5} {'input':<20} {'rendered (stdlib)':<32} {'agree':<6} codepoints introduced")
    print("-" * 100)
    changed = []
    for tag, src in inputs:
        got = mine.get(tag, "(not found)")
        other = theirs.get(tag) if theirs is not None else None
        # The gate claim is which codepoints appear, not how an extractor breaks
        # lines. Compare the non-ASCII sets, and note text differences separately.
        if theirs is None:
            agree = "n/a"
        elif other is None:
            agree = "seg"
        elif {c for c, _ in non_ascii(other)} == {c for c, _ in non_ascii(got)}:
            agree = "yes" if other == got else "seg"
        else:
            agree = "NO"
        intro = non_ascii(got)
        names = ", ".join(f"U+{ord(c):04X} {n}" for c, n in intro) or "-"
        flag = " *" if (intro or got.strip() != src.strip()) else ""
        print(f"{tag:<5} {src:<20} {describe(got):<32} {agree:<6} {names}{flag}")
        if intro or got.strip() != src.strip():
            changed.append((tag, src, got, intro))
        if agree == "NO":
            print(f"      CHARACTER DISAGREEMENT: poppler saw {describe(other)}")
    return changed


def codepoint_sets(path):
    mine = {ch for ch in stdlib_text(path) if ord(ch) > 127}
    other_text = poppler_text(path)
    theirs = None if other_text is None else {ch for ch in other_text if ord(ch) > 127}
    return mine, theirs


def compare_document(path, label):
    mine, theirs = codepoint_sets(path)
    fmt = lambda s: ", ".join(sorted(f"U+{ord(c):04X}" for c in s)) or "(none)"
    print(f"\n  document level, {label}:")
    print(f"    stdlib  non-ASCII: {fmt(mine)}")
    if theirs is None:
        print("    poppler non-ASCII: (poppler not installed)")
        return
    print(f"    poppler non-ASCII: {fmt(theirs)}")
    print(f"    agreement on the character set: "
          f"{'YES' if mine == theirs else 'NO, ' + fmt(mine ^ theirs) + ' differ'}")


def main():
    os.makedirs(FIX, exist_ok=True)
    typ = os.path.join(FIX, "characterize.typ")
    data_markup = os.path.join(FIX, "characterize_data.yaml")

    # markup path: fixture template, data file present but unused by it
    pdf_markup = os.path.join(FIX, "characterize_markup.pdf")
    render(data_markup, pdf_markup, template=typ)
    inputs = probe_inputs(typ)
    changed_markup = report(
        "PATH 1: Typst MARKUP (sequences typed into a .typ file)",
        inputs, tagged(stdlib_text(pdf_markup)), tagged(poppler_text(pdf_markup)))
    compare_document(pdf_markup, "markup path")

    # content path: the real template, probes arriving as YAML string values
    pdf_content = os.path.join(FIX, "characterize_content.pdf")
    render(data_markup, pdf_content)
    changed_content = report(
        "PATH 2: CONTENT (same sequences as YAML values through templates/resume.typ)",
        inputs, tagged(stdlib_text(pdf_content)), tagged(poppler_text(pdf_content)))
    compare_document(pdf_content, "content path")

    print(f"\n{'=' * 100}")
    print("SUMMARY")
    print("=" * 100)
    print(f"markup path transformed  {len(changed_markup)} of {len(inputs)} probes")
    for tag, src, got, _ in changed_markup:
        print(f"    {tag}  {src!r} -> {describe(got)}")
    print(f"content path transformed {len(changed_content)} of {len(inputs)} probes")
    for tag, src, got, _ in changed_content:
        print(f"    {tag}  {src!r} -> {describe(got)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
