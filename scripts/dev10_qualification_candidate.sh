#!/usr/bin/env bash
set -euo pipefail

source_result="${SOURCE:-}"
regressions_result="${REGRESSIONS:-}"
consumer_result="${CONSUMER:-}"

printf 'source-matrix=%s\nindependent-regressions=%s\nprivate-consumer=%s\n' \
  "$source_result" "$regressions_result" "$consumer_result"

if [[ "$source_result" != success || "$regressions_result" != success || "$consumer_result" != success ]]; then
  echo "::error::DEV-10 evidence incomplete or unsuccessful; no qualification granted"
  exit 1
fi

echo "DEV-10 evidence aggregate passed; candidate only, not protected applicability or programme acceptance"
