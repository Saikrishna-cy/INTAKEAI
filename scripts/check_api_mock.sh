#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${ROOT_DIR}/.env.mock.local"

if [[ -f "${ENV_FILE}" ]]; then
  set -a
  source "${ENV_FILE}"
  set +a
fi

HOST="${API_HOST:-127.0.0.1}"
PORT="${API_PORT:-8001}"
BASE_URL="http://${HOST}:${PORT}"

echo "Checking mock API at ${BASE_URL}"

echo "1) Health"
curl -sS "${BASE_URL}/health" | sed -n '1,120p'
echo

echo "2) Start chat session (mock data path)"
START_RES="$(curl -sS -X POST "${BASE_URL}/chat-interviews/start" \
  -H "Content-Type: application/json" \
  -d '{"participant_id":"local-mock-user","language":"en"}')"
echo "${START_RES}" | sed -n '1,160p'
echo

SESSION_ID="$(echo "${START_RES}" | sed -n 's/.*"session_id":"\([^"]*\)".*/\1/p')"

if [[ -z "${SESSION_ID}" ]]; then
  echo "Could not parse session_id from /chat-interviews/start response."
  exit 1
fi

echo "3) Send participant message"
curl -sS -X POST "${BASE_URL}/chat-interviews/${SESSION_ID}/messages" \
  -H "Content-Type: application/json" \
  -d '{"text":"I liked the onboarding but got confused in checkout"}' | sed -n '1,220p'
echo

echo "Mock API check complete."
