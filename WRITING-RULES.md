# Writing rules manifest

Generated from `writing-rules.toml` by `scripts/lint_writing.py --manifest`. Do not hand edit: hand maintaining this file would reintroduce the drift the config exists to remove.

Config last updated 2026-08-12. 21 rules enforced, 14 declared and not enforced.

## Enforced

| Rule id | Rule | Enforced by | Stated in |
|---|---|---|---|
| `banned-codepoint` | No banned punctuation codepoints in source | `lint_writing.py` | collapsed 2026-08-10 from CLAUDE.md:13, outreach/playbook.md:44-45, content/rite-internship.yaml:20; those three now point here |
| `unknown-non-ascii` | Non-ASCII that is neither banned nor allowlisted fails | `lint_writing.py` | derived from the CLAUDE.md:12 scope sentence |
| `pdf-banned-codepoint` | No banned codepoints in rendered PDF text | `lint_writing.py` | the punctuation rule applied to rendered output |
| `pdf-unknown-non-ascii` | Non-ASCII in rendered PDF text must be on the PDF allowlist | `lint_writing.py` | derived |
| `char-cap` | Blocks under a heading declaring a character cap must fit it | `lint_writing.py` | collapsed 2026-08-10 from outreach/playbook.md:46-47; caps are now declared per heading |
| `banned-word` | No banned adjectives, listed once under Banned words below | `lint_writing.py` | collapsed 2026-08-10 from content/rite-internship.yaml:19 |
| `pragma-missing-reason` | A writing-lint pragma must carry a reason | `lint_writing.py` | derived from the pragma design |
| `placeholder-marker` | No CONFIRM or unresolved marker survives into a generated artifact | `lint_writing.py` | `CLAUDE.md:66` |
| `not-ready-entry` | An entry flagged not ready must not render onto a resume | `lint_writing.py` | `content/portfolio.yaml:9` |
| `resume-one-page` | A rendered resume is one page | `lint_writing.py` | `CLAUDE.md:130`, `.claude/commands/apply.md:31` |
| `reframe-vocabulary` | A tailored resume's vocabulary is a subset of the master's | `lint_writing.py` | reframing is permitted and bounded; enforce it rather than promise it |
| `resume-page-fill` | The final page is filled to the floor, not merely within the ceiling | `lint_writing.py` | measured, not stated: resume-one-page was half the requirement. A ceiling with no floor catches overflow and is blind to a quarter-empty page. |
| `font-floor` | Body text is at least 10pt, sub floor accents named here only | `lint_writing.py` | `templates/master-resume.tex:6`, the floor itself now lives in [font] floor_pt in this file; the CLAUDE.md prose was removed when the resume source moved to .tex |
| `internal-only-tracked` | No tracked file contains an internal_only key | `lint_writing.py` | `content/rite-internship.yaml:21` |
| `orphan-rule-file` | A file declaring generation rules must be referenced from an entry point | `lint_writing.py` | derived from content/rite-internship.yaml being unreferenced |
| `stale-citation` | Every manifest citation still resolves to the text it quotes | `lint_writing.py` | measured, not stated: 19 citations went stale in Phase 2 when collapsing the rules shifted line numbers |
| `unregistered-artifact` | Every file a run produces is in the artifact registry | `apply_gate.py` | measured, not stated: nothing prevented a future artifact from being born ungated |
| `stale-artifact` | The artifact linted is the one just rendered | `apply_gate.py` | measured, not stated: linting a previous run's PDF while the fresh one is dirty |
| `template-identity` | The master a tailored resume was cut from is the committed master | `apply_gate.py` | retargeted 2026-08-12 from templates/resume.typ to templates/master-resume.tex |
| `linter-error-is-refusal` | Linter exit 2 refuses the run rather than passing it | `apply_gate.py` | a green exit code from a tool that never ran its checks |
| `tex-markup-shorthand` | No transformable shorthand in .tex body text | `lint_writing.py` | measured 2026-08-12, tests/characterize_tex.py; it was declared and unenforced from 2026-08-11 while the premise was unmeasured |

- **`banned-codepoint`**: Three prose statements with three different scopes collapsed into this file. The narrowest of them banned only the em dash, which is why four en dashes survived an earlier cleanup.
- **`pdf-banned-codepoint`**: Separate claim from source cleanliness. Typesetting can substitute characters. This and the three rules below were unreachable on the .tex path from 2026-08-11 to 2026-08-12, recorded then as tex-pdf-unchecked, because no TeX engine was installed and nothing rendered the tailored .tex. pdflatex now renders it inside scripts/apply_gate.py and all four apply, so that entry is closed and gone.
- **`char-cap`**: The RESPEC notes measure 297 and 298 characters today. One of them was over the cap before it was fixed; the exact prior length is not recoverable from the current file and no figure for it is recorded here.
- **`banned-word`**: Suppressible per line with a writing-lint pragma carrying a reason. The pragma covers its own line only.
- **`placeholder-marker`**: The trailing question mark form of this rule is checked in resume data YAML only, not in prose, where question marks are ordinary.
- **`not-ready-entry`**: Retargeted 2026-08-12 onto the tailored .tex, matched by entry id against the portfolio's own ids. The rite entry was the only one carrying the marker, and it was stale: the write-up had landed in content/rite-internship.yaml and the master had been carrying its bullets for a day. Syncing the library to the master closed it, so the marker now flags only entries that genuinely have no write-up.
- **`reframe-vocabulary`**: Catches exactly one thing: a token that was not there before. It cannot catch a false claim assembled from words already present, a reordering that implies something untrue, or a figure moved from the project that earned it.
- **`resume-page-fill`**: Floor is [cut] target_fill, calibrated against every one page cut of the master rather than guessed. Measured as the last baseline on the final page against the text block, inferring the block from the first baseline and equal top and bottom margins. The scale tops out near 101.5, not 100: see the comment on [cut].
- **`internal-only-tracked`**: Was classified unenforceable in Phase 1. Moving the data to gitignored sidecars turned it into a one line check. The rule was in the wrong shape, not beyond checking.
- **`template-identity`**: The claim changed with the renderer and is weaker than it was. Under Typst
this asserted that content never reached .typ source, which is what made the markup
transform table safe for resume copy. The .tex master holds final wording AS markup,
so that guarantee is not available at any price and tex-markup-shorthand replaces it
by checking the copy directly. What remains is worth keeping on its own: a cut made
from an uncommitted master is an artifact the repo cannot reproduce.
- **`tex-markup-shorthand`**: Scoped to .tex body text with comments stripped and the URL argument of \href dropped. Measured rather than assumed by analogy: the ellipsis and the tilde transform under Typst and do not transform here, so both are absent from the list.

## Declared, not enforced

A rule stated and not checked should be visible as such rather than implied to be covered.

| Rule id | Rule | Stated in | Why it is not enforced |
|---|---|---|---|
| `outside-the-repo` | Any tool between a linted file and the recipient can reintroduce these characters | the boundary of what this repo can gate | Pasting an email body into a composer that applies autocorrect, an ATS that re-renders a resume, or a phone keyboard that substitutes an apostrophe, all sit outside anything here can check. The gate covers files in this repo and the PDFs it renders. It does not cover what happens after a file leaves. Naming that is the honest version of this manifest; implying full coverage is not. |
| `nbsp-capability` | A deliberate non breaking space costs nothing under pdfTeX, and cost the capability under Typst | consequence of banning U+00A0, recorded as a capability given up | This entry was true of Typst and is not true of pdfTeX, which is the kind of stale claim a measurement is for. Typst wrote a non breaking space as ~ and rendered it to U+00A0, so the template could not hold one at all. Measured 2026-08-12 by tests/characterize_tex.py: under pdfTeX a ~ is a non breaking space in the layout and extracts as an ordinary space, introducing no banned codepoint. So the capability is back, and the ban on U+00A0 no longer costs it. The entry stays because the rest of it still holds: poppler normalizes U+00A0 to a space while the stdlib extractor preserves it, so a pasted one is caught only by the stdlib extractor's conservatism. If authority for the PDF check ever moves to poppler, that stops being detected and nothing would announce it. |
| `not-x-its-y` | No "it's not X, it's Y" constructions | `CLAUDE.md:20` | Needs to separate the rhetorical frame from ordinary negation. The probe regex written during Phase 1 returned zero hits on a repo known to contain ordinary negations, so it was both leaky and blind. |
| `no-invented-metrics` | Never invent metrics | `CLAUDE.md:22`, `content/portfolio.yaml:20`, `content/rite-internship.yaml:11` | Cross checking numbers in a generated resume against source files collides with dates, phone digits, version numbers, and rewordings such as 4,000+ against 4000. |
| `bullet-shape` | Every resume bullet: strong verb, what you built, a concrete result, one line | `CLAUDE.md:25` | "One line" has no character definition and "concrete result" is semantic. |
| `email-length` | Outreach email is 4 to 6 sentences | `outreach/playbook.md:32` | Sentence splitting is unreliable on text containing URLs and abbreviations. |
| `authorship-verbs` | Do not use verbs implying hand authorship for agent built work | `content/rite-internship.yaml:90`, `content/rite-internship.yaml:330` | Scoped per entry, not global. content/portfolio.yaml:127 says the user hand wrote Metal kernels for MLcompiler, which is true. A global check would flag an accurate statement, and the cheapest way to green the run would be to delete something true. Enforcing per entry requires the generated artifact to record which portfolio entry each bullet came from, which it does not. |
| `metric-conditions` | Never state a metric without its conditions | content/rite-internship.yaml generation_rules | Requires understanding whether a sentence carries the conditions, which is semantic. |
| `do-not-claim` | Nothing from a do_not_claim block, including by implication | content/rite-internship.yaml generation_rules | Catching a claim made by implication is semantic. The blocks are enforced by being read, not by grep. |
| `evaluated-not-used` | Say evaluated, not used, for keywords listed evaluated_only | content/rite-internship.yaml generation_rules | Requires knowing which sense a keyword carries in a sentence. |
| `followup-window` | Set a follow-up date 5 to 7 days out | `CLAUDE.md:143` | Nothing in the repo records a send date, so the gap in jobs/tracker.csv is measured from the date a row was added rather than from a send. Enforcing it would mean inventing a field to satisfy a checker. Recording send dates is a product decision. |
| `tone` | Concise, direct, declarative, active voice | `CLAUDE.md:21` | Not mechanically checkable. |
| `no-auto-send` | Never auto-submit an application or auto-send an email | `CLAUDE.md:146`, `.claude/commands/apply.md:53` | A property of operator behaviour, not of file contents. |
| `honest-commits` | Never fake or backdate commit history | `CLAUDE.md:106` | A property of how commits are made, not of file contents. |

## Banned codepoints

| Codepoint | Name |
|---|---|
| U+2010 | HYPHEN |
| U+2011 | NON-BREAKING HYPHEN |
| U+2012 | FIGURE DASH |
| U+2013 | EN DASH |
| U+2014 | EM DASH |
| U+2015 | HORIZONTAL BAR |
| U+2212 | MINUS SIGN |
| U+FE58 | SMALL EM DASH |
| U+FE63 | SMALL HYPHEN-MINUS |
| U+FF0D | FULLWIDTH HYPHEN-MINUS |
| U+2018 | LEFT SINGLE QUOTATION MARK |
| U+2019 | RIGHT SINGLE QUOTATION MARK |
| U+201C | LEFT DOUBLE QUOTATION MARK |
| U+201D | RIGHT DOUBLE QUOTATION MARK |
| U+00A0 | NO-BREAK SPACE |
| U+2026 | HORIZONTAL ELLIPSIS |
| U+200B | ZERO WIDTH SPACE |

## Allowlists

Every entry carries a date and a reason. An allowlist is not grown to make a run pass.

| Scope | Codepoint | Name | Dated | Reason |
|---|---|---|---|---|
| source | U+00B7 | MIDDLE DOT | 2026-08-10 | MIDDLE DOT, deliberate separator in the outreach signature line. |
| source | U+00D7 | MULTIPLICATION SIGN | 2026-08-11 | MULTIPLICATION SIGN, deliberate in final resume copy (2x faster, 2.4x aggregate) in templates/master-resume.tex, and present in the previous resume PDF. the user ruled it stays rather than being rewritten to the letter x. |
| rendered PDF | U+2022 | BULLET | 2026-08-10 | BULLET, the list marker. Emitted by Typst's list until 2026-08-12 and by the \labelitemi redefinition in templates/master-resume.tex since. Cannot appear in source, so it is allowed in rendered output only. |
| rendered PDF | U+00D7 | MULTIPLICATION SIGN | 2026-08-11 | MULTIPLICATION SIGN, as the source allowlist entry. Reaches the PDF from final copy. |
| rendered PDF | U+2018 | LEFT SINGLE QUOTATION MARK | 2026-08-10 | Renderer emitted. pdfTeX converts a typed quote into a curly one, measured 2026-08-12 by tests/characterize_tex.py; Typst's smartquote did the same before it. Correct typography in a PDF, and not the tell we are chasing. Curly quotes stay banned in source, so the provenance split holds: the source gate catches pasted ones, the PDF gate tolerates rendered ones. These four entries were dead code until 2026-08-12, because check_pdf tested the ban before the allowlist. |
| rendered PDF | U+2019 | RIGHT SINGLE QUOTATION MARK | 2026-08-10 | Renderer emitted, as U+2018. This is the rendered form of a typed apostrophe and is the one that actually occurs: the master holds several. |
| rendered PDF | U+201C | LEFT DOUBLE QUOTATION MARK | 2026-08-10 | Renderer emitted, as U+2018. |
| rendered PDF | U+201D | RIGHT DOUBLE QUOTATION MARK | 2026-08-10 | Renderer emitted, as U+2018. |

## Named exemptions

| Kind | Where | Dated | Reason |
|---|---|---|---|
| scan path | `tests/fixtures` | 2026-08-10 | Negative control corpus. Every file here holds a deliberate violation and is linted by tests/negative_control.py, which asserts each one fails. Excluded from the repo sweep only; it is covered, by a different runner. |

## Renderer

Pinned to pdflatex 3.141592653-2.6-1.40.29, characterized 2026-08-12 by `tests/characterize_tex.py`. A render against a different version refuses, because the transform table below is only true of the version it was measured on.

Measured transforms. The .tex master holds final wording as markup, so every bullet travels this path; under the retired Typst path content arrived as a data value and was not parsed as markup at all.

| Typed in .tex body text | Renders as |
|---|---|
| `--` | U+2013 EN DASH |
| `---` | U+2014 EM DASH |
| ```x''` | U+201C U+201D curly double quotes |
| ``x'` | U+2018 U+2019 curly single quotes |
| `'` | U+2019, the apostrophe |
| `...` | three ASCII periods, unchanged |
| `~` | an ordinary space, not U+00A0 |

## Banned words

robust, leverage, seamless, comprehensive <!-- writing-lint: allow=banned-word reason="the manifest lists them" -->

Suppress a single line with a pragma carrying a reason. The pragma covers its own line only, and a pragma without a reason is itself a violation (`pragma-missing-reason`).

