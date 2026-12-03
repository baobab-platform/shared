#!/usr/bin/env bash
set -euo pipefail

evaluator="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/dev10_qualification_candidate.sh"

assert_result() {
  local expected="$1" source="$2" regressions="$3" consumer="$4"
  local actual=0
  SOURCE="$source" REGRESSIONS="$regressions" CONSUMER="$consumer" bash "$evaluator" >/dev/null 2>&1 || actual=$?
  if [[ "$expected" == pass && "$actual" -ne 0 ]]; then
    echo "Expected pass for source=$source regressions=$regressions consumer=$consumer" >&2
    exit 1
  fi
  if [[ "$expected" == fail && "$actual" -eq 0 ]]; then
    echo "Expected fail for source=$source regressions=$regressions consumer=$consumer" >&2
    exit 1
  fi
}

# Positive path: only three explicit successes produce a passing candidate.
assert_result pass success success success

# Each upstream job failing independently must fail the aggregate.
assert_result fail failure success success
assert_result fail success failure success
assert_result fail success success failure

# Non-success terminal states, unknown states and missing evidence fail closed.
assert_result fail cancelled success success
assert_result fail success skipped success
assert_result fail unknown success success
assert_result fail "" success success
assert_result fail failure cancelled skipped

echo "DEV-10 qualification candidate decision tests passed"
