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
FIX = os.path.join(HERE, "fixtures")

EN_DASH = "\u2013"
E_ACUTE = "\u00e9"
PRAGMA = "writing-" + "lint:"          # assembled so this file has no live pragma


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

    # --- placeholder-marker: mini repo, CONFIRM in a resume data file ------
    write("placeholder/resumes/Acme_SWE.yaml", (
        "name: Test Candidate\n"
        "experience:\n"
        "  - org: Acme\n"
        "    role: CONFIRM exact title\n"
        "    bullets:\n"
        "      - Built a thing that worked.\n"
    ))

    # --- not-ready-entry: mini repo, flagged entry rendered onto a resume --
    write("not_ready/content/portfolio.yaml", (
        "experience:\n"
        "  - id: rite\n"
        "    org: Rite Software Solutions\n"
        "    bullets:\n"
        "      default:\n"
        "        - \"AWAITING WRITE-UP: replace with real bullets.\"\n"
    ))
    write("not_ready/resumes/Acme_SWE.yaml", (
        "name: Test Candidate\n"
        "experience:\n"
        "  - org: Rite Software Solutions\n"
        "    role: Software Engineering Intern\n"
        "    bullets:\n"
        "      - Did work that has not been written up yet.\n"
    ))

    # --- font-floor: mini repo with its own config naming two sites --------
    write("font_floor/writing-rules.toml", (
        "[meta]\n"
        'updated = "2026-08-10"\n'
        "\n"
        "[font]\n"
        "floor_pt = 10\n"
        'files = ["templates/resume.typ"]\n'
        "\n"
        "[[font.sub_floor_sites]]\n"
        'file = "templates/resume.typ"\n'
        "line = 4\n"
        "size_pt = 9\n"
        'dated = "2026-08-10"\n'
        'reason = "named accent one"\n'
        "\n"
        "[[font.sub_floor_sites]]\n"
        'file = "templates/resume.typ"\n'
        "line = 5\n"
        "size_pt = 9\n"
        'dated = "2026-08-10"\n'
        'reason = "named accent two"\n'
    ))
    write("font_floor/templates/resume.typ", (
        "// font floor fixture\n"
        '#set text(font: "New Computer Modern", size: 10pt)\n'
        "\n"
        "#text(size: 9pt)[named accent one]\n"
        "#text(size: 9pt)[named accent two]\n"
        "#text(size: 8pt)[third site, not named, must fail]\n"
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

    # --- typst-markup-shorthand: comment line must NOT fire, markup line must --
    write("markup_shorthand/writing-rules.toml", (
        "[meta]\n"
        'updated = "2026-08-10"\n'
        "\n"
        "[markup]\n"
        'files = ["templates/resume.typ"]\n'
        'shorthands = ["--", "...", "~"]\n'
    ))
    write("markup_shorthand/templates/resume.typ", (
        "// section rule ---- and a --root flag, both inside a comment\n"
        '#set text(font: "New Computer Modern", size: 10pt)\n'
        "#text[a -- b]\n"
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

    # --- PDF fixtures: source data, rendered by the negative control run ---
    base = (
        "name: Test Candidate\n"
        "contact:\n"
        "  email: test@example.com\n"
        "education:\n"
        "  school: Test University\n"
        "  degree: BS Computer Science\n"
        "  grad: June 2028\n"
        "  location: Somewhere, CA\n"
        "projects:\n"
    )
    filler = lambda n, start=1: "".join(
        f"      - \"Bullet {i} carries enough words to occupy a full line of the "
        f"rendered page so the fill measurement has something to measure here.\"\n"
        for i in range(start, start + n))

    # Every count below is sized against [cut] target_fill, because a fixture that
    # holds one violation must not trip the fill floor as its second. They were
    # resized on 2026-08-12 when the floor was calibrated from 0.90 to 0.932; each
    # measured value here was read off the rendered fixture, not estimated.
    # One bullet is worth about 3.13 points of fill in this template.
    #
    # 26 bullets measures 93.79% and 27 measures 96.9%, so 27 clears the floor with
    # room for the floor to move again before this needs another look.
    write("pdf/dash.yaml", base + (
        "  - name: Dash Project\n"
        "    bullets:\n"
        f"      - \"Ran the sweep Tue{EN_DASH}Thu and reported the result.\"\n"
        + filler(26, 2)
    ))
    write("pdf/unknown.yaml", base + (
        "  - name: Unknown Project\n"
        "    bullets:\n"
        f"      - \"Worked at a caf{E_ACUTE} on the pipeline and shipped it.\"\n"
        + filler(26, 2)
    ))
    # Two pages AND a filled second page. The fixture must violate the page count
    # and nothing else, so it cannot be allowed to trip the fill floor as well.
    # 58 bullets measures 91.4% on the final page and now sits under the floor,
    # 59 measures 94.5%, 60 measures 97.7%, 62 spills to a third page.
    write("pdf/twopage.yaml", base + (
        "  - name: Overflowing Project\n"
        "    bullets:\n" + filler(60)
    ))
    # 25 bullets measures 92.4% and now sits under the floor; 26 measures 95.5% and
    # 27 measures 98.6%. The clean control has to pass every rule including the fill
    # floor, or "clean" would only mean "clean of the rules that existed before".
    write("pdf/clean.yaml", base + (
        "  - name: Clean Project\n"
        "    bullets:\n" + filler(27)
    ))
    write("pdf/underfill.yaml", base + (
        "  - name: Underfilled Project\n"
        "    bullets:\n"
        "      - \"One bullet, which leaves the page about six sevenths empty.\"\n"
    ))

    print(f"fixtures written under {FIX}")


if __name__ == "__main__":
    main()
