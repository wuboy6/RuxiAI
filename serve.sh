#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec python3 -B scripts/ruxiai.py serve --choose --demo --open "$@"
