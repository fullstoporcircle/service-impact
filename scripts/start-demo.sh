#!/usr/bin/env bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"
export PYTHONPATH="$ROOT_DIR/src${PYTHONPATH:+:$PYTHONPATH}"
DB_PATH="${SERVICE_IMPACT_DB:-$ROOT_DIR/data/service-impact-demo}"
"$ROOT_DIR/.venv-relate/bin/python" -m service_impact.demo --db "$DB_PATH"
exec "$ROOT_DIR/.venv-relate/bin/python" -m service_impact.web_app --db "$DB_PATH" --port "${SERVICE_IMPACT_PORT:-8501}"
