# Writing rules manifest

Generated from `writing-rules.toml` by `scripts/lint_writing.py --manifest`. Do not hand edit: hand maintaining this file would reintroduce the drift the config exists to remove.

Config last updated 2026-08-10. 21 rules enforced, 16 declared and not enforced.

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
| `not-ready-entry` | An entry flagged not ready must not render onto a resume | `lint_writing.py` | `content/portfolio.yaml:98`, `content/portfolio.yaml:108` |
| `resume-one-page` | A rendered resume is one page | `lint_writing.py` | `CLAUDE.md:130`, `.claude/commands/apply.md:30` |
| `reframe-vocabulary` | A tailored resume's vocabulary is a subset of the master's | `lint_writing.py` | reframing is permitted and bounded; enforce it rather than promise it |
| `resume-page-fill` | The final page is filled to the floor, not merely within the ceiling | `lint_writing.py` | measured, not stated: resume-one-page was half the requirement. A ceiling with no floor catches overflow and is blind to a quarter-empty page. |
| `font-floor` | Body text is at least 10pt, sub floor accents named here only | `lint_writing.py` | `templates/resume.typ:14`, the floor itself now lives in [font] floor_pt in this file; the CLAUDE.md prose was removed when the resume source moved to .tex |
| `internal-only-tracked` | No tracked file contains an internal_only key | `lint_writing.py` | `content/rite-internship.yaml:21` |
| `orphan-rule-file` | A file declaring generation rules must be referenced from an entry point | `lint_writing.py` | derived from content/rite-internship.yaml being unreferenced |
| `typst-markup-shorthand` | No transformable shorthand in .typ markup text | `lint_writing.py` | measured, not stated: tests/characterize_typst.py |
| `stale-citation` | Every manifest citation still resolves to the text it quotes | `lint_writing.py` | measured, not stated: 19 citations went stale in Phase 2 when collapsing the rules shifted line numbers |
| `unregistered-artifact` | Every file a run produces is in the artifact registry | `apply_gate.py` | measured, not stated: nothing prevented a future artifact from being born ungated |
| `stale-artifact` | The artifact linted is the one just rendered | `apply_gate.py` | measured, not stated: linting a previous run's PDF while the fresh one is dirty |
| `template-identity` | The .typ handed to the renderer is the committed template, and content arrives as data | `apply_gate.py` | the Phase 3 finding holds only while content is never interpolated into .typ source |
| `linter-error-is-refusal` | Linter exit 2 refuses the run rather than passing it | `apply_gate.py` | a green exit code from a tool that never ran its checks |

- **`banned-codepoint`**: Three prose statements with three different scopes collapsed into this file. The narrowest of them banned only the em dash, which is why four en dashes survived an earlier cleanup.
- **`pdf-banned-codepoint`**: Separate claim from source cleanliness. Typesetting can substitute characters.
- **`char-cap`**: The RESPEC notes measure 297 and 298 characters today. One of them was over the cap before it was fixed; the exact prior length is not recoverable from the current file and no figure for it is recorded here.
- **`banned-word`**: Suppressible per line with a writing-lint pragma carrying a reason. The pragma covers its own line only.
- **`placeholder-marker`**: The trailing question mark form of this rule is checked in resume data YAML only, not in prose, where question marks are ordinary.
- **`reframe-vocabulary`**: Catches exactly one thing: a token that was not there before. It cannot catch a false claim assembled from words already present, a reordering that implies something untrue, or a figure moved from the project that earned it.
- **`resume-page-fill`**: Floor is [cut] target_fill. Measured as the last baseline on the final page against the text block, inferring the block from the first baseline and equal top and bottom margins.
- **`internal-only-tracked`**: Was classified unenforceable in Phase 1. Moving the data to gitignored sidecars turned it into a one line check. The rule was in the wrong shape, not beyond checking.
- **`typst-markup-shorthand`**: Scoped to .typ files with comments stripped. A double hyphen in a YAML value is safe and is not flagged, because the content path does not transform it.

## Declared, not enforced

A rule stated and not checked should be visible as such rather than implied to be covered.

| Rule id | Rule | Stated in | Why it is not enforced |
|---|---|---|---|
| `outside-the-repo` | Any tool between a linted file and the recipient can reintroduce these characters | the boundary of what this repo can gate | Pasting an email body into a composer that applies autocorrect, an ATS that re-renders a resume, or a phone keyboard that substitutes an apostrophe, all sit outside anything here can check. The gate covers files in this repo and the PDFs it renders. It does not cover what happens after a file leaves. Naming that is the honest version of this manifest; implying full coverage is not. |
| `nbsp-capability` | A deliberate non breaking space is unavailable in the template | consequence of banning U+00A0, recorded as a capability given up | Not merely a banned character. Typst writes a non breaking space as ~, which renders to U+00A0, so the template cannot hold one at all. That is the right default for a one page resume, where the places a non breaking space would help are few and the risk of an invisible banned character is constant. If you ever want one, this is the entry to argue with rather than a rule to work around. Related: poppler normalizes U+00A0 to a space while the stdlib extractor preserves it, so the stdlib extractor's conservatism is load bearing. If authority for the PDF check ever moves to poppler, this stops being detected and nothing would announce that. |
| `tex-pdf-unchecked` | The PDF rendered from the .tex path is not checked by this repo | no TeX engine on this machine; recorded 2026-08-11 | The loop now emits a tailored .tex and stops. There is no pdflatex, xelatex, lualatex, tectonic, or TeX Live install here, so nothing renders it and none of the PDF checks run against it. Specifically NOT applied to the .tex path: pdf-banned-codepoint, pdf-unknown-non-ascii, resume-one-page, and placeholder-marker on rendered output. Those four remain enforced for the Typst path, which still renders. the user compiles the .tex in Overleaf under pdfLaTeX and checks the page count by hand. This entry exists so the gap is visible rather than implied; installing BasicTeX closes it and the checks apply unchanged. |
| `tex-markup-shorthand` | No transformable shorthand in .tex body text | expected by analogy with the measured Typst behaviour; not measured | TeX is expected to convert -- to an en dash and --- to an em dash in body text, the same class of transform measured for Typst in Phase 3. Expected is not measured, and measuring needs an engine this machine does not have, so the rule is not enforced on an unconfirmed premise. templates/master-resume.tex contains zero occurrences today, checked with comments stripped, so adopting it later starts from a clean file. The fixture and the .typ scoped implementation it would copy already exist. |
| `not-x-its-y` | No "it's not X, it's Y" constructions | `CLAUDE.md:20` | Needs to separate the rhetorical frame from ordinary negation. The probe regex written during Phase 1 returned zero hits on a repo known to contain ordinary negations, so it was both leaky and blind. |
| `no-invented-metrics` | Never invent metrics | `CLAUDE.md:22`, `content/portfolio.yaml:16`, `content/rite-internship.yaml:11` | Cross checking numbers in a generated resume against source files collides with dates, phone digits, version numbers, and rewordings such as 4,000+ against 4000. |
| `bullet-shape` | Every resume bullet: strong verb, what you built, a concrete result, one line | `CLAUDE.md:25` | "One line" has no character definition and "concrete result" is semantic. |
| `email-length` | Outreach email is 4 to 6 sentences | `outreach/playbook.md:32` | Sentence splitting is unreliable on text containing URLs and abbreviations. |
| `authorship-verbs` | Do not use verbs implying hand authorship for agent built work | `content/rite-internship.yaml:90`, `content/rite-internship.yaml:330` | Scoped per entry, not global. content/portfolio.yaml:127 says the user hand wrote Metal kernels for MLcompiler, which is true. A global check would flag an accurate statement, and the cheapest way to green the run would be to delete something true. Enforcing per entry requires the generated artifact to record which portfolio entry each bullet came from, which it does not. |
| `metric-conditions` | Never state a metric without its conditions | content/rite-internship.yaml generation_rules | Requires understanding whether a sentence carries the conditions, which is semantic. |
| `do-not-claim` | Nothing from a do_not_claim block, including by implication | content/rite-internship.yaml generation_rules | Catching a claim made by implication is semantic. The blocks are enforced by being read, not by grep. |
| `evaluated-not-used` | Say evaluated, not used, for keywords listed evaluated_only | content/rite-internship.yaml generation_rules | Requires knowing which sense a keyword carries in a sentence. |
| `followup-window` | Set a follow-up date 5 to 7 days out | `CLAUDE.md:143` | Nothing in the repo records a send date, so the gap in jobs/tracker.csv is measured from the date a row was added rather than from a send. Enforcing it would mean inventing a field to satisfy a checker. Recording send dates is a product decision. |
| `tone` | Concise, direct, declarative, active voice | `CLAUDE.md:21` | Not mechanically checkable. |
| `no-auto-send` | Never auto-submit an application or auto-send an email | `CLAUDE.md:146`, `.claude/commands/apply.md:52` | A property of operator behaviour, not of file contents. |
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
| rendered PDF | U+2022 | BULLET | 2026-08-10 | BULLET, emitted by Typst's list marker in templates/resume.typ. Cannot appear in source, so it is allowed in rendered output only. U+00D7 is deliberately NOT pre-allowed: it appears in the input resume PDF, which the pipeline does not produce, so its appearance in pipeline output would be a decision to make then. |
| rendered PDF | U+00D7 | MULTIPLICATION SIGN | 2026-08-11 | MULTIPLICATION SIGN, as the source allowlist entry. Reaches the PDF from final copy. |
| rendered PDF | U+2018 | LEFT SINGLE QUOTATION MARK | 2026-08-10 | Renderer emitted. Typst smartquote converts a straight ASCII quote typed as markup into a curly one. Correct typography in a PDF, and not the tell we are chasing. Curly quotes stay banned in source, so the provenance split holds: the source gate catches pasted ones, the PDF gate tolerates rendered ones. |
| rendered PDF | U+2019 | RIGHT SINGLE QUOTATION MARK | 2026-08-10 | Renderer emitted by smartquote, as U+2018. Also the rendered form of a typed apostrophe. |
| rendered PDF | U+201C | LEFT DOUBLE QUOTATION MARK | 2026-08-10 | Renderer emitted by smartquote, as U+2018. |
| rendered PDF | U+201D | RIGHT DOUBLE QUOTATION MARK | 2026-08-10 | Renderer emitted by smartquote, as U+2018. |

## Named exemptions

| Kind | Where | Dated | Reason |
|---|---|---|---|
| scan path | `tests/fixtures` | 2026-08-10 | Negative control corpus. Every file here holds a deliberate violation and is linted by tests/negative_control.py, which asserts each one fails. Excluded from the repo sweep only; it is covered, by a different runner. |
| sub floor font | `templates/resume.typ:49` at 9pt | 2026-08-10 | Header contact line accent. Deliberate since the template was written, not a squeeze to fit. |
| sub floor font | `templates/resume.typ:88` at 9pt | 2026-08-10 | Project link accent in the entry meta column. Deliberate, same vintage. |

## Renderer

Pinned to typst 0.15.0, characterized 2026-08-10 by `tests/characterize_typst.py`. A render against a different version refuses, because the transform table above is only true of the version it was measured on.

Measured transforms, markup path only. Text arriving as a data value is not parsed as markup and is not transformed.

| Typed in .typ markup | Renders as |
|---|---|
| `--` | U+2013 EN DASH |
| `---` | U+2014 EM DASH |
| `...` | U+2026 HORIZONTAL ELLIPSIS |
| `~` | U+00A0 NO-BREAK SPACE |
| `straight quote` | U+2018/2019/201C/201D curly quotes |

## Banned words

robust, leverage, seamless, comprehensive <!-- writing-lint: allow=banned-word reason="the manifest lists them" -->

Suppress a single line with a pragma carrying a reason. The pragma covers its own line only, and a pragma without a reason is itself a violation (`pragma-missing-reason`).

