#!/bin/sh
# Starts the combat viewer on a Mac or Linux. The first run sets it up.
cd "$(dirname "$0")" || exit 1
[ -x .venv/bin/python ] || python3 -m venv .venv || { echo "Install Python 3 from https://www.python.org/downloads/ and try again."; exit 1; }
.venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt && exec .venv/bin/python app.py "$@"
