# Writing rules manifest

Generated from `writing-rules.toml` by `scripts/lint_writing.py --manifest`. Do not hand edit: hand maintaining this file would reintroduce the drift the config exists to remove.

Config last updated 2026-08-12. 29 rules enforced, 13 declared and not enforced.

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
| `placeholder-marker` | No CONFIRM or unresolved marker survives into a generated artifact | `lint_writing.py` | `CLAUDE.md:103` |
| `not-ready-entry` | An entry flagged not ready must not render onto a resume | `lint_writing.py` | `content/portfolio.yaml:9` |
| `resume-one-page` | A rendered resume is one page | `lint_writing.py` | `CLAUDE.md:177`, `.claude/commands/apply.md:31` |
| `acronym-expansion` | An acronym from the posting may be reproduced, never expanded | `lint_writing.py` | measured, not stated: two cohort 0d letters called the team Applied Machine Learning Ark where the posting says Data-AML-Engine Orchestration |
| `unstated-antecedent` | A generated message never offers something it has not named | `lint_writing.py` | measured, not stated: the recruiter note read "If a copy in your inbox is easier than the portal, I can send one" through three rewrites, and never once said a copy of what |
| `outreach-template-version` | Every outreach draft on disk was written by the current templates | `lint_writing.py` | measured, not stated: the templates were rewritten four times in one session and the drafts were regenerated per affected folder each time, which is not the same as regenerating all of them; a folder untouched by a round kept the previous round's prose, measured, not stated: outreach.md is gitignored, so git diff reports no change however stale a draft is, and the obvious check for this is silently empty |
| `letter-resume-consistency` | A technology named in a cover letter is on that resume's Technologies line | `lint_writing.py` | measured, not stated: the Dynamo letter cited Docker as the adjacent evidence for not having Kubernetes while the tailored line in the same folder had dropped Docker to fit |
| `skill-provenance` | Every skill on a tailored resume traces to an entry that used it | `lint_writing.py` | `content/portfolio.yaml:73` |
| `cover-letter-length` | A cover letter's body is 250 to 350 words | `lint_writing.py` | disputed: one source argues under 200 words, a survey of 625 hiring managers reports a preference for about 400. The range is a judgment between them and is recorded as such rather than presented as a consensus. |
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
| `followup-window` | A sent application has a follow-up date 5 to 7 days out | `lint_writing.py` | moved from declared to enforced 2026-08-12, when application.json gained sent_at |
| `contact-verification` | Every outreach target records where its address came from | `lint_writing.py` | a guessed address that looks like a confirmed one gets sent |

- **`banned-codepoint`**: Three prose statements with three different scopes collapsed into this file. The narrowest of them banned only the em dash, which is why four en dashes survived an earlier cleanup.
- **`pdf-banned-codepoint`**: Separate claim from source cleanliness. Typesetting can substitute characters. This and the three rules below were unreachable on the .tex path from 2026-08-11 to 2026-08-12, recorded then as tex-pdf-unchecked, because no TeX engine was installed and nothing rendered the tailored .tex. pdflatex now renders it inside scripts/apply_gate.py and all four apply, so that entry is closed and gone.
- **`char-cap`**: The RESPEC notes measure 297 and 298 characters today. One of them was over the cap before it was fixed; the exact prior length is not recoverable from the current file and no figure for it is recorded here.
- **`banned-word`**: Suppressible per line with a writing-lint pragma carrying a reason. The pragma covers its own line only.
- **`placeholder-marker`**: The trailing question mark form of this rule is checked in resume data YAML only, not in prose, where question marks are ordinary.
- **`not-ready-entry`**: Retargeted 2026-08-12 onto the tailored .tex, matched by entry id against the portfolio's own ids. The rite entry was the only one carrying the marker, and it was stale: the write-up had landed in content/rite-internship.yaml and the master had been carrying its bullets for a day. Syncing the library to the master closed it, so the marker now flags only entries that genuinely have no write-up.
- **`acronym-expansion`**: Unless the expansion appears in the posting too. reframe-vocabulary caught the live case BY ACCIDENT and the accident is measurable: it fired only because "applied" and "ark" appear in no vocabulary source, and against the same posting "Advanced Machine Learning", "Automated Machine Learning", and "Adaptive Model Layer" all pass it clean because every word in them appears somewhere. So the class was uncovered and one novel token tripped a check. Three or more letters only: two letter acronyms match any pair of consecutive capitalised words and the false positive rate is not worth it, while the fabrication risk lives in the longer internal ones.
- **`unstated-antecedent`**: Not an AI tell, so the humanizer pass does not look for it; ordinary unclear writing that survives review because the reader supplies the missing word without noticing. Bounded on purpose: it reads the message blocks rather than the guidance around them, it knows one list of things the user actually offers rather than pretending to resolve reference in general, and it asks only whether a candidate antecedent appears earlier in the SAME message. It cannot tell a good antecedent from a bad one. It can tell the absence of any. The measurement phrases are the third class and catch the note cap dropping an evidence sentence and leaving "I can send the numbers" pointing at nothing.
- **`outreach-template-version`**: The one defect in this path that reads as correct. A stale resume overflows a page and the page-count check catches it; a stale draft is fluent, on-message English that the user already approved once, and nothing about reading it says which version it is. The stamp is a hash of the hooks and the six functions that assemble a message, so a template edit invalidates every draft without anyone remembering to bump a number, and an edit to the roster table or the footer does not, because neither is prose he sends. A missing stamp fails exactly like a wrong one: a draft written before stamping existed is the draft most likely to be stale. Fixtures for other rules are stamped at test time by the same mechanism that builds the PDF fixtures, because a fixture that has to track the real system and is checked in instead will drift.
- **`letter-resume-consistency`**: Two artifacts in one envelope disagreeing is worse than either being thin. Scoped to names in the skills bank, which is the only definition of a technology this repo has that is not a guess; a word the bank does not know is bounded by reframe-vocabulary instead. The limit worth stating: it cannot tell "I have not used X" from "I used X", so a bank skill named in a letter as ABSENT would be wrongly required on the line. The Kubernetes sentence escapes only because Kubernetes is not in the bank. If that case arises the pragma is the answer, not deleting the sentence.
- **`skill-provenance`**: The anti-stuffing rule. reframe-vocabulary CANNOT do this job and must not be mistaken for doing it: content/portfolio.yaml is one of its vocabulary sources, so anything written into the skills bank is permitted vocabulary by construction and a padded bank sails through it. What is checked here is provenance, that the emitted name is in the bank and its used_in names at least one entry. Five entries in the bank sit at used_in = [] today, claimed on the master and evidenced by nothing in the library, and are blocked from every tailored resume until that is fixed.
- **`cover-letter-length`**: Measured between the body markers, so furniture cannot buy or cost room. This is the rare rule about a letter that a machine can check at all; specificity of the opening, one quantified result per body paragraph, and not restating the resume are all real requirements and none of them is checkable, so they live in the structure the scaffold writes into the file as comments.
- **`reframe-vocabulary`**: On a resume: catches exactly one thing, a token that was not there before. On a cover letter it is narrowed to claim shaped tokens, because a letter is new prose and the whole subset rule reported ordinary English on a real one; the blind spot of the narrow form is that an all lowercase technology name slips through, and a capitalised ordinary word mid sentence is a false positive needing a pragma. Both forms compare after a suffix strip, so an inflection of a permitted word is permitted. It cannot catch a false claim assembled from words already present, a reordering that implies something untrue, or a figure moved from the project that earned it. It also cannot catch a padded skills line, because content/portfolio.yaml is itself a vocabulary source, so every entry in the skills bank is permitted vocabulary by construction; the used_in provenance check is what holds that line honest. A cover letter is additionally allowed the words of the posting sitting in its own folder, which is a real widening bounded to that one file.
- **`resume-page-fill`**: MEASURED 2026-08-12 against every one page entry set with skills fitted by rendering, because a rule that cannot fail must not sit in the enforced column: it CAN still fire, on 16 of the 24 sets. The suspicion was that the skills search pads every resume to the ceiling and kills the check. It does not. A skills line cannot pad a page that is missing entries: the pinned-only cut reaches 58.29% with all 32 skills emitted, and every one and two project cut lands between 73% and 93%. The seven cohort 0d resumes all read 101.28% because they all used the same maximal five entry set, not because the check is dead. This rule is in fact what enforces the entries-first ordering: a cut that stopped short of the largest set that fits falls under the floor and the gate refuses it. Applies to resumes only; [cover_letter] pdf_glob is exempt, because a letter has no entries to cut and one that fills a page is a letter nobody finishes. Floor is [cut] target_fill, calibrated against every one page cut of the master rather than guessed. Measured as the last baseline on the final page against the text block, inferring the block from the first baseline and equal top and bottom margins. The scale tops out near 101.5, not 100: see the comment on [cut].
- **`internal-only-tracked`**: Was classified unenforceable in Phase 1. Moving the data to gitignored sidecars turned it into a one line check. The rule was in the wrong shape, not beyond checking.
- **`template-identity`**: The claim changed with the renderer and is weaker than it was. Under Typst
this asserted that content never reached .typ source, which is what made the markup
transform table safe for resume copy. The .tex master holds final wording AS markup,
so that guarantee is not available at any price and tex-markup-shorthand replaces it
by checking the copy directly. What remains is worth keeping on its own: a cut made
from an uncommitted master is an artifact the repo cannot reproduce.
- **`tex-markup-shorthand`**: Scoped to .tex body text with comments stripped and the URL argument of \href dropped. Measured rather than assumed by analogy: the ellipsis and the tilde transform under Typst and do not transform here, so both are absent from the list.
- **`followup-window`**: Declared and unenforceable until the data existed. Nothing recorded a send date, so the gap could only be measured from the day a tracker row was added, and enforcing it would have meant inventing a field to satisfy a checker. sent_at is set when the user confirms sending, which made the rule checkable without inventing anything. Same move as splitting internal_only into gitignored sidecars: the rule was in the wrong shape, not beyond checking. Unsent applications are not checked, because a follow-up date before a send is meaningless rather than late.
- **`contact-verification`**: A corporate pattern address is a hypothesis about the company's format, not a fact about the person. HUNTER_API_KEY is not set, so nothing pattern derived is checked here; scripts/outreach.py puts those under a heading that says so rather than in the send-ready table. This rule enforces the labelling, which is the part a machine can check. It cannot check whether a label is true.

## Declared, not enforced

A rule stated and not checked should be visible as such rather than implied to be covered.

| Rule id | Rule | Stated in | Why it is not enforced |
|---|---|---|---|
| `outside-the-repo` | Any tool between a linted file and the recipient can reintroduce these characters | the boundary of what this repo can gate | Pasting an email body into a composer that applies autocorrect, an ATS that re-renders a resume, or a phone keyboard that substitutes an apostrophe, all sit outside anything here can check. The gate covers files in this repo and the PDFs it renders. It does not cover what happens after a file leaves. Naming that is the honest version of this manifest; implying full coverage is not. |
| `nbsp-capability` | A deliberate non breaking space costs nothing under pdfTeX, and cost the capability under Typst | consequence of banning U+00A0, recorded as a capability given up | This entry was true of Typst and is not true of pdfTeX, which is the kind of stale claim a measurement is for. Typst wrote a non breaking space as ~ and rendered it to U+00A0, so the template could not hold one at all. Measured 2026-08-12 by tests/characterize_tex.py: under pdfTeX a ~ is a non breaking space in the layout and extracts as an ordinary space, introducing no banned codepoint. So the capability is back, and the ban on U+00A0 no longer costs it. The entry stays because the rest of it still holds: poppler normalizes U+00A0 to a space while the stdlib extractor preserves it, so a pasted one is caught only by the stdlib extractor's conservatism. If authority for the PDF check ever moves to poppler, that stops being detected and nothing would announce it. |
| `not-x-its-y` | No "it's not X, it's Y" constructions | `CLAUDE.md:45` | Needs to separate the rhetorical frame from ordinary negation. The probe regex written during Phase 1 returned zero hits on a repo known to contain ordinary negations, so it was both leaky and blind. |
| `no-invented-metrics` | Never invent metrics | `CLAUDE.md:47`, `content/portfolio.yaml:20`, `content/rite-internship.yaml:11` | Cross checking numbers in a generated resume against source files collides with dates, phone digits, version numbers, and rewordings such as 4,000+ against 4000. |
| `bullet-shape` | Every resume bullet: strong verb, what you built, a concrete result, one line | `CLAUDE.md:50` | "One line" has no character definition and "concrete result" is semantic. |
| `email-length` | Outreach email is 4 to 6 sentences | `outreach/playbook.md:52` | Sentence splitting is unreliable on text containing URLs and abbreviations. |
| `authorship-verbs` | Do not use verbs implying hand authorship for agent built work | `content/rite-internship.yaml:90`, `content/rite-internship.yaml:330` | Scoped per entry, not global. content/portfolio.yaml:127 says the user hand wrote Metal kernels for MLcompiler, which is true. A global check would flag an accurate statement, and the cheapest way to green the run would be to delete something true. Enforcing per entry requires the generated artifact to record which portfolio entry each bullet came from, which it does not. |
| `metric-conditions` | Never state a metric without its conditions | content/rite-internship.yaml generation_rules | Requires understanding whether a sentence carries the conditions, which is semantic. |
| `do-not-claim` | Nothing from a do_not_claim block, including by implication | content/rite-internship.yaml generation_rules | Catching a claim made by implication is semantic. The blocks are enforced by being read, not by grep. |
| `evaluated-not-used` | Say evaluated, not used, for anything marked evaluated rather than production | content/rite-internship.yaml generation_rules, keywords.evaluated_only, `content/portfolio.yaml:59` | Requires knowing which sense a keyword carries in a sentence, which is why it is declared and read rather than grepped. Extended 2026-08-12 from the Rite dossier's evaluated_only keywords to the skills bank's evidence field, which works the same way: a skill marked evaluated was compared or benchmarked, not shipped, and prose must say so. The Technologies line is deliberately exempt, because it claims familiarity rather than production ownership and benchmarking a vector store against another clears that bar. The four retrieval skills are the live case: all four were used at Satven during a comparison, and which one shipped is unrecorded, so all four are marked evaluated until the user says. |
| `tone` | Concise, direct, declarative, active voice | `CLAUDE.md:46` | Not mechanically checkable. |
| `no-auto-send` | Never auto-submit an application or auto-send an email | `CLAUDE.md:304`, `.claude/commands/apply.md:54` | A property of operator behaviour, not of file contents. |
| `honest-commits` | Never fake or backdate commit history | `CLAUDE.md:147` | A property of how commits are made, not of file contents. |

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

