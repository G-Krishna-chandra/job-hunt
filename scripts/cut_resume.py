#!/usr/bin/env python3
"""
Cut the two page master resume down to a tailored one page .tex.

templates/master-resume.tex holds every entry at final wording. Each entry sits
between `%% ENTRY: <id>` and `%% END ENTRY: <id>`, so tailoring is deleting whole
blocks by id. Wording is never edited here: this tool only removes.

    python scripts/cut_resume.py --list
    python scripts/cut_resume.py --keep rite,satven,mlcompiler --out resumes/X.tex
    python scripts/cut_resume.py --verify-each

Three things the master's structure requires this tool to handle, found by
reading it rather than by assuming a delete is enough:

  1. `\\section{Experience}` and `\\section{Projects}` sit OUTSIDE every entry
     block, so dropping all the entries under one leaves a heading and a rule
     line over nothing. A section is dropped when it owned entries and all of
     them were cut. `\\section{Education}` owns no entries and always survives.
  2. The `\\vspace` between two entries sits outside both, so a cut leaves it
     behind and the gaps accumulate. Runs are collapsed and trailing ones before
     a section or the end of the document are removed.
  3. `\\section{Technologies}` sits INSIDE its entry block, so it needs no
     special handling; cutting that id removes its heading too.

--verify-each is a static check: it deletes each block in turn and confirms the
result is brace and environment balanced. That is weaker than compiling, and it
is not a substitute for it.
"""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MASTER = os.path.join(ROOT, "templates", "master-resume.tex")

ENTRY_RE = re.compile(r"^%%\s*ENTRY:\s*(\S+)\s*$")
END_RE = re.compile(r"^%%\s*END ENTRY:\s*(\S+)\s*$")
SECTION_RE = re.compile(r"\\section\{([^}]*)\}")
VSPACE_RE = re.compile(r"^\s*\\vspace\{[^}]*\}\s*$")


def parse(lines):
    """-> ({id: (start, end)} 1-indexed inclusive, [(line, title)])"""
    blocks, open_id, sections = {}, None, []
    for i, line in enumerate(lines, 1):
        m = ENTRY_RE.match(line)
        if m:
            if open_id:
                raise SystemExit(f"line {i}: ENTRY {m.group(1)} inside unclosed {open_id}")
            open_id, start = m.group(1), i
            continue
        m = END_RE.match(line)
        if m:
            if m.group(1) != open_id:
                raise SystemExit(f"line {i}: END ENTRY {m.group(1)} closes {open_id}")
            blocks[open_id] = (start, i)
            open_id = None
            continue
        if SECTION_RE.search(line):
            sections.append((i, SECTION_RE.search(line).group(1)))
    if open_id:
        raise SystemExit(f"unclosed ENTRY {open_id}")
    return blocks, sections


def section_owns(blocks, sections, lines):
    """-> {section line: [entry ids under it]}, skipping sections inside a block."""
    owns = {}
    inside = {ln for s, e in blocks.values() for ln in range(s, e + 1)}
    outer = [(ln, title) for ln, title in sections if ln not in inside]
    # A block carrying its own \section heads its own section and is not owned by
    # the preceding one. Without this, keeping `technologies` kept the `Projects`
    # heading alive after every project entry had been cut.
    self_headed = {bid for bid, (s, e) in blocks.items()
                   if any(SECTION_RE.search(lines[i - 1]) for i in range(s, e + 1))}
    for idx, (ln, _title) in enumerate(outer):
        nxt = outer[idx + 1][0] if idx + 1 < len(outer) else len(lines) + 1
        owns[ln] = [bid for bid, (s, _e) in blocks.items()
                    if ln < s < nxt and bid not in self_headed]
    return owns


def cut(lines, keep):
    blocks, sections = parse(lines)
    unknown = set(keep) - set(blocks)
    if unknown:
        raise SystemExit(f"no such entry id: {sorted(unknown)}. Known: {sorted(blocks)}")
    drop_lines = set()
    for bid, (s, e) in blocks.items():
        if bid not in keep:
            drop_lines |= set(range(s, e + 1))
    for ln, owned in section_owns(blocks, sections, lines).items():
        if owned and not any(b in keep for b in owned):
            drop_lines.add(ln)

    out = [l for i, l in enumerate(lines, 1) if i not in drop_lines]

    # collapse the \vspace runs that a cut leaves stranded
    cleaned, pending = [], []
    for line in out:
        if VSPACE_RE.match(line):
            pending.append(line)
            continue
        if pending:
            if line.strip() and not SECTION_RE.search(line) and "\\end{document}" not in line:
                cleaned.append(pending[0])
            pending = []
        cleaned.append(line)
    return cleaned


def balanced(lines):
    text = re.sub(r"(?<!\\)%.*$", "", "\n".join(lines), flags=re.M)
    nb = text.replace("\\{", "").replace("\\}", "")
    begins = sorted(re.findall(r"\\begin\{(\w+)\}", text))
    ends = sorted(re.findall(r"\\end\{(\w+)\}", text))
    return nb.count("{") == nb.count("}") and begins == ends


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--master", default=MASTER)
    ap.add_argument("--keep", help="comma separated entry ids to keep")
    ap.add_argument("--out", help="write the tailored .tex here")
    ap.add_argument("--list", action="store_true", help="list entry ids")
    ap.add_argument("--verify-each", action="store_true",
                    help="delete each block in turn and check the result is balanced")
    args = ap.parse_args()

    lines = open(args.master, encoding="utf-8").read().splitlines()
    blocks, sections = parse(lines)

    if args.list:
        owns = section_owns(blocks, sections, lines)
        for bid, (s, e) in sorted(blocks.items(), key=lambda kv: kv[1][0]):
            sec = next((t for ln, t in sections
                        if ln in owns and bid in owns[ln]), "(own section)")
            print(f"  {bid:<14} lines {s:>3}-{e:<3} {e - s + 1:>3} lines   under: {sec}")
        return 0

    if args.verify_each:
        print(f"deleting each of {len(blocks)} blocks in turn (static balance check)")
        bad = 0
        for bid in sorted(blocks):
            keep = set(blocks) - {bid}
            ok = balanced(cut(lines, keep))
            print(f"  drop {bid:<14} {'balanced' if ok else 'UNBALANCED'}")
            bad += 0 if ok else 1
        ok_all = balanced(cut(lines, set()))
        print(f"  drop everything    {'balanced' if ok_all else 'UNBALANCED'}")
        bad += 0 if ok_all else 1
        print("\nstatic verification " + ("PASSED" if not bad else f"FAILED ({bad})"))
        print("This is brace and environment balance only. It does not prove the\n"
              "document compiles; that needs a TeX engine.")
        return 1 if bad else 0

    if not args.keep:
        ap.error("pass --keep, --list, or --verify-each")
    keep = {k.strip() for k in args.keep.split(",") if k.strip()}
    out = cut(lines, keep)
    if not balanced(out):
        raise SystemExit("cut produced an unbalanced document, refusing to write")
    dropped = sorted(set(blocks) - keep)
    text = "\n".join(out) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"wrote {os.path.relpath(args.out, ROOT)}: kept {sorted(keep)}, "
              f"dropped {dropped}")
        print(f"  {len(lines)} lines -> {len(out)} lines")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
