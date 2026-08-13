# Hand run entry point. Same checker as the /apply gate and the pre-commit hook.
.PHONY: lint controls paths characterize manifest tracker due queue \
        queue-control cap-control outreach-control gate

PY := .venv/bin/python
# One path per invocation, quoted here rather than at the call site, because every
# artifact filename now holds a space and an apostrophe. For several paths, pipe
# them in NUL delimited the way the pre-commit hook does.
PATHS ?=
JOB ?=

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

characterize:         ## re-measure what pdflatex does to text
	$(PY) tests/characterize_tex.py

manifest:             ## regenerate WRITING-RULES.md from the config
	$(PY) scripts/lint_writing.py --manifest

tracker:              ## regenerate jobs/tracker.csv from the application records
	$(PY) scripts/application.py --tracker

due:                  ## applications whose follow-up is due today
	$(PY) scripts/application.py --due

gate:                 ## gate one job folder: make gate JOB='NVIDIA - ...'
	$(PY) scripts/apply_gate.py --snapshot
	$(PY) scripts/apply_gate.py --run --job "$(JOB)"

queue:                ## serve the work queue on 127.0.0.1:8765
	$(PY) scripts/queue_server.py --rebuild-pending
