#!/bin/sh
cd "$(dirname "$0")" || exit 1
if python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
    exec python3 run.py demo --open --port 0
fi
printf '%s\n' 'Please install Python 3.9 or later from https://www.python.org/downloads/'
exit 1
