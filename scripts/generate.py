#!/usr/bin/env python3
"""
Generate the mechanical artifacts for one already fetched job folder.

    python scripts/generate.py --job "<folder>" --keep rite,satven,... \
        --prefer systems_ml,languages,infrastructure,data \
        --coursework "Data Structures & Algorithms, ..."

Runs skill selection against the posting, cuts and writes the resume, builds the
question sheet, DRAFTS the cover letter from the entries the cut kept, and writes the
outreach draft. It does NOT gate: that is a separate step by design, so nothing here
can present its own output as checked. The letter it writes is a draft to edit on the
queue page, not a finished one.

Identical cuts are reused rather than re-derived. Two postings that classify the same
way produce the same resume, and manufacturing a difference to look tailored is
worse than sharing one: it is the same document with noise added. This records the
sha of each rendered resume so folders sharing a render can be named.
"""
import argparse
import hashlib
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def run(argv, **kw):
    proc = subprocess.run([sys.executable] + argv, capture_output=True, text=True,
                          cwd=ROOT, **kw)
    if proc.returncode != 0:
        raise SystemExit(f"{argv[0]} failed:\n{proc.stderr.strip()[:600]}")
    return proc.stdout


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--job", required=True)
    ap.add_argument("--keep", help="entry ids to keep, for reproducing a decision")
    ap.add_argument("--rank", help="relevance order; entries are placed first to the "
                                   "largest set that holds one page, then skills "
                                   "fill what is left")
    ap.add_argument("--prefer", required=True, help="group order for the fill")
    ap.add_argument("--coursework", required=True)
    ap.add_argument("--primary", required=True, help="primary tag, for the record")
    ap.add_argument("--secondary", default="", help="secondary tag, for the record")
    ap.add_argument("--addressee", default="", help="a real name beats a salutation")
    args = ap.parse_args()

    import application
    import cover_letter
    job = application.Job(args.job)
    if not os.path.exists(job.jd):
        raise SystemExit(f"no posting in {job.rel(job.dir)}; fetch it first")
    # The employer's cap, checked again here. run_cohort stops a folder being
    # created; this stops one that already exists from being generated into, which
    # is the case a hand run or a restored folder produces.
    record = job.read_record()
    capped = application.cap_refusal(record.get("company"), folder=job.name)
    if capped:
        raise SystemExit(f"company-cap: {capped}. Close or delete one before "
                         f"generating {job.name}.")

    import select_skills
    import cut_resume
    if args.rank:
        # Entries first, then skills. Both consume the same page, and padding the
        # keyword line before placing entries cost an entire Technologies section on
        # rank mlcompiler,hackmarket,technologies,cris,homeability.
        bank = select_skills.load_portfolio().get("skills_bank", [])
        jd_text = open(job.jd, encoding="utf-8").read()
        keep, count, ordered, hit = select_skills.plan(
            bank, jd_text, [r.strip() for r in args.rank.split(",") if r.strip()],
            cut_resume.load_cut_config(),
            prefer=[g.strip() for g in args.prefer.split(",") if g.strip()])
        keep_arg = ",".join(sorted(keep))
        emitted, _trace = select_skills.emit(ordered, hit, count)
        skills = select_skills.render_line(emitted, False)
    else:
        keep_arg = args.keep
        skills = run([os.path.join(ROOT, "scripts", "select_skills.py"),
                      "--job", args.job, "--keep", keep_arg,
                      "--prefer", args.prefer]).strip()
    run([os.path.join(ROOT, "scripts", "cut_resume.py"),
         "--keep", keep_arg, "--skills", skills,
         "--coursework", args.coursework, "--out", job.resume_tex])
    run([os.path.join(ROOT, "scripts", "application_questions.py"), "--job", args.job])
    # A letter for a form with no letter field is work nobody asked for, and a
    # scaffold left in the folder makes the gate refuse forever for a letter that
    # was never wanted. Where the board SAYS no, none is written and the reason goes
    # on the record; where the board cannot be read, one is scaffolded, because a
    # missing letter costs more than an unused one.
    record = job.read_record()
    record.setdefault("resume", {})
    record["resume"]["kept"] = [k.strip() for k in keep_arg.split(",")]
    record["resume"]["coursework_selected"] = [c.strip() for c in
                                               args.coursework.split(",")]
    record["classification"] = {"primary": args.primary,
                                "secondary": args.secondary or None}
    record["resume"]["skills_line"] = skills.split("}", 1)[-1].strip()
    record["resume"]["cut_sha"] = hashlib.sha256(
        open(job.resume_tex, "rb").read()).hexdigest()[:12]
    job.write_record(record)

    # THE LETTER IS DRAFTED FROM THE CUT, so the cut has to be on the
    # record before this runs. It used to be drafted first, which meant
    # draft_paragraphs read an empty `kept`, fell back to a single entry,
    # and produced a 216 word letter that the gate refused. Every folder in
    # a batch failed the same way and each looked like its own problem.
    accepted = (job.read_record().get("cover_letter") or {}).get("accepted_by_form")
    if accepted is False:
        if os.path.exists(job.cover_tex):
            os.remove(job.cover_tex)
    else:
        if not os.path.exists(job.cover_tex):
            cover_letter.scaffold(job, addressee=args.addressee or None)
        # A DRAFT, not a skeleton. Leaving a scaffold behind means every folder
        # arrives at the gate refused and waits for prose, which is fine for one
        # folder and useless for twelve. The draft is assembled from the master's
        # own bullets for the entries THIS cut kept, so it cannot claim anything the
        # resume does not, and it is a draft: it goes in the queue page's boxes to
        # be edited. A letter that already has words in it is never overwritten.
        if cover_letter.word_count(job.cover_tex) < cover_letter.SCAFFOLD_FLOOR:
            cover_letter.write_body(job, cover_letter.draft_paragraphs(job))



    run([os.path.join(ROOT, "scripts", "outreach.py"), "--job", args.job])
    print(f"{job.name}")
    print(f"    cut sha {record['resume']['cut_sha']}  keep {keep_arg}")
    words = (cover_letter.word_count(job.cover_tex)
             if os.path.exists(job.cover_tex) else 0)
    print(f"    letter  " + ("none, the form does not take one" if not words
                             else f"drafted, {words} words, edit on `make queue`"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
