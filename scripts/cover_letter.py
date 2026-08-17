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
import profile_paths

# Under this many words the body is a skeleton rather than a letter, so a drafting
# pass may replace it. Above it, somebody has written something and nothing
# overwrites that.
SCAFFOLD_FLOOR = 60

BODY_START = "%% BODY START"
BODY_END = "%% BODY END"


def preamble():
    """The master's preamble, read rather than copied, minus the resume-only bits."""
    master = profile_paths.profile_path("templates", "master-resume.tex")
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


def _who():
    """The person this profile is for. Hardcoding a name here put one person's
    identity into every other person's cover letter."""
    import profile_paths
    return (profile_paths.load_facts().get("person") or {})


def _contact_line():
    """The header's contact row, built from whatever this person actually has.

    An empty field is omitted rather than rendered blank, so a profile with no
    LinkedIn does not ship a letter with a dangling separator.
    """
    who = _who()
    bits = []
    if who.get("email"):
        bits.append("\\mbox{\\hrefWithoutArrow{mailto:%s}{%s}}%%"
                    % (who["email"], who["email"]))
    if who.get("phone"):
        bits.append("\\mbox{\\hrefWithoutArrow{tel:%s}{%s}}%%"
                    % (who["phone"], who["phone"]))
    if who.get("linkedin"):
        bits.append("\\mbox{\\hrefWithoutArrow{%s}{LinkedIn}}%%" % who["linkedin"])
    elif who.get("github"):
        bits.append("\\mbox{\\hrefWithoutArrow{%s}{GitHub}}%%" % who["github"])
    sep = "        \\kern 5.0 pt%\n        \\AND%\n        \\kern 5.0 pt%\n"
    return "".join("        " + b + "\n" + (sep if i < len(bits) - 1 else "")
                   for i, b in enumerate(bits))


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
        + f"        \\fontsize{{25 pt}}{{25 pt}}\\selectfont {_who()['full_name']}\n\n"
        + "        \\vspace{5 pt}\n\n"
        + "        \\normalsize\n"
        + _contact_line()
        + "    \\end{header}\n\n"
        + "    \\vspace{0.2 cm}\n\n"
        + f"    \\begin{{onecolentry}}\n        {today}\n    \\end{{onecolentry}}\n\n"
        + "    \\vspace{0.2 cm}\n\n"
        + f"    \\begin{{onecolentry}}\n        {salutation}\n    \\end{{onecolentry}}\n\n"
        + "    \\vspace{0.2 cm}\n\n"
        + SCAFFOLD_BODY
        + "\n    \\vspace{0.2 cm}\n\n"
        + f"    \\begin{{onecolentry}}\n        {_who()['full_name']}\n"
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


# --------------------------------------------------------------------------
# drafting
# --------------------------------------------------------------------------

def _entry_bullets(entry_id):
    """The highlight lines of one master entry, as sentences. -> [str]"""
    import re
    master = profile_paths.profile_path("templates", "master-resume.tex")
    text = open(master, encoding="utf-8").read()
    m = re.search(r"%%\s*ENTRY:\s*%s\b(.*?)%%\s*END ENTRY" % re.escape(entry_id),
                  text, re.S)
    if not m:
        return []
    out = []
    for line in m.group(1).splitlines():
        line = line.strip()
        if not line.startswith("\\item"):
            continue
        out.append(re.sub(r"\s+", " ", line[len("\\item"):]).strip())
    return out


def _entry_title(entry_id):
    """The bold heading of an entry, for naming it in prose."""
    import re
    master = profile_paths.profile_path("templates", "master-resume.tex")
    text = open(master, encoding="utf-8").read()
    m = re.search(r"%%\s*ENTRY:\s*%s\b(.*?)%%\s*END ENTRY" % re.escape(entry_id),
                  text, re.S)
    if not m:
        return entry_id
    t = re.search(r"\\textbf\{([^}]+)\}", m.group(1))
    return re.sub(r"\s+", " ", t.group(1)).strip(" :") if t else entry_id


# Entries that are employment rather than a project, said differently in prose.
EMPLOYERS = {"rite": "Rite Software", "satven": "Satven"}

# Words that identify nothing: every posting has them, so they cannot say which
# entry a posting is closest to.
STOP = set("""a an and the of for to in on with by at as is are be will you your our
we they this that from or not have has had can may must should would could it its
work working works team teams role position intern internship summer program
experience skills ability able strong excellent new using use used across each
other more most than then them their there these those which who what when where
about into over under between during within without also both such same own
""".split())


def _jd_words(job):
    import re
    if not os.path.exists(job.jd):
        return set()
    text = open(job.jd, encoding="utf-8").read().lower()
    return {w for w in re.split(r"[^a-z0-9+#.]+", text)
            if len(w) > 3 and w not in STOP}


def _first_responsibility(job):
    """The posting's own first responsibility line, so paragraph one answers
    something the reader wrote rather than something generic."""
    import re
    if not os.path.exists(job.jd):
        return None
    lines = [re.sub(r"^[\u2022\-*\s]+", "", l).strip()
             for l in open(job.jd, encoding="utf-8").read().splitlines()]
    for line in lines:
        # A URL is not a responsibility. One got quoted as the opening line, and its
        # triple hyphen came out of pdflatex as an em dash, which the PDF checker
        # bans: a bad sentence and a gate refusal from one mistake.
        if "://" in line or "www." in line or line.count("/") > 2:
            continue
        if 45 <= len(line) <= 190 and line[:1].isupper() and not line.endswith(":"):
            low = line.lower()
            if any(v in low for v in (" data", "build", "develop", "analy", "design",
                                      "support", "assist", "work with", "test")):
                return line.rstrip(".")
    return None


# How a skill is spelled when it is named back to the employer.
SKILL_CASE = {"excel": "Excel", "sql": "SQL", "tableau": "Tableau", "spark": "Spark",
              "snowflake": "Snowflake", "java": "Java", "angular": "Angular",
              "kubernetes": "Kubernetes", ".net": ".NET", "matlab": "MATLAB",
              "sas": "SAS"}


# TeX specials, escaped ONLY on text that comes from outside the master. The
# master's own bullets already carry their escapes (70\%, Q4\_0), so escaping
# everything would double them; what needs it is the company, the role, and the
# line quoted out of the posting, all of which are somebody else's prose. A raw
# ampersand in a quoted responsibility line is a fatal pdflatex error and no PDF.
TEX_SPECIALS = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$",
                "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
                "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


# An employer's prose also carries an employer's typography, and the PDF checker
# bans an em dash in rendered output whoever wrote it. Folded to ASCII on the way
# in, for the same reason the question sheet folds: this is the user's document, and
# widening the checker to accept whatever a posting contains would be the wrong
# trade.
OUTSIDE_FOLD = {"\u2014": ", ", "\u2013": "-", "\u2018": "'", "\u2019": "'",
                "\u201c": '"', "\u201d": '"', "\u2026": "...", "\u00a0": " ",
                "\u202f": " ", "\u2022": "-", "\u00b7": "-"}


def tex_escape(text):
    """Fold an outsider's typography to ASCII, then escape TeX's specials."""
    if not text:
        return text
    for bad, good in OUTSIDE_FOLD.items():
        text = text.replace(bad, good)
    text = "".join(c if c.isascii() else " " for c in text)
    text = "".join(TEX_SPECIALS.get(c, c) for c in text)
    # AFTER escaping, or the braces inserted here get escaped themselves. TeX
    # ligates -- into an en dash and --- into an em dash, both banned in rendered
    # output; {} between them keeps literal hyphens without changing the text.
    return re.sub(r"-{2,}", lambda m: "-{}" * (len(m.group(0)) - 1) + "-", text)


def _skills_bank():
    import yaml
    with open(profile_paths.profile_path("content", "portfolio.yaml"),
              encoding="utf-8") as f:
        return (yaml.safe_load(f) or {}).get("skills_bank", [])


def draft_paragraphs(job):
    """A first draft of the five paragraphs, from what this repo already records.

    Assembled rather than invented: every sentence with a fact in it is one of the
    master's own bullets for an entry THIS cut kept, so the letter cannot claim
    something the resume does not, and its vocabulary is the master's, which is what
    reframe-vocabulary requires. Which entry leads is decided by how much of the
    posting's own vocabulary that entry's bullets actually share, so a data posting
    does not open on an API gateway just because the tag said fullstack.

    It is a draft. It goes in the boxes to be edited, which is the point: editing a
    grounded draft is a different job from writing one from nothing.
    """
    import re
    rec = job.read_record()
    role = tex_escape(rec.get("role", "the role"))
    company = tex_escape(rec.get("company", ""))
    kept = [k for k in ((rec.get("resume") or {}).get("kept") or [])
            if k != "technologies"]
    jd = _jd_words(job)

    def overlap(entry_id):
        text = " ".join(_entry_bullets(entry_id)).lower()
        words = {w for w in re.split(r"[^a-z0-9+#.]+", text)
                 if len(w) > 3 and w not in STOP}
        return len(words & jd)

    order = sorted(kept, key=lambda e: (-overlap(e), kept.index(e)))
    lead = order[0] if order else "rite"
    second = order[1] if len(order) > 1 else None

    # The Technologies line is cut to fit, so a bullet naming Redis can end up in a
    # letter posted with a resume that dropped Redis. letter-resume-consistency is
    # right to refuse that: two artifacts in one envelope must not disagree. The
    # bullet is dropped here rather than the check being widened.
    line = ((rec.get("resume") or {}).get("skills_line") or "").lower()
    bank = [k["name"] for k in _skills_bank()] if line else []
    missing = [b.lower() for b in bank if b.lower() not in line]

    def usable(bullet):
        low = bullet.lower()
        return not any(re.search(rf"\b{re.escape(m)}\b", low) for m in missing)

    def paragraph_for(entry_id, first):
        bullets = [b for b in _entry_bullets(entry_id) if usable(b)]
        if not bullets:
            return ""
        # Two bullets where they are short, one where the first is already a
        # paragraph. A letter that reprints the whole entry is the resume again.
        take = bullets[:2] if len(bullets[0].split()) < 55 else bullets[:1]
        where = EMPLOYERS.get(entry_id)
        if where:
            body = " ".join(take)
            body = body[0].lower() + body[1:]
            return f"At {where} I {'' if first else 'also '}{body}"
        title = _entry_title(entry_id).split("(")[0].split(":")[0].strip()
        lead_in = ("The project I would point at is" if first
                   else "Alongside that,")
        return f"{lead_in} {title}. " + " ".join(take)

    asked_line = tex_escape(_first_responsibility(job))
    p1 = (f"I am applying for the {role} position. "
          + (f"The line in the posting I want to answer directly is \"{asked_line}\", "
             f"because it describes what I have already been doing."
             if asked_line else
             "The part of the posting I want to answer is the work itself, because "
             "it describes what I have already been doing."))
    p2 = paragraph_for(lead, True)
    p3 = paragraph_for(second, False) if second else ""

    skills = ((rec.get("resume") or {}).get("skills_line") or "").lower()
    jd_raw = (open(job.jd, encoding="utf-8").read().lower()
              if os.path.exists(job.jd) else "")
    asked = [SKILL_CASE[w] for w in SKILL_CASE
             if re.search(rf"\b{re.escape(w)}\b", jd_raw) and w not in skills]
    if asked:
        named = (asked[0] if len(asked) == 1
                 else ", ".join(asked[:-1]) + " and " + asked[-1])
        p4 = (f"One thing I should be straightforward about. The posting asks for "
              f"{named}, and I have not shipped that. The adjacent evidence is the "
              f"habit of checking a result before trusting it, which is the same "
              f"habit whatever the tool is.")
    else:
        p4 = ""
    # The repo line names whatever THIS person publishes, or is dropped. It used to
    # hardcode one person's repository, which meant a second profile's letters cited
    # a project that is not theirs.
    repo = (_who().get("github") or "").rstrip("/")
    lead = f"The code is at {repo.replace('https://', '')}. " if repo else ""
    p5 = (f"{lead}I would welcome a short conversation about what the first weeks "
          f"of the internship actually look like.")

    paras = [p for p in (p1, p2, p3, p4, p5) if p]
    lo, hi = _range()

    # LAND IN THE RANGE. cover-letter-length is enforced on the rendered file, so a
    # draft that comes out at 215 words is a gate refusal rather than a draft, and
    # across a batch that is most of them. Bullets are added from the entries this
    # cut kept, in the order they appear, until the body clears the floor; nothing
    # is invented to reach it, and if the kept entries genuinely cannot fill a
    # letter it comes back short and says so rather than padding.
    spare = []
    for entry_id in order[2:] + ([second] if second else []) + [lead]:
        for b in [x for x in _entry_bullets(entry_id) if usable(x)][1:]:
            if b not in " ".join(paras) and b not in spare:
                spare.append(b)
    i = 2 if len(paras) > 2 else len(paras) - 1
    while _words(paras) < lo and spare:
        paras[i] = (paras[i] + " " + spare.pop(0)).strip()
    while _words(paras) > hi and len(paras) > 3:
        # Trim from the second evidence paragraph before the gap or the close: the
        # gap is the honest half and the close carries the ask.
        cut = paras[2].rsplit(". ", 1)[0]
        if cut == paras[2] or len(cut.split()) < 30:
            break
        paras[2] = cut + "."
    return paras


def _range():
    import tomllib
    with open(profile_paths.config_path(), "rb") as f:
        cl = tomllib.load(f).get("cover_letter", {})
    return cl.get("min_words", 250) + 10, cl.get("max_words", 350) - 10


def _words(paras):
    return sum(len(p.split()) for p in paras)
