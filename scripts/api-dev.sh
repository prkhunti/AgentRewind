#!/bin/sh
set -eu
export PYTHONPATH="packages${PYTHONPATH:+:$PYTHONPATH}"
exec python -m uvicorn apps.api.main:app --host 127.0.0.1 --port "${PORT:-7311}" --reload
