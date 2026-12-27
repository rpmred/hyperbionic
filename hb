#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
case "${1:-}" in
  fetch) python3 tools/inputs.py; ./gradlew --quiet help ;;
  build) shift; if [[ ${1:-} == --offline ]]; then shift; fi; exec ./gradlew --offline --quiet assemble "$@" ;;
  verify) exec python3 tools/verify.py ;;
  beside) exec python3 tools/build.py --beside ;;
  run|qualify|report) exec python3 tools/phone.py "$@" ;;
  *) echo 'Usage: ./hb fetch | build --offline | verify | beside | run SUITE --serial DEVICE | qualify --serial DEVICE | report LOG'; exit 2 ;;
esac
