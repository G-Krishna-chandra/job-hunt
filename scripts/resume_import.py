#!/usr/bin/env python3
"""Read an existing resume and propose the entries a master resume is made of.

PROPOSE, not decide. Every boundary this file guesses is shown to the user and
confirmed, because a wrong entry boundary is not a cosmetic error: entry ids are the
unit tailoring deletes, and an id that spans two jobs makes both undeletable.

Formats, in descending order of how much can be known:

  .tex    sections and any existing markers are read directly. Highest confidence.
  .docx   an OOXML zip. Paragraph text and bold runs come out exactly; layout does
          not. Read without a dependency, because requiring python-docx to onboard
          would put a pip install between a person and their first resume.
  .pdf    text extraction only. Bold is gone, so headings are inferred from position
          and wording, and the inference is always shown.
  .md .txt treated as plain text.

What is never inferred: which entries are jobs. That decides pinning, pinning
decides what a cut may delete, and a project mistaken for a job silently stops being
cuttable. It is asked.
"""
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

# Headings that name a section in almost every resume. Matched case-insensitively
# against a whole short line. Anything else that looks like a heading is offered to
# the user as a question rather than assumed.
KNOWN_SECTIONS = {
    "experience": "Experience",
    "work experience": "Experience",
    "professional experience": "Experience",
    "employment": "Experience",
    "internships": "Experience",
    "projects": "Projects",
    "personal projects": "Projects",
    "selected projects": "Projects",
    "education": "Education",
    "skills": "Technologies",
    "technical skills": "Technologies",
    "technologies": "Technologies",
    "languages": "Technologies",
}

DATE_RE = re.compile(
    r"(?i)\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*\d{4}"
    r"|\b\d{4}\s*[-\u2010-\u2015]\s*(\d{4}|present|current)"
    r"|\b(19|20)\d{2}\b")
BULLET_RE = re.compile(r"^\s*([-*\u2022\u00b7]|\\item)\s+")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE_RE = re.compile(r"(\+?\d[\d\s().-]{7,}\d)")
URL_RE = re.compile(r"(?i)\b((?:https?://)?(?:www\.)?"
                    r"(?:github\.com|linkedin\.com|gitlab\.com)/[\w./-]+)")


class ImportError_(SystemExit):
    """Said as a sentence, because this is the first thing a new user runs."""


def read_source(path):
    """-> (lines, fmt). Never raises on a readable file it simply cannot parse."""
    if not os.path.exists(path):
        raise ImportError_(f"no resume at {path}")
    ext = os.path.splitext(path)[1].lower()
    if ext == ".tex":
        return open(path, encoding="utf-8", errors="replace").read().splitlines(), "tex"
    if ext == ".docx":
        return _docx_lines(path), "docx"
    if ext == ".pdf":
        import pdf_text
        try:
            return pdf_text.extract_text(path).splitlines(), "pdf"
        except Exception as exc:                                # noqa: BLE001
            raise ImportError_(
                f"could not read text out of {path}: {exc}\n"
                f"If it is a scanned image there is no text to read. Export a text "
                f"or LaTeX version and pass that instead.")
    if ext in (".md", ".txt"):
        return open(path, encoding="utf-8", errors="replace").read().splitlines(), "text"
    raise ImportError_(
        f"cannot read {ext or 'a file with no extension'}. Give a .tex, .pdf, .docx, "
        f".md or .txt.")


def _docx_lines(path):
    """Paragraph text from OOXML, without a dependency.

    A .docx is a zip holding word/document.xml. Paragraphs are <w:p>, runs are
    <w:t>. Everything else, styling included, is discarded on purpose: what is
    wanted here is the words in order.
    """
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ImportError_(f"{path} is not a readable .docx: {exc}")
    out = []
    for para in re.findall(r"<w:p[ >].*?</w:p>|<w:p/>", xml, re.S):
        text = "".join(re.findall(r"<w:t[^>]*>(.*?)</w:t>", para, re.S))
        text = (text.replace("&amp;", "&").replace("&lt;", "<")
                    .replace("&gt;", ">").replace("&quot;", '"').replace("&#39;", "'"))
        out.append(text.strip())
    return out


def contact_guess(lines):
    """-> {email, phone, links[]} found anywhere in the document.

    Offered as a default to confirm, never written unasked. A resume header is the
    one place these are reliably present, and retyping them is friction with no
    upside.
    """
    blob = "\n".join(lines[:40])
    found = {"email": "", "phone": "", "links": []}
    m = EMAIL_RE.search(blob)
    if m:
        found["email"] = m.group(0)
    m = PHONE_RE.search(blob)
    if m:
        phone = re.sub(r"[^\d+]", " ", m.group(1))
        phone = re.sub(r"\s+", " ", phone).strip()
        if len(re.sub(r"\D", "", phone)) >= 10:
            found["phone"] = phone
    for u in URL_RE.findall(blob):
        u = u.rstrip(".,);")
        if u not in found["links"]:
            found["links"].append(u)
    return found


def _is_heading(line, fmt):
    """-> canonical section name, or None."""
    s = line.strip()
    if fmt == "tex":
        m = re.match(r"\\section\*?\{([^}]*)\}", s)
        if m:
            key = re.sub(r"[^a-z ]", "", m.group(1).lower()).strip()
            return KNOWN_SECTIONS.get(key, m.group(1).strip())
        return None
    if not s or len(s) > 42 or BULLET_RE.match(s):
        return None
    key = re.sub(r"[^a-z ]", "", s.lower()).strip()
    if key in KNOWN_SECTIONS:
        return KNOWN_SECTIONS[key]
    # An all-caps short line with no digits is a heading in most resumes. Reported
    # with its own confidence so the caller can ask rather than assume.
    if s.isupper() and not any(c.isdigit() for c in s) and 2 <= len(s.split()) <= 4:
        return s.title()
    return None


DATE_ONLY_RE = re.compile(
    r"(?i)^[\s|,-]*((jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*"
    r"\d{4}|\d{4}|present|current)([\s|,-]*(to|[-\u2010-\u2015])?[\s|,-]*"
    r"((jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*\d{4}|\d{4}|"
    r"present|current))?[\s|,.-]*$")


def slugify(text, taken=()):
    """A short readable id from a title.

    Two or three words, not the whole line crushed together: ids are typed by hand
    into --rank and --keep, and "mlcompilerllminfer" is a worse handle than
    "mlcompiler" for something a person has to remember and retype.
    """
    words = re.findall(r"[A-Za-z][A-Za-z0-9+#]*", (text or "entry"))
    stop = {"the", "a", "an", "and", "of", "for", "at", "in", "to", "with", "intern",
            "internship", "engineer", "software", "senior", "junior"}
    keep = [w.lower() for w in words if w.lower() not in stop] or [w.lower() for w in words]
    base = "".join(keep[:2])[:18] or "entry"
    out, n = base, 2
    while out in taken:
        out, n = f"{base}{n}", n + 1
    return out


def propose(lines, fmt):
    """-> (sections, entries, notes)

    entries: [{id, title, section, lines[], confidence, why}]
    Confidence is reported, not acted on: a low confidence entry is asked about
    first, but every entry is confirmable.
    """
    if fmt == "tex" and any(re.match(r"^%%\s*ENTRY:", l) for l in lines):
        return _from_markers(lines)

    # Confidence is a property of the FORMAT more than of any one line. A PDF has
    # lost the bold runs and the layout that said "this is a heading", so every
    # boundary in one is a guess and is labelled as such.
    conf = {"tex": "med", "docx": "med", "pdf": "low", "text": "low"}.get(fmt, "low")
    sections, entries, notes = [], [], []
    current = None
    buf = []
    pending_date = []

    def flush(title, body, section, conf, why):
        if not body:
            return
        entries.append({"id": slugify(title, {e["id"] for e in entries}),
                        "title": title.strip(), "section": section,
                        "lines": body[:], "confidence": conf, "why": why})

    title = None
    for raw in lines:
        head = _is_heading(raw, fmt)
        if head:
            flush(title or "", buf, current, conf, "ended by a section heading")
            title, buf = None, []
            current = head
            if head not in sections:
                sections.append(head)
            continue
        if current in (None, "Education", "Technologies"):
            continue
        s = raw.strip()
        if not s:
            continue
        # A line with no letters is furniture: a stray bullet glyph, a rule, a page
        # number. It is neither a title nor a bullet, and proposing it as an entry
        # name wastes the user's attention on something no answer improves.
        if not re.search(r"[A-Za-z]", s):
            continue
        if BULLET_RE.match(s) or (fmt == "tex" and "\\item" in s):
            buf.append(s)
            continue
        # A non-bullet line inside a section starts a new entry when it carries a
        # date, which is what a job or project heading almost always looks like,
        # OR when bullets have already begun: the bullets belong to the entry above,
        # so plain prose after them is the next entry's name. Without that second
        # case a project with no date on its title line was absorbed into the one
        # before it, and both became undeletable as a unit.
        if DATE_RE.search(s) or (title is None) or buf:
            flush(title or "", buf, current, conf, "ended by the next title line")
            # A line that is ONLY a date is the date of the entry below it, not its
            # name. PDF text order puts the date first often enough that taking it
            # as the title produced ids like "june2025sep2025".
            if DATE_ONLY_RE.match(s):
                title, buf = None, []
                pending_date.append(s)
            else:
                title, buf = s, []
            continue
        buf.append(s)
    flush(title or "", buf, current, conf, "end of document")

    if conf == "low":
        notes.append(
            "read from a format that has lost its styling, so every boundary below "
            "is a guess: confirm each one")
    if not entries:
        notes.append("no entries could be separated; every boundary will be asked")
    return sections, entries, notes


def _from_markers(lines):
    """A .tex that already carries markers is read, not guessed at."""
    sections, entries = [], []
    current, open_id, buf, title = None, None, [], ""
    for raw in lines:
        m = re.match(r"^%%\s*ENTRY:\s*(\S+)", raw)
        if m:
            open_id, buf, title = m.group(1), [], ""
            continue
        if re.match(r"^%%\s*END ENTRY:", raw):
            if open_id:
                entries.append({"id": open_id, "title": title or open_id,
                                "section": current, "lines": buf[:],
                                "confidence": "high", "why": "read from an existing marker"})
            open_id = None
            continue
        head = _is_heading(raw, "tex")
        if head:
            current = head
            if head not in sections:
                sections.append(head)
        if open_id:
            buf.append(raw.rstrip())
            if not title:
                t = re.search(r"\\textbf\{([^}]*)\}", raw)
                if t:
                    title = t.group(1)
    return sections, entries, ["existing %% ENTRY markers were read directly"]


if __name__ == "__main__":                                      # pragma: no cover
    src = sys.argv[1]
    ls, fmt = read_source(src)
    secs, ents, notes = propose(ls, fmt)
    print(f"format: {fmt}   lines: {len(ls)}")
    print(f"contact: {contact_guess(ls)}")
    print(f"sections: {secs}")
    for e in ents:
        print(f"  {e['id']:<18} [{e['section']}] {e['title'][:52]!r} "
              f"({len(e['lines'])} lines, {e['confidence']})")
    for n in notes:
        print(f"note: {n}")
