#!/usr/bin/env python3
"""
Unified service starter for production deployment.
Starts both the LiveKit agent and translation API in the same container.
Includes a simple proxy to forward translation requests from port 8080 to 8001.
"""

import asyncio
import multiprocessing
import subprocess
import sys
import os
from dotenv import load_dotenv
import requests
from http.server import HTTPServer, BaseHTTPRequestHandler
import threading
import json

# Load environment variables
load_dotenv('.env.local')

import uvicorn
from api_translation import app as translation_app

TRANSLATION_API_BASE_URL = "http://localhost:8001"
PROXIED_PATH_PREFIXES = (
    "/chat-interviews",
    "/api/translation-status",
)
PROXIED_EXACT_PATHS = {
    "/api/translate-study",
    "/health",
}

def run_translation_api():
    """Run the translation API server."""
    print("Starting Translation API on port 8001...")
    uvicorn.run(
        translation_app,
        host="0.0.0.0",
        port=8001,
        log_level="info"
    )

def run_livekit_agent():
    """Run the LiveKit agent using the CLI interface."""
    print("Starting LiveKit Agent...")
    # Use subprocess to run the agent with 'start' command
    subprocess.run([sys.executable, "agent.py", "start"])

class TranslationProxyHandler(BaseHTTPRequestHandler):
    """Simple HTTP proxy handler for translation API requests."""

    def _should_proxy(self) -> bool:
        if self.path in PROXIED_EXACT_PATHS:
            return True
        return any(self.path.startswith(prefix) for prefix in PROXIED_PATH_PREFIXES)

    def _forward_request(self) -> None:
        if self.path == "/api/translation-proxy-health":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            response = json.dumps({"status": "healthy", "proxy": "active"})
            self.wfile.write(response.encode())
            return

        if not self._should_proxy():
            self.send_response(404)
            self.end_headers()
            return

        try:
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length) if content_length > 0 else None
            upstream_headers = {
                key: value
                for key, value in self.headers.items()
                if key.lower() not in {"host", "content-length"}
            }

            response = requests.request(
                method=self.command,
                url=f"{TRANSLATION_API_BASE_URL}{self.path}",
                headers=upstream_headers,
                data=body,
                timeout=30,
                allow_redirects=False,
            )

            self.send_response(response.status_code)
            for key, value in response.headers.items():
                if key.lower() in {"content-length", "connection", "transfer-encoding", "server", "date"}:
                    continue
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(response.content)

        except Exception as e:
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            error_response = json.dumps({"status": "error", "message": str(e)})
            self.wfile.write(error_response.encode())

    def do_POST(self):
        """Forward POST requests to the translation/chat API."""
        self._forward_request()

    def do_GET(self):
        """Forward GET requests to the translation/chat API."""
        self._forward_request()

    def do_OPTIONS(self):
        """Forward CORS preflight requests to the translation/chat API."""
        self._forward_request()

    def log_message(self, format, *args):
        """Suppress default logging."""
        pass

def run_proxy_server():
    """Run a simple proxy server on port 8080."""
    print("Starting translation proxy on port 8080...")
    server = HTTPServer(('0.0.0.0', 8080), TranslationProxyHandler)

    # Run in thread
    proxy_thread = threading.Thread(target=server.serve_forever, daemon=True)
    proxy_thread.start()
    print("Translation proxy started on port 8080")

if __name__ == "__main__":
    # Check if we should run only one service (for debugging)
    if len(sys.argv) > 1:
        if sys.argv[1] == "agent":
            run_livekit_agent()
        elif sys.argv[1] == "translation":
            run_translation_api()
        else:
            print(f"Unknown service: {sys.argv[1]}")
            print("Usage: python start_services.py [agent|translation]")
            sys.exit(1)
    else:
        # Run all services in production
        # Start translation API in a separate process
        translation_process = multiprocessing.Process(target=run_translation_api)
        translation_process.start()

        # Start the proxy server (runs in thread)
        run_proxy_server()

        # Run LiveKit agent in main process
        try:
            run_livekit_agent()
        except KeyboardInterrupt:
            print("\nShutting down services...")
            translation_process.terminate()
            translation_process.join()
            print("Services stopped.")
