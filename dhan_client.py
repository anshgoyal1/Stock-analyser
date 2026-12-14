"""Optional DhanHQ API v2 Data Client (Market Quote & Historical Data)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import requests

from cache_db import cache_get, cache_set, get_dhan_credentials


DHAN_API_BASE = "https://api.dhan.co/v2"
DHAN_SCRIP_MASTER_URL = "https://images.dhan.co/api-data/api-scrip-master.csv"
_IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

_HEADERS_BASE = {
    "Accept": "application/json",
    "Content-Type": "application/json",
}


def has_dhan_credentials(db_path: Path | None = None) -> bool:
    creds = get_dhan_credentials(db_path=db_path)
    return bool(creds["client_id"] and creds["access_token"])


def get_dhan_status(db_path: Path | None = None) -> dict[str, Any]:
    creds = get_dhan_credentials(db_path=db_path)
    configured = bool(creds["client_id"] and creds["access_token"])
    cid = creds["client_id"]
    masked_cid = f"{cid[:2]}***{cid[-2:]}" if len(cid) > 4 else ("***" if cid else "")
    return {
        "configured": configured,
        "source": creds["source"],
        "client_id_masked": masked_cid,
        "public_scrip_master_url": DHAN_SCRIP_MASTER_URL,
    }


def _dhan_headers(db_path: Path | None = None) -> dict[str, str]:
    creds = get_dhan_credentials(db_path=db_path)
    if not creds["client_id"] or not creds["access_token"]:
        raise RuntimeError("DhanHQ API credentials not configured.")
    return {
        **_HEADERS_BASE,
        "client-id": creds["client_id"],
        "access-token": creds["access_token"],
    }


def fetch_dhan_ohlc_batch(
    items: list[dict[str, Any]],
    *,
    db_path: Path | None = None,
) -> dict[str, tuple[float, float | None]]:
    """Batch-fetch LTP and % change via POST /v2/marketfeed/ohlc for items with dhan_security_id.

    Returns mapping: symbol -> (last_price, change_pct).
    """
    creds = get_dhan_credentials(db_path=db_path)
    if not creds["client_id"] or not creds["access_token"]:
        return {}

    payload_by_seg: dict[str, list[int]] = {}
    lookup: dict[tuple[str, str], str] = {}
    for item in items:
        sec_id = str(item.get("dhan_security_id") or "").strip()
        seg = str(item.get("dhan_segment") or "").strip()
        if not sec_id or not seg or not sec_id.isdigit():
            continue
        payload_by_seg.setdefault(seg, []).append(int(sec_id))
        lookup[(seg, sec_id)] = item["symbol"]

    if not payload_by_seg:
        return {}

    try:
        resp = requests.post(
            f"{DHAN_API_BASE}/marketfeed/ohlc",
            headers=_dhan_headers(db_path=db_path),
            json=payload_by_seg,
            timeout=5,
        )
        resp.raise_for_status()
        body = resp.json()
    except Exception:
        return {}

    data = body.get("data") or {}
    out: dict[str, tuple[float, float | None]] = {}
    for seg, sec_map in data.items():
        if not isinstance(sec_map, dict):
            continue
        for sec_id, quote in sec_map.items():
            sym = lookup.get((seg, str(sec_id)))
            if not sym or not isinstance(quote, dict):
                continue
            last_price = quote.get("last_price")
            ohlc = quote.get("ohlc") or {}
            prev_close = ohlc.get("close")
            if last_price is None:
                continue
            lp = round(float(last_price), 2)
            chg = None
            if prev_close:
                pc = float(prev_close)
                if pc:
                    chg = round(((lp / pc) - 1.0) * 100.0, 2)
            out[sym] = (lp, chg)
            cache_set(
                "quote",
                sym.upper(),
                {"price": lp, "change_pct": chg, "source": "dhan_v2"},
                ttl_seconds=120,
                db_path=db_path,
            )
    return out


def _period_to_dates(period: str) -> tuple[str, str]:
    today = dt.datetime.now(_IST).date()
    to_date = (today + dt.timedelta(days=1)).isoformat()
    p = (period or "2y").lower().strip()
    days_map = {
        "1mo": 31,
        "3mo": 92,
        "6mo": 183,
        "1y": 366,
        "2y": 732,
        "5y": 1826,
        "max": 3652,
    }
    days = days_map.get(p, 732)
    from_date = (today - dt.timedelta(days=days)).isoformat()
    return from_date, to_date


def fetch_dhan_ohlc_quote(
    security_id: str,
    exchange_segment: str,
    *,
    db_path: Path | None = None,
) -> dict[str, float | None] | None:
    """Fetch live LTP and intraday OHLC for one instrument via POST /v2/marketfeed/ohlc."""
    sec_id = str(security_id or "").strip()
    seg = str(exchange_segment or "").strip()
    if not sec_id or not seg or not sec_id.isdigit() or not has_dhan_credentials(db_path=db_path):
        return None
    try:
        resp = requests.post(
            f"{DHAN_API_BASE}/marketfeed/ohlc",
            headers=_dhan_headers(db_path=db_path),
            json={seg: [int(sec_id)]},
            timeout=5,
        )
        resp.raise_for_status()
        body = resp.json()
    except Exception:
        return None

    quote = ((body.get("data") or {}).get(seg) or {}).get(sec_id)
    if not isinstance(quote, dict) or quote.get("last_price") is None:
        return None
    ohlc = quote.get("ohlc") or {}
    return {
        "last_price": float(quote["last_price"]),
        "open": float(ohlc["open"]) if ohlc.get("open") is not None else None,
        "high": float(ohlc["high"]) if ohlc.get("high") is not None else None,
        "low": float(ohlc["low"]) if ohlc.get("low") is not None else None,
        "prev_close": float(ohlc["close"]) if ohlc.get("close") is not None else None,
    }


def fetch_dhan_daily_history(
    security_id: str,
    exchange_segment: str,
    instrument: str,
    period: str = "2y",
    *,
    db_path: Path | None = None,
) -> pd.DataFrame | None:
    """Fetch daily OHLCV candles from POST /v2/charts/historical when Dhan credentials exist."""
    if not has_dhan_credentials(db_path=db_path):
        return None
    if not security_id or not exchange_segment:
        return None

    from_date, to_date = _period_to_dates(period)
    import pandas as pd
    req_body = {
        "securityId": str(security_id),
        "exchangeSegment": exchange_segment,
        "instrument": instrument or "EQUITY",
        "expiryCode": 0,
        "oi": False,
        "fromDate": from_date,
        "toDate": to_date,
    }
    try:
        resp = requests.post(
            f"{DHAN_API_BASE}/charts/historical",
            headers=_dhan_headers(db_path=db_path),
            json=req_body,
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception:
        return None

    timestamps = data.get("timestamp") or []
    opens = data.get("open") or []
    highs = data.get("high") or []
    lows = data.get("low") or []
    closes = data.get("close") or []
    volumes = data.get("volume") or []
    if not timestamps or not closes:
        return None

    rows = []
    for idx, ts in enumerate(timestamps):
        ist_dt = dt.datetime.fromtimestamp(float(ts), tz=_IST).replace(tzinfo=None)
        rows.append(
            {
                "Date": pd.Timestamp(ist_dt.date()),
                "Open": float(opens[idx]) if idx < len(opens) else None,
                "High": float(highs[idx]) if idx < len(highs) else None,
                "Low": float(lows[idx]) if idx < len(lows) else None,
                "Close": float(closes[idx]) if idx < len(closes) else None,
                "Adj Close": float(closes[idx]) if idx < len(closes) else None,
                "Volume": float(volumes[idx]) if idx < len(volumes) else 0.0,
            }
        )
    df = pd.DataFrame(rows)
    if df.empty:
        return None
    df = df.set_index("Date").sort_index()
    df = df[~df.index.duplicated(keep="last")].dropna(subset=["Close"]).copy()

    # Overlay today's live LTP/OHLC from marketfeed so today's price is always reflected
    live = fetch_dhan_ohlc_quote(security_id, exchange_segment, db_path=db_path)
    if live and live.get("last_price") is not None:
        today_ts = pd.Timestamp(dt.datetime.now(_IST).date())
        lp = live["last_price"]
        if today_ts in df.index:
            df.loc[today_ts, "Close"] = lp
            df.loc[today_ts, "Adj Close"] = lp
            if live.get("high") is not None:
                df.loc[today_ts, "High"] = max(float(df.loc[today_ts, "High"] or lp), live["high"], lp)
            if live.get("low") is not None:
                df.loc[today_ts, "Low"] = min(float(df.loc[today_ts, "Low"] or lp), live["low"], lp)
        elif dt.datetime.now(_IST).weekday() < 5:
            df.loc[today_ts] = {
                "Open": live.get("open") or lp,
                "High": max(live.get("high") or lp, lp),
                "Low": min(live.get("low") or lp, lp),
                "Close": lp,
                "Adj Close": lp,
                "Volume": 0.0,
            }
            df = df.sort_index()
    return df
