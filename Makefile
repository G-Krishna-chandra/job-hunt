# Hand run entry point. Same checker as the /apply gate and the pre-commit hook.
.PHONY: setup onboard doctor lock-master lint controls paths characterize manifest due queue \
        queue-control cap-control outreach-control onboard-control purge-control \
        purge-check fit-control fit-check worklist worklist-control \
        metrics metrics-control purge-since install-hooks gate

PY := .venv/bin/python
# One path per invocation, quoted here rather than at the call site, because every
# artifact filename now holds a space and an apostrophe. For several paths, pipe
# them in NUL delimited the way the pre-commit hook does.
PATHS ?=
JOB ?=

setup:                ## first run: check the toolchain, create profile/, say what to fill in
	$(PY) scripts/setup.py

onboard:              ## build a profile from your own resume: make onboard RESUME=cv.pdf
	$(PY) scripts/onboard.py $(if $(RESUME),--resume "$(RESUME)") \
	  $(if $(REDO),--redo $(REDO)) $(if $(ANSWERS),--answers "$(ANSWERS)")

doctor:                ## what is configured and what is not; SUITES=1 also runs the checks
	$(PY) scripts/doctor.py

lock-master:          ## record the master resume as the one tailored cuts must come from
	$(PY) scripts/apply_gate.py --lock-master

lint:                 ## sweep the repo, or PATHS='job-content/.../x.tex' for one ignored file
ifeq ($(PATHS),)
	$(PY) scripts/lint_writing.py
else
	$(PY) scripts/lint_writing.py --paths "$(PATHS)"
endif

controls:             ## every rule demonstrated capable of failing, printed first
	$(PY) tests/negative_control.py

paths:                ## the whole loop against a job name built to break quoting
	$(PY) tests/path_control.py

queue-control:        ## prove the queue server writes, refuses, and never sends
	$(PY) tests/server_control.py

cap-control:          ## prove the per company application cap refuses and passes
	$(PY) tests/cap_control.py

outreach-control:     ## prove one message per folder, no placeholders, recruiter split
	$(PY) tests/outreach_control.py

onboard-control:      ## prove make onboard refuses before it invents, then builds a profile
	$(PY) tests/onboard_control.py

metrics:              ## counts, funnel, outcomes and active time, all derived
	$(PY) scripts/metrics.py

metrics-control:      ## prove a 10 minute gap counts and a 20 minute gap does not
	$(PY) tests/metrics_control.py

worklist:             ## what is owed today, one task per job, newest first
	$(PY) scripts/worklist.py $(if $(KIND),--kind "$(KIND)")

worklist-control:     ## prove the task chain never shows a blocked task
	$(PY) tests/worklist_control.py

fit-control:          ## prove an off-target posting is refused before a resume is cut
	$(PY) tests/fit_control.py

fit-check:            ## read one posting and say whether it is technical work: make fit-check JOB='...'
	$(PY) scripts/fit_check.py --job "$(JOB)"

purge-control:        ## prove a wrapped name is caught where a literal grep misses it
	$(PY) tests/purge_control.py

purge-since:          ## per commit sweep: make purge-since REV=<sha>, default the published tip
	$(PY) scripts/purge_check.py --since "$(if $(REV),$(REV),origin/main)"

install-hooks:        ## point git at the tracked hooks/ so a commit carrying a name is refused
	git config core.hooksPath hooks
	@echo "  core.hooksPath = hooks; pre-commit lints and scans the staged diff,"
	@echo "  commit-msg scans the message. make purge-check is the full sweep."

purge-check:          ## sweep this repo, or REPO=/path/to/clone, for anyone the profile knows
	$(PY) scripts/purge_check.py $(if $(REPO),--repo "$(REPO)")

characterize:         ## re-measure what pdflatex does to text
	$(PY) tests/characterize_tex.py

manifest:             ## regenerate WRITING-RULES.md from the config
	$(PY) scripts/lint_writing.py --manifest

due:                  ## applications whose follow-up is due today
	$(PY) scripts/application.py --due

gate:                 ## gate one job folder: make gate JOB='NVIDIA - ...'
	$(PY) scripts/apply_gate.py --snapshot
	$(PY) scripts/apply_gate.py --run --job "$(JOB)"

queue:                ## serve the work queue on 127.0.0.1:8765
	$(PY) scripts/queue_server.py --rebuild-pending
