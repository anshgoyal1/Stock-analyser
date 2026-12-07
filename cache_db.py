"""Thread-safe SQLite caching, search history, watchlist, and settings store."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
DEFAULT_DB_PATH = ROOT / "data" / "stock_cache.db"

DEFAULT_TTLS = {
    "search": 24 * 60 * 60,       # 24 hours
    "history": 10 * 60,           # 10 minutes
    "fundamentals": 6 * 60 * 60,  # 6 hours
    "news": 30 * 60,              # 30 minutes
    "analysis": 10 * 60,          # 10 minutes
    "watchlist": 15 * 60,         # 15 minutes
    "quote": 5 * 60,              # 5 minutes
    "catalog": 7 * 24 * 60 * 60,  # 7 days
}

_WRITE_LOCK = threading.Lock()
_INITIALIZED_PATHS: set[str] = set()


def get_db_path() -> Path:
    custom = os.environ.get("STOCK_ANALYZER_CACHE_DB")
    return Path(custom).expanduser().resolve() if custom else DEFAULT_DB_PATH


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    _ensure_schema(conn, str(path))
    return conn


def _ensure_schema(conn: sqlite3.Connection, path_key: str) -> None:
    if path_key in _INITIALIZED_PATHS:
        return
    with _WRITE_LOCK:
        if path_key in _INITIALIZED_PATHS:
            return
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS kv_cache (
                namespace TEXT NOT NULL,
                cache_key TEXT NOT NULL,
                value_json TEXT NOT NULL,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL,
                hit_count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (namespace, cache_key)
            );
            CREATE INDEX IF NOT EXISTS idx_kv_cache_expires
                ON kv_cache (expires_at);

            CREATE TABLE IF NOT EXISTS recent_searches (
                symbol TEXT PRIMARY KEY,
                query TEXT NOT NULL,
                company_name TEXT NOT NULL,
                currency TEXT NOT NULL DEFAULT 'INR',
                current_price REAL,
                action TEXT,
                combined_score REAL,
                searched_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_recent_searches_time
                ON recent_searches (searched_at DESC);

            CREATE TABLE IF NOT EXISTS pinned_watchlist (
                symbol TEXT PRIMARY KEY,
                ticker TEXT NOT NULL,
                name TEXT NOT NULL,
                exchange TEXT NOT NULL DEFAULT 'NSE',
                category TEXT NOT NULL DEFAULT 'Stocks',
                added_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_pinned_watchlist_time
                ON pinned_watchlist (added_at DESC);

            CREATE TABLE IF NOT EXISTS app_settings (
                setting_key TEXT PRIMARY KEY,
                setting_value TEXT NOT NULL,
                updated_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS paper_trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                shares INTEGER NOT NULL,
                entry REAL NOT NULL,
                stop REAL NOT NULL,
                target REAL,
                opened_at REAL NOT NULL,
                opened_day TEXT NOT NULL,
                exit_price REAL,
                closed_at REAL,
                closed_day TEXT,
                pnl REAL,
                status TEXT NOT NULL DEFAULT 'open'
            );
            CREATE INDEX IF NOT EXISTS idx_paper_trades_status
                ON paper_trades (status, opened_at DESC);
            CREATE INDEX IF NOT EXISTS idx_paper_trades_day
                ON paper_trades (opened_day);
            """
        )
        conn.commit()
        _INITIALIZED_PATHS.add(path_key)


def _format_iso(ts: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))


def cache_get(
    namespace: str,
    cache_key: str,
    *,
    allow_expired: bool = False,
    db_path: Path | None = None,
) -> tuple[Any | None, dict[str, Any]]:
    """Fetch a cached JSON value and cache metadata. Returns (None, meta) on miss."""
    now = time.time()
    conn = _connect(db_path)
    try:
        row = conn.execute(
            """
            SELECT value_json, created_at, expires_at, hit_count
            FROM kv_cache
            WHERE namespace = ? AND cache_key = ?
            """,
            (namespace, cache_key),
        ).fetchone()

        if row is None:
            return None, {"hit": False, "source": "live"}

        created_at = float(row["created_at"])
        expires_at = float(row["expires_at"])
        if not allow_expired and expires_at <= now:
            return None, {"hit": False, "source": "live", "expired": True}

        with _WRITE_LOCK:
            conn.execute(
                """
                UPDATE kv_cache
                SET hit_count = hit_count + 1
                WHERE namespace = ? AND cache_key = ?
                """,
                (namespace, cache_key),
            )
            conn.commit()

        value = json.loads(row["value_json"])
        meta = {
            "hit": True,
            "source": "sqlite",
            "cached_at": _format_iso(created_at),
            "expires_at": _format_iso(expires_at),
            "age_seconds": max(0, int(now - created_at)),
            "ttl_remaining_seconds": max(0, int(expires_at - now)),
            "hits": int(row["hit_count"]) + 1,
        }
        return value, meta
    finally:
        conn.close()


def cache_set(
    namespace: str,
    cache_key: str,
    value: Any,
    ttl_seconds: int | None = None,
    *,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Store a JSON-serializable value in SQLite cache and return metadata."""
    now = time.time()
    ttl = ttl_seconds if ttl_seconds is not None else DEFAULT_TTLS.get(namespace, 600)
    expires_at = now + max(1, int(ttl))
    serialized = json.dumps(value, separators=(",", ":"))

    conn = _connect(db_path)
    try:
        with _WRITE_LOCK:
            conn.execute(
                """
                INSERT INTO kv_cache (namespace, cache_key, value_json, created_at, expires_at, hit_count)
                VALUES (?, ?, ?, ?, ?, 0)
                ON CONFLICT(namespace, cache_key) DO UPDATE SET
                    value_json = excluded.value_json,
                    created_at = excluded.created_at,
                    expires_at = excluded.expires_at,
                    hit_count = 0
                """,
                (namespace, cache_key, serialized, now, expires_at),
            )
            conn.commit()
    finally:
        conn.close()

    return {
        "hit": False,
        "source": "live",
        "cached_at": _format_iso(now),
        "expires_at": _format_iso(expires_at),
        "age_seconds": 0,
        "ttl_remaining_seconds": max(1, int(ttl)),
        "hits": 0,
    }


def purge_expired(db_path: Path | None = None) -> int:
    """Remove expired entries from kv_cache."""
    now = time.time()
    conn = _connect(db_path)
    try:
        with _WRITE_LOCK:
            cursor = conn.execute("DELETE FROM kv_cache WHERE expires_at <= ?", (now,))
            conn.commit()
            return int(cursor.rowcount)
    finally:
        conn.close()


def clear_cache(namespace: str | None = None, db_path: Path | None = None) -> int:
    """Clear all cache entries or entries for a specific namespace."""
    conn = _connect(db_path)
    try:
        with _WRITE_LOCK:
            if namespace:
                cursor = conn.execute("DELETE FROM kv_cache WHERE namespace = ?", (namespace,))
            else:
                cursor = conn.execute("DELETE FROM kv_cache")
            conn.commit()
            return int(cursor.rowcount)
    finally:
        conn.close()


def record_recent_search(payload: dict[str, Any], db_path: Path | None = None) -> None:
    """Record or update a stock in recent_searches (keep latest 12)."""
    symbol = str(payload.get("symbol") or "").strip()
    if not symbol:
        return
    now = time.time()
    rec = payload.get("recommendation") or {}
    scoring = payload.get("scoring") or {}

    conn = _connect(db_path)
    try:
        with _WRITE_LOCK:
            conn.execute(
                """
                INSERT INTO recent_searches (
                    symbol, query, company_name, currency, current_price, action, combined_score, searched_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    query = excluded.query,
                    company_name = excluded.company_name,
                    currency = excluded.currency,
                    current_price = excluded.current_price,
                    action = excluded.action,
                    combined_score = excluded.combined_score,
                    searched_at = excluded.searched_at
                """,
                (
                    symbol,
                    str(payload.get("query") or symbol),
                    str(payload.get("company_name") or symbol),
                    str(payload.get("currency") or "INR"),
                    payload.get("current_price"),
                    rec.get("action"),
                    scoring.get("combined_weighted_score"),
                    now,
                ),
            )
            conn.execute(
                """
                DELETE FROM recent_searches
                WHERE symbol NOT IN (
                    SELECT symbol FROM recent_searches ORDER BY searched_at DESC LIMIT 12
                )
                """
            )
            conn.commit()
    finally:
        conn.close()


def get_recent_searches(limit: int = 8, db_path: Path | None = None) -> list[dict[str, Any]]:
    """Return most recently analyzed symbols."""
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT symbol, query, company_name, currency, current_price, action, combined_score, searched_at
            FROM recent_searches
            ORDER BY searched_at DESC
            LIMIT ?
            """,
            (max(1, int(limit)),),
        ).fetchall()
        return [
            {
                "symbol": row["symbol"],
                "query": row["query"],
                "company_name": row["company_name"],
                "currency": row["currency"],
                "current_price": row["current_price"],
                "action": row["action"],
                "combined_score": row["combined_score"],
                "searched_at": _format_iso(float(row["searched_at"])),
            }
            for row in rows
        ]
    finally:
        conn.close()


def get_pinned_watchlist(db_path: Path | None = None) -> list[dict[str, Any]]:
    """Return user-pinned watchlist instruments from SQLite."""
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT symbol, ticker, name, exchange, category, added_at
            FROM pinned_watchlist
            ORDER BY added_at DESC
            """
        ).fetchall()
        return [
            {
                "symbol": row["symbol"],
                "ticker": row["ticker"],
                "name": row["name"],
                "exchange": row["exchange"],
                "category": row["category"],
                "added_at": _format_iso(float(row["added_at"])),
            }
            for row in rows
        ]
    finally:
        conn.close()


def toggle_pinned_watchlist(
    symbol: str,
    name: str = "",
    exchange: str = "NSE",
    category: str = "Stocks",
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Toggle a symbol in pinned_watchlist and return updated state."""
    clean_sym = symbol.strip().upper()
    ticker = clean_sym.lstrip("^").rsplit(".", 1)[0]
    conn = _connect(db_path)
    try:
        with _WRITE_LOCK:
            existing = conn.execute(
                "SELECT symbol FROM pinned_watchlist WHERE symbol = ?",
                (clean_sym,),
            ).fetchone()
            if existing:
                conn.execute("DELETE FROM pinned_watchlist WHERE symbol = ?", (clean_sym,))
                pinned = False
            else:
                conn.execute(
                    """
                    INSERT INTO pinned_watchlist (symbol, ticker, name, exchange, category, added_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (clean_sym, ticker, name or clean_sym, exchange, category, time.time()),
                )
                pinned = True
            conn.commit()
    finally:
        conn.close()

    return {
        "symbol": clean_sym,
        "pinned": pinned,
        "items": get_pinned_watchlist(db_path=db_path),
    }


def get_cache_stats(db_path: Path | None = None) -> dict[str, Any]:
    """Return SQLite cache statistics by namespace and database file size."""
    path = db_path or get_db_path()
    now = time.time()
    conn = _connect(path)
    try:
        rows = conn.execute(
            """
            SELECT
                namespace,
                COUNT(*) AS total_entries,
                SUM(CASE WHEN expires_at > ? THEN 1 ELSE 0 END) AS active_entries,
                COALESCE(SUM(hit_count), 0) AS total_hits
            FROM kv_cache
            GROUP BY namespace
            ORDER BY namespace
            """,
            (now,),
        ).fetchall()
        namespaces = {
            row["namespace"]: {
                "total": int(row["total_entries"]),
                "active": int(row["active_entries"] or 0),
                "hits": int(row["total_hits"] or 0),
            }
            for row in rows
        }
        total_active = sum(item["active"] for item in namespaces.values())
        total_entries = sum(item["total"] for item in namespaces.values())
        total_hits = sum(item["hits"] for item in namespaces.values())
        size_bytes = path.stat().st_size if path.exists() else 0
        return {
            "db_path": str(path),
            "size_bytes": size_bytes,
            "total_entries": total_entries,
            "active_entries": total_active,
            "total_hits": total_hits,
            "namespaces": namespaces,
        }
    finally:
        conn.close()


def get_dhan_credentials(db_path: Path | None = None) -> dict[str, str]:
    """Return Dhan client_id and access_token from env vars or local SQLite settings."""
    env_cid = os.environ.get("DHAN_CLIENT_ID", "").strip()
    env_tok = os.environ.get("DHAN_ACCESS_TOKEN", "").strip()
    if env_cid and env_tok:
        return {"client_id": env_cid, "access_token": env_tok, "source": "env"}

    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT setting_key, setting_value FROM app_settings WHERE setting_key IN ('dhan_client_id', 'dhan_access_token')"
        ).fetchall()
        vals = {row["setting_key"]: row["setting_value"] for row in rows}
        cid = vals.get("dhan_client_id", "").strip() or env_cid
        tok = vals.get("dhan_access_token", "").strip() or env_tok
        return {
            "client_id": cid,
            "access_token": tok,
            "source": "sqlite" if (cid and tok) else "none",
        }
    finally:
        conn.close()


def set_dhan_credentials(client_id: str, access_token: str, db_path: Path | None = None) -> None:
    """Persist Dhan API v2 client_id and access_token in local SQLite settings."""
    now = time.time()
    conn = _connect(db_path)
    try:
        with _WRITE_LOCK:
            for key, val in [("dhan_client_id", client_id.strip()), ("dhan_access_token", access_token.strip())]:
                conn.execute(
                    """
                    INSERT INTO app_settings (setting_key, setting_value, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(setting_key) DO UPDATE SET
                        setting_value = excluded.setting_value,
                        updated_at = excluded.updated_at
                    """,
                    (key, val, now),
                )
            conn.commit()
    finally:
        conn.close()


IST_OFFSET = 5.5 * 60 * 60


def ist_day(ts: float | None = None) -> str:
    """IST calendar day for a timestamp: the paper log counts Indian market days."""
    stamp = time.time() if ts is None else ts
    return time.strftime("%Y-%m-%d", time.gmtime(stamp + IST_OFFSET))


def _paper_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "symbol": row["symbol"],
        "shares": int(row["shares"]),
        "entry": float(row["entry"]),
        "stop": float(row["stop"]),
        "target": float(row["target"]) if row["target"] is not None else None,
        "opened_at": _format_iso(float(row["opened_at"])),
        "opened_day": row["opened_day"],
        "exit_price": float(row["exit_price"]) if row["exit_price"] is not None else None,
        "closed_at": _format_iso(float(row["closed_at"])) if row["closed_at"] else None,
        "closed_day": row["closed_day"],
        "pnl": float(row["pnl"]) if row["pnl"] is not None else None,
        "status": row["status"],
    }


def record_paper_trade(
    symbol: str,
    shares: int,
    entry: float,
    stop: float,
    target: float | None = None,
    *,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Log a long paper trade. No order is placed anywhere."""
    clean = (symbol or "").strip().upper()
    if not clean:
        raise ValueError("symbol is required")
    try:
        share_count = int(shares)
        entry_price = float(entry)
        stop_price = float(stop)
        target_price = float(target) if target not in (None, "") else None
    except (TypeError, ValueError):
        raise ValueError("shares, entry and stop must be numbers") from None
    if share_count < 1:
        raise ValueError("shares must be at least 1")
    if entry_price <= 0 or stop_price <= 0:
        raise ValueError("entry and stop must be positive")
    if stop_price >= entry_price:
        raise ValueError("a long paper trade needs a stop below its entry")

    now = time.time()
    conn = _connect(db_path)
    try:
        with _WRITE_LOCK:
            cursor = conn.execute(
                """
                INSERT INTO paper_trades
                    (symbol, shares, entry, stop, target, opened_at, opened_day, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'open')
                """,
                (clean, share_count, entry_price, stop_price, target_price, now, ist_day(now)),
            )
            conn.commit()
            trade_id = int(cursor.lastrowid)
        row = conn.execute("SELECT * FROM paper_trades WHERE id = ?", (trade_id,)).fetchone()
        return _paper_dict(row)
    finally:
        conn.close()


def close_paper_trade(trade_id: int, exit_price: float, *, db_path: Path | None = None) -> dict[str, Any]:
    """Close a paper trade at an exit price and store the realised P&L."""
    try:
        trade_id = int(trade_id)
        exit_value = float(exit_price)
    except (TypeError, ValueError):
        raise ValueError("a trade id and an exit price are required") from None
    if exit_value <= 0:
        raise ValueError("exit price must be positive")

    conn = _connect(db_path)
    try:
        row = conn.execute("SELECT * FROM paper_trades WHERE id = ?", (trade_id,)).fetchone()
        if row is None:
            raise ValueError(f"no paper trade with id {trade_id}")
        if row["status"] == "closed":
            raise ValueError(f"paper trade {trade_id} is already closed")

        now = time.time()
        pnl = (exit_value - float(row["entry"])) * int(row["shares"])
        with _WRITE_LOCK:
            conn.execute(
                """
                UPDATE paper_trades
                SET status = 'closed', exit_price = ?, closed_at = ?, closed_day = ?, pnl = ?
                WHERE id = ?
                """,
                (exit_value, now, ist_day(now), pnl, trade_id),
            )
            conn.commit()
        updated = conn.execute("SELECT * FROM paper_trades WHERE id = ?", (trade_id,)).fetchone()
        return _paper_dict(updated)
    finally:
        conn.close()


def list_paper_trades(
    limit: int = 25,
    day: str | None = None,
    *,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Recent paper trades, newest first, optionally for one IST day."""
    conn = _connect(db_path)
    try:
        if day:
            rows = conn.execute(
                "SELECT * FROM paper_trades WHERE opened_day = ? ORDER BY opened_at DESC LIMIT ?",
                (day, max(1, int(limit))),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM paper_trades ORDER BY opened_at DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
        return [_paper_dict(row) for row in rows]
    finally:
        conn.close()


def paper_trade_stats(day: str | None = None, *, db_path: Path | None = None) -> dict[str, Any]:
    """What the risk checks need: trades taken today, realised P&L today, open exposure."""
    target_day = day or ist_day()
    conn = _connect(db_path)
    try:
        open_row = conn.execute(
            """
            SELECT COUNT(*) AS open_count,
                   COALESCE(SUM(shares * entry), 0) AS open_capital
            FROM paper_trades WHERE status = 'open'
            """
        ).fetchone()
        today_row = conn.execute(
            """
            SELECT COUNT(*) AS trades_today,
                   COALESCE(SUM(CASE WHEN status = 'closed' AND closed_day = ? THEN pnl ELSE 0 END), 0) AS realized
            FROM paper_trades WHERE opened_day = ?
            """,
            (target_day, target_day),
        ).fetchone()
        closed_today = conn.execute(
            "SELECT COUNT(*) AS n FROM paper_trades WHERE closed_day = ?",
            (target_day,),
        ).fetchone()
        return {
            "day": target_day,
            "trades_today": int(today_row["trades_today"] or 0),
            "realized_pnl_today": round(float(today_row["realized"] or 0.0), 2),
            "closed_today": int(closed_today["n"] or 0),
            "open_trades": int(open_row["open_count"] or 0),
            "open_capital": round(float(open_row["open_capital"] or 0.0), 2),
        }
    finally:
        conn.close()


def clear_dhan_credentials(db_path: Path | None = None) -> None:
    """Remove stored Dhan API v2 credentials from local SQLite settings."""
    conn = _connect(db_path)
    try:
        with _WRITE_LOCK:
            conn.execute(
                "DELETE FROM app_settings WHERE setting_key IN ('dhan_client_id', 'dhan_access_token')"
            )
            conn.commit()
    finally:
        conn.close()


BACKUP_FORMAT = "stock-analyser-backup"
BACKUP_VERSION = 1


def _paper_row_for_backup(row: sqlite3.Row) -> dict[str, Any]:
    """One paper_trades row with epoch timestamps, the shape a backup file stores."""
    return {
        "id": int(row["id"]),
        "symbol": row["symbol"],
        "shares": int(row["shares"]),
        "entry": float(row["entry"]),
        "stop": float(row["stop"]),
        "target": float(row["target"]) if row["target"] is not None else None,
        "opened_at": float(row["opened_at"]),
        "opened_day": row["opened_day"],
        "exit_price": float(row["exit_price"]) if row["exit_price"] is not None else None,
        "closed_at": float(row["closed_at"]) if row["closed_at"] is not None else None,
        "closed_day": row["closed_day"],
        "pnl": float(row["pnl"]) if row["pnl"] is not None else None,
        "status": row["status"],
    }


def export_backup(
    *, include_credentials: bool = True, db_path: Path | None = None
) -> dict[str, Any]:
    """The state a wiped data/ directory loses: the paper log plus the saved Dhan config.

    include_credentials=False keeps the access token out of the file, for a download
    that leaves the machine or a public deployment the caller cannot authenticate on.
    """
    conn = _connect(db_path)
    try:
        rows = conn.execute("SELECT * FROM paper_trades ORDER BY opened_at").fetchall()
        trades = [_paper_row_for_backup(row) for row in rows]
    finally:
        conn.close()

    dhan = None
    if include_credentials:
        creds = get_dhan_credentials(db_path=db_path)
        if creds["client_id"] and creds["access_token"]:
            dhan = {"client_id": creds["client_id"], "access_token": creds["access_token"]}

    payload: dict[str, Any] = {
        "format": BACKUP_FORMAT,
        "version": BACKUP_VERSION,
        "exported_at": _format_iso(time.time()),
        "paper_trades": trades,
        "dhan": dhan,
    }
    if not include_credentials:
        payload["note"] = (
            "Dhan credentials are left out of this download. Export from the machine running "
            "the app, or unlock writes on the deployment first, to include them."
        )
    return payload


def _backup_float(value: Any) -> float | None:
    """A backup number, or None for the empty cells of an open trade."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return float(value)


def _backup_timestamp(value: Any) -> float | None:
    """Backups store epoch seconds; also accept the '%Y-%m-%d %H:%M:%S' form we display."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    try:
        return float(text)
    except ValueError:
        return time.mktime(time.strptime(text, "%Y-%m-%d %H:%M:%S"))


def _backup_trade_row(raw: Any) -> tuple[Any, ...] | None:
    """Validate one trade from a backup file into a paper_trades row, or None if unusable."""
    if not isinstance(raw, dict):
        return None
    try:
        symbol = str(raw.get("symbol") or "").strip().upper()
        shares = int(raw.get("shares"))
        entry = float(raw.get("entry"))
        stop = float(raw.get("stop"))
        target = _backup_float(raw.get("target"))
        opened_at = _backup_timestamp(raw.get("opened_at"))
        exit_price = _backup_float(raw.get("exit_price"))
        closed_at = _backup_timestamp(raw.get("closed_at"))
        pnl = _backup_float(raw.get("pnl"))
    except (TypeError, ValueError):
        return None
    if not symbol or shares < 1 or entry <= 0 or stop <= 0:
        return None
    if opened_at is None or opened_at <= 0:
        return None
    if exit_price is not None and exit_price <= 0:
        return None

    closed = str(raw.get("status") or "").strip().lower() == "closed" and exit_price is not None
    if not closed:
        exit_price, closed_at, pnl = None, None, None
    elif pnl is None:
        pnl = round((exit_price - entry) * shares, 2)

    opened_day = str(raw.get("opened_day") or "").strip() or ist_day(opened_at)
    closed_day = None
    if closed:
        closed_day = str(raw.get("closed_day") or "").strip() or ist_day(closed_at or opened_at)

    return (
        symbol,
        shares,
        entry,
        stop,
        target,
        opened_at,
        opened_day,
        exit_price,
        closed_at,
        closed_day,
        pnl,
        "closed" if closed else "open",
    )


def import_backup(payload: Any, db_path: Path | None = None) -> dict[str, Any]:
    """Merge a backup file back into the local database.

    Non-destructive and idempotent: existing trades are matched on symbol and open time,
    so restoring the same file twice adds nothing. Returns what was imported.
    """
    if not isinstance(payload, dict):
        raise ValueError("a backup file must be a JSON object")
    found_format = str(payload.get("format") or "")
    if found_format and found_format != BACKUP_FORMAT:
        raise ValueError(f"that file is not a {BACKUP_FORMAT} backup")
    version = payload.get("version", BACKUP_VERSION)
    try:
        version = int(version)
    except (TypeError, ValueError):
        raise ValueError("the backup version must be a number") from None
    if version > BACKUP_VERSION:
        raise ValueError(
            f"backup version {version} is newer than this app understands (max {BACKUP_VERSION})"
        )

    raw_trades = payload.get("paper_trades") or []
    if not isinstance(raw_trades, list):
        raise ValueError("paper_trades must be a list")

    imported = skipped = invalid = 0
    conn = _connect(db_path)
    try:
        for raw in raw_trades:
            row = _backup_trade_row(raw)
            if row is None:
                invalid += 1
                continue
            symbol, _shares, _entry, _stop, _target, opened_at = row[:6]
            existing = conn.execute(
                "SELECT 1 FROM paper_trades WHERE symbol = ? AND ABS(opened_at - ?) < 0.5",
                (symbol, opened_at),
            ).fetchone()
            if existing:
                skipped += 1
                continue
            with _WRITE_LOCK:
                conn.execute(
                    """
                    INSERT INTO paper_trades
                        (symbol, shares, entry, stop, target, opened_at, opened_day,
                         exit_price, closed_at, closed_day, pnl, status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    row,
                )
                conn.commit()
            imported += 1
    finally:
        conn.close()

    dhan_restored = False
    dhan = payload.get("dhan")
    if isinstance(dhan, dict):
        client_id = str(dhan.get("client_id") or "").strip()
        access_token = str(dhan.get("access_token") or "").strip()
        if client_id and access_token:
            set_dhan_credentials(client_id, access_token, db_path=db_path)
            dhan_restored = True

    return {
        "trades_found": len(raw_trades),
        "trades_imported": imported,
        "trades_skipped": skipped,
        "trades_invalid": invalid,
        "dhan_restored": dhan_restored,
        "restored_at": _format_iso(time.time()),
        "stats": paper_trade_stats(db_path=db_path),
    }
