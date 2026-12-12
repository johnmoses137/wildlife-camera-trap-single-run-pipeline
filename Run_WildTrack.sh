#!/bin/sh
cd "$(dirname "$0")" || exit 1
for python in python3.12 python3.11 python3; do
    if command -v "$python" >/dev/null 2>&1; then
        exec "$python" launch.py "$@"
    fi
done
printf 'Install Python 3.11 or 3.12, then try again.\n' >&2
exit 1
