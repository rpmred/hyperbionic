#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
case "${1:-}" in
  work) shift; exec python3 tools/work.py "$@" ;;
  exec) shift; exec python3 tools/work.py exec "$@" ;;
  tty) shift; exec python3 tools/work.py tty "$@" ;;
  fetch) python3 tools/inputs.py; ./gradlew --quiet help ;;
  build) shift; if [[ ${1:-} == --offline ]]; then shift; fi; exec ./gradlew --offline --quiet assemble "$@" ;;
  preview|sdk)
    if [[ $# == 2 && ${2:-} == --compact ]]; then export HB_IMAGE_PROFILE=compact
    elif [[ $# == 2 && ${2:-} == --minimal ]]; then export HB_IMAGE_PROFILE=minimal
    elif [[ $# != 1 ]]; then echo "Usage: ./hb $1 [--compact|--minimal]" >&2; exit 2; fi
    ./hb build --offline; ./hb verify
    if [[ $1 == sdk ]]; then exec python3 tools/android_sdk.py; fi
    exec python3 tools/preview.py ;;
  verify) exec python3 tools/verify.py ;;
  beside) exec python3 tools/build.py --beside ;;
  run|qualify|report) exec python3 tools/phone.py "$@" ;;
  *) echo 'Usage: ./hb work --help | exec [--tty] [--serial DEVICE] -- CMD | tty [--serial DEVICE] -- CMD | fetch | build --offline | verify | preview [--compact|--minimal] | sdk [--compact|--minimal] | beside | run SUITE --serial DEVICE | qualify --serial DEVICE | report LOG'; exit 2 ;;
esac
