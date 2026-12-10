#!/bin/sh
# Point this checkout's git hooks at scripts/hooks (the pre-push privacy scan).
# Safe to run more than once.
set -e
cd "$(dirname "$0")/.."
if [ ! -d .git ] && ! git rev-parse --git-dir >/dev/null 2>&1; then
  echo "Not a git checkout; no hooks to install." >&2
  exit 0
fi
chmod +x scripts/hooks/pre-push
git config core.hooksPath scripts/hooks
echo "Installed the pre-push privacy hook (core.hooksPath = scripts/hooks)."
