#!/bin/sh
# Double-click to start. If RAGME is already running, its window comes back. Closing this window quits it.
cd "$(dirname "$0")"
[ -d .venv ] && [ -f models/chat.gguf ] || ./setup.sh || exit 1
exec ./ragme.sh
