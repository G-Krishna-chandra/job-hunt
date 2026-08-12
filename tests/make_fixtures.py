#!/usr/bin/env python3
"""
Regenerate tests/fixtures/. Run when a fixture needs to change.

Fixtures are generated rather than hand typed so the exact codepoints and the
exact character counts are guaranteed. A cap fixture that is 299 characters
because an editor trimmed a space would silently stop testing the cap.

Each fixture holds exactly ONE violation, on the line recorded in
tests/negative_control.py.

This file is itself linted, so violation material is written as escapes, and the
two lines that genuinely need a banned word carry a pragma. The pragma token is
assembled at runtime so this source does not contain a parseable pragma of its
own while still writing one into the fixture.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FIX = os.path.join(HERE, "fixtures")

EN_DASH = "\u2013"
E_ACUTE = "\u00e9"
PRAGMA = "writing-" + "lint:"          # assembled so this file has no live pragma


def tex_doc(body):
    """A one section document carrying `body`, under the master's own preamble.

    Borrowed rather than written out, so a fixture renders under the same font,
    encoding, and geometry as a real resume. A fixture with a preamble of its own
    would measure a document this repo never produces, and the fill floor is
    calibrated against the master's geometry.
    """
    master = open(os.path.join(ROOT, "templates", "master-resume.tex"),
                  encoding="utf-8").read()
    preamble = master.split("\\begin{document}")[0]
    return (preamble
            + "\\begin{document}\n"
            + "\\section{Fixture}\n"
            + "\\begin{onecolentry}\n\\begin{highlights}\n"
            + body
            + "\\end{highlights}\n\\end{onecolentry}\n"
            + "\\end{document}\n")


def write(rel, text):
    path = os.path.join(FIX, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def main():
    os.makedirs(FIX, exist_ok=True)

    # --- clean control: must pass -----------------------------------------
    write("clean.md", (
        "# Clean fixture\n"
        "\n"
        "This file is plain ASCII. Ranges use hyphens like Tue-Thu and 5-7 days.\n"
        "It exists so a run that fires on everything is distinguishable from a\n"
        "run that works.\n"
    ))

    # --- banned-codepoint: one EN DASH on line 3 ---------------------------
    write("banned_codepoint.md", (
        "# Banned codepoint fixture\n"
        "\n"
        f"Send Tue{EN_DASH}Thu in the morning.\n"
        "The line above holds one EN DASH and nothing else is wrong.\n"
    ))

    # --- unknown-non-ascii: one U+00E9 on line 3 ---------------------------
    write("unknown_non_ascii.md", (
        "# Unknown non-ASCII fixture\n"
        "\n"
        f"A caf{E_ACUTE} is not on the allowlist.\n"
        "U+00E9 is neither banned nor allowed, so it must be reported as unknown.\n"
    ))

    # --- banned-word: one banned adjective on line 3 -----------------------
    write("banned_word.md", (
        "# Banned word fixture\n"
        "\n"
        "The system is robust under load.\n"   # writing-lint: allow=banned-word reason="writes the banned-word fixture"
        "That adjective is on the banned list.\n"
    ))

    # --- pragma-missing-reason: pragma without reason on line 3 ------------
    write("pragma_missing_reason.md", (
        "# Pragma without a reason\n"
        "\n"
        f"This line is suppressed with no justification. {PRAGMA} allow=banned-word\n"
        "A pragma with no reason is itself a violation.\n"
    ))

    # --- pragma narrowness: line 3 suppressed, line 4 still fails ----------
    write("pragma_narrow.md", (
        "# Pragma covers its own line only\n"
        "\n"
        f"This line says robust. {PRAGMA} allow=banned-word reason=\"proves the pragma works\"\n"   # writing-lint: allow=banned-word reason="writes the pragma narrowness fixture"
        "This line says robust too and must still fail.\n"   # writing-lint: allow=banned-word reason="writes the pragma narrowness fixture"
    ))

    # --- char-cap: heading declares 300, body is 301 ------------------------
    body_301 = ("Hi there, this is a connection note written to sit exactly one "
                "character over the declared cap so the check has something to "
                "catch. It is padded with ordinary words and nothing else is "
                "wrong with it at all, no dashes and no banned words here ok")
    body_301 = body_301 + "." * (301 - len(body_301))
    assert len(body_301) == 301, len(body_301)
    write("cap_over.md", (
        "# Cap fixture\n"
        "\n"
        "## LinkedIn connection note (300 char cap)\n"
        f"{body_301}\n"
    ))

    body_300 = body_301[:300]
    assert len(body_300) == 300
    write("cap_exact.md", (
        "# Cap boundary fixture, exactly at the cap, must pass\n"
        "\n"
        "## LinkedIn connection note (300 char cap)\n"
        f"{body_300}\n"
    ))

    # --- placeholder-marker: mini repo, CONFIRM in a tailored resume -------
    # Each mini repo below carries the config it needs. Without one it inherits the
    # canonical config, whose reframe vocabulary sources do not exist inside a
    # fixture root, so every word in the fixture would be reported as introduced and
    # the fixture would hold twenty violations instead of one.
    write("placeholder/writing-rules.toml", (
        "[meta]\n"
        'updated = "2026-08-12"\n'
        "\n"
        "[artifacts]\n"
        'resume_data_glob = "resumes/*.tex"\n'
        'placeholder_markers = ["CONFIRM", "AWAITING WRITE-UP"]\n'
    ))
    write("placeholder/resumes/Acme_SWE.tex", (
        "%% ENTRY: acme\n"
        "\\textbf{Software Engineer}, \\textbf{Acme}\n"
        "\\item CONFIRM exact title before sending this.\n"
        "%% END ENTRY: acme\n"
    ))

    # --- not-ready-entry: mini repo, flagged entry kept in a tailored cut ---
    write("not_ready/writing-rules.toml", (
        "[meta]\n"
        'updated = "2026-08-12"\n'
        "\n"
        "[artifacts]\n"
        'resume_data_glob = "resumes/*.tex"\n'
        'portfolio = "content/portfolio.yaml"\n'
        'not_ready_marker = "AWAITING WRITE-UP"\n'
    ))
    write("not_ready/content/portfolio.yaml", (
        "experience:\n"
        "  - id: rite\n"
        "    org: Rite Software Solutions\n"
        "    bullets:\n"
        "      default:\n"
        "        - \"AWAITING WRITE-UP: replace with real bullets.\"\n"
    ))
    write("not_ready/resumes/Acme_SWE.tex", (
        "%% ENTRY: mlcompiler\n"
        "\\item A project that is written up and may be sent.\n"
        "%% END ENTRY: mlcompiler\n"
        "%% ENTRY: rite\n"
        "\\item Did work that has not been written up yet.\n"
        "%% END ENTRY: rite\n"
    ))

    # --- skill-provenance: a skill the portfolio does not evidence --------------
    # Line 2 emits a skill whose used_in names a real entry and must pass. Line 3
    # emits one whose used_in is empty, which is the anti-stuffing case: it is IN
    # the bank, so reframe-vocabulary permits it, and only provenance catches it.
    write("skill_provenance/writing-rules.toml", (
        "[meta]\n"
        'updated = "2026-08-12"\n'
        "\n"
        "[skills]\n"
        'bank = "skills_bank"\n'
        "\n"
        "[artifacts]\n"
        'resume_data_glob = "resumes/*.tex"\n'
        'portfolio = "content/portfolio.yaml"\n'
    ))
    write("skill_provenance/content/portfolio.yaml", (
        "skills_bank:\n"
        '  - { name: "Metal", used_in: [mlcompiler] }\n'
        '  - { name: "Kubernetes", used_in: [] }\n'
    ))
    write("skill_provenance/resumes/tailored.tex", (
        "%% ENTRY: technologies\n"
        "\\textbf{Languages, Technologies \\& Frameworks:} Metal\n"
        "\\textbf{Languages, Technologies \\& Frameworks:} Kubernetes\n"
        "%% END ENTRY: technologies\n"
    ))

    # --- followup-window: sent, with a follow-up outside the window -----------
    # The first record is sent with a follow-up 6 days out and must pass. The
    # second is sent with one 20 days out and must fail. A third is unsent with no
    # follow-up at all and must pass, because a follow-up date before a send is
    # meaningless rather than late.
    write("followup/writing-rules.toml", (
        "[meta]\n"
        'updated = "2026-08-12"\n'
        "\n"
        "[outreach]\n"
        "followup_min_days = 5\n"
        "followup_max_days = 7\n"
        "\n"
        "[job_folder]\n"
        'root = "job-content"\n'
        'record = "application.json"\n'
    ))
    write("followup/job-content/Good - Engineer/application.json",
          '{\n  "sent_at": "2026-08-01",\n'
          '  "outreach": { "followup_date": "2026-08-07", "targets": [] }\n}\n')
    write("followup/job-content/Late - Engineer/application.json",
          '{\n  "sent_at": "2026-08-01",\n'
          '  "outreach": { "followup_date": "2026-08-21", "targets": [] }\n}\n')
    write("followup/job-content/Unsent - Engineer/application.json",
          '{\n  "sent_at": null,\n'
          '  "outreach": { "followup_date": null, "targets": [] }\n}\n')

    # --- contact-verification: a target with no provenance on its address ------
    # The first target is labelled and must pass; the second has no verification
    # field, which is the case where a guess sits in a table looking confirmed.
    write("verification/writing-rules.toml", (
        "[meta]\n"
        'updated = "2026-08-12"\n'
        "\n"
        "[outreach]\n"
        'verification_values = ["confirmed", "unverified guess"]\n'
        "\n"
        "[job_folder]\n"
        'root = "job-content"\n'
        'record = "application.json"\n'
    ))
    write("verification/job-content/Probe - Engineer/application.json",
          '{\n  "outreach": { "targets": [\n'
          '    { "name": "Real Person", "email": "a@b.com", "verification": "confirmed" },\n'
          '    { "name": "Guessed Person", "email": "c@d.com" }\n'
          '  ] }\n}\n')

    # --- letter-resume-consistency: the Dynamo Docker case, reproduced ----------
    # The letter names two bank skills. Metal is on the resume's Technologies line
    # and must not fire. Docker is not, which is exactly the contradiction found in
    # the real Dynamo folder: the letter cited Docker as the adjacent evidence for
    # not having Kubernetes while the tailored line had dropped Docker to fit.
    write("letter_consistency/writing-rules.toml", (
        "[meta]\n"
        'updated = "2026-08-12"\n'
        "\n"
        "[skills]\n"
        'bank = "skills_bank"\n'
        "\n"
        "[artifacts]\n"
        'portfolio = "content/portfolio.yaml"\n'
        'resume_data_glob = "job-content/*/resume.tex"\n'
        "\n"
        "[job_folder]\n"
        'root = "job-content"\n'
        'resume_tex = "resume.tex"\n'
        'cover_tex = "letter.tex"\n'
    ))
    write("letter_consistency/content/portfolio.yaml", (
        "skills_bank:\n"
        '  - { name: "Metal", used_in: [mlcompiler] }\n'
        '  - { name: "Docker", used_in: [rite] }\n'
    ))
    write("letter_consistency/job-content/Probe - Engineer/resume.tex", (
        "\\textbf{Languages, Technologies \\& Frameworks:} Metal\n"
    ))
    write("letter_consistency/job-content/Probe - Engineer/letter.tex", (
        "%% BODY START\n"
        "I wrote Metal compute kernels for the quantized matmul path.\n"
        "My container experience is Docker rather than anything orchestrated.\n"
        "%% BODY END\n"
    ))

    # --- acronym-expansion: the live case, reproduced --------------------------
    # The posting says "Data-AML-Engine Orchestration" and never writes AML out.
    # Line 2 reproduces the acronym verbatim and must not fire. Line 3 expands it
    # into "Applied Machine Learning", which is what went into two real letters.
    # Line 4 writes "Model as a Service", which the posting DOES expand, so it must
    # not fire either: that is the branch that keeps the rule from banning every
    # expansion rather than the invented ones.
    write("acronym/writing-rules.toml", (
        "[meta]\n"
        'updated = "2026-08-12"\n'
        "\n"
        "[job_folder]\n"
        'root = "job-content"\n'
        'cover_tex = "letter.tex"\n'
        "\n"
        "[reframe]\n"
        'cover_letter_glob = "job-content/*/letter.tex"\n'
        'cover_letter_extra_source = "job-description.md"\n'
    ))
    write("acronym/job-content/Probe - Engineer/job-description.md", (
        "The Data-AML-Engine Orchestration team builds serving infrastructure.\n"
        "We offer MaaS, or Model as a Service, to downstream users.\n"
    ))
    write("acronym/job-content/Probe - Engineer/letter.tex", (
        "%% BODY START\n"
        "I am applying to the Data-AML-Engine Orchestration team.\n"
        "I have followed the Applied Machine Learning group for a while.\n"
        "Your Model as a Service offering is the part I find most interesting.\n"
        "%% BODY END\n"
    ))

    # --- path safety: a job name carrying every character that breaks a shell --
    # Not a mini repo for the linter. tests/path_control.py drives the real cutter,
    # the real renderer, and the real gate against this name. A comma, an
    # apostrophe, parentheses, and an ampersand all appear in real company and role
    # names, and naive interpolation breaks on each of them silently.
    write("job_paths/name.txt",
          "Acme Robotics & Co. - Software Engineer, Systems (Fall 2026), the user's Team\n")

    # --- font-floor: mini repo with its own config naming two sites --------
    write("font_floor/writing-rules.toml", (
        "[meta]\n"
        'updated = "2026-08-12"\n'
        "\n"
        "[font]\n"
        "floor_pt = 10\n"
        'files = ["templates/master-resume.tex"]\n'
        "\n"
        "[[font.sub_floor_sites]]\n"
        'file = "templates/master-resume.tex"\n'
        "line = 4\n"
        "size_pt = 9\n"
        'dated = "2026-08-12"\n'
        'reason = "named accent one"\n'
        "\n"
        "[[font.sub_floor_sites]]\n"
        'file = "templates/master-resume.tex"\n'
        "line = 5\n"
        "size_pt = 9\n"
        'reason = "named accent two"\n'
        'dated = "2026-08-12"\n'
    ))
    write("font_floor/templates/master-resume.tex", (
        "% font floor fixture\n"
        "\\documentclass[10pt, letterpaper]{article}\n"
        "\n"
        "\\fontsize{9 pt}{9 pt}\\selectfont named accent one\n"
        "\\fontsize{9pt}{9pt}\\selectfont named accent two\n"
        "\\fontsize{8 pt}{8 pt}\\selectfont third site, not named, must fail\n"
    ))

    # --- internal-only-tracked: key present on line 4 ----------------------
    write("internal_only/content/entry.yaml", (
        "projects:\n"
        "  - id: example\n"
        "    name: Example\n"
        "    internal_only:\n"
        "      note: this must never sit in a tracked file\n"
    ))

    # --- orphan-rule-file: generation_rules with no entry point pointer ----
    write("orphan/CLAUDE.md", (
        "# Entry point\n"
        "\n"
        "This entry point references nothing, which is the defect.\n"
    ))
    write("orphan/content/rules.yaml", (
        "# a rule file nobody points at\n"
        "generation_rules:\n"
        "  - Never state a metric that is not in the metrics block.\n"
    ))

    # --- tex-markup-shorthand: comment and href URL must NOT fire, body text must --
    write("tex_markup/writing-rules.toml", (
        "[meta]\n"
        'updated = "2026-08-12"\n'
        "\n"
        "[tex_markup]\n"
        'files = ["resume.tex"]\n'
        'shorthands = ["--"]\n'
    ))
    write("tex_markup/resume.tex", (
        "% entry marker ---- and a --root flag, both inside a TeX comment\n"
        "\\href{https://example.com/a--b}{Link label carrying no shorthand}\n"
        "\\item Built a Python -- Flask pipeline that shipped.\n"
    ))

    # --- stale-citation: config cites a line that no longer says that ----------
    write("stale_citation/CLAUDE.md", (
        "# Entry point\n"
        "This line has been rewritten since the citation was recorded.\n"
    ))
    write("stale_citation/writing-rules.toml", (
        "[meta]\n"
        'updated = "2026-08-10"\n'
        "\n"
        "[[rules]]\n"
        'id = "banned-word"\n'
        'status = "enforced"\n'
        'title = "a rule whose citation has gone stale"\n'
        "sources = [\n"
        '  { file = "CLAUDE.md", line = 2, quote = "text that is no longer on that line" },\n'
        "]\n"
    ))

    # --- reframe-vocabulary: a technology the master never mentions -----------
    write("reframe/writing-rules.toml", (
        "[meta]\n"
        'updated = "2026-08-11"\n'
        "\n"
        "[reframe]\n"
        'tailored_glob = "resumes/*.tex"\n'
        'vocabulary_sources = ["master.tex"]\n'
    ))
    write("reframe/master.tex", (
        "% master vocabulary\n"
        "\\item Built the serving stack in Rust and benchmarked continuous batching "
        "on a cluster.\n"
    ))
    write("reframe/resumes/tailored.tex", (
        "% line 2 reorders master words only, which reframing allows\n"
        "\\item Benchmarked continuous batching in a Rust serving stack.\n"
        "\\item Built the serving stack on Kubernetes.\n"
    ))

    # --- cover letter: vocabulary widened by the posting, and only by it -------
    # Line 3 names a framework that is in neither the master nor the posting and
    # must fail. Line 2 uses "Dynamo", which appears ONLY in the posting beside it,
    # and must pass: that is the widening this scope exists for, and without the
    # passing line the fixture would prove only that the check fires on everything.
    write("cover_letter/writing-rules.toml", (
        "[meta]\n"
        'updated = "2026-08-12"\n'
        "\n"
        "[cover_letter]\n"
        "min_words = 3\n"
        "max_words = 400\n"
        "\n"
        "[reframe]\n"
        'cover_letter_glob = "job-content/*/letter.tex"\n'
        'cover_letter_extra_source = "job-description.md"\n'
        'vocabulary_sources = ["master.tex"]\n'
    ))
    write("cover_letter/master.tex", (
        "% master vocabulary. Wide enough that ordinary connecting words are not\n"
        "% themselves findings, or the fixture would hold six violations and prove\n"
        "% nothing about the one it is for.\n"
        "\\item I built the serving stack on a cluster and also benchmarked "
        "continuous batching.\n"
    ))
    write("cover_letter/job-content/Probe - Engineer/job-description.md", (
        "We are hiring for Dynamo, our distributed inference platform.\n"
    ))
    write("cover_letter/job-content/Probe - Engineer/letter.tex", (
        "%% BODY START\n"
        "I benchmarked continuous batching on the Dynamo serving stack.\n"
        "I also built the stack on Kubernetes.\n"
        "%% BODY END\n"
    ))

    # --- cover-letter-length: body outside the configured range ---------------
    write("cover_letter_length/writing-rules.toml", (
        "[meta]\n"
        'updated = "2026-08-12"\n'
        "\n"
        "[cover_letter]\n"
        "min_words = 250\n"
        "max_words = 350\n"
        "\n"
        "[reframe]\n"
        'cover_letter_glob = "job-content/*/letter.tex"\n'
    ))
    write("cover_letter_length/job-content/Probe - Engineer/letter.tex", (
        "%% BODY START\n"
        "Far too short to carry a metric with the conditions it was measured under.\n"
        "%% BODY END\n"
    ))

    # --- PDF fixtures: .tex sources, rendered by the negative control run ---
    # Built from the master's own preamble, so a fixture renders under the same
    # font, encoding, and geometry as a real resume. A fixture with its own
    # preamble would measure a document this repo never produces, and the fill
    # floor is calibrated against the master's geometry.
    filler = lambda n, start=1: "".join(
        f"    \\item Bullet {i} carries enough words to occupy a full line of the "
        f"rendered page so the fill measurement has something to measure here.\n"
        for i in range(start, start + n))

    # Every count below is sized against [cut] target_fill, because a fixture that
    # holds one violation must not trip the fill floor as its second. Each value was
    # read off the rendered fixture, not estimated. Under this preamble one bullet is
    # worth about 4.06 points of fill, and 25 bullets spill to a second page.
    #
    # 24 bullets measures 97.97% on one page. 23 would measure about 93.9%, which
    # clears the floor by less than a bullet, so 24 is the count with room in it.
    write("pdf/dash.tex", tex_doc(
        f"    \\item Ran the sweep Tue{EN_DASH}Thu and reported the result.\n"
        + filler(23, 2)))
    write("pdf/unknown.tex", tex_doc(
        f"    \\item Worked at a caf{E_ACUTE} on the pipeline and shipped it.\n"
        + filler(23, 2)))
    # Two pages AND a filled second page. The fixture must violate the page count
    # and nothing else, so it cannot be allowed to trip the fill floor as well.
    # 48 measures 92.97% and would sit under the floor, 49 measures 97.03%.
    write("pdf/twopage.tex", tex_doc(filler(49)))
    # The clean control has to pass every rule including the fill floor, or "clean"
    # would only mean "clean of the rules that existed before".
    write("pdf/clean.tex", tex_doc(filler(24)))
    write("pdf/underfill.tex", tex_doc(
        "    \\item One bullet, which leaves the page almost entirely empty.\n"))


    print(f"fixtures written under {FIX}")


if __name__ == "__main__":
    main()
