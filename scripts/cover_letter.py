#!/usr/bin/env python3
"""
Scaffold and measure a cover letter that reads as a set with the resume.

The preamble is the master resume's own, taken from the file rather than copied, so
the two documents share a font, a size, and a geometry and cannot drift into looking
like they came from different people.

    python scripts/cover_letter.py --new "NVIDIA - Software Engineering Intern, Dynamo"
    python scripts/cover_letter.py --words "NVIDIA - ..."

This tool does not write the prose. It cannot: a letter that is worth sending names
a specific thing about a specific team, and the strongest finding in the research is
that a generic letter is worse than no letter. What it does is fix the parts that
are mechanical, which is where a generator would otherwise drift: the preamble, the
addressee block, the body delimiters that make the word count exact, and the
structure, written into the file as comments so the shape survives editing.

The body sits between %% BODY START and %% BODY END. Everything else is furniture,
and the word count reads only what is between them, so a longer address block cannot
quietly buy room for a longer letter.

Length is disputed in the sources and the manifest records the dispute rather than
implying a consensus. See cover-letter-length in WRITING-RULES.md.
"""
import argparse
import datetime
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

BODY_START = "%% BODY START"
BODY_END = "%% BODY END"


def preamble():
    """The master's preamble, read rather than copied, minus the resume-only bits."""
    master = os.path.join(ROOT, "templates", "master-resume.tex")
    text = open(master, encoding="utf-8").read()
    if "\\begin{document}" not in text:
        raise SystemExit(f"{master} has no \\begin{{document}}")
    return text.split("\\begin{document}")[0]


SCAFFOLD_BODY = r"""%% BODY START
%% 1. The role, and the specific thing about THIS team that connects to real work
%%    already done. Vague admiration is the tell of a template.

%% 2. The single most relevant entry, with its metric AND the conditions it was
%%    measured under. Do not restate the resume; the reader just read it.

%% 3. The second most relevant entry, chosen to cover posting requirements the
%%    first did not.

%% 4. The gap, if the posting asks for something not held. Name it once, name the
%%    adjacent evidence, do not claim it and do not apologise. Omit this paragraph
%%    only if there is no gap, never because it is uncomfortable.

%% 5. Close: one low ask, plus the proof link.
%% BODY END
"""


def scaffold(job, addressee=None, company=None, role=None, today=None):
    """Write a cover letter skeleton for this job folder."""
    today = today or datetime.date.today().strftime("%B %d, %Y")
    salutation = f"Dear {addressee}," if addressee else "Dear Hiring Team,"
    doc = (
        preamble()
        + "\\begin{document}\n\n"
        # \AND is defined after \begin{document} in the master, not in its
        # preamble, so a letter built from the preamble alone has an undefined
        # control sequence in its contact line. Defined here the same way rather
        # than by dropping the separator, so the two documents' headers match.
        + "    \\newcommand{\\AND}{\\unskip\n"
        + "        \\cleaders\\copy\\ANDbox\\hskip\\wd\\ANDbox\n"
        + "        \\ignorespaces\n    }\n"
        + "    \\newsavebox\\ANDbox\n"
        + "    \\sbox\\ANDbox{$|$}\n\n"
        + "    \\begin{header}\n"
        + "        \\fontsize{25 pt}{25 pt}\\selectfont Your Full Name\n\n"
        + "        \\vspace{5 pt}\n\n"
        + "        \\normalsize\n"
        + "        \\mbox{\\hrefWithoutArrow{mailto:you@example.edu}{you@example.edu}}%\n"
        + "        \\kern 5.0 pt%\n        \\AND%\n        \\kern 5.0 pt%\n"
        + "        \\mbox{\\hrefWithoutArrow{tel:+1 555 0100}{+1 555 0100}}%\n"
        + "        \\kern 5.0 pt%\n        \\AND%\n        \\kern 5.0 pt%\n"
        + "        \\mbox{\\hrefWithoutArrow{https://linkedin.com/in/example/}{LinkedIn}}%\n"
        + "    \\end{header}\n\n"
        + "    \\vspace{0.2 cm}\n\n"
        + f"    \\begin{{onecolentry}}\n        {today}\n    \\end{{onecolentry}}\n\n"
        + "    \\vspace{0.2 cm}\n\n"
        + f"    \\begin{{onecolentry}}\n        {salutation}\n    \\end{{onecolentry}}\n\n"
        + "    \\vspace{0.2 cm}\n\n"
        + SCAFFOLD_BODY
        + "\n    \\vspace{0.2 cm}\n\n"
        + "    \\begin{onecolentry}\n        Your Full Name\n"
        + "    \\end{onecolentry}\n\n"
        + "\\end{document}\n"
    )
    os.makedirs(os.path.dirname(job.cover_tex), exist_ok=True)
    with open(job.cover_tex, "w", encoding="utf-8") as f:
        f.write(doc)
    return job.cover_tex


def body_text(tex_path):
    """The prose between the body markers, with TeX stripped. -> str

    Delimited rather than inferred, so a longer address block cannot quietly buy
    room for a longer letter and a shorter one cannot cost it.
    """
    text = open(tex_path, encoding="utf-8").read()
    if BODY_START not in text or BODY_END not in text:
        raise SystemExit(
            f"{tex_path} has no {BODY_START} / {BODY_END} pair, so its length cannot "
            f"be measured. The markers are what make the count exact."
        )
    body = text.split(BODY_START, 1)[1].split(BODY_END, 1)[0]
    body = re.sub(r"(?<!\\)%.*$", "", body, flags=re.M)     # comments
    body = re.sub(r"\\href\{[^}]*\}", " ", body)            # the URL, not the label
    body = re.sub(r"\\[A-Za-z@]+\*?", " ", body)            # control sequences
    body = re.sub(r"[{}]", " ", body)
    return re.sub(r"\s+", " ", body).strip()


def word_count(tex_path):
    return len(body_text(tex_path).split())


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--new", metavar="JOB", help="scaffold a letter in this job folder")
    ap.add_argument("--words", metavar="JOB", help="word count of the letter's body")
    ap.add_argument("--addressee", help="a real name beats a generic salutation")
    args = ap.parse_args()

    import application
    if args.new:
        job = application.Job(args.new)
        path = scaffold(job, addressee=args.addressee)
        print(f"wrote {job.rel(path)}")
        print("The prose is yours. A generic letter is worse than no letter.")
        return 0
    if args.words:
        job = application.Job(args.words)
        n = word_count(job.cover_tex)
        print(f"{n} words in the body of {job.rel(job.cover_tex)}")
        return 0
    ap.error("pass --new or --words")


if __name__ == "__main__":
    raise SystemExit(main())


# The five paragraph briefs, in one place, so the queue page can show the same
# guidance the scaffold carries instead of a second copy that drifts from it.
PARAGRAPH_BRIEFS = [
    "The role, and the specific thing about THIS team that connects to real work "
    "already done. Vague admiration is the tell of a template.",
    "The single most relevant entry, with its metric AND the conditions it was "
    "measured under. Do not restate the resume; the reader just read it.",
    "The second most relevant entry, chosen to cover posting requirements the "
    "first did not.",
    "The gap, if the posting asks for something not held. Name it once, name the "
    "adjacent evidence, do not claim it and do not apologise. Leave this one empty "
    "only if there is no gap, never because it is uncomfortable.",
    "Close: one low ask, plus the proof link.",
]


def write_body(job, paragraphs):
    """Put written paragraphs into the letter's body. -> the path.

    The furniture is untouched. Only the span between the body markers moves, which
    is the same span cover-letter-length measures, so what is counted is what was
    written rather than the header and the date.
    """
    import re
    path = job.cover_tex
    if not os.path.exists(path):
        scaffold(job)
    text = open(path, encoding="utf-8").read()
    body = BODY_START + "\n" + "\n\n    \\vspace{0.2 cm}\n\n".join(
        "    \\begin{onecolentry}\n        " + p.strip().replace("\n", "\n        ")
        + "\n    \\end{onecolentry}"
        for p in paragraphs if p and p.strip()) + "\n" + BODY_END
    text = re.sub(re.escape(BODY_START) + r".*?" + re.escape(BODY_END),
                  lambda _m: body, text, flags=re.S)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path
