# Hand run entry point. Same checker as the /apply gate and the pre-commit hook.
.PHONY: lint controls characterize manifest

PY := .venv/bin/python
PATHS ?=

lint:                 ## sweep the repo, or PATHS="a.md b.pdf" to cover ignored files
ifeq ($(PATHS),)
	$(PY) scripts/lint_writing.py
else
	$(PY) scripts/lint_writing.py --paths $(PATHS)
endif

controls:             ## every rule demonstrated capable of failing, printed first
	$(PY) tests/negative_control.py

characterize:         ## re-measure what the renderer does to text
	$(PY) tests/characterize_typst.py

manifest:             ## regenerate WRITING-RULES.md from the config
	$(PY) scripts/lint_writing.py --manifest
