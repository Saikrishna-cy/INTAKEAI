#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_PY="${ROOT_DIR}/venv/bin/python"
ENV_FILE="${ROOT_DIR}/.env.mock.local"

if [[ ! -f "${VENV_PY}" ]]; then
  echo "Missing venv python at ${VENV_PY}"
  echo "Create it first: python3 -m venv venv && source venv/bin/activate && pip install -r requirements.txt"
  exit 1
fi

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "Missing ${ENV_FILE}"
  echo "Create it from template:"
  echo "  cp ${ROOT_DIR}/.env.mock.local.example ${ENV_FILE}"
  exit 1
fi

set -a
source "${ENV_FILE}"
set +a

HOST="${API_HOST:-127.0.0.1}"
PORT="${API_PORT:-8001}"

echo "Starting API in mock mode..."
echo "  CHAT_INTERVIEW_USE_MOCK_DATA=${CHAT_INTERVIEW_USE_MOCK_DATA:-unset}"
echo "  URL=http://${HOST}:${PORT}"

cd "${ROOT_DIR}"
exec "${VENV_PY}" -m uvicorn convo_backend.api.app:app --host "${HOST}" --port "${PORT}"
