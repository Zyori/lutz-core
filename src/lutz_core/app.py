"""Run a single-user dashboard on loopback, or speak MCP over stdio."""

import argparse
import json
import os
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, protocol
from .tools import Tools
from .workspace import Workspace

WEB = Path(__file__).parent / "web"
ASSETS = {
    "/": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/desk.js": ("desk.js", "text/javascript"),
}


def handler(workspace: Workspace, demo: bool):
    token = secrets.token_hex(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Never put request paths or record contents in access logs.

        def reply(self, code, body, mime="application/json"):
            if mime == "application/json":
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            )
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def local(self):
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def do_GET(self):
            if not self.local():
                return self.reply(403, {"error": "Open the printed loopback address."})
            if self.path not in ASSETS:
                return self.reply(404, {"error": "Not found."})
            file, mime = ASSETS[self.path]
            body = (WEB / file).read_bytes()
            if self.path == "/":
                body = body.replace(b"__TOKEN__", token.encode()).replace(
                    b"__MODE__", b"Demo" if demo else b"Local"
                )
            self.reply(200, body, mime)

        def do_POST(self):
            if (
                not self.local()
                or self.headers.get("Origin") != "http://" + self.headers["Host"]
                or not secrets.compare_digest(self.headers.get("X-Lutz", "").encode(), token.encode())
            ):
                return self.reply(403, {"error": "Refresh the dashboard to reconnect."})
            if self.path != "/api" or self.headers.get_content_type() != "application/json":
                return self.reply(400, {"error": "Expected a JSON request."})
            try:
                size = int(self.headers["Content-Length"])
                if not 0 < size <= 16384:
                    raise ValueError("Invalid request size.")
                data = json.loads(self.rfile.read(size))
                action = data["action"]
                fields = data.get("fields", {})
                if not isinstance(fields, dict) or not isinstance(action, str):
                    raise TypeError("Expected a named action and fields.")
                result = None if action == "state" else workspace.change(action, fields)
                output = {"state": workspace.dashboard(), "result": result}
            except (KeyError, TypeError, AttributeError, RecursionError, json.JSONDecodeError):
                return self.reply(400, {"error": "Check the supplied fields or provider response."})
            except ValueError as exc:
                return self.reply(400, {"error": str(exc)[:240]})
            except OSError:
                return self.reply(
                    502, {"error": "Could not reach the provider. Check the board and try again."}
                )
            except Exception as exc:  # noqa: BLE001 - never expose internal errors over HTTP
                print("Request failed", type(exc).__name__, file=sys.stderr)
                return self.reply(500, {"error": "Could not complete the request. Check local storage."})
            self.reply(200, output)

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["serve", "mcp"])
    parser.add_argument("--home", type=Path, default=Path.home() / ".lutz")
    parser.add_argument("--demo", action="store_true", help="Use a separate directory with examples")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    os.umask(0o077)
    workspace = Workspace(args.home / "demo" if args.demo else args.home)
    if args.demo:
        workspace.demo()
    if args.mode == "mcp":
        tools = Tools(workspace)

        def handle(message, dispatcher):
            return protocol.handle_rpc_message(
                message, dispatcher, tools=tools.definitions(), name="lutz-core", version=__version__
            )

        return protocol.serve(handle, tools)
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler(workspace, args.demo)) as server:
        print(f"Open http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
