#!/usr/bin/env python3
"""Local web UI for the Indian stock analyzer with SQLite caching."""

from __future__ import annotations

import argparse
import json
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from cache_db import (
    clear_cache,
    get_cache_stats,
    get_pinned_watchlist,
    get_recent_searches,
    toggle_pinned_watchlist,
)
from stock_analyzer import analyze, build_watchlist, result_to_payload, yahoo_get_json
from stock_search import fuzzy_search_stocks, sync_nse_master_catalog


ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static" if (ROOT / "static").is_dir() else ROOT


class AnalyzerHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        print(f"{self.address_string()} - {format % args}")

    def send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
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
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.end_headers()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/cache/clear":
            params = parse_qs(parsed.query)
            namespace = (params.get("namespace") or [None])[0]
            cleared = clear_cache(namespace=namespace)
            self.send_json({"cleared": cleared, "stats": get_cache_stats()})
            return
        if parsed.path == "/api/watchlist/toggle":
            length = int(self.headers.get("Content-Length") or 0)
            raw_body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                body = json.loads(raw_body.decode("utf-8"))
            except Exception:
                body = {}
            symbol = str(body.get("symbol") or "").strip()
            if not symbol:
                self.send_json({"error": "symbol is required"}, 400)
                return
            res = toggle_pinned_watchlist(
                symbol=symbol,
                name=str(body.get("name") or ""),
                exchange=str(body.get("exchange") or "NSE"),
                category=str(body.get("category") or "Stocks"),
            )
            self.send_json(res)
            return
        self.send_error(404)

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/cache":
            params = parse_qs(parsed.query)
            namespace = (params.get("namespace") or [None])[0]
            cleared = clear_cache(namespace=namespace)
            self.send_json({"cleared": cleared, "stats": get_cache_stats()})
            return
        self.send_error(404)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)

        if parsed.path == "/api/analyze":
            params = parse_qs(parsed.query)
            stock = (params.get("stock") or [""])[0].strip()
            period = (params.get("period") or ["2y"])[0]
            interval = (params.get("interval") or ["1d"])[0]
            ssl_verify = (params.get("ssl") or ["auto"])[0]
            force = (params.get("refresh") or ["0"])[0] == "1"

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
                    use_cache=not force,
                )
                self.send_json(result_to_payload(result))
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 404)
            except Exception as exc:
                self.send_json({"error": str(exc)}, 500)
            return

        if parsed.path == "/api/watchlist":
            params = parse_qs(parsed.query)
            ssl_verify = (params.get("ssl") or ["auto"])[0]
            limit = int((params.get("limit") or ["8"])[0])
            force = (params.get("refresh") or ["0"])[0] == "1"

            try:
                payload = build_watchlist(
                    ssl_verify=ssl_verify,
                    limit=limit,
                    use_cache=not force,
                )
                self.send_json(payload)
            except Exception as exc:
                self.send_json({"error": str(exc)}, 500)
            return

        if parsed.path == "/api/search":
            params = parse_qs(parsed.query)
            query = (params.get("q") or [""])[0]
            category = (params.get("category") or ["All"])[0]
            limit = int((params.get("limit") or ["8"])[0])
            include_remote = (params.get("remote") or ["1"])[0] == "1"
            enrich_quotes = (params.get("quotes") or ["0"])[0] == "1"
            ssl_verify = (params.get("ssl") or ["auto"])[0]
            results = fuzzy_search_stocks(
                query,
                category=category,
                limit=limit,
                include_remote=include_remote,
                enrich_quotes=enrich_quotes,
                ssl_verify=ssl_verify,
                yahoo_fetcher=yahoo_get_json,
            )
            self.send_json({"query": query, "category": category, "results": results})
            return

        if parsed.path == "/api/watchlist/saved":
            self.send_json({"items": get_pinned_watchlist()})
            return

        if parsed.path == "/api/recent":
            params = parse_qs(parsed.query)
            limit = int((params.get("limit") or ["8"])[0])
            self.send_json({"recent": get_recent_searches(limit=limit)})
            return

        if parsed.path == "/api/cache":
            self.send_json(get_cache_stats())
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

    threading.Thread(target=sync_nse_master_catalog, daemon=True).start()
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
