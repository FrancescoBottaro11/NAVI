#!/usr/bin/env sh
# Avvia Navi su macOS con un doppio clic
cd "$(dirname "$0")" || exit 1
for p in python3.13 python3.12 python3.14 python3.11 python3; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(not (3, 11) <= sys.version_info[:2] <= (3, 14))'; then exec "$p" scripts/avvia.py "$@"; fi
done
echo "Serve Python da 3.11 a 3.14: https://www.python.org/downloads/"
printf "Premi Invio per chiudere… "; read -r _; exit 1
