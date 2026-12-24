#!/bin/sh
# Launch RAGME (or any ragme module / script: ./ragme.sh eval/run.py ...) inside the no-network sandbox.
set -eu
cd "$(dirname "$0")"
RAGME_HOME="${RAGME_HOME:-$HOME/.ragme}"; export RAGME_HOME
umask 077; mkdir -p "$RAGME_HOME/run"
RUN="$(cd "$RAGME_HOME/run" && pwd -P)"
[ $# -gt 0 ] || set -- -m ragme.server
exec sandbox-exec -D RUN="$RUN" -f sandbox.sb .venv/bin/python "$@"
