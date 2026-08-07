#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python -m pip install -r requirements.txt
export GRADIO_ANALYTICS_ENABLED=False
export PORT="${PORT:-7860}"
python app.py
