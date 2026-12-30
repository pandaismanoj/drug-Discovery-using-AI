#!/usr/bin/env python3
"""Small development HTTP API for the Android client."""
from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

from agent import Orchestrator, Store

MAX_BODY_BYTES = 128 * 1024
MAX_MOLECULES = 50


class AgentHandler(BaseHTTPRequestHandler):
    store_path = "runs/agent_state.sqlite"

    def _send_json(self, status: int, body: dict) -> None:
        payload = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._send_json(200, {"status": "ok"})
        else:
            self._send_json(404, {"status": "error", "error": "not found"})

    def do_POST(self) -> None:
        if self.path != "/screen":
            self._send_json(404, {"status": "error", "error": "not found"})
            return
        if self.headers.get_content_type() != "application/json":
            self._send_json(415, {"status": "error", "error": "Content-Type must be application/json"})
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self._send_json(400, {"status": "error", "error": "invalid Content-Length"})
            return
        if length < 0 or length > MAX_BODY_BYTES:
            self._send_json(413, {"status": "error", "error": "request body is too large"})
            return
        try:
            body = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_json(400, {"status": "error", "error": "body must be valid JSON"})
            return
        smiles = body.get("smiles") if isinstance(body, dict) else None
        target = body.get("target") if isinstance(body, dict) else None
        if not isinstance(smiles, list) or not smiles or len(smiles) > MAX_MOLECULES:
            self._send_json(400, {
                "status": "error",
                "error": f"smiles must be a non-empty array of at most {MAX_MOLECULES} strings",
            })
            return
        if any(not isinstance(item, str) or not item.strip() for item in smiles):
            self._send_json(400, {"status": "error", "error": "each SMILES value must be a non-empty string"})
            return
        if target is not None and not isinstance(target, str):
            self._send_json(400, {"status": "error", "error": "target must be a string"})
            return

        store = Store(self.store_path)
        try:
            report = Orchestrator(store=store).screen(smiles, target=target or None)
        finally:
            store.close()
        self._send_json(200, report)

    def log_message(self, format: str, *args) -> None:
        print(f"{self.address_string()} - {format % args}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="bind address (default: localhost only)")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--state", default="runs/agent_state.sqlite")
    args = parser.parse_args(argv)
    if not 0 < args.port < 65536:
        parser.error("--port must be between 1 and 65535")
    AgentHandler.store_path = args.state
    server = HTTPServer((args.host, args.port), AgentHandler)
    print(f"Agent API listening on http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping agent API")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
