#!/usr/bin/env python3
"""Local web UI for the Indian stock analyzer with SQLite caching."""

from __future__ import annotations

import argparse
import functools
import hmac
import importlib
import json
import mimetypes
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse

from cache_db import (
    clear_cache,
    clear_dhan_credentials,
    close_paper_trade,
    export_backup,
    get_cache_stats,
    get_pinned_watchlist,
    get_recent_searches,
    import_backup,
    list_paper_trades,
    paper_trade_stats,
    record_paper_trade,
    set_dhan_credentials,
    toggle_pinned_watchlist,
)


@functools.lru_cache(maxsize=None)
def _mod(name: str) -> Any:
    """Lazy-import heavy data modules after the HTTP port is bound."""
    return importlib.import_module(name)


def _should_defer_catalog_sync() -> bool:
    flag = (os.environ.get("DEFER_CATALOG_SYNC") or "").strip().lower()
    if flag in {"1", "true", "yes"}:
        return True
    if flag in {"0", "false", "no"}:
        return False
    return bool(os.environ.get("RENDER"))


def _startup_warmup() -> None:
    """Warm heavy modules in the background so /healthz responds before imports finish."""
    for name in ("dhan_client", "stock_search", "stock_analyzer", "day_trade"):
        try:
            _mod(name)
        except Exception:
            pass
    if not _should_defer_catalog_sync():
        try:
            _mod("stock_search").sync_nse_master_catalog()
        except Exception:
            pass


ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static" if (ROOT / "static").is_dir() else ROOT

# Only these top-level asset files are published over HTTP. Everything else in the
# project folder (data/stock_cache.db, *.py sources, .cache/, charts/) stays private.
PUBLIC_ASSETS = frozenset({"index.html", "app.js", "styles.css", "favicon.ico"})

# A restore file is a few hundred KB at most; anything bigger is not a backup.
MAX_BACKUP_BYTES = 5 * 1024 * 1024


def normalize_public_host(value: str) -> str:
    """Lowercase a Host header value and drop a default :80 / :443 port."""
    host = (value or "").strip().lower()
    for suffix in (":443", ":80"):
        if host.endswith(suffix):
            return host[: -len(suffix)]
    return host


# Writes normally require a loopback Host. A reverse-proxied deployment opts in to
# its own public hostname(s) here, comma separated, e.g.
#   PUBLIC_HOSTS=trade.example.com
# Nothing else is accepted, so DNS-rebinding protection still holds: a name that is
# not listed resolves to this box and is then refused.
ALLOWED_PUBLIC_HOSTS = frozenset(
    host
    for host in (
        normalize_public_host(part)
        for part in (
            *(os.environ.get("PUBLIC_HOSTS") or "").split(","),
            os.environ.get("RENDER_EXTERNAL_HOSTNAME") or "",
        )
    )
    if host
)

# A public host is reachable by anyone holding the URL, so writes there need this
# shared secret as well. Unset means the public deployment serves reads only; a
# loopback Host never needs a token, so local use is unchanged.
WRITE_TOKEN = (os.environ.get("WRITE_TOKEN") or "").strip()
WRITE_COOKIE_NAME = "stock_analyzer_write_token"
WRITE_COOKIE_MAX_AGE = 30 * 24 * 60 * 60

DEFAULT_CORS_ORIGINS = ("https://anshgoyal1.github.io",)


def normalize_origin(value: str) -> str:
    parsed = urlparse((value or "").strip())
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return ""
    return f"{parsed.scheme.lower()}://{normalize_public_host(parsed.netloc)}"


ALLOWED_CORS_ORIGINS = frozenset(
    origin
    for origin in (
        normalize_origin(part)
        for part in (*DEFAULT_CORS_ORIGINS, *(os.environ.get("CORS_ORIGINS") or "").split(","))
    )
    if origin
)


def tokens_match(supplied: str, expected: str) -> bool:
    """Constant-time compare that tolerates non-ASCII input instead of raising."""
    if not supplied or not expected:
        return False
    try:
        return hmac.compare_digest(supplied, expected)
    except TypeError:
        return hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))


def float_query_param(
    params: dict[str, list[str]],
    name: str,
    default: float,
    *,
    minimum: float = 0.0,
    maximum: float = 1e9,
) -> float:
    """Parse a bounded numeric query parameter, raising ValueError for a 400 response."""
    raw = (params.get(name) or [str(default)])[0].strip()
    try:
        value = float(raw.replace(",", ""))
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number.") from None
    if not (minimum <= value <= maximum):
        raise ValueError(f"{name} must be between {minimum:g} and {maximum:g}.")
    return value


def int_query_param(
    params: dict[str, list[str]],
    name: str,
    default: int,
    *,
    minimum: int = 1,
    maximum: int = 50,
) -> int:
    """Parse a bounded integer query parameter, raising ValueError for a 400 response."""
    raw = (params.get(name) or [str(default)])[0].strip()
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be an integer.") from None
    if value < minimum or value > maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}.")
    return value


class AnalyzerHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        print(f"{self.address_string()} - {format % args}")

    def send_cors_headers(self) -> None:
        origin = self.cors_origin()
        if not origin:
            return
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")

    def send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_cors_headers()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not getattr(self, "_head_only", False):
            self.wfile.write(body)

    def send_download(self, payload: dict, filename: str) -> None:
        """Send a JSON body as a file, never cached."""
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Cache-Control", "no-store")
        self.send_cors_headers()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not getattr(self, "_head_only", False):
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
        if not getattr(self, "_head_only", False):
            self.wfile.write(body)

    def do_HEAD(self) -> None:
        # Uptime checks and prefetchers send HEAD; answer with GET's headers only.
        self._head_only = True
        self.do_GET()

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        origin = self.cors_origin()
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Write-Token")
            self.send_header("Access-Control-Max-Age", "600")
            if (self.headers.get("Access-Control-Request-Private-Network") or "").lower() == "true":
                self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Content-Length", "0")
        self.end_headers()

    @staticmethod
    def is_loopback_host(host_header: str) -> bool:
        """True only for Host values that name this machine (defeats DNS rebinding)."""
        raw = (host_header or "").strip().lower()
        if not raw:
            return False
        if raw.startswith("["):
            end = raw.find("]")
            if end == -1:
                return False
            host, rest = raw[1:end], raw[end + 1 :]
            if rest and not (rest.startswith(":") and rest[1:].isdigit()):
                return False
        elif raw.count(":") == 1:
            host, port = raw.split(":", 1)
            if not port.isdigit():
                return False
        else:
            host = raw
        if host in {"localhost", "127.0.0.1", "::1", "0:0:0:0:0:0:0:1"}:
            return True
        parts = host.split(".")
        return (
            len(parts) == 4
            and parts[0] == "127"
            and all(part.isdigit() and 0 <= int(part) <= 255 for part in parts[1:])
        )

    def cors_origin(self) -> str | None:
        """Return the request Origin if it is an allow-listed frontend origin."""
        raw = (self.headers.get("Origin") or "").strip()
        if not raw:
            return None
        normalized = normalize_origin(raw)
        if not normalized or normalized not in ALLOWED_CORS_ORIGINS:
            return None
        return raw

    def origin_allowed(self) -> bool:
        """Allow writes from this server's own origin, allow-listed frontends, or CLI clients."""
        origin = (self.headers.get("Origin") or "").strip()
        if not origin:
            return True
        parsed_origin = urlparse(origin)
        if parsed_origin.scheme not in {"http", "https"} or not parsed_origin.netloc:
            return False
        if normalize_origin(origin) in ALLOWED_CORS_ORIGINS:
            return True
        host = normalize_public_host(self.headers.get("Host") or "")
        return bool(host) and normalize_public_host(parsed_origin.netloc) == host

    def host_allowed(self) -> bool:
        """Loopback, or a hostname this deployment explicitly allow-listed."""
        host = self.headers.get("Host") or ""
        if not host.strip():
            return False
        if self.is_loopback_host(host):
            return True
        return normalize_public_host(host) in ALLOWED_PUBLIC_HOSTS

    @staticmethod
    def query_param(query: str, name: str) -> str:
        """Read one query value verbatim, so a token keeps its + and = characters."""
        for part in (query or "").split("&"):
            key, _, value = part.partition("=")
            if key == name:
                return unquote(value).strip()
        return ""

    def request_write_token(self) -> str:
        """The shared secret from the X-Write-Token header or the unlock cookie."""
        header = (self.headers.get("X-Write-Token") or "").strip()
        if header:
            return header
        for chunk in (self.headers.get("Cookie") or "").split(";"):
            name, _, value = chunk.strip().partition("=")
            if name == WRITE_COOKIE_NAME:
                return unquote(value.strip())
        return ""

    def write_token_ok(self) -> bool:
        if not WRITE_TOKEN:
            return False
        return tokens_match(self.request_write_token(), WRITE_TOKEN)

    def require_local_write(self) -> bool:
        """Gate every write on an allowed Host, a matching Origin and the write token."""
        if not self.host_allowed():
            self.send_json(
                {"error": "Requests must target a loopback or an allow-listed host."}, 403
            )
            return False
        if not self.origin_allowed():
            self.send_json({"error": "Cross-origin requests are not allowed."}, 403)
            return False
        if self.is_loopback_host(self.headers.get("Host") or ""):
            return True
        # Anyone who has the public URL reaches this point, so writes need the secret.
        if not WRITE_TOKEN:
            self.send_json(
                {"error": "This deployment is read-only. Set WRITE_TOKEN to enable writes."},
                403,
            )
            return False
        if not self.write_token_ok():
            self.send_json(
                {
                    "error": "A write token is required. Open /?write_token=<token> once in "
                    "this browser, or send the X-Write-Token header."
                },
                401,
            )
            return False
        return True

    def backup_access(self) -> bool | None:
        """Whether this download may carry the saved Dhan token.

        A backup is a read, so an allow-listed public host is still served one; it just
        keeps the access token out unless the request proves it holds the write token.
        None means the request was refused and its response has already been sent.
        """
        if not self.host_allowed():
            self.send_json(
                {"error": "Requests must target a loopback or an allow-listed host."}, 403
            )
            return None
        if self.is_loopback_host(self.headers.get("Host") or ""):
            return True
        # A token that was offered but is wrong is a mistake worth reporting, not a
        # reason to hand back a backup silently missing its credentials.
        if self.request_write_token() and not self.write_token_ok():
            self.send_json(
                {"error": "That write token is not valid. Open /?write_token=<token> once in this browser."},
                401,
            )
            return None
        return bool(WRITE_TOKEN) and self.write_token_ok()

    def send_write_unlock(self) -> None:
        """Trade a correct ?write_token= for an HttpOnly cookie, then drop it from the URL."""
        cookie = (
            f"{WRITE_COOKIE_NAME}={quote(WRITE_TOKEN, safe='')}; Path=/; "
            f"Max-Age={WRITE_COOKIE_MAX_AGE}; HttpOnly; SameSite=Strict"
        )
        if not self.is_loopback_host(self.headers.get("Host") or ""):
            cookie += "; Secure"
        self.send_response(303)
        self.send_header("Location", "/")
        self.send_header("Set-Cookie", cookie)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self) -> None:
        if not self.require_local_write():
            return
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
        if parsed.path == "/api/dhan/config":
            content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if content_type != "application/json":
                self.send_json({"error": "Content-Type must be application/json."}, 415)
                return
            length = int(self.headers.get("Content-Length") or 0)
            raw_body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                body = json.loads(raw_body.decode("utf-8"))
            except Exception:
                body = {}
            client_id = str(body.get("client_id") or "").strip()
            access_token = str(body.get("access_token") or "").strip()
            if not client_id or not access_token:
                self.send_json({"error": "Both client_id and access_token are required."}, 400)
                return
            set_dhan_credentials(client_id, access_token)
            self.send_json(_mod("dhan_client").get_dhan_status())
            return
        if parsed.path == "/api/backup/restore":
            content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if content_type != "application/json":
                self.send_json({"error": "Content-Type must be application/json."}, 415)
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BACKUP_BYTES:
                self.send_json({"error": "That backup file is larger than 5 MB."}, 413)
                return
            raw_body = self.rfile.read(length) if length > 0 else b""
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception:
                self.send_json({"error": "the backup file must be JSON"}, 400)
                return
            try:
                restored = import_backup(payload)
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            self.send_json({"restored": restored, "dhan": _mod("dhan_client").get_dhan_status()})
            return
        if parsed.path == "/api/dhan/sync":
            synced = _mod("stock_search").sync_nse_master_catalog(force=True)
            self.send_json({"synced": synced, "stats": get_cache_stats(), "dhan": _mod("dhan_client").get_dhan_status()})
            return
        if parsed.path in {"/api/daytrade/paper", "/api/daytrade/paper/close"}:
            content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if content_type != "application/json":
                self.send_json({"error": "Content-Type must be application/json."}, 415)
                return
            length = int(self.headers.get("Content-Length") or 0)
            raw_body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                body = json.loads(raw_body.decode("utf-8"))
            except Exception:
                self.send_json({"error": "body must be valid JSON"}, 400)
                return
            try:
                if parsed.path == "/api/daytrade/paper":
                    trade = record_paper_trade(
                        str(body.get("symbol") or ""),
                        body.get("shares"),
                        body.get("entry"),
                        body.get("stop"),
                        body.get("target"),
                    )
                    status = 201
                else:
                    trade = close_paper_trade(body.get("id"), body.get("exit_price"))
                    status = 200
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            self.send_json({"trade": trade, "stats": paper_trade_stats()}, status)
            return
        self.send_error(404)

    def do_DELETE(self) -> None:
        if not self.require_local_write():
            return
        parsed = urlparse(self.path)
        if parsed.path == "/api/cache":
            params = parse_qs(parsed.query)
            namespace = (params.get("namespace") or [None])[0]
            cleared = clear_cache(namespace=namespace)
            self.send_json({"cleared": cleared, "stats": get_cache_stats()})
            return
        if parsed.path == "/api/dhan/config":
            clear_dhan_credentials()
            self.send_json(_mod("dhan_client").get_dhan_status())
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
                sa = _mod("stock_analyzer")
                result = sa.analyze(
                    stock_query=stock,
                    period=period,
                    interval=interval,
                    with_chart=False,
                    ssl_verify=ssl_verify,
                    use_cache=not force,
                )
                self.send_json(sa.result_to_payload(result))
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 404)
            except Exception as exc:
                self.send_json({"error": str(exc)}, 500)
            return

        if parsed.path == "/api/watchlist":
            params = parse_qs(parsed.query)
            ssl_verify = (params.get("ssl") or ["auto"])[0]
            force = (params.get("refresh") or ["0"])[0] == "1"
            try:
                limit = int_query_param(params, "limit", 8)
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return

            try:
                payload = _mod("stock_analyzer").build_watchlist(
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
            try:
                limit = int_query_param(params, "limit", 8)
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            include_remote = (params.get("remote") or ["1"])[0] == "1"
            enrich_quotes = (params.get("quotes") or ["0"])[0] == "1"
            ssl_verify = (params.get("ssl") or ["auto"])[0]
            results = _mod("stock_search").fuzzy_search_stocks(
                query,
                category=category,
                limit=limit,
                include_remote=include_remote,
                enrich_quotes=enrich_quotes,
                ssl_verify=ssl_verify,
                yahoo_fetcher=_mod("stock_analyzer").yahoo_get_json,
            )
            self.send_json({"query": query, "category": category, "results": results})
            return

        if parsed.path == "/api/watchlist/saved":
            self.send_json({"items": get_pinned_watchlist()})
            return

        if parsed.path == "/api/recent":
            params = parse_qs(parsed.query)
            try:
                limit = int_query_param(params, "limit", 8)
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            self.send_json({"recent": get_recent_searches(limit=limit)})
            return

        if parsed.path == "/api/daytrade/paper":
            params = parse_qs(parsed.query)
            try:
                limit = int_query_param(params, "limit", 25, maximum=100)
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            day = (params.get("day") or [None])[0]
            self.send_json({
                "trades": list_paper_trades(limit=limit, day=day),
                "stats": paper_trade_stats(day),
            })
            return

        if parsed.path == "/api/daytrade/scan":
            params = parse_qs(parsed.query)
            try:
                limit = int_query_param(params, "limit", 12, maximum=25)
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            symbols = [s for s in (params.get("symbols") or [""])[0].split(",") if s.strip()]
            try:
                dt_mod = _mod("day_trade")
                payload = dt_mod.scan_daily_setups(
                    symbols or _mod("stock_analyzer").DEFAULT_WATCHLIST_UNIVERSE,
                    limit=limit,
                )
            except Exception as exc:
                self.send_json({"error": f"scan failed: {exc}"}, 502)
                return
            payload["source"] = "Yahoo daily closes via SQLite cache"
            self.send_json(payload)
            return

        if parsed.path == "/api/daytrade/plan":
            params = parse_qs(parsed.query)
            symbol = (params.get("symbol") or [""])[0].strip()
            if not symbol:
                self.send_json({"error": "symbol is required"}, 400)
                return
            stop_rule = (params.get("stop") or ["or_mid"])[0].strip().lower()
            if stop_rule not in {"or_mid", "or_low", "or_high"}:
                self.send_json({"error": "stop must be or_mid, or_low or or_high"}, 400)
                return
            try:
                budget = float_query_param(params, "budget", 100_000.0, minimum=1.0, maximum=100_000_000.0)
                max_loss = float_query_param(params, "max_loss", 1_000.0, minimum=1.0, maximum=1_000_000.0)
                target_r = float_query_param(params, "target_r", 2.0, minimum=0.1, maximum=20.0)
                replays = int_query_param(params, "replays", 10_000, minimum=100, maximum=20_000)
                or_minutes = int_query_param(params, "or_minutes", 15, minimum=5, maximum=60)
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            dt_mod = _mod("day_trade")
            try:
                payload = dt_mod.build_day_trade_plan(
                    symbol,
                    budget=budget,
                    max_loss=max_loss,
                    stop_rule=stop_rule,
                    target_r=target_r,
                    or_minutes=or_minutes,
                    replays=replays,
                )
            except dt_mod.DayTradeError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            except Exception as exc:
                self.send_json({"error": f"plan failed: {exc}"}, 502)
                return
            self.send_json(payload)
            return

        if parsed.path == "/healthz":
            self.send_json({"status": "ok"})
            return

        if parsed.path == "/api/backup":
            include_credentials = self.backup_access()
            if include_credentials is None:
                return
            stamp = time.strftime("%Y%m%d-%H%M", time.localtime())
            self.send_download(
                export_backup(include_credentials=include_credentials),
                f"stock-analyser-backup-{stamp}.json",
            )
            return

        if parsed.path == "/api/cache":
            self.send_json(get_cache_stats())
            return

        if parsed.path == "/api/dhan/config":
            self.send_json(_mod("dhan_client").get_dhan_status())
            return

        if parsed.path in {"/", "/index.html"}:
            supplied = self.query_param(parsed.query, "write_token")
            if tokens_match(supplied, WRITE_TOKEN):
                self.send_write_unlock()
                return
            self.send_static(STATIC_DIR / "index.html")
            return

        asset_name = parsed.path.lstrip("/")
        if asset_name not in PUBLIC_ASSETS:
            self.send_error(404)
            return
        requested = (STATIC_DIR / asset_name).resolve()
        if requested.parent != STATIC_DIR.resolve():
            self.send_error(404)
            return
        self.send_static(requested)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local stock analyzer UI.")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", default=int(os.environ.get("PORT", "8000")), type=int)
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), AnalyzerHandler)
    print(f"Stock analyzer UI running at http://{args.host}:{args.port}", flush=True)
    threading.Thread(target=_startup_warmup, daemon=True).start()
    if ALLOWED_PUBLIC_HOSTS:
        allowed = ", ".join(sorted(ALLOWED_PUBLIC_HOSTS))
        print(f"Writes also accepted for public host(s): {allowed}", flush=True)
        if WRITE_TOKEN:
            print("Public writes require the write token.", flush=True)
        else:
            print("No WRITE_TOKEN set: public hosts are read-only.", flush=True)
        print(
            "Backups: downloads carry the Dhan token for loopback or unlocked requests only.",
            flush=True,
        )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
