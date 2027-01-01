#!/usr/bin/env bash
# The checks CI runs, in the same order, so a local pass means a CI pass.
#   bash scripts/check.sh          everything (the tests take about 4 minutes on 4 CPUs)
#   bash scripts/check.sh --fast   everything except pytest
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -d .venv/bin ]; then
  PATH="$PWD/.venv/bin:$PATH"
elif [ -d .venv/Scripts ]; then
  PATH="$PWD/.venv/Scripts:$PATH"
fi

fast=0
[ "${1:-}" = "--fast" ] && fast=1

# COSCRIBE_CHECK_TIMING=1 prints only completed phase IDs and elapsed ms to stderr.
# Linux uptime has 10 ms resolution and includes suspend. Keep the commands outside
# functions and conditionals so errexit and signal handling stay with the original shell.
phase_start_ms=
phase_mark() {
  [[ ${COSCRIBE_CHECK_TIMING:-} == 1 && ${OSTYPE:-} == linux* ]] || return 0
  local seconds fraction rest now
  if ! IFS='. ' read -r seconds fraction rest 2>/dev/null </proc/uptime ||
     [[ ! $seconds =~ ^[0-9]{1,12}$ || ! $fraction =~ ^[0-9]{2}$ ]]; then
    phase_start_ms=
    return 0
  fi
  now=$((10#$seconds * 1000 + 10#$fraction * 10))
  if [[ $1 == start ]]; then
    phase_start_ms=$now
  elif [[ -n $phase_start_ms ]] && (( now >= phase_start_ms )); then
    printf '%d %d\n' "$1" "$((now - phase_start_ms))" >&2 || :
  fi
}

echo "== frontend: tsc -b and vite build =="
# `tsc -b` is stricter than `tsc --noEmit -p .`; CI runs this one.
phase_mark start
(cd frontend && npm run build)
phase_mark 1

echo "== frontend unit tests (vitest) =="
phase_mark start
(cd frontend && npm test)
phase_mark 2

echo "== oxlint =="
phase_mark start
(cd frontend && npx --no-install oxlint)

echo "== ruff =="
ruff check src tests packages
# A text file opened without an encoding reads in the locale's code page on
# Windows, not UTF-8. It is a preview rule, and `preview = true` in the config
# would turn on other rules' preview behaviour too, so it runs on its own.
ruff check --preview --select PLW1514 src tests packages

echo "== mypy =="
# The engines and the MCP adapter in packages/ (decision 0069) are checked with the app's rules.
mypy src packages/coscribe-dashboard/src packages/coscribe-pdf/src packages/coscribe-pptx/src packages/coscribe-xlsx/src packages/coscribe-docx/src packages/coscribe-mcp/src

echo "== import boundaries =="
lint-imports

# Numbers about the code that may only get better (quality/baseline.json): a worse
# number fails. Raising one is the maintainer's decision (`ratchet.py --update --accept-worse`).
echo "== generated wire types =="
python scripts/gen_wire_ts.py --check

echo "== generated tool titles =="
python scripts/gen_tool_titles.py --check

echo "== component map =="
python scripts/gen_components.py --check

echo "== ratchet =="
python scripts/ratchet.py --enforce
phase_mark 3

if [ "$fast" -eq 0 ]; then
  echo "== pytest =="
  phase_mark start
  # COSCRIBE_TESTS: the test files a pull request selected (scripts/ci_scope.py, decision 0059).
  # Empty means every test; the coverage floor is only measured then.
  read -r -a tests <<< "${COSCRIBE_TESTS:-}"
  floor=()
  [ "${#tests[@]}" -gt 0 ] && floor=(--cov-fail-under=0)
  if [ -n "${COSCRIBE_COVERAGE:-}" ]; then
    # CI sets this; locally it costs a fifth more time for a number nobody reads.
    pytest -q -n 4 --reruns 1 --cov --cov-report=term --cov-report=xml "${floor[@]}" "${tests[@]}"
  else
    pytest -q -n 4 --reruns 1 "${tests[@]}"
  fi
  phase_mark 4
fi
echo "All checks passed."
