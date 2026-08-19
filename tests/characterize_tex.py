#!/usr/bin/env python3
"""
Characterize every text transform between templates/master-resume.tex and the PDF a
recipient opens.

A double hyphen is two legal ASCII hyphens. If the engine converts it, the PDF
acquires a character the source gate cannot see. tex-markup-shorthand was declared
and not enforced because that conversion was expected by analogy with Typst and
never measured. This measures it.

One path, not two. Under Typst the resume content arrived as a data value and was
never parsed as markup, which is what template-identity existed to guarantee. The
.tex master holds final wording as markup, so every bullet travels the markup path
and there is no second path to compare it against. That makes this measurement the
only thing standing between a typed shorthand and a banned codepoint in the PDF.

The probe document is built from the master's own preamble, so the font, the
encoding, and the ToUnicode setup are the ones a real resume renders under rather
than a plausible imitation of them. Output is extracted with both extractors the
negative control cross checks, so a disagreement shows up as a disagreement.

    .venv/bin/python tests/characterize_tex.py
"""
import os
import re
import shutil
import subprocess
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FIX = os.path.join(HERE, "fixtures", "tex")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import profile_paths  # noqa: E402

MASTER = profile_paths.profile_path("templates", "master-resume.tex", required=False)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

TAG_RE = re.compile(r"(R\d\d)\s*(.*)$")

# Same probe numbering as the Typst characterization it replaces, so the two
# tables can be read against each other. Every sequence here is legal ASCII that
# an author could reasonably type into a bullet.
PROBES = [
    ("R01", "--"),
    ("R02", "---"),
    ("R03", "..."),
    ("R04", "``quoted''"),
    ("R05", "`single'"),
    ("R06", "don't"),
    ("R07", '"straight double"'),
    ("R08", "a~b"),
    ("R09", "5~7"),
    ("R10", "<- and ->"),
    ("R11", "!="),
    ("R12", "1st"),
    ("R13", "profile"),
    ("R14", "workflow"),
    ("R15", "efficient"),
    ("R16", "final"),
    ("R17", "flag --user here"),
    ("R18", "x -- y"),
]


def build_probe_document(path):
    """The master's preamble with a probe body, so this measures the real stack."""
    master = open(MASTER, encoding="utf-8").read()
    if "\\begin{document}" not in master:
        raise SystemExit(f"{MASTER} has no \\begin{{document}}")
    preamble = master.split("\\begin{document}")[0]
    body = "\n\n".join(f"{tag} {src}" for tag, src in PROBES)
    with open(path, "w", encoding="utf-8") as f:
        f.write(preamble + "\\begin{document}\n\\raggedright\n\n" + body
                + "\n\n\\end{document}\n")


def render(tex_path):
    engine = shutil.which("pdflatex")
    if not engine:
        raise SystemExit(
            "characterizing the .tex path needs pdflatex and none is installed. "
            "Without it the transform table cannot be measured, and a rule built on "
            "an unmeasured premise is what tex-markup-shorthand exists to avoid."
        )
    proc = subprocess.run(
        [engine, "-interaction=nonstopmode", "-halt-on-error",
         "-output-directory", os.path.dirname(tex_path), tex_path],
        capture_output=True, text=True)
    pdf = os.path.splitext(tex_path)[0] + ".pdf"
    if proc.returncode != 0 or not os.path.exists(pdf):
        raise SystemExit(f"probe document did not compile:\n{proc.stdout[-1500:]}")
    return pdf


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
            out[m.group(1)] = m.group(2).strip()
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


def report(title, mine, theirs):
    print(f"\n{'=' * 100}")
    print(title)
    print("=" * 100)
    print("agree: yes = identical, seg = same characters but different line "
          "segmentation, NO = different characters")
    print(f"{'tag':<5} {'typed in .tex':<20} {'rendered (stdlib)':<32} "
          f"{'agree':<6} codepoints introduced")
    print("-" * 100)
    changed = []
    for tag, src in PROBES:
        got = mine.get(tag, "(not found)")
        other = theirs.get(tag) if theirs is not None else None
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


def compare_document(path):
    mine = {ch for ch in stdlib_text(path) if ord(ch) > 127}
    other_text = poppler_text(path)
    theirs = None if other_text is None else {ch for ch in other_text if ord(ch) > 127}
    fmt = lambda s: ", ".join(sorted(f"U+{ord(c):04X}" for c in s)) or "(none)"
    print("\n  document level:")
    print(f"    stdlib  non-ASCII: {fmt(mine)}")
    if theirs is None:
        print("    poppler non-ASCII: (poppler not installed)")
        return
    print(f"    poppler non-ASCII: {fmt(theirs)}")
    print(f"    agreement on the character set: "
          f"{'YES' if mine == theirs else 'NO, ' + fmt(mine ^ theirs) + ' differ'}")


def banned_codepoints():
    import tomllib
    with open(profile_paths.config_path(), "rb") as f:
        cfg = tomllib.load(f)
    return {chr(int(cp, 16)) for cp in cfg.get("codepoints", {}).get("banned", [])}


def main():
    os.makedirs(FIX, exist_ok=True)
    tex = os.path.join(FIX, "characterize.tex")
    build_probe_document(tex)
    pdf = render(tex)

    changed = report("TeX MARKUP: sequences typed into a .tex body, rendered by "
                     "pdflatex", tagged(stdlib_text(pdf)), tagged(poppler_text(pdf)))
    compare_document(pdf)

    banned = banned_codepoints()
    print(f"\n{'=' * 100}")
    print("SUMMARY")
    print("=" * 100)
    print(f"transformed {len(changed)} of {len(PROBES)} probes")
    for tag, src, got, _intro in changed:
        print(f"    {tag}  {src!r} -> {describe(got)}")
    print()
    print("Sequences that introduce a BANNED codepoint. These are what "
          "tex-markup-shorthand")
    print("must refuse in .tex body text, and nothing else belongs on that list:")
    offenders = []
    for tag, src, got, intro in changed:
        hits = sorted({c for c, _n in intro} & banned)
        if hits:
            offenders.append((tag, src, hits))
            names = ", ".join(f"U+{ord(c):04X} {unicodedata.name(c)}" for c in hits)
            print(f"    {tag}  {src!r} -> {names}")
    if not offenders:
        print("    (none)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
