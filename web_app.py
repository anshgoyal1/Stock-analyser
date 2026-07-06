#!/usr/bin/env python3
"""Local web UI for the Indian stock analyzer."""

from __future__ import annotations

import argparse
import json
import mimetypes
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from stock_analyzer import analyze, build_watchlist, result_to_payload


ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
WATCHLIST_CACHE: dict[str, tuple[float, dict]] = {}
WATCHLIST_TTL_SECONDS = 15 * 60


class AnalyzerHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        print(f"{self.address_string()} - {format % args}")

    def send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_static(self, path: Path) -> None:
        if not path.exists() or not path.is_file():
            self.send_error(404)
            return

        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)

        if parsed.path == "/api/analyze":
            params = parse_qs(parsed.query)
            stock = (params.get("stock") or [""])[0].strip()
            period = (params.get("period") or ["2y"])[0]
            interval = (params.get("interval") or ["1d"])[0]
            ssl_verify = (params.get("ssl") or ["auto"])[0]

            if not stock:
                self.send_json({"error": "Stock is required."}, 400)
                return

            try:
                result = analyze(
                    stock_query=stock,
                    period=period,
                    interval=interval,
                    with_chart=False,
                    ssl_verify=ssl_verify,
                )
                self.send_json(result_to_payload(result))
            except Exception as exc:
                self.send_json({"error": str(exc)}, 500)
            return

        if parsed.path == "/api/watchlist":
            params = parse_qs(parsed.query)
            ssl_verify = (params.get("ssl") or ["auto"])[0]
            limit = int((params.get("limit") or ["8"])[0])
            force = (params.get("refresh") or ["0"])[0] == "1"
            cache_key = f"{ssl_verify}:{limit}"
            cached = WATCHLIST_CACHE.get(cache_key)

            if cached and not force and time.time() - cached[0] < WATCHLIST_TTL_SECONDS:
                payload = dict(cached[1])
                payload["cached"] = True
                self.send_json(payload)
                return

            try:
                payload = build_watchlist(ssl_verify=ssl_verify, limit=limit)
                payload["cached"] = False
                WATCHLIST_CACHE[cache_key] = (time.time(), payload)
                self.send_json(payload)
            except Exception as exc:
                self.send_json({"error": str(exc)}, 500)
            return

        if parsed.path in {"/", "/index.html"}:
            self.send_static(STATIC_DIR / "index.html")
            return

        requested = (STATIC_DIR / parsed.path.lstrip("/")).resolve()
        if STATIC_DIR.resolve() not in requested.parents and requested != STATIC_DIR.resolve():
            self.send_error(403)
            return
        self.send_static(requested)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local stock analyzer UI.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8000, type=int)
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), AnalyzerHandler)
    print(f"Stock analyzer UI running at http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
