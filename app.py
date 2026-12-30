"""Run the local Netflix database chat with Python's built-in web server."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import webbrowser

import assistant

STATIC = Path(__file__).resolve().parent / "static"
ASSETS = {"/": ("index.html", "text/html; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8"),
          "/chat.js": ("chat.js", "text/javascript; charset=utf-8")}


def clean_history(value):
    if not isinstance(value, list):
        return []
    history = []
    for turn in value[-2:]:
        if not isinstance(turn, dict) or not isinstance(turn.get("sql"), str):
            continue
        columns = turn.get("columns", [])
        rows = turn.get("rows", [])
        history.append({
            "question": str(turn.get("question", ""))[:1000],
            "sql": turn["sql"][:12000],
            "columns": [str(c)[:100] for c in columns[:20]] if isinstance(columns, list) else [],
            "rows": [[str(v)[:200] if isinstance(v, str) else v for v in row[:20]]
                     for row in rows[:5] if isinstance(row, list)] if isinstance(rows, list) else [],
        })
    return history


class Handler(BaseHTTPRequestHandler):
    server_version = "NetflixLocalChat/1.0"

    def send_bytes(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, value):
        self.send_bytes(status, json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8"),
                        "application/json; charset=utf-8")

    def valid_host(self):
        port = self.server.server_address[1]
        return self.headers.get("Host", "") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def do_GET(self):
        if not self.valid_host():
            return self.send_json(403, {"error": "Local access only."})
        if self.path == "/api/status":
            try:
                tags = assistant.local_request("/api/tags", timeout=3)
                models = [m.get("name", "") for m in tags.get("models", [])]
                return self.send_json(200, {"model": assistant.MODEL, "ready": assistant.MODEL in models})
            except RuntimeError:
                return self.send_json(200, {"model": assistant.MODEL, "ready": False})
        if self.path in ASSETS:
            filename, content_type = ASSETS[self.path]
            return self.send_bytes(200, (STATIC / filename).read_bytes(), content_type)
        self.send_json(404, {"error": "Not found."})

    def do_POST(self):
        origin = self.headers.get("Origin")
        if not self.valid_host() or (origin and origin != "http://" + self.headers.get("Host", "")):
            return self.send_json(403, {"error": "Local access only."})
        if self.path != "/api/ask":
            return self.send_json(404, {"error": "Not found."})
        if self.headers.get_content_type() != "application/json":
            return self.send_json(415, {"error": "JSON required."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 50000:
                return self.send_json(413, {"error": "Request too large or empty."})
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("Invalid request.")
            question = payload.get("question", "")
            if not isinstance(question, str) or not 1 <= len(question.strip()) <= 1000:
                raise ValueError("Enter a question of up to 1,000 characters.")
            result = assistant.answer(question.strip(), clean_history(payload.get("history")))
            self.send_json(200, result)
        except (ValueError, RuntimeError) as exc:
            self.send_json(400, {"error": str(exc)})
        except Exception:
            self.send_json(500, {"error": "Something went wrong. Please try again."})


def main():
    parser = argparse.ArgumentParser(description="Local chat for the Netflix SQLite database")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--open", action="store_true", help="Open the browser after starting")
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    address = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"Netflix local chat: {address}", flush=True)
    if args.open:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
