#!/bin/sh
#-
# SPDX-License-Identifier: BSD-2-Clause
#
# Project preflight for the aegis-assistant Makefile contract.
#
# Reports the tools the other targets actually invoke. The targets call them as
# `python3 -m <name>`, so a console script on PATH is not proof the module is
# importable by the interpreter the recipes use; each item is checked that way.
#
# Usage: sh preflight.sh [--json] [--purpose NAME]
# Exit 0 when every item is present, 1 when something is missing (the contract is
# still emitted), 2 on usage errors.
set -u

PURPOSES='application | library | tool | service | docs | config | data | skills | infra | fork'

json=0
purpose=
while [ $# -gt 0 ]; do
	case $1 in
	--json) json=1 ;;
	--purpose)
		if [ $# -lt 2 ] || [ -z "$2" ]; then
			printf 'preflight.sh: --purpose needs a non-empty name; use %s\n' "$PURPOSES" >&2
			exit 2
		fi
		purpose=$2
		shift
		;;
	-h|--help)
		printf '%s\n' \
			"usage: sh preflight.sh [--json] [--purpose NAME]" \
			"reports the tools and data the build targets need" \
			"--purpose NAME is emitted as the top-level purpose field in --json" \
			"allowed NAME: $PURPOSES"
		exit 0
		;;
	*)
		printf 'preflight.sh: unknown argument %s\n' "$1" >&2
		exit 2
		;;
	esac
	shift
done

if [ -n "$purpose" ]; then
	case $purpose in
	application|library|tool|service|docs|config|data|skills|infra|fork) ;;
	*)
		printf 'preflight.sh: unknown --purpose %s; use %s\n' "$purpose" "$PURPOSES" >&2
		exit 2
		;;
	esac
fi

# Every item is checked by the interpreter the recipes use. A name is reported
# "ok" with the detail the check produced, or "missing" with a reason.
results=
add() { results="$results
$1|$2|$3"; }

if python3 --version >/dev/null 2>&1; then
	add python3 ok "$(python3 --version 2>/dev/null)"
else
	add python3 missing "python3 is not on PATH"
fi

py() { PYTHONPATH=src python3 "$@" 2>/dev/null; }

if mod=$(py -c 'import pytest; print(pytest.__version__)'); then
	add pytest ok "$mod"
else
	add pytest missing "pytest is not importable by the interpreter the targets use"
fi

if mod=$(py -c 'import pytest_cov; print(pytest_cov.__version__)'); then
	add pytest-cov ok "$mod"
else
	add pytest-cov missing "pytest-cov is not importable; the coverage gate cannot run"
fi

if mod=$(py -c 'import importlib.util; print("present" if importlib.util.find_spec("ruff") else "")'); then
	add ruff ok "$mod"
else
	add ruff missing "ruff is not importable by the interpreter the targets use"
fi

if mod=$(py -c 'import pip; print(pip.__version__)'); then
	add pip ok "$mod"
else
	add pip missing "pip is not importable; the install targets cannot run"
fi

if mod=$(py -c 'import aegis; print(aegis.__file__)'); then
	add project ok "$mod"
else
	add project missing "aegis is not importable from the source tree"
fi

if mod=$(py -c '
from pathlib import Path
from aegis.config import settings
p = Path(settings.access_control_file)
raise SystemExit(0 if p.is_file() else 1)
'); then
	add access-control ok "data/access_control.json is present"
else
	add access-control missing "the access-control data file is absent"
fi

os=$(uname -s 2>/dev/null || printf 'unknown')
arch=$(uname -m 2>/dev/null || printf 'unknown')
cwd=$(pwd -P 2>/dev/null || pwd)

json_escape() {
	printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g'
}

missing=0
count=0
while IFS='|' read -r name state detail; do
	[ -n "$name" ] || continue
	count=$((count + 1))
	[ "$state" = ok ] || missing=$((missing + 1))
done <<EOF
$results
EOF

if [ "$json" = 1 ]; then
	printf '{\n'
	printf '  "schema_version": "1.0",\n'
	printf '  "tool": "preflight",\n'
	if [ -n "$purpose" ]; then
		printf '  "purpose": "%s",\n' "$(json_escape "$purpose")"
	fi
	printf '  "metadata": {\n'
	printf '    "os": "%s",\n' "$(json_escape "$os")"
	printf '    "arch": "%s",\n' "$(json_escape "$arch")"
	printf '    "cwd": "%s",\n' "$(json_escape "$cwd")"
	printf '    "checked": %s\n' "$count"
	printf '  },\n'
	printf '  "status": ['
	printf '%s\n' "$results" | sed '/^$/d' | \
	awk -v first=1 '{
		name = $0; sub(/\|.*/, "", name)
		state = $0; sub(/^[^|]*\|/, "", state); sub(/\|.*/, "", state)
		detail = $0; sub(/^[^|]*\|[^|]*\|/, "", detail)
		if (!first) printf ","
		first = 0
		if (state == "ok")
			printf "\n    {\"index\": %d, \"name\": \"%s\", \"state\": \"ok\", \"available\": true, \"detail\": \"%s\"}",
				NR - 1, name, detail
		else
			printf "\n    {\"index\": %d, \"name\": \"%s\", \"state\": \"missing\", \"available\": false, \"reason\": \"%s\"}",
				NR - 1, name, detail
	}'
	printf '\n  ],\n'
	printf '  "items": []\n'
	printf '}\n'
else
	if [ -n "$purpose" ]; then
		printf 'preflight: purpose=%s os=%s arch=%s\n' "$purpose" "$os" "$arch"
	else
		printf 'preflight: os=%s arch=%s\n' "$os" "$arch"
	fi
	printf '%s\n' "$results" | sed '/^$/d' | while IFS='|' read -r name state detail; do
		if [ "$state" = ok ]; then
			printf 'ok    %-16s %s\n' "$name" "$detail"
		else
			printf 'miss  %-16s %s\n' "$name" "$detail"
		fi
	done
	if [ "$missing" -eq 0 ]; then
		printf 'preflight: all %s item(s) present\n' "$count"
	else
		printf 'preflight: %s item(s) missing\n' "$missing"
	fi
fi

if [ "$missing" -gt 0 ]; then
	exit 1
fi
exit 0
