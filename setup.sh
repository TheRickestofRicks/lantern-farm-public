#!/bin/sh
# Lantern Farm one-command setup.
#
#   ./setup.sh --name1 Ada --name2 Bram [--first 1|2] [--cli-player 1|2] [--port N]
#   ./setup.sh --dev ...     also make .venv with the test packages (requirements-dev.txt)
#   ./setup.sh --no-hooks    skip installing the pre-push privacy hook (git checkouts only)
#
# Playing needs only Python 3.10+. This writes config.local.json (private,
# gitignored) with your player names and fresh web keys; it never prints the keys.
set -e
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "Lantern Farm needs Python 3.10 or newer (python3 was not found)." >&2
  exit 1
fi
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "Lantern Farm needs Python 3.10 or newer; found $("$PY" --version 2>&1)." >&2
  exit 1
fi

DEV=0
HOOKS=1
for arg in "$@"; do
  if [ "$arg" = "--dev" ]; then DEV=1; fi
  if [ "$arg" = "--no-hooks" ]; then HOOKS=0; fi
done

# In a git checkout, install the pre-push privacy check (skip with --no-hooks).
if [ "$HOOKS" = 1 ] && [ -d .git ]; then
  sh scripts/install_hooks.sh
fi

if [ "$DEV" = 1 ]; then
  if [ ! -d .venv ]; then
    "$PY" -m venv .venv
  fi
  .venv/bin/python -m pip install --quiet --upgrade pip
  .venv/bin/python -m pip install --quiet -r requirements-dev.txt
  echo "Test packages installed in .venv. Run tests with:"
  echo "  .venv/bin/python -m unittest discover -p 'test_*.py'"
fi

# Pass everything except --dev on to cli.py setup.
for arg in "$@"; do
  shift
  [ "$arg" = "--dev" ] && continue
  [ "$arg" = "--no-hooks" ] && continue
  set -- "$@" "$arg"
done

"$PY" cli.py setup "$@"
echo
echo "Next:"
echo "  python3 cli.py new \"Our Farm\"     # start a farm"
echo "  python3 web.py                    # browser play; then: python3 cli.py links"
echo "  python3 cli.py export             # chatbot play (see CHATBOT_PROMPT.md)"
