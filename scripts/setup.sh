#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PYTHON="${CLOUDPILOT_PYTHON:-python3.12}"
"$PYTHON" -c 'import sys; assert sys.version_info[:2] == (3,12), "Use Python 3.12"'
if [[ -d .venv ]] && ! .venv/bin/python -c 'import sys; assert sys.version_info[:2] == (3,12)' 2>/dev/null; then
  mv .venv ".venv.copied-$(date +%Y%m%d-%H%M%S)"
fi
if [[ ! -x .venv/bin/python ]]; then "$PYTHON" -m venv .venv; fi
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install --upgrade pip
REQUIREMENTS=backend/requirements.lock.txt
if [[ ! -f "$REQUIREMENTS" ]]; then REQUIREMENTS=backend/requirements.txt; fi
python -m pip install -r "$REQUIREMENTS"
cd frontend
npm ci
echo "CloudPilot environment is ready."
echo "API: uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000"
echo "UI:  npm run dev"
