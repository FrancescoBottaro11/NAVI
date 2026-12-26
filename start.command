#!/usr/bin/env sh
# Start NAVI on macOS with a double click
cd "$(dirname "$0")" || exit 1
for p in python3.13 python3.12 python3.14 python3.11 python3; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(not (3, 11) <= sys.version_info[:2] <= (3, 14))'; then exec "$p" scripts/start.py "$@"; fi
done
echo "Python 3.11 to 3.14 is needed: https://www.python.org/downloads/"
printf "Press Enter to close… "; read -r _; exit 1
