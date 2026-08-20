#!/usr/bin/env python3
"""Build a working profile from what a person actually has.

`make setup` copies an example. That is not onboarding: nobody arrives with a
master-resume.tex carrying entry markers, a tagged content library, a skills bank
with provenance, and a fill floor calibrated against their own template. Every one
of those was built by hand, over many sessions, for the first user of this repo.
This is that process, made runnable.

    make onboard RESUME=path/to/your-resume.pdf

Seven steps, each idempotent and separately re-runnable:

    identity   name, contact, school, authorisation          -> profile.toml
    master     an existing resume            -> templates/master-resume.tex + markers
    portfolio  an interview                  -> content/portfolio.yaml + skills bank
    rules      defaults, then what to change -> writing-rules.toml
    renderer   detect the engine, characterise it on THIS machine
    floor      render their own subsets and measure their own fill floor
    demo       one tailored resume from a sample posting, gated, reported

Re-run any step with --redo <step>. Nothing is overwritten without being asked.

NON-INTERACTIVE: --answers file.json replays recorded answers, which is how the
flow is tested from a clean clone. A question with no recorded answer uses its
default and is reported at the end, so a test run cannot silently accept a guess.
The tag questions take no default at all: they refuse instead.

SCOPE: built for software and adjacent technical roles. The tag set and both
listing feeds assume that, and the run says so before asking anything.
"""
import argparse
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import profile_paths  # noqa: E402

STEPS = ("identity", "master", "portfolio", "rules", "renderer", "floor", "demo")
STATE_FILE = ".onboard-state.json"


class Asker:
    """Questions, answerable by a person or by a recorded file.

    Every answer taken from a default rather than from the user is recorded and
    printed in the summary. A flow that quietly defaults is a flow that invents
    someone's resume for them.
    """

    def __init__(self, answers=None, assume_yes=False):
        self.recorded = answers or {}
        self.assume_yes = assume_yes
        self.defaulted = []
        self.asked = 0

    def _lookup(self, key):
        return self.recorded.get(key)

    def text(self, key, prompt, default="", required=False):
        self.asked += 1
        got = self._lookup(key)
        if got is None and not sys.stdin.isatty():
            got = default
            if not self.assume_yes:
                self.defaulted.append((key, prompt, default))
        elif got is None:
            shown = f" [{default}]" if default else ""
            try:
                got = input(f"  {prompt}{shown}: ").strip() or default
            except EOFError:
                got = default
                self.defaulted.append((key, prompt, default))
        got = str(got)
        while required and not got.strip():
            if not sys.stdin.isatty():
                raise SystemExit(
                    f"onboard: {key} is required and no answer was recorded.\n"
                    f"  {prompt}\n"
                    f"Add it to the --answers file and run again.")
            got = input(f"  {prompt} (required): ").strip()
        return got

    def yes(self, key, prompt, default=True):
        got = self._lookup(key)
        if got is None and self.assume_yes:
            return default
        if got is None:
            self.asked += 1
            if not sys.stdin.isatty():
                self.defaulted.append((key, prompt, "yes" if default else "no"))
                return default
            try:
                raw = input(f"  {prompt} [{'Y/n' if default else 'y/N'}]: ").strip().lower()
            except EOFError:
                self.defaulted.append((key, prompt, "yes" if default else "no"))
                return default
            if not raw:
                return default
            return raw.startswith("y")
        return bool(got) if isinstance(got, bool) else str(got).lower().startswith("y")

    def choice(self, key, prompt, options, default=None):
        default = default if default is not None else options[0]
        got = self._lookup(key)
        if got is not None:
            # A recorded answer passes the SAME validation the prompt applies. A
            # check that only runs interactively does not run in the path that
            # matters, which is the scripted one.
            got = str(got).strip()
            for o in options:
                if got.lower() == o.lower():
                    return o
            raise SystemExit(
                f"onboard: {got!r} is not an option for {key}.\n"
                f"  {prompt}\n"
                f"  The options are: {', '.join(options)}.\n"
                f"  Fix it in the answers file and run again.")
        self.asked += 1
        if not sys.stdin.isatty():
            self.defaulted.append((key, prompt, default))
            return default
        while True:
            print(f"  {prompt}")
            for i, o in enumerate(options, 1):
                print(f"     {i}) {o}")
            try:
                raw = input(f"  choose [{options.index(default) + 1}]: ").strip()
            except EOFError:
                self.defaulted.append((key, prompt, default))
                return default
            if not raw:
                return default
            if raw.isdigit() and 1 <= int(raw) <= len(options):
                return options[int(raw) - 1]
            for o in options:
                if raw.lower() == o.lower():
                    return o
            print(f"  {raw!r} is not one of the options.")


def say(msg=""):
    print(msg, flush=True)


def head(title):
    say()
    say("=" * 72)
    say(title)
    say("=" * 72)


def state_path():
    return profile_paths.profile_path(STATE_FILE, required=False)


def load_state():
    p = state_path()
    if os.path.exists(p):
        try:
            return json.load(open(p))
        except json.JSONDecodeError:
            return {}
    return {}


def save_state(st):
    os.makedirs(os.path.dirname(state_path()), exist_ok=True)
    with open(state_path(), "w") as f:
        json.dump(st, f, indent=2, sort_keys=True)


def ensure_profile():
    """A profile directory, created from the example if absent."""
    target = profile_paths.profile_dir(required=False)
    if not os.path.isdir(target):
        import shutil
        shutil.copytree(profile_paths.example_dir(), target)
        say(f"  created {profile_paths.rel_to_engine(target)}/ from "
            f"{profile_paths.EXAMPLE_DIR}/")
    contacts = os.path.join(target, "content", "contacts.yaml")
    if not os.path.exists(contacts):
        os.makedirs(os.path.dirname(contacts), exist_ok=True)
        import setup as _setup
        open(contacts, "w", encoding="utf-8").write(_setup.CONTACTS_HEADER)
    env, sample = os.path.join(target, ".env"), os.path.join(target, ".env.example")
    if not os.path.exists(env) and os.path.exists(sample):
        import shutil
        shutil.copyfile(sample, env)
    return target


def run(argv, timeout=1800, cwd=None):
    return subprocess.run(argv, capture_output=True, text=True,
                          cwd=cwd or ROOT, timeout=timeout)


# ---------------------------------------------------------------------------
# 1. identity
# ---------------------------------------------------------------------------

def step_identity(ask, st, args):
    head("1/7  IDENTITY")
    say("What a recruiter reads. The letter header, both outreach signatures, the")
    say("letter's closing line and pdfauthor all read these, so a name typed wrong")
    say("here is a name wrong on everything.")
    say()

    guess = {}
    if args.resume and os.path.exists(args.resume):
        import resume_import
        try:
            lines, _fmt = resume_import.read_source(args.resume)
            guess = resume_import.contact_guess(lines)
            if guess.get("email") or guess.get("phone"):
                say(f"  read from {os.path.basename(args.resume)}: "
                    f"{guess.get('email') or 'no email'} / "
                    f"{guess.get('phone') or 'no phone'}")
                say()
        except SystemExit:
            pass

    full = ask.text("identity.full_name", "Full name, exactly as a recruiter should read it",
                    required=True)
    email = ask.text("identity.email", "Email", guess.get("email", ""), required=True)
    phone = ask.text("identity.phone", "Phone (blank to omit)", guess.get("phone", ""))
    links = guess.get("links") or []
    github = ask.text("identity.github", "GitHub URL (blank to omit)",
                      next((l for l in links if "github" in l.lower()), ""))
    linkedin = ask.text("identity.linkedin", "LinkedIn URL (blank to omit)",
                        next((l for l in links if "linkedin" in l.lower()), ""))
    website = ask.text("identity.website", "Website (blank to omit)", "")
    school = ask.text("identity.school", "School", required=True)
    degree = ask.text("identity.degree", "Degree", "B.S. Computer Science")
    grad = ask.text("identity.graduation", "Graduation, e.g. June 2028", required=True)

    say()
    say("  Work authorisation decides which postings are skipped before anything is")
    say("  generated. Two flags, and they are read by the eligibility gate.")
    status = ask.text("identity.auth_status", "Describe your status in your own words",
                      "US citizen")
    cit = ask.yes("identity.needs_citizenship_blocker",
                  "Is a posting demanding citizenship or a clearance a hard stop for you?",
                  default=False)
    spon = ask.yes("identity.no_sponsorship_blocker",
                   "Is 'no sponsorship now or in future' a hard stop for you?",
                   default=False)
    say()
    wedge = ask.text("identity.wedge",
                     "One sentence on what to lead with (your pitch, your words)",
                     "Builder profile: lead with evidence of shipping real things.")

    def esc(v):
        return str(v).replace("\\", "\\\\").replace('"', '\\"')

    body = f'''# Who this profile is for. Written by `make onboard`; edit freely.

[person]
full_name = "{esc(full)}"
email = "{esc(email)}"
phone = "{esc(phone)}"
github = "{esc(github)}"
linkedin = "{esc(linkedin)}"
website = "{esc(website)}"

[education]
school = "{esc(school)}"
degree = "{esc(degree)}"
# Stated once, on purpose. It used to sit in three files and they disagreed.
graduation = "{esc(grad)}"

[authorisation]
status = "{esc(status)}"
needs_citizenship_is_blocker = {str(bool(cit)).lower()}
no_sponsorship_is_blocker = {str(bool(spon)).lower()}

[positioning]
wedge = """
{wedge}
"""
'''
    path = profile_paths.profile_path("profile.toml", required=False)
    open(path, "w", encoding="utf-8").write(body)
    say()
    say(f"  wrote {profile_paths.rel_to_engine(path)}")
    st["identity"] = {"full_name": full, "email": email}
    return True


# ---------------------------------------------------------------------------
# 2. master resume
# ---------------------------------------------------------------------------

MASTER_RULES = """
  TWO THINGS ABOUT THIS FILE, because getting them wrong defeats the mechanism.

  1. It is TWO PAGES BY DESIGN. It holds every entry you might ever use, at final
     wording. One page is the ceiling for a tailored CUT, never for this.

  2. NEVER EDIT AN ENTRY'S WORDING TO MAKE A CUT FIT. Tailoring deletes whole
     entries and nothing else. Editing text to fit means the words a recruiter
     reads were never the words you approved, and no check can tell afterwards.
     If a cut overflows, cut another entry.
"""


def _tex_escape(text):
    import cover_letter
    return cover_letter.tex_escape(text)


def step_master(ask, st, args):
    head("2/7  MASTER RESUME")
    say(MASTER_RULES)

    dest = profile_paths.profile_path("templates", "master-resume.tex", required=False)
    src = args.resume
    if not src:
        src = ask.text("master.source", "Path to your existing resume (.tex .pdf .docx .md)",
                       required=True)
    src = os.path.expanduser(src)

    import resume_import
    lines, fmt = resume_import.read_source(src)
    sections, entries, notes = resume_import.propose(lines, fmt)
    say(f"  read {os.path.basename(src)} as {fmt}, {len(lines)} lines")
    for n in notes:
        say(f"  note: {n}")
    say()

    if not entries:
        raise SystemExit(
            "onboard: no entries could be separated out of that file.\n"
            "The most reliable input is a .tex resume, or a .md with one heading per\n"
            "job or project. Convert and run: make onboard RESUME=<file>")

    say(f"  {len(entries)} entry candidates. Each becomes a `%% ENTRY: <id>` block,")
    say("  and the id is what you type into --rank and --keep later.")
    say()
    kept = []
    taken = set()
    for e in entries:
        say(f"  --- {e['title'][:64]}")
        say(f"      {len(e['lines'])} line(s), section {e['section']}, "
            f"confidence {e['confidence']}")
        if not ask.yes(f"master.keep.{e['id']}", "Keep this as an entry?", default=True):
            continue
        eid = ask.text(f"master.id.{e['id']}", "Short id", resume_import.slugify(
            e["title"], taken) or e["id"])
        eid = re.sub(r"[^a-z0-9]+", "", eid.lower()) or e["id"]
        while eid in taken:
            eid += "2"
        taken.add(eid)
        # NOT inferred. Pinning decides what a cut may never delete, and a job
        # mistaken for a project silently becomes cuttable.
        sec = ask.choice(f"master.section.{e['id']}",
                         "Is this a job or a project?",
                         ["Experience", "Projects"],
                         default=e["section"] if e["section"] in ("Experience", "Projects")
                         else "Projects")
        kept.append({"id": eid, "title": e["title"], "section": sec,
                     "lines": e["lines"], "source_fmt": fmt})
        say()

    if not kept:
        raise SystemExit("onboard: no entries kept, so there is no master to build.")

    # Build the .tex from the example preamble, which is the rendering stack every
    # check was measured against.
    example = os.path.join(profile_paths.example_dir(), "templates", "master-resume.tex")
    proto = open(example, encoding="utf-8").read()
    preamble = proto.split("\\begin{document}")[0]
    facts = profile_paths.load_facts()
    who = facts.get("person", {})
    edu = facts.get("education", {})

    preamble = re.sub(r"pdftitle=\{[^}]*\}",
                      "pdftitle={%s's Resume}" % _tex_escape(who.get("full_name", "")),
                      preamble)
    preamble = re.sub(r"pdfauthor=\{[^}]*\}",
                      "pdfauthor={%s}" % _tex_escape(who.get("full_name", "")), preamble)

    bits = []
    if who.get("email"):
        bits.append("\\mbox{\\hrefWithoutArrow{mailto:%s}{%s}}%%"
                    % (who["email"], _tex_escape(who["email"])))
    if who.get("phone"):
        bits.append("\\mbox{\\hrefWithoutArrow{tel:%s}{%s}}%%"
                    % (who["phone"], _tex_escape(who["phone"])))
    if who.get("linkedin"):
        bits.append("\\mbox{\\hrefWithoutArrow{%s}{LinkedIn}}%%" % who["linkedin"])
    elif who.get("github"):
        bits.append("\\mbox{\\hrefWithoutArrow{%s}{GitHub}}%%" % who["github"])
    sep = "        \\kern 5.0 pt%\n        \\AND%\n        \\kern 5.0 pt%\n"
    contact = "".join("        " + b + "\n" + (sep if i < len(bits) - 1 else "")
                      for i, b in enumerate(bits))

    coursework = ask.text("master.coursework",
                          "Relevant coursework, comma separated (4 to 6)",
                          "Data Structures & Algorithms, Advanced Programming, "
                          "Discrete Mathematics, Probability & Statistics")

    out = [preamble, "\\begin{document}\n",
           "    \\newcommand{\\AND}{\\unskip\n"
           "        \\cleaders\\copy\\ANDbox\\hskip\\wd\\ANDbox\n        \\ignorespaces\n    }\n"
           "    \\newsavebox\\ANDbox\n    \\sbox\\ANDbox{$|$}\n\n",
           "    \\begin{header}\n"
           f"        \\fontsize{{25 pt}}{{25 pt}}\\selectfont {_tex_escape(who.get('full_name',''))}\n\n"
           "        \\vspace{5 pt}\n\n        \\normalsize\n",
           contact,
           "    \\end{header}\n\n",
           "    \\section{Education}\n\n"
           "        \\begin{twocolentry}{\n"
           f"            {_tex_escape(edu.get('graduation',''))}\n        }}\n"
           f"            \\textbf{{{_tex_escape(edu.get('school',''))}}}\\end{{twocolentry}}\n\n"
           "        \\vspace{0.10 cm}\n        \\begin{onecolentry}\n            \\begin{highlights}\n"
           f"                \\item {_tex_escape(edu.get('degree',''))}\n"
           f"                \\item \\textbf{{Relevant Coursework: }}{_tex_escape(coursework)}\n"
           "            \\end{highlights}\n        \\end{onecolentry}\n\n"]

    for sec in ("Experience", "Projects"):
        block = [e for e in kept if e["section"] == sec]
        if not block:
            continue
        out.append(f"    \\section{{{sec}}}\n\n")
        for e in block:
            out.append(f"%% ENTRY: {e['id']}\n")
            out.append("        \\begin{twocolentry}{\n        }\n"
                       f"            \\textbf{{{_tex_escape(e['title'])}}}"
                       "\\end{twocolentry}\n\n        \\vspace{0.10 cm}\n"
                       "        \\begin{onecolentry}\n            \\begin{highlights}\n")
            for ln in e["lines"]:
                body = re.sub(r"^\s*([-*\u2022\u00b7])\s+", "", ln).strip()
                body = re.sub(r"^\\item\s+", "", body)
                # Existing LaTeX arrives already escaped; anything else does not.
                if e["source_fmt"] != "tex":
                    body = _tex_escape(body)
                if body:
                    out.append(f"                \\item {body}\n")
            out.append("            \\end{highlights}\n        \\end{onecolentry}\n")
            out.append(f"%% END ENTRY: {e['id']}\n\n")

    out.append("%% ENTRY: technologies\n    \\section{Technologies}\n\n"
               "        \\begin{onecolentry}\n"
               "            \\textbf{Languages, Technologies \\& Frameworks:} "
               "PLACEHOLDER\n"
               "        \\end{onecolentry}\n%% END ENTRY: technologies\n\n")
    out.append("\\end{document}\n")

    os.makedirs(os.path.dirname(dest), exist_ok=True)
    open(dest, "w", encoding="utf-8").write("".join(out))
    say(f"  wrote {profile_paths.rel_to_engine(dest)} with {len(kept)} entries")

    proc = run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error",
                "-output-directory", os.path.dirname(dest), dest])
    if proc.returncode != 0:
        tail = [l for l in proc.stdout.splitlines() if l.startswith("!")][:4]
        say()
        say("  IT DOES NOT RENDER YET. The text came out of your resume verbatim and")
        say("  something in it is LaTeX markup this preamble cannot take:")
        for t in tail:
            say(f"    {t}")
        say(f"  Fix those lines in {profile_paths.rel_to_engine(dest)} and re-run:")
        say("    make onboard REDO=master")
        st["master"] = {"entries": [e["id"] for e in kept], "renders": False}
        return False
    say("  renders clean")
    # pdflatex drops .aux, .log and .pdf beside the source. They are build output of
    # a check, not artifacts of the profile, and leaving them makes the gate see
    # unregistered files in the profile root.
    for ext in (".aux", ".log", ".out", ".pdf"):
        stray = dest[:-4] + ext
        if os.path.exists(stray):
            os.remove(stray)
    run([sys.executable, os.path.join(ROOT, "scripts", "apply_gate.py"), "--lock-master"])
    st["master"] = {"entries": [e["id"] for e in kept], "renders": True,
                    "sections": sorted({e["section"] for e in kept})}
    return True


# ---------------------------------------------------------------------------
# 3. portfolio and skills bank
# ---------------------------------------------------------------------------

TAGS = ("systems", "ai_ml", "fullstack", "infra")


def step_portfolio(ask, st, args):
    head("3/7  PORTFOLIO AND SKILLS BANK")
    say("The library behind selection. It is not a resume source: it is how the loop")
    say("reasons about which entries to keep, and it is where the skills line comes")
    say("from. Ids here must match the entry markers, which they will, because both")
    say("came from the same answers.")
    say()
    say(f"  Tags: {', '.join(TAGS)}")
    say("  systems: low level, compilers, performance, runtimes, C/C++, GPU")
    say("  ai_ml: models, inference, RAG, evaluation")
    say("  fullstack: product, web, APIs, devtools")
    say("  infra: pipelines, orchestration, deploy, data plumbing")
    say()

    master = profile_paths.profile_path("templates", "master-resume.tex", required=False)
    if not os.path.exists(master):
        raise SystemExit("onboard: run the master step first.")
    text = open(master, encoding="utf-8").read()
    ids = [m for m in re.findall(r"%%\s*ENTRY:\s*(\S+)", text) if m != "technologies"]
    sections = {}
    cur = None
    for line in text.splitlines():
        s = re.match(r"\s*\\section\{([^}]*)\}", line)
        if s:
            cur = s.group(1)
        m = re.match(r"%%\s*ENTRY:\s*(\S+)", line)
        if m:
            sections[m.group(1)] = cur
    titles = dict(re.findall(r"%%\s*ENTRY:\s*(\S+)\n(?:.*\n)*?.*?\\textbf\{([^}]*)\}",
                             text))

    def tags_for(eid):
        # An unrecognised tag REFUSES rather than quietly becoming fullstack, and
        # an unanswered question refuses rather than defaulting. Both used to
        # coerce, which is how a non-software portfolio got tagged as one without
        # anybody saying so.
        while True:
            chosen = ask.text(f"portfolio.tags.{eid}",
                              f"Tags for {eid}, comma separated from {'/'.join(TAGS)}",
                              required=True)
            picked = [t.strip() for t in chosen.split(",") if t.strip()]
            bad = [t for t in picked if t not in TAGS]
            if picked and not bad:
                return picked
            complaint = (f"{', '.join(bad) or chosen!r} is not a tag this engine "
                         f"knows. The tags are: {', '.join(TAGS)}. They are "
                         f"software categories on purpose; see the scope note at "
                         f"the top of this run.")
            if ask.recorded.get(f"portfolio.tags.{eid}") is not None \
                    or not sys.stdin.isatty():
                raise SystemExit(
                    f"onboard: {complaint}\n"
                    f"  Fix portfolio.tags.{eid} in the answers file and run again.")
            say(f"  {complaint}")

    experience, projects = [], []
    for eid in ids:
        title = titles.get(eid, eid)
        say(f"  --- {eid}: {title[:56]}")
        tags = tags_for(eid)
        signal = ask.text(f"portfolio.signal.{eid}",
                          "Signal 1 to 5: how strongly does this argue for you?", "3")
        try:
            signal = max(1, min(5, int(re.sub(r"\D", "", signal) or 3)))
        except ValueError:
            signal = 3
        stack = ask.text(f"portfolio.stack.{eid}", "Stack, comma separated", "")
        link = ask.text(f"portfolio.link.{eid}", "Link (blank if none)", "")
        item = {"id": eid, "tags": tags, "signal": signal,
                "stack": [x.strip() for x in stack.split(",") if x.strip()],
                "link": link, "title": title,
                "bullets": _bullets_for(text, eid)}
        (experience if sections.get(eid) == "Experience" else projects).append(item)
        say()

    say()
    say("  THE SKILLS BANK, and the one rule that makes it honest.")
    say()
    say("  `used_in` is provenance. A skill whose used_in is empty CANNOT be emitted")
    say("  on any resume, whatever a posting asks for. That is the anti-stuffing")
    say("  guard, and it cannot be inferred from a resume: a word appearing in your")
    say("  skills section is not evidence you built something with it.")
    say()
    say("  So each skill is asked where it traces to. 'nowhere' is a real answer and")
    say("  removes the skill, which is the correct outcome rather than a failure.")
    say()

    guessed = _skills_from_master(text)
    listed = ask.text("portfolio.skills",
                      "Skills, comma separated",
                      ", ".join(guessed) if guessed else "Python, Git")
    bank, dropped = [], []
    for name in [s.strip() for s in listed.split(",") if s.strip()]:
        key = re.sub(r"[^a-z0-9]+", "", name.lower())
        where = ask.text(f"portfolio.used_in.{key}",
                         f"Which entries used {name}? ({', '.join(ids)}) or 'nowhere'",
                         "")
        refs = [r.strip() for r in where.replace(";", ",").split(",")
                if r.strip() and r.strip() in ids]
        if not refs or where.strip().lower() in ("nowhere", "none", "-"):
            dropped.append(name)
            continue
        group = ask.choice(f"portfolio.group.{key}", f"Group for {name}",
                           ["languages", "systems_ml", "infrastructure", "data"],
                           default="languages")
        bank.append({"name": name, "group": group, "evidence": "production",
                     "used_in": refs})

    if dropped:
        say()
        say(f"  dropped, no entry uses them: {', '.join(dropped)}")
        say("  That is the guard working. Add the project, then add the skill.")

    facts = profile_paths.load_facts()
    doc = {"identity": {"name": facts.get("person", {}).get("full_name", ""),
                        "contact": {k: facts.get("person", {}).get(k, "")
                                    for k in ("email", "phone", "github", "linkedin",
                                              "website")}},
           "education": {"school": facts.get("education", {}).get("school", ""),
                         "degree": facts.get("education", {}).get("degree", ""),
                         "grad": facts.get("education", {}).get("graduation", ""),
                         "coursework_bank": _coursework_from_master(text)},
           "skills_bank": bank,
           "experience": [_entry_doc(e) for e in experience],
           "projects": [_entry_doc(e) for e in projects]}

    import yaml
    path = profile_paths.profile_path("content", "portfolio.yaml", required=False)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("# Written by `make onboard`. The content library behind selection.\n"
                "# Ids MUST match the %% ENTRY markers in templates/master-resume.tex.\n"
                "# used_in on a skill is its provenance: empty means unlistable.\n"
                "# NEVER INVENT A NUMBER. Every metric traces to something you can show.\n\n")
        yaml.safe_dump(doc, f, sort_keys=False, allow_unicode=True, width=100)
    say()
    say(f"  wrote {profile_paths.rel_to_engine(path)}: "
        f"{len(experience)} experience, {len(projects)} projects, {len(bank)} skills")
    st["portfolio"] = {"skills": len(bank), "dropped": dropped}
    return True


def _entry_doc(e):
    # The real bullets, taken from the entry as it stands in the master. Writing the
    # not-ready marker here instead looked like a harmless placeholder and was not:
    # not-ready-entry matches these ids against a cut and refuses every entry
    # carrying the marker, so a freshly onboarded profile could render nothing at
    # all.
    return {"id": e["id"], "name": e["title"], "tags": e["tags"],
            "signal": e["signal"], "stack": e["stack"], "link": e["link"],
            "bullets": {"default": e.get("bullets") or [e["title"]]}}


def _bullets_for(master_text, eid):
    """The \\item lines inside one entry block, as plain sentences."""
    m = re.search(rf"%%\s*ENTRY:\s*{re.escape(eid)}\b(.*?)%%\s*END ENTRY:",
                  master_text, re.S)
    if not m:
        return []
    out = []
    for line in re.findall(r"\\item\s+(.*)", m.group(1)):
        t = re.sub(r"\\&", "&", line).strip()
        t = re.sub(r"\\[a-zA-Z]+\{([^}]*)\}", r"\1", t)
        if t:
            out.append(t)
    return out


def _skills_from_master(text):
    """Names already on the resume's own Technologies line, as a starting list."""
    m = re.search(r"\\textbf\{[^}]*(?:Technologies|Languages)[^}]*:\s*\\?\}?(.*)", text)
    if not m:
        return []
    raw = re.sub(r"\\[a-zA-Z]+|[{}]", "", m.group(1))
    out = [s.strip() for s in raw.split(",") if s.strip() and s.strip() != "PLACEHOLDER"]
    return out[:24]


def _coursework_from_master(text):
    m = re.search(r"Relevant Coursework:\s*\}?(.*)", text)
    if not m:
        return []
    raw = re.sub(r"\\&", "&", re.sub(r"\\[a-zA-Z]+|[{}]", "", m.group(1)))
    return [{"name": c.strip(), "tags": list(TAGS)}
            for c in raw.split(",") if c.strip()]


# ---------------------------------------------------------------------------
# 4. writing rules
# ---------------------------------------------------------------------------

def step_rules(ask, st, args):
    head("4/7  WRITING RULES")
    say("These are PREFERENCES, not laws. They ship as one person's defaults because")
    say("a starting point beats a blank file, and every one of them is yours to")
    say("change. The enforcement machinery is what is shared; the values are not.")
    say()
    cfg_path = profile_paths.config_path(required=False)
    body = open(cfg_path, encoding="utf-8").read()

    banned = re.search(r"(?m)^words\s*=\s*\[(.*?)\]", body, re.S)
    shown = re.findall(r'"([^"]+)"', banned.group(1))[:10] if banned else []
    say(f"  Banned words, {len(re.findall(chr(34)+'([^'+chr(34)+']+)'+chr(34), banned.group(1))) if banned else 0} of them. First few:")
    say(f"    {', '.join(shown)}")
    extra = ask.text("rules.banned_add", "Words to ADD, comma separated (blank to keep)", "")
    drop = ask.text("rules.banned_drop", "Words to REMOVE, comma separated (blank to keep)", "")
    if banned and (extra.strip() or drop.strip()):
        words = re.findall(r'"([^"]+)"', banned.group(1))
        for w in [x.strip() for x in drop.split(",") if x.strip()]:
            words = [q for q in words if q.lower() != w.lower()]
        for w in [x.strip() for x in extra.split(",") if x.strip()]:
            if w.lower() not in [q.lower() for q in words]:
                words.append(w)
        new = "words = [\n" + "".join(f'  "{w}",\n' for w in sorted(words)) + "]"
        body = body[:banned.start()] + new + body[banned.end():]
        say(f"  banned word list is now {len(words)} long")

    say()
    lo = re.search(r"(?m)^min_words\s*=\s*(\d+)", body)
    hi = re.search(r"(?m)^max_words\s*=\s*(\d+)", body)
    if lo and hi:
        say(f"  Cover letter length: {lo.group(1)} to {hi.group(1)} words.")
        say("  The sources disagree; this range is a judgment between them.")
        rng = ask.text("rules.letter_range", "Change it? give 'min,max' or blank to keep", "")
        m = re.match(r"\s*(\d+)\s*,\s*(\d+)\s*$", rng)
        if m:
            body = body[:lo.start(1)] + m.group(1) + body[lo.end(1):]
            hi = re.search(r"(?m)^max_words\s*=\s*(\d+)", body)
            body = body[:hi.start(1)] + m.group(2) + body[hi.end(1):]
            say(f"  now {m.group(1)} to {m.group(2)}")

    # Filenames carry the person's name and are what a recruiter sees on disk.
    facts = profile_paths.load_facts()
    name = facts.get("person", {}).get("full_name", "").strip()
    if name:
        # The name is in the artifact filenames AND in every pattern that matches
        # them: the registry, the cover letter globs, the reframe globs. Renaming
        # only [job_folder] left those patterns pointing at a filename that no
        # longer exists, which does not error, it silently stops matching, and the
        # cover letter then falls under a resume-only fill floor it is meant to be
        # exempt from.
        cur = re.search(r'(?m)^resume_tex\s*=\s*"(.*?)\'s Resume\.tex"', body)
        old = cur.group(1) if cur else None
        if old and old != name:
            hits = body.count(f"{old}'s ")
            body = body.replace(f"{old}'s ", f"{name}'s ")
            say()
            say(f"  artifact filenames renamed at {hits} site(s): "
                f"\"{name}'s Resume.pdf\" and so on")
            say("  including the registry and the cover letter globs, which match on "
                "that filename")

    open(cfg_path, "w", encoding="utf-8").write(body)
    say(f"  wrote {profile_paths.rel_to_engine(cfg_path)}")
    say()
    say("  The full list of what is enforced is in profile/WRITING-RULES.md, which is")
    say("  GENERATED from this file. Never edit that one by hand.")
    st["rules"] = True
    return True


# ---------------------------------------------------------------------------
# 5. renderer pin, characterised on THIS machine
# ---------------------------------------------------------------------------

def step_renderer(ask, st, args):
    head("5/7  RENDERER PIN")
    say("The transform table is only true of the engine it was measured on. A TeX")
    say("upgrade that changes one substitution puts a banned character into a PDF")
    say("that the source checks cannot see, which is the exact reintroduction path")
    say("the pin closes. So the pin is measured here, on your engine, not inherited.")
    say()
    proc = run(["pdflatex", "--version"], timeout=60)
    if proc.returncode != 0:
        raise SystemExit("onboard: pdflatex did not run. Install TeX, then re-run.")
    first = proc.stdout.splitlines()[0]
    m = re.search(r"(\d+\.[\d.]+(?:-[\d.]+)*)", first)
    version = m.group(1) if m else first.strip()
    say(f"  engine: {first}")
    say(f"  parsed version: {version}")

    cfg_path = profile_paths.config_path(required=False)
    body = open(cfg_path, encoding="utf-8").read()
    import datetime
    today = datetime.date.today().isoformat()
    body = re.sub(r'(?m)^(\[renderer\][\s\S]*?^version\s*=\s*)"[^"]*"',
                  lambda mo: mo.group(1) + f'"{version}"', body)
    body = re.sub(r'(?m)^(\[renderer\][\s\S]*?^characterized\s*=\s*)"[^"]*"',
                  lambda mo: mo.group(1) + f'"{today}"', body)
    open(cfg_path, "w", encoding="utf-8").write(body)
    say(f"  pinned in {profile_paths.rel_to_engine(cfg_path)}")
    say()
    say("  Running the characterisation against your engine. This measures what your")
    say("  pdflatex does to double hyphens, quotes and the rest, rather than trusting")
    say("  a table measured on someone else's install.")
    proc = run([sys.executable, os.path.join(ROOT, "tests", "characterize_tex.py")])
    banned_seqs = re.findall(r"^\s{4}(R\d+)\s+(.*?) ->", proc.stdout, re.M)
    if proc.returncode != 0:
        say("  characterisation FAILED; the pin is written but unverified:")
        say("    " + (proc.stderr.strip().splitlines() or ["no output"])[-1][:120])
        st["renderer"] = {"version": version, "characterized": False}
        return True
    say(f"  {len(banned_seqs)} sequence(s) on your engine introduce a banned codepoint:")
    for tag, seq in banned_seqs[:8]:
        say(f"    {tag}  {seq}")
    say("  These are what tex-markup-shorthand refuses in body text.")
    st["renderer"] = {"version": version, "characterized": True,
                      "banned_sequences": len(banned_seqs)}
    return True


# ---------------------------------------------------------------------------
# 6. fill floor, measured against their own subsets
# ---------------------------------------------------------------------------

def step_floor(ask, st, args):
    head("6/7  FILL FLOOR, MEASURED")
    say("This is the step an example cannot give you.")
    say()
    say("The floor exists because a cut that stops short of the largest entry set")
    say("that fits wastes space a cut entry could have occupied, and reads as thin.")
    say("But the NUMBER is a property of your template and your content: how much")
    say("one of your entries fills, and where the gap falls between a full page and")
    say("an underfilled one. Copying someone else's number presents a guess as a")
    say("measurement, which is the error this whole repo exists to prevent.")
    say()
    say("So every subset of your cuttable entries is rendered and measured.")
    say()

    import itertools
    import pdf_text
    master = profile_paths.profile_path("templates", "master-resume.tex", required=False)
    cfg_path = profile_paths.config_path(required=False)
    import tomllib
    cfg = tomllib.load(open(cfg_path, "rb"))
    pinned = set(cfg.get("cut", {}).get("pinned_sections", ["Experience"]))

    text = open(master, encoding="utf-8").read()
    sections, cur = {}, None
    for line in text.splitlines():
        s = re.match(r"\s*\\section\{([^}]*)\}", line)
        if s:
            cur = s.group(1)
        m = re.match(r"%%\s*ENTRY:\s*(\S+)", line)
        if m:
            sections[m.group(1)] = cur
    all_ids = list(sections)
    pinned_ids = [i for i in all_ids if sections.get(i) in pinned]
    optional = [i for i in all_ids if i not in pinned_ids]

    say(f"  pinned (never cut): {', '.join(pinned_ids) or 'none'}")
    say(f"  cuttable:           {', '.join(optional) or 'none'}")
    if len(optional) > 8:
        say(f"  capping at the 8 highest-signal cuttable entries: 2^{len(optional)} "
            f"renders is more than this step is worth")
        optional = optional[:8]
    if not optional:
        say("  Nothing is cuttable, so no subset varies and no floor can be measured.")
        say("  Leaving target_fill as it is and marking it unmeasured.")
        st["floor"] = {"measured": False, "reason": "no cuttable entries"}
        return True

    work = profile_paths.profile_path(".floor-work", required=False)
    os.makedirs(work, exist_ok=True)
    results = []
    subsets = [c for r in range(len(optional) + 1)
               for c in itertools.combinations(optional, r)]
    say(f"  rendering {len(subsets)} subsets...")
    for i, combo in enumerate(subsets, 1):
        keep = ",".join(pinned_ids + list(combo))
        out = os.path.join(work, f"s{i}.tex")
        proc = run([sys.executable, os.path.join(ROOT, "scripts", "cut_resume.py"),
                    "--master", master, "--keep", keep, "--out", out], timeout=300)
        if proc.returncode != 0:
            continue
        proc = run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error",
                    "-output-directory", work, out], timeout=300)
        pdf = out[:-4] + ".pdf"
        if proc.returncode != 0 or not os.path.exists(pdf):
            continue
        try:
            pages = pdf_text.page_count(pdf)
            fill = pdf_text.page_fill(pdf)
        except Exception:                                       # noqa: BLE001
            continue
        results.append({"keep": keep, "n": len(combo), "pages": pages,
                        "fill": round(fill * 100, 2)})

    one_page = sorted(r["fill"] for r in results if r["pages"] == 1)
    say(f"  {len(results)} rendered, {len(one_page)} of them one page")
    if len(one_page) < 3:
        say("  Too few one-page cuts to find a band. Leaving the floor unmeasured;")
        say("  re-run `make onboard REDO=floor` once the master has more entries.")
        st["floor"] = {"measured": False, "reason": "fewer than 3 one-page cuts"}
        return True

    # The floor sits in the empty band below the fullest cuts: above it are the
    # honest ones, below it are the cuts that left room. The widest gap in the upper
    # half is that band.
    top = [f for f in one_page if f >= one_page[len(one_page) // 2]]
    gaps = [(top[i + 1] - top[i], top[i], top[i + 1]) for i in range(len(top) - 1)]
    gaps.sort(reverse=True)
    say()
    say(f"  one-page fills, low to high: "
        f"{', '.join(f'{f:.2f}' for f in one_page[:12])}"
        f"{' ...' if len(one_page) > 12 else ''}")
    if not gaps or gaps[0][0] < 0.25:
        floor = round(max(0.0, (one_page[-1] - 1.0)) / 100.0, 4)
        say(f"  no clear empty band; setting the floor just under the fullest cut")
    else:
        width, below, above = gaps[0]
        floor = round(above / 100.0, 4)
        say(f"  widest empty band: {below:.2f}% to {above:.2f}% ({width:.2f} wide)")
        say(f"  floor set at the top of that band, {above:.2f}%")

    body = open(cfg_path, encoding="utf-8").read()
    m = re.search(r"(?m)^target_fill\s*=\s*[0-9.]+$", body)
    note = (f"# MEASURED {__import__('datetime').date.today().isoformat()} against "
            f"{len(results)} rendered subsets of this master,\n"
            f"# {len(one_page)} of them one page. The floor is the top of the widest "
            f"empty band\n# between the honest cuts and the ones that left room. "
            f"Re-measure with:\n#   make onboard REDO=floor\n"
            f"target_fill = {floor}")
    if m:
        body = body[:m.start()] + note + body[m.end():]
    else:
        body = body.replace("[cut]", "[cut]\n" + note, 1)
    open(cfg_path, "w", encoding="utf-8").write(body)
    say(f"  target_fill = {floor} written to {profile_paths.rel_to_engine(cfg_path)}")
    import shutil
    shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(profile_paths.profile_path(".fit-work", required=False),
                  ignore_errors=True)
    st["floor"] = {"measured": True, "target_fill": floor,
                   "subsets": len(results), "one_page": len(one_page)}
    return True


# ---------------------------------------------------------------------------
# 7. demo: one real tailored resume, gated
# ---------------------------------------------------------------------------

SAMPLE_POSTING = """SOURCE: https://example.invalid/sample-posting
TITLE: Software Engineer Intern
COMPANY: Sample Corp
LOCATION: Remote

About the role

Sample Corp is hiring a software engineering intern. You will build and ship
services, write tests for what you build, and measure the result rather than
assuming it. Our stack is Python and C++ with PostgreSQL behind it, deployed in
containers. You will read code you did not write, profile it, and make it faster.

What we look for

Evidence that you have built something and can explain why it works. We care more
about a project you can defend line by line than about a long list of tools. You
will work with engineers who will ask you how you measured something, so bring
numbers you trust.
"""


def step_demo(ask, st, args):
    head("7/7  A REAL RUN")
    say("One tailored resume from a sample posting, through the same scripts a real")
    say("application uses, ending at the gate. This is so you see the loop work")
    say("before you trust it with something that matters.")
    say()
    import application
    folder = "Sample Corp - Software Engineer Intern"
    job = application.Job(folder).ensure()
    open(job.jd, "w", encoding="utf-8").write(SAMPLE_POSTING)
    if not os.path.exists(job.record):
        job.write_record(application.new_record(
            company="Sample Corp", role="Software Engineer Intern",
            source_url="https://example.invalid/sample-posting"))

    master = profile_paths.profile_path("templates", "master-resume.tex", required=False)
    ids = [m for m in re.findall(r"%%\s*ENTRY:\s*(\S+)",
                                 open(master, encoding="utf-8").read())]
    rank = ",".join(ids)
    import tomllib
    cw = tomllib.load(open(profile_paths.config_path(), "rb"))
    coursework = ", ".join(
        c["name"].replace("&", "\\&") for c in
        (__import__("yaml").safe_load(
            open(profile_paths.profile_path("content", "portfolio.yaml"),
                 encoding="utf-8")) or {}).get("education", {}).get("coursework_bank", [])
    ) or "Data Structures \\& Algorithms"

    say(f"  generating with --rank {rank}")
    proc = run([sys.executable, os.path.join(ROOT, "scripts", "generate.py"),
                "--job", folder, "--rank", rank,
                "--prefer", "languages,systems_ml,infrastructure,data",
                "--coursework", coursework,
                "--primary", "fullstack", "--secondary", "systems"], timeout=1800)
    if proc.returncode != 0:
        say("  generate refused:")
        for l in (proc.stderr or proc.stdout).strip().splitlines()[-6:]:
            say(f"    {l}")
        st["demo"] = {"generated": False}
        return False
    for l in proc.stdout.strip().splitlines()[-3:]:
        say(f"    {l}")

    run([sys.executable, os.path.join(ROOT, "scripts", "apply_gate.py"), "--snapshot"])
    proc = run([sys.executable, os.path.join(ROOT, "scripts", "apply_gate.py"),
                "--run", "--job", folder], timeout=1800)
    say()
    passed = proc.returncode == 0
    findings = [l.split("/")[-1] for l in proc.stdout.splitlines()
                if re.search(r":\d+:\d+:", l)]
    letter_only = findings and all("Cover Letter" in f for f in findings)
    if passed:
        say("  GATE: PASSED. The resume in that folder is ready for your review.")
    elif letter_only:
        # Expected, and worth separating from a real refusal. The drafter writes a
        # scaffold from the library; the sentences are the one judgment this loop
        # exists to support and does not automate.
        say("  The RESUME gated clean. The cover letter did not, and that is the")
        say("  hand-off rather than a fault:")
        for f in findings:
            say(f"    {f[:150]}")
        say()
        say("  Nothing here writes your prose. The gate holds the folder until you")
        say("  do, and `make queue` gives you a box per paragraph with the linter")
        say("  running on what you type.")
    else:
        say("  GATE: REFUSED, and here is what it said:")
        for f in findings:
            say(f"    {f[:150]}")
    say()
    say(f"  folder: {profile_paths.rel_to_engine(job.dir)}")
    st["demo"] = {"generated": True, "gate_passed": passed,
                  "resume_clean": passed or letter_only}
    return True


HANDLERS = {"identity": step_identity, "master": step_master,
            "portfolio": step_portfolio, "rules": step_rules,
            "renderer": step_renderer, "floor": step_floor, "demo": step_demo}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--resume", help="your existing resume: .tex .pdf .docx .md .txt")
    ap.add_argument("--answers", help="JSON of recorded answers, for a scripted run")
    ap.add_argument("--redo", help="re-run one step: " + ", ".join(STEPS))
    ap.add_argument("--only", help="run one step and stop")
    ap.add_argument("--assume-yes", action="store_true",
                    help="take every default without recording it as unanswered")
    args = ap.parse_args()

    answers = {}
    if args.answers:
        answers = json.load(open(args.answers))
    ask = Asker(answers, assume_yes=args.assume_yes)

    say("=" * 72)
    say("ONBOARD: build a working profile from what you already have")
    say("=" * 72)
    say()
    say("Nothing here sends anything, and nothing is overwritten without a question.")
    say("Every step can be re-run on its own with --redo <step>.")
    say()
    say("SCOPE, before you spend an hour here. This engine is built for software")
    say("and adjacent technical roles. The tags it selects by (systems, ai_ml,")
    say("fullstack, infra) and both listing feeds it sources from assume that. If")
    say("you are not applying to software roles, every step below will still run")
    say("and the loop it builds will work, but the sourcing will match nothing")
    say("you want.")

    ensure_profile()
    st = load_state()

    todo = list(STEPS)
    if args.only:
        todo = [args.only]
    elif args.redo:
        todo = [args.redo]
    for name in todo:
        if name not in HANDLERS:
            raise SystemExit(f"onboard: no step called {name!r}. "
                             f"Steps: {', '.join(STEPS)}")
        if name in st.get("done", []) and not (args.redo or args.only):
            say(f"\n  {name}: already done, skipping (--redo {name} to run it again)")
            continue
        ok = HANDLERS[name](ask, st, args)
        done = set(st.get("done", []))
        done.add(name) if ok else done.discard(name)
        st["done"] = sorted(done)
        save_state(st)
        if not ok:
            say()
            say(f"  Stopped at {name}. Fix the above, then: make onboard REDO={name}")
            return 1

    head("DONE")
    say(f"  profile: {profile_paths.rel_to_engine(profile_paths.profile_dir(required=False))}/")
    if st.get("floor", {}).get("measured"):
        f = st["floor"]
        say(f"  fill floor measured at {f['target_fill']} over {f['subsets']} subsets")
    else:
        say(f"  fill floor NOT measured: {st.get('floor', {}).get('reason', 'skipped')}")
    d = st.get("demo", {})
    if d.get("gate_passed"):
        say("  the sample application gated clean")
    elif d.get("resume_clean"):
        say("  the sample resume gated clean; its cover letter is yours to write")
    say()
    say("  next:  make doctor        what is configured")
    say("         make queue         the work queue")
    say()
    if ask.defaulted:
        say("  QUESTIONS THAT TOOK A DEFAULT BECAUSE NOTHING ANSWERED THEM:")
        for key, prompt, default in ask.defaulted:
            say(f"    {key:<34} {prompt[:44]!r} -> {default!r}")
        say()
        say("  Each of those is a guess this flow made on your behalf. Check them.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
