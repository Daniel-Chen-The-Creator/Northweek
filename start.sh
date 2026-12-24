#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
if [ ! -x .venv/bin/python ]; then
  py=""
  for candidate in python3 python3.12 python3.13 python3.11; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys, venv, ensurepip; sys.exit(sys.version_info < (3,11))'; then
      py="$candidate"
      break
    fi
  done
  if [ -z "$py" ]; then
    echo "Install Python 3.11 or newer with venv and ensurepip (python3-venv on Debian) and retry." >&2
    exit 1
  fi
  "$py" -m venv .venv
fi
if ! cmp -s requirements.txt .venv/.nortivation-requirements; then
  .venv/bin/python -m pip install -r requirements.txt
  cp requirements.txt .venv/.nortivation-requirements
fi
exec .venv/bin/python run.py
