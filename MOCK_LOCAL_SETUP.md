# Local Mock Setup (No API Keys)

This setup lets you run and validate backend interview flows without real API keys.
It is local-only and safe for git because `.env.mock.local` is ignored.

## 1) One-time setup

From repo root:

```bash
cp .env.mock.local.example .env.mock.local
chmod +x scripts/run_api_mock.sh scripts/check_api_mock.sh
```

## 2) Start backend in mock mode

```bash
./scripts/run_api_mock.sh
```

This starts FastAPI with:
- `CHAT_INTERVIEW_USE_MOCK_DATA=true`
- no OpenAI key required for chat interview route checks

Default URL is `http://127.0.0.1:8001`.

## 3) Check it quickly

In a second terminal:

```bash
./scripts/check_api_mock.sh
```

It will:
1. call `/health`
2. start a chat session via `/chat-interviews/start`
3. send a message via `/chat-interviews/{session_id}/messages`

## 4) Portal/manual QA

Point your frontend/portal backend URL to:

`http://127.0.0.1:8001`

Then test flows as a user. Changes in backend code will reflect immediately after restart.

## Notes

- `.env.mock.local` is gitignored, so pushes are safe.
- Keep production/staging env files separate.
- If you need different host/port, set in `.env.mock.local`:

```bash
API_HOST=127.0.0.1
API_PORT=8001
```
