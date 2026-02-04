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

    def do_POST(self):
        """Handle POST requests and forward to translation API."""
        if self.path == '/api/translate-study':
            try:
                # Read the request body
                content_length = int(self.headers.get('Content-Length', 0))
                body = self.rfile.read(content_length)

                # Forward to the translation API on port 8001
                response = requests.post(
                    'http://localhost:8001/api/translate-study',
                    data=body,
                    headers={'Content-Type': 'application/json'},
                    timeout=30
                )

                # Send response back
                self.send_response(response.status_code)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(response.content)

            except Exception as e:
                # Send error response
                self.send_response(500)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                error_response = json.dumps({"status": "error", "message": str(e)})
                self.wfile.write(error_response.encode())
        else:
            self.send_response(404)
            self.end_headers()

    def do_GET(self):
        """Handle GET requests for health checks."""
        if self.path == '/api/translation-proxy-health':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            response = json.dumps({"status": "healthy", "proxy": "active"})
            self.wfile.write(response.encode())
        else:
            self.send_response(404)
            self.end_headers()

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