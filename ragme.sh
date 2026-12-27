#!/bin/sh
# Launch RAGME (or any ragme module / script: ./ragme.sh eval/run.py ...). Everything but the launcher runs in a sandbox.
set -eu
cd "$(dirname "$0")"
umask 077
[ $# -gt 0 ] || set -- -m ragme.server
exec .venv/bin/python -I ragme/launcher.py "$@"
