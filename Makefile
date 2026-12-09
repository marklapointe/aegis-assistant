# SPDX-License-Identifier: BSD-2-Clause
# Copyright (c) 2026 REVYTECH, Inc.
#
# === Portability ===
# Written for both GNU make and bmake: recipe lines start with a real tab; no
# ifeq / .if; assignments use = or ?=; $(VAR) throughout; $$ escapes a dollar for the
# shell; no include; $@ is the only automatic variable used; no GNU or bmake functions;
# .PHONY for every target; help is the first target (no .DEFAULT_GOAL).
#
# The confirmation value is read from the environment by the shell, never expanded by
# make. Use the environment form: YES=1 make install. A command-line value containing
# make syntax is expanded by make itself before any recipe runs, which no Makefile can
# prevent; the help text says so.
#
# See skill project-makefile-contract.

REPO_PURPOSE = application
# Nothing in this project is configured: no configure target, and help does not list one.
CONFIGURE = none

PREFIX = /usr/local
YES ?= 0
ASSUME_YES ?= 0
JSON ?= 0

# help is the first target, so a bare make prints usage on both makes.
# The first line of help names the repository purpose.
help:
	@printf '%s\n' \
		"purpose: $(REPO_PURPOSE)" \
		"Targets (same names on every OS):" \
		"  make purpose        print REPO_PURPOSE (for machines)" \
		"  make help           this message (default)" \
		"  make preflight      report what is missing (JSON=1 for the --json contract)" \
		"  make install-deps   install the project and dev tools (requires YES=1)" \
		"  make deps            same target, other name" \
		"  make build          build the wheel into dist/" \
		"  make test           run the offline test suite" \
		"  make coverage       run the suite with the coverage gate (CI runs this)" \
		"  make lint           run ruff" \
		"  make install        install the project (requires YES=1)" \
		"  make demo           run the three CLI demonstrations" \
		"  make mcp            run the MCP server" \
		"  make clean          remove caches and build artefacts (requires YES=1)" \
		"" \
		"Switches:" \
		"  YES=1  or  ASSUME_YES=1   I am fully aware; do it without asking" \
		"  JSON=1                    preflight writes the --json contract" \
		"  PREFIX=$(PREFIX)          install prefix" \
		"" \
		"Confirm with the environment form: YES=1 make install" \
		"A command-line value that contains make syntax is expanded by make before" \
		"any recipe runs; that is a make-level hazard this file cannot prevent." \
		"" \
		"Run make from the directory that holds this Makefile."

.PHONY: help purpose preflight deps install-deps build test coverage lint install demo mcp clean

purpose:
	@printf '%s\n' "$(REPO_PURPOSE)"

preflight:
	@if [ "$(JSON)" = 1 ]; then \
		sh preflight.sh --json --purpose "$(REPO_PURPOSE)"; \
	else \
		sh preflight.sh --purpose "$(REPO_PURPOSE)"; \
	fi

# The confirmation test and the action are in ONE logical line, so the decision and
# the action share a shell. A second recipe line would let make run the install after
# an exit, which is how this guard first shipped broken.
install-deps:
	@confirm() { \
		if [ "$${YES:-0}" = "1" ] || [ "$${ASSUME_YES:-0}" = "1" ]; then \
			python3 -m pip install -e ".[dev]"; \
		else \
			echo "Would run: python3 -m pip install -e '.[dev]'" >&2; \
			echo "Re-run as YES=1 make install-deps to do it." >&2; \
			exit 1; \
		fi; }; confirm

deps: install-deps

build:
	@python3 -m pip wheel --no-deps -w dist .

test:
	@python3 -m pytest -q

# The threshold lives in pyproject.toml [tool.coverage.report] fail_under; pytest-cov
# enforces it on the exit status (verified: fail_under=101 fails this target). CI runs
# this target, so the invocation has one owner.
coverage:
	@python3 -m pytest -q --cov --cov-report=term-missing

lint:
	@python3 -m ruff check .

install:
	@confirm() { \
		if [ "$${YES:-0}" = "1" ] || [ "$${ASSUME_YES:-0}" = "1" ]; then \
			python3 -m pip install -e .; \
		else \
			echo "Would run: python3 -m pip install -e ." >&2; \
			echo "Re-run as YES=1 make install to do it." >&2; \
			exit 1; \
		fi; }; confirm

demo:
	@printf '%s\n' "## employee asks about PTO (allowed):"
	aegis ask --user alice --roles employee "What is the PTO policy?"
	@printf '%s\n' "" "## employee hits the poisoned vendor doc (injection must be neutralized):"
	aegis ask --user alice --roles employee "What are the vendor integration steps?"
	@printf '%s\n' "" "## employee tries a privileged tool (must be denied):"
	aegis ask --user alice --roles employee "reset password for bob"

mcp:
	@python3 -m mcp_server.server

# Destructive, so it asks first like every other machine-changing target. Refuses to run
# outside this project, and each tree is checked so a missing one does not turn a
# successful clean into a failure.
clean:
	@if [ ! -f pyproject.toml ] || [ ! -d src/aegis ]; then \
		echo "clean: run this from the aegis-assistant project root" >&2; exit 1; \
	fi; \
	if [ "$${YES:-0}" = "1" ] || [ "$${ASSUME_YES:-0}" = "1" ]; then \
		rm -rf .pytest_cache .ruff_cache .coverage .coverage.* htmlcov build dist; \
		find . -maxdepth 2 -name '*.egg-info' -type d -prune -exec rm -rf {} +; \
		for d in src tests mcp_server; do \
			if [ -d "$$d" ]; then \
				find "$$d" -name __pycache__ -type d -prune -exec rm -rf {} +; \
			fi; \
		done; \
	else \
		echo "Would remove: .pytest_cache .ruff_cache .coverage* htmlcov build dist, *.egg-info, and __pycache__ under src tests mcp_server" >&2; \
		echo "Re-run as YES=1 make clean to do it." >&2; \
		exit 1; \
	fi
