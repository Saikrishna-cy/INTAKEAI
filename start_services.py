#!/usr/bin/env python3
"""
Unified service starter for production deployment.

Target architecture
-------------------
- one unified FastAPI app for backend HTTP APIs
- one LiveKit agent runtime
- one lightweight proxy on port 8080

Runtime model
-------------
- Unified API runs on port 8001
- Proxy runs on port 8080 and forwards API traffic to 8001
- LiveKit agent runs in the main process

Notes
-----
This file assumes the consolidated API entrypoint exists at:

    src/convo_backend/api/app.py

with:

    from fastapi import FastAPI
    app = FastAPI(...)
"""

from __future__ import annotations

import json
import multiprocessing
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import requests
import uvicorn
from dotenv import load_dotenv

# Load environment variables early
load_dotenv(".env.local")

# Unified backend API app
from convo_backend.api.app import app as api_app


API_HOST = os.getenv("API_HOST", "0.0.0.0")
API_PORT = int(os.getenv("API_PORT", "8001"))
PROXY_HOST = os.getenv("PROXY_HOST", "0.0.0.0")
PROXY_PORT = int(os.getenv("PROXY_PORT", "8080"))
API_BASE_URL = f"http://127.0.0.1:{API_PORT}"

# Forward all backend-facing API surfaces through the proxy.
# Keep this explicit so non-API paths can still 404 cleanly.
PROXIED_PATH_PREFIXES: tuple[str, ...] = (
    "/api/",
    "/chat-interviews",
    "/highlight-reels",
    "/clips",
)

PROXIED_EXACT_PATHS: set[str] = {
    "/health",
}


def _should_proxy_path(path: str) -> bool:
    if path in PROXIED_EXACT_PATHS:
        return True
    return any(path.startswith(prefix) for prefix in PROXIED_PATH_PREFIXES)


def run_unified_api() -> None:
    """Run the unified FastAPI app."""
    print(f"Starting unified API on port {API_PORT}...")
    uvicorn.run(
        api_app,
        host=API_HOST,
        port=API_PORT,
        log_level=os.getenv("API_LOG_LEVEL", "info"),
    )


def run_livekit_agent() -> None:
    """Run the LiveKit agent using the CLI interface."""
    print("Starting LiveKit Agent...")
    subprocess.run([sys.executable, "agent.py", "start"], check=False)


class ApiProxyHandler(BaseHTTPRequestHandler):
    """Simple HTTP proxy that forwards external API traffic to the unified backend API."""

    server_version = "ConvoApiProxy/1.0"

    def _write_json(self, status_code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _forward_request(self) -> None:
        if self.path == "/api/proxy-health":
            self._write_json(
                200,
                {
                    "status": "healthy",
                    "proxy": "active",
                    "upstream": API_BASE_URL,
                },
            )
            return

        if not _should_proxy_path(self.path):
            self._write_json(
                404,
                {
                    "status": "error",
                    "message": f"Path not proxied: {self.path}",
                },
            )
            return

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(content_length) if content_length > 0 else None

            upstream_headers = {
                key: value
                for key, value in self.headers.items()
                if key.lower() not in {"host", "content-length", "connection"}
            }

            response = requests.request(
                method=self.command,
                url=f"{API_BASE_URL}{self.path}",
                headers=upstream_headers,
                data=body,
                timeout=60,
                allow_redirects=False,
            )

            self.send_response(response.status_code)

            for key, value in response.headers.items():
                if key.lower() in {
                    "content-length",
                    "connection",
                    "transfer-encoding",
                    "server",
                    "date",
                }:
                    continue
                self.send_header(key, value)

            self.send_header("Content-Length", str(len(response.content)))
            self.end_headers()
            self.wfile.write(response.content)

        except Exception as exc:
            self._write_json(
                500,
                {
                    "status": "error",
                    "message": str(exc),
                },
            )

    def do_GET(self) -> None:
        self._forward_request()

    def do_POST(self) -> None:
        self._forward_request()

    def do_PUT(self) -> None:
        self._forward_request()

    def do_PATCH(self) -> None:
        self._forward_request()

    def do_DELETE(self) -> None:
        self._forward_request()

    def do_OPTIONS(self) -> None:
        self._forward_request()

    def log_message(self, format: str, *args) -> None:
        """Suppress default BaseHTTPRequestHandler logging."""
        return


def run_proxy_server() -> HTTPServer:
    """Start the proxy server on the external port."""
    print(f"Starting API proxy on port {PROXY_PORT}...")
    server = HTTPServer((PROXY_HOST, PROXY_PORT), ApiProxyHandler)

    proxy_thread = threading.Thread(target=server.serve_forever, daemon=True)
    proxy_thread.start()

    print(f"API proxy started on port {PROXY_PORT}")
    return server


def _shutdown_process(process: multiprocessing.Process | None) -> None:
    """Best-effort process shutdown helper."""
    if process is None:
        return

    if process.is_alive():
        process.terminate()
        process.join(timeout=10)

    if process.is_alive():
        process.kill()
        process.join(timeout=5)


def main(argv: list[str]) -> int:
    """
    Entrypoint.

    Supported modes
    ---------------
    python start_services.py api
    python start_services.py agent
    python start_services.py proxy
    python start_services.py

    Default with no args:
    - start unified API in a child process
    - start proxy in a background thread
    - run LiveKit agent in main process
    """
    if len(argv) > 1:
        mode = argv[1].strip().lower()

        if mode == "api":
            run_unified_api()
            return 0

        if mode == "agent":
            run_livekit_agent()
            return 0

        if mode == "proxy":
            server = run_proxy_server()
            try:
                threading.Event().wait()
            except KeyboardInterrupt:
                print("\nShutting down proxy...")
                server.shutdown()
                server.server_close()
            return 0

        print(f"Unknown service: {argv[1]}")
        print("Usage: python start_services.py [api|agent|proxy]")
        return 1

    api_process: multiprocessing.Process | None = None
    proxy_server: HTTPServer | None = None

    try:
        api_process = multiprocessing.Process(target=run_unified_api, daemon=True)
        api_process.start()

        proxy_server = run_proxy_server()

        run_livekit_agent()
        return 0

    except KeyboardInterrupt:
        print("\nShutting down services...")
        return 0

    finally:
        if proxy_server is not None:
            try:
                proxy_server.shutdown()
                proxy_server.server_close()
            except Exception:
                pass

        _shutdown_process(api_process)
        print("Services stopped.")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))