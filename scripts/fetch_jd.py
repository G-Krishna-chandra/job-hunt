#!/usr/bin/env python3
"""
Fetch a job description from a posting URL as plain text.

Most ATS boards are JavaScript shells: fetching the HTML gets you an empty page.
But nearly all of them have a public JSON endpoint behind the shell. This maps a
human-facing posting URL to that endpoint and prints the JD.

    python scripts/fetch_jd.py <url>
    python scripts/fetch_jd.py <url> --out jobs/raw/company.txt

Handled directly (verified endpoints):
    Greenhouse   boards.greenhouse.io / job-boards.greenhouse.io
    Lever        jobs.lever.co
    Ashby        jobs.ashbyhq.com
    Workday      *.myworkdayjobs.com          (the big one; pure JS otherwise)

Anything else falls back to schema.org JobPosting JSON-LD, then to stripping the
raw HTML. If a fallback returns something short or empty, the posting is probably
JS-rendered: paste the JD text instead. Stdlib only, no keys, no dependencies.
"""
import argparse
import html
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

# Some boards reject the default urllib agent outright.
UA = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"
    ),
    "Accept": "application/json, text/html;q=0.9",
}


def _fetch(url: str, as_json: bool = False):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=25) as r:
        body = r.read().decode("utf-8", errors="replace")
    return json.loads(body) if as_json else body


def strip_html(raw: str) -> str:
    """HTML (possibly entity-escaped) -> readable plain text."""
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
    text = re.sub(r"(?i)<li\b[^>]*>", "\n- ", text)
    text = re.sub(r"(?i)<(br|/p|/div|/li|/ul|/h[1-6]|/tr)\b[^>]*>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\xa0]+", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
    return "\n".join(line.strip() for line in text.splitlines()).strip()


def _doc(url, title=None, company=None, location=None, extra=None, body=""):
    head = [f"SOURCE: {url}"]
    for label, val in (("TITLE", title), ("COMPANY", company), ("LOCATION", location)):
        if val:
            head.append(f"{label}: {val}")
    for k, v in (extra or {}).items():
        if v:
            head.append(f"{k.upper()}: {v}")
    return "\n".join(head) + "\n\n" + body.strip() + "\n"


# --- board handlers --------------------------------------------------------
# Each returns a plain-text JD, or raises so main() can fall back.

def greenhouse(url, parts):
    q = urllib.parse.parse_qs(parts.query)
    if "job_app" in parts.path and q.get("for") and q.get("token"):
        board, job_id = q["for"][0], q["token"][0]      # embedded board on a career site
    else:
        m = re.search(r"/([^/]+)/jobs/(\d+)", parts.path)   # /<board>/jobs/<id>
        if not m:
            raise ValueError("unrecognized Greenhouse URL")
        board, job_id = m.group(1), m.group(2)
    api = f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}"
    d = _fetch(api, as_json=True)
    return _doc(
        url, d.get("title"), d.get("company_name"),
        (d.get("location") or {}).get("name"),
        body=strip_html(d.get("content", "")),
    )


def lever(url, parts):
    # /<company>/<uuid>
    seg = [s for s in parts.path.split("/") if s]
    if len(seg) < 2:
        raise ValueError("unrecognized Lever URL")
    company, job_id = seg[0], seg[1]
    d = _fetch(f"https://api.lever.co/v0/postings/{company}/{job_id}?mode=json", as_json=True)
    cat = d.get("categories") or {}
    chunks = [d.get("descriptionPlain") or strip_html(d.get("description", ""))]
    for lst in d.get("lists") or []:
        chunks.append(f"\n{lst.get('text', '')}\n" + strip_html(lst.get("content", "")))
    chunks.append(d.get("additionalPlain") or strip_html(d.get("additional", "")))
    return _doc(
        url, d.get("text"), company, cat.get("location"),
        extra={"team": cat.get("team"), "commitment": cat.get("commitment")},
        body="\n".join(c for c in chunks if c),
    )


def ashby(url, parts):
    # /<org>/<jobId>  -> the org's board feed, then match the id
    seg = [s for s in parts.path.split("/") if s]
    if not seg:
        raise ValueError("unrecognized Ashby URL")
    org = seg[0]
    job_id = seg[1] if len(seg) > 1 else None
    d = _fetch(
        f"https://api.ashbyhq.com/posting-api/job-board/{org}?includeCompensation=true",
        as_json=True,
    )
    jobs = d.get("jobs") or []
    job = next((j for j in jobs if j.get("id") == job_id), None)
    if job is None:
        raise ValueError(
            f"job {job_id} not on the {org} Ashby board ({len(jobs)} listed; posting may be closed)"
        )
    return _doc(
        url, job.get("title"), org, job.get("location"),
        extra={"team": job.get("team"), "type": job.get("employmentType")},
        body=job.get("descriptionPlain") or strip_html(job.get("descriptionHtml", "")),
    )


def workday(url, parts):
    """<tenant>.wdN.myworkdayjobs.com/[locale/]<board>/job|details/<path>
    -> /wday/cxs/<tenant>/<board>/job/<path>"""
    tenant = parts.netloc.split(".")[0]
    seg = [s for s in parts.path.split("/") if s]
    if re.fullmatch(r"[a-z]{2}(-[A-Z]{2})?", seg[0] if seg else ""):
        seg = seg[1:]                                   # drop the locale
    if len(seg) < 2:
        raise ValueError("unrecognized Workday URL")
    board, rest = seg[0], seg[1:]
    if rest and rest[0] in ("job", "details"):
        rest = rest[1:]                                 # normalize both spellings to /job/
    api = f"https://{parts.netloc}/wday/cxs/{tenant}/{board}/job/" + "/".join(rest)
    d = _fetch(api, as_json=True)
    info = d.get("jobPostingInfo") or {}
    return _doc(
        url, info.get("title"), tenant, info.get("location"),
        extra={"req": info.get("jobReqId"), "posted": info.get("startDate"),
               "type": info.get("timeType")},
        body=strip_html(info.get("jobDescription", "")),
    )


HANDLERS = [
    (r"(^|\.)greenhouse\.io$", greenhouse),
    (r"^jobs\.lever\.co$", lever),
    (r"^jobs\.ashbyhq\.com$", ashby),
    (r"myworkdayjobs\.com$", workday),
]


# --- fallbacks -------------------------------------------------------------

# A company careers page that embeds a Greenhouse board rather than redirecting to
# one. The job id is in the query string; the board token appears only in the page's
# own embed script, so both halves have to be read before there is an API to ask.
GH_EMBED_RE = re.compile(r"job_board/js\?for=([A-Za-z0-9_-]+)")
GH_ID_RE = re.compile(r"(?:gh_jid=|/)(\d{6,})")


def greenhouse_embedded(url, parts, page):
    """Greenhouse behind a company's own careers URL. -> the posting, or ValueError.

    Worth a handler of its own because the failure is silent rather than loud. A
    plain fetch of quantbot.com/careers/?gh_jid=4299767009 returns 200 with a
    navigation menu and the sentence "Recruitment for Summer 2026 internships is now
    closed", which is about a different year and about a different job. Nothing in
    that page says it is not the posting, so the fallback path would have handed back
    page chrome that reads like an answer.
    """
    job_id = (urllib.parse.parse_qs(parts.query).get("gh_jid") or [None])[0]
    if not job_id:
        m = GH_ID_RE.search(parts.path)
        job_id = m.group(1) if m else None
    if not job_id:
        raise ValueError("no Greenhouse job id in this URL")
    m = GH_EMBED_RE.search(page)
    if not m:
        raise ValueError("no Greenhouse board token embedded in this page")
    board = m.group(1)
    d = _fetch(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}"
               f"?content=true", as_json=True)
    return _doc(
        url, d.get("title"), d.get("company_name"),
        (d.get("location") or {}).get("name"),
        extra={"board": board, "req": d.get("id"), "posted": d.get("updated_at")},
        body=strip_html(d.get("content", "")),
    )


def jsonld(url, page):
    """schema.org JobPosting embedded in the HTML. Many career sites ship this."""
    for block in re.findall(
        r'(?is)<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', page
    ):
        try:
            data = json.loads(block.strip())
        except json.JSONDecodeError:
            continue
        for node in data if isinstance(data, list) else [data]:
            if not isinstance(node, dict) or node.get("@type") != "JobPosting":
                continue
            org = (node.get("hiringOrganization") or {})
            loc = (node.get("jobLocation") or {})
            loc = loc[0] if isinstance(loc, list) and loc else loc
            addr = (loc or {}).get("address") or {}
            return _doc(
                url, node.get("title"),
                org.get("name") if isinstance(org, dict) else None,
                ", ".join(x for x in (addr.get("addressLocality"),
                                      addr.get("addressRegion")) if x) or None,
                body=strip_html(node.get("description", "")),
            )
    raise ValueError("no JobPosting JSON-LD")


def raw_html(url, page):
    body = strip_html(page)
    if len(body) < 400:
        raise ValueError("page has almost no text (JavaScript-rendered)")
    return _doc(url, body=body)


def fetch_jd(url: str) -> str:
    parts = urllib.parse.urlparse(url)
    for pattern, handler in HANDLERS:
        if re.search(pattern, parts.netloc):
            return handler(url, parts)
    page = _fetch(url)
    for handler in (greenhouse_embedded, jsonld):
        try:
            return handler(url, parts, page) if handler is greenhouse_embedded \
                else handler(url, page)
        except ValueError:
            continue
    return raw_html(url, page)


def main() -> int:
    ap = argparse.ArgumentParser(description="Fetch a job posting as plain text.")
    ap.add_argument("url")
    ap.add_argument("--out", help="write here instead of stdout")
    args = ap.parse_args()

    try:
        text = fetch_jd(args.url)
    except (urllib.error.HTTPError, urllib.error.URLError, ValueError, KeyError) as e:
        print(f"could not extract a JD: {e}", file=sys.stderr)
        print("Paste the posting text instead; the loop works the same either way.",
              file=sys.stderr)
        return 1

    if args.out:
        with open(args.out, "w") as f:
            f.write(text)
        print(f"wrote {args.out} ({len(text)} chars)")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
