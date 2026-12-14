#!/usr/bin/env python3
"""
Indian stock analyzer (NSE/BSE) using Yahoo Finance data.

Usage:
  python stock_analyzer.py TCS --chart
  python stock_analyzer.py "Tata Motors" --period 2y --json
"""

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import json
import math
import os
import re
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

os.environ.setdefault("MPLCONFIGDIR", str((Path.cwd() / ".cache" / "matplotlib").resolve()))

import numpy as np
import pandas as pd
import requests
import yfinance as yf
from curl_cffi import requests as curl_requests

from cache_db import cache_get, cache_set, record_recent_search
from dhan_client import fetch_dhan_daily_history, has_dhan_credentials
from stock_search import fuzzy_search_stocks, get_instrument_meta, upsert_instrument


@dataclass
class AnalysisResult:
    query: str
    symbol: str
    company_name: str
    currency: str
    current_price: float
    fundamentals: dict[str, Any]
    technicals: dict[str, Any]
    scoring: dict[str, Any]
    recommendation: dict[str, Any]
    news: list[dict[str, Any]]
    historical_movements: dict[str, Any]
    chart_data: list[dict[str, Any]]
    timeframe_charts: dict[str, Any]
    data_warnings: list[str]
    chart_path: str | None
    cache: dict[str, Any] = field(default_factory=dict)


YAHOO_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json,*/*",
}


DEFAULT_WATCHLIST_UNIVERSE = [
    "RELIANCE.NS",
    "TCS.NS",
    "INFY.NS",
    "HDFCBANK.NS",
    "ICICIBANK.NS",
    "SBIN.NS",
    "BHARTIARTL.NS",
    "LT.NS",
    "ITC.NS",
    "AXISBANK.NS",
    "M&M.NS",
    "MARUTI.NS",
    "TATASTEEL.NS",
    "SUNPHARMA.NS",
    "CIPLA.NS",
    "BAJFINANCE.NS",
    "TITAN.NS",
    "NTPC.NS",
    "POWERGRID.NS",
    "ADANIPORTS.NS",
    "COALINDIA.NS",
    "BEL.NS",
    "HAL.NS",
    "TRENT.NS",
]


def safe_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        out = float(value)
        if math.isnan(out):
            return None
        return out
    except (TypeError, ValueError):
        return None


def fmt_num(value: float | None, digits: int = 2) -> str:
    if value is None:
        return "N/A"
    return f"{value:.{digits}f}"


def fmt_pct(value: float | None, digits: int = 2) -> str:
    if value is None:
        return "N/A"
    return f"{value * 100:.{digits}f}%"


def yahoo_get_json(
    url: str,
    params: dict[str, Any] | None,
    ssl_verify: str,
    warnings: list[str],
) -> dict[str, Any]:
    verify = ssl_verify != "off"
    try:
        response = requests.get(
            url,
            params=params,
            headers=YAHOO_HEADERS,
            timeout=15,
            verify=verify,
        )
        response.raise_for_status()
        return response.json()
    except requests.exceptions.SSLError as exc:
        if ssl_verify != "auto":
            raise
        warnings.append(
            "SSL certificate verification failed for Yahoo Finance; retried with "
            "verification disabled for this request."
        )
        requests.packages.urllib3.disable_warnings()  # type: ignore[attr-defined]
        response = requests.get(
            url,
            params=params,
            headers=YAHOO_HEADERS,
            timeout=15,
            verify=False,
        )
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as exc:
        raise RuntimeError(f"Yahoo request failed: {exc}") from exc


def yahoo_get_text(
    url: str,
    params: dict[str, Any] | None,
    ssl_verify: str,
    warnings: list[str],
) -> str:
    verify = ssl_verify != "off"
    try:
        response = requests.get(
            url,
            params=params,
            headers=YAHOO_HEADERS,
            timeout=15,
            verify=verify,
        )
        response.raise_for_status()
        return response.text
    except requests.exceptions.SSLError:
        if ssl_verify != "auto":
            raise
        warnings.append(
            "SSL certificate verification failed for Yahoo Finance news; retried "
            "with verification disabled for this request."
        )
        requests.packages.urllib3.disable_warnings()  # type: ignore[attr-defined]
        response = requests.get(
            url,
            params=params,
            headers=YAHOO_HEADERS,
            timeout=15,
            verify=False,
        )
        response.raise_for_status()
        return response.text


TICKERTAPE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    ),
    "Referer": "https://www.tickertape.in/",
    "Accept": "application/json,text/html;q=0.9,*/*;q=0.8",
}

FUNDAMENTAL_KEYS = (
    "market_cap",
    "trailing_pe",
    "forward_pe",
    "price_to_book",
    "dividend_yield",
    "return_on_equity",
    "return_on_assets",
    "debt_to_equity",
    "current_ratio",
    "profit_margin",
    "operating_margin",
    "revenue_growth",
    "earnings_growth",
    "book_value",
    "eps_trailing",
    "eps_forward",
    # The fiscal year the forward EPS (and therefore the forward PE) refers to, e.g. FY2027E.
    "eps_forward_period",
    # Set instead of the two fields above when the forecast is quoted in another currency,
    # so the panel can say why the forward tiles are blank (INFY publishes in USD).
    "eps_forward_note",
)

# Bumped whenever a cached payload's meaning changes. v8 adds BharatStock's TTM EPS
# as the fallback when TradingView is refused, and keeps v7's reconciled trailing PE.
FUNDAMENTALS_CACHE_PREFIX = "v8:"

# BharatStock answers a documented REST API from cloud hosts, so it can fill the TTM EPS
# on a deployment that TradingView refuses. Its free plan allows 60 requests a day, so the
# client keeps its own counter and stops below that. Without a key the panel simply keeps
# Tickertape's TTM earnings.
BHARATSTOCK_API_KEY = (os.environ.get("BHARATSTOCK_API_KEY") or "").strip()
BHARATSTOCK_BASE = "https://bharatstockapi.com/v1"
try:
    BHARATSTOCK_DAILY_CAP = int(os.environ.get("BHARATSTOCK_DAILY_CAP") or 50)
except ValueError:
    BHARATSTOCK_DAILY_CAP = 50
# Set once the key is rejected, so a bad key costs one request rather than one per symbol.
_BHARATSTOCK_DISABLED = False
_BHARATSTOCK_QUOTA_WARNED = False
_BHARATSTOCK_LOCK = threading.Lock()

# What yfinance's .info can still add when Tickertape does not carry a field. Yahoo
# refuses some cloud hosts, so this only ever supplements the primary source.
YFINANCE_INFO_FIELDS = {
    "market_cap": "marketCap",
    "trailing_pe": "trailingPE",
    "forward_pe": "forwardPE",
    "price_to_book": "priceToBook",
    "dividend_yield": "dividendYield",
    "return_on_equity": "returnOnEquity",
    "return_on_assets": "returnOnAssets",
    "debt_to_equity": "debtToEquity",
    "current_ratio": "currentRatio",
    "profit_margin": "profitMargins",
    "operating_margin": "operatingMargins",
    "revenue_growth": "revenueGrowth",
    "earnings_growth": "earningsGrowth",
    "book_value": "bookValue",
    "eps_trailing": "trailingEps",
    "eps_forward": "forwardEps",
}


def tickertape_get(
    url: str,
    params: dict[str, Any] | None,
    ssl_verify: str,
    warnings: list[str],
) -> requests.Response:
    """GET from Tickertape, retrying without certificate checks in auto mode."""
    verify = ssl_verify != "off"
    try:
        return requests.get(
            url, params=params, headers=TICKERTAPE_HEADERS, timeout=25, verify=verify
        )
    except requests.exceptions.SSLError:
        if ssl_verify != "auto":
            raise
        warnings.append(
            "SSL certificate verification failed for Tickertape; retried with it disabled."
        )
        requests.packages.urllib3.disable_warnings()  # type: ignore[attr-defined]
        return requests.get(
            url, params=params, headers=TICKERTAPE_HEADERS, timeout=25, verify=False
        )


def divide_or_none(numerator: Any, denominator: Any) -> float | None:
    num = safe_float(numerator)
    den = safe_float(denominator)
    if num is None or den is None or den == 0:
        return None
    return num / den


def growth_or_none(previous: Any, current: Any) -> float | None:
    prev = safe_float(previous)
    cur = safe_float(current)
    if prev is None or cur is None or prev == 0:
        return None
    return (cur - prev) / abs(prev)


def scale_or_none(value: Any, factor: float) -> float | None:
    """Rebase a ratio between the percent and fraction each source reports."""
    number = safe_float(value)
    return None if number is None else number * factor


def _multiple_from(price: Any, eps: Any) -> float | None:
    """Close over the EPS shown beside it, or None when either cannot make a multiple."""
    px = safe_float(price)
    earnings = safe_float(eps)
    if px is None or earnings is None or px <= 0 or earnings <= 0:
        return None
    return px / earnings


def forward_pe_from(price: Any, eps_forward: Any) -> float | None:
    """Forward multiple on the panel's own basis: analysed close over the EPS shown.

    Each source divides by its own close, which drifts from the price on screen, so the
    multiple is always derived here instead and both tiles agree. A forecast loss has no
    multiple to show.
    """
    return _multiple_from(price, eps_forward)


def trailing_pe_from(price: Any, eps_trailing: Any) -> float | None:
    """Trailing multiple on the same basis: analysed close over the TTM EPS shown.

    Tickertape strikes ``ttmPe`` on its own snapshot close, so the tile drifted from the
    price on screen (932 against a 940.35 close) and stopped agreeing with the EPS beside
    it. Deriving it here reconciles the pair, and matches how the forward tiles are built.
    A trailing loss has no multiple to show.
    """
    return _multiple_from(price, eps_trailing)


def tickertape_name_query(base: str) -> str | None:
    """A company-name word to search when the ticker is too short for Tickertape."""
    for hit in fuzzy_search_stocks(base, limit=6, include_remote=False):
        if str(hit.get("symbol") or "").split(".")[0].upper() != base:
            continue
        for word in re.split(r"[^A-Za-z0-9]+", str(hit.get("name") or "")):
            if len(word) >= 3:
                return word
    return None


def tickertape_sid(symbol: str, ssl_verify: str, warnings: list[str]) -> str | None:
    """Resolve an NSE/BSE symbol to Tickertape's id (RELIANCE -> RELI).

    Tickertape rejects search text shorter than three characters, so a ticker such
    as LT is searched by company name (Larsen) and then matched on the ticker.
    """
    base = symbol.split(".")[0].upper()
    query = base if len(base) >= 3 else tickertape_name_query(base)
    if not query:
        return None
    response = tickertape_get(
        "https://api.tickertape.in/search", {"text": query, "types": "stock"}, ssl_verify, warnings
    )
    if response.status_code != 200:
        raise RuntimeError(f"Tickertape search failed: HTTP {response.status_code}")
    for item in (response.json().get("data") or {}).get("stocks") or []:
        if str(item.get("ticker") or "").upper() == base:
            sid = str(item.get("sid") or "").strip()
            if sid:
                return sid
    return None


def tickertape_statement_ratios(
    slug: str,
    ssl_verify: str,
    warnings: list[str],
) -> dict[str, float | None]:
    """Ratios Tickertape publishes only inside its annual statements payload."""
    if not slug:
        return {}
    response = tickertape_get(
        f"https://www.tickertape.in/{slug.strip('/')}", None, ssl_verify, warnings
    )
    if response.status_code != 200:
        raise RuntimeError(f"Tickertape company page failed: HTTP {response.status_code}")
    match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', response.text, re.S)
    if not match:
        raise RuntimeError("Tickertape company page carried no __NEXT_DATA__ payload.")
    props = (json.loads(match.group(1)).get("props") or {}).get("pageProps") or {}

    income = (props.get("income-normal-annual") or [{}])[-1]
    balance = (props.get("balancesheet-normal-annual") or [{}])[-1]
    revenue = income.get("incTrev")
    net_income = income.get("incNinc")

    leverage = divide_or_none(balance.get("balTdeb"), balance.get("balTeq"))
    if leverage is not None:
        leverage *= 100  # shown as a percentage, like every other source

    years = [
        row
        for row in (
            ((props.get("securitySummary") or {}).get("financialSummary") or {})
            .get("fiscalYearToData")
            or []
        )
        if isinstance(row, dict)
    ]
    years.sort(key=lambda row: safe_float(row.get("year")) or 0)
    revenue_growth = earnings_growth = None
    if len(years) >= 2:
        revenue_growth = growth_or_none(years[-2].get("revenue"), years[-1].get("revenue"))
        earnings_growth = growth_or_none(years[-2].get("profit"), years[-1].get("profit"))

    return {
        "current_ratio": divide_or_none(balance.get("balTca"), balance.get("balTcl")),
        "debt_to_equity": leverage,
        "profit_margin": divide_or_none(net_income, revenue),
        "operating_margin": divide_or_none(income.get("incPbi"), revenue),
        "return_on_assets": divide_or_none(net_income, balance.get("balTota")),
        "revenue_growth": revenue_growth,
        "earnings_growth": earnings_growth,
    }


def tickertape_fundamentals(
    symbol: str,
    ssl_verify: str,
    warnings: list[str],
) -> dict[str, Any] | None:
    """Fundamentals from Tickertape, which answers plain HTTP from cloud hosts.

    Returns None when the symbol is not listed there, so the caller can fall back.
    """
    sid = tickertape_sid(symbol, ssl_verify, warnings)
    if not sid:
        warnings.append(f"Tickertape has no listing matching {symbol}.")
        return None
    response = tickertape_get(
        f"https://api.tickertape.in/stocks/info/{sid}", None, ssl_verify, warnings
    )
    if response.status_code != 200:
        raise RuntimeError(f"Tickertape company info failed: HTTP {response.status_code}")
    data = response.json().get("data") or {}
    info = data.get("info") or {}
    ratios = data.get("ratios") or {}

    market_cap = safe_float(ratios.get("marketCap"))
    roe = safe_float(ratios.get("roe"))
    ttm_pe = safe_float(ratios.get("ttmPe"))
    ttm_eps = divide_or_none(safe_float(ratios.get("lastPrice")), ttm_pe)
    tickertape_only: dict[str, Any] = {
        "market_cap": market_cap * 1e7 if market_cap is not None else None,  # crore -> rupees
        "trailing_pe": ttm_pe or safe_float(ratios.get("pe")),
        "price_to_book": safe_float(ratios.get("pbr")),
        "dividend_yield": safe_float(ratios.get("divYield")),  # already a percentage
        "return_on_equity": roe / 100 if roe is not None else None,
        "book_value": safe_float(ratios.get("bps")),
        # ``ratios.eps`` is the last full fiscal year's earnings per share, while ``ttmPe``
        # is a TTM multiple, so the two trailing tiles were built on different earnings
        # (INDUSINDBK read 11.41 beside a 24.2 multiple, which its own EPS would put at 82).
        # Recovering the TTM EPS from the payload's own price and multiple keeps the EPS
        # (TTM) tile on the same earnings the PE is struck against.
        "eps_trailing": ttm_eps if ttm_eps is not None else safe_float(ratios.get("eps")),
    }
    tickertape_only.update(
        tickertape_statement_ratios(str(data.get("slug") or ""), ssl_verify, warnings)
    )
    return {
        "company_name": str(info.get("name") or symbol),
        "currency": "INR",
        "fundamentals": tickertape_only,
    }


TRADINGVIEW_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Origin": "https://www.tradingview.com",
    "Referer": "https://www.tradingview.com/",
}

# Tickertape publishes no analyst estimates and its index stops before 2025's listings,
# so this carries forward EPS for every symbol and fills the rest of the panel for the
# names Tickertape does not list. It answers plain JSON from a residential host but
# refuses some cloud egress, so a refusal is silent and remembered for the process.
TRADINGVIEW_COLUMNS = (
    "name",
    "close",
    "market_cap_basic",
    "price_earnings_ttm",
    "price_book_fq",
    "dividends_yield",
    "return_on_equity",
    "return_on_assets",
    "debt_to_equity",
    "current_ratio",
    "net_margin",
    "operating_margin",
    "total_revenue_yoy_growth_fy",
    "book_value_per_share_fq",
    "earnings_per_share_diluted_ttm",
    "earnings_per_share_forecast_next_fy",
)


def tradingview_ticker(symbol: str) -> str | None:
    """Map an NSE/BSE symbol onto TradingView's exchange-prefixed ticker."""
    base = symbol.split(".")[0].upper()
    if not base or base.startswith("^"):
        return None
    suffix = symbol.split(".")[-1].upper() if "." in symbol else "NS"
    return f"{'BSE' if suffix == 'BO' else 'NSE'}:{base}"


# Set once the scanner refuses this host, so a blocked deployment pays for one request
# instead of one per symbol.
_TRADINGVIEW_REFUSED = False

# Rows from a watchlist-wide scanner request, keyed by ticker and holding the columns they
# were asked for. A short life lets the scan that fetched them reuse them without letting
# a single-symbol analysis read a stale row.
_TRADINGVIEW_PREFETCH: dict[str, tuple[float, tuple[str, ...], dict[str, Any]]] = {}
_TRADINGVIEW_PREFETCH_LOCK = threading.Lock()
TRADINGVIEW_PREFETCH_TTL = 120


def tradingview_scan(
    tickers: list[str],
    columns: tuple[str, ...],
    ssl_verify: str,
    warnings: list[str],
) -> dict[str, dict[str, Any]]:
    """One scanner call, returning the rows keyed by the ticker asked for."""
    global _TRADINGVIEW_REFUSED
    wanted = [str(ticker).upper() for ticker in tickers]
    rows: dict[str, dict[str, Any]] = {}
    column_key = tuple(columns)
    now = time.time()
    missing: list[str] = []
    with _TRADINGVIEW_PREFETCH_LOCK:
        for ticker in wanted:
            entry = _TRADINGVIEW_PREFETCH.get(ticker)
            if entry and entry[1] == column_key and now - entry[0] <= TRADINGVIEW_PREFETCH_TTL:
                rows[ticker] = entry[2]
            else:
                missing.append(ticker)
    if not missing or _TRADINGVIEW_REFUSED:
        return rows
    body = {"symbols": {"tickers": missing, "query": {"types": []}}, "columns": list(columns)}
    verify = ssl_verify != "off"
    try:
        response = requests.post(
            "https://scanner.tradingview.com/india/scan",
            json=body,
            headers=TRADINGVIEW_HEADERS,
            timeout=25,
            verify=verify,
        )
    except requests.exceptions.SSLError:
        if ssl_verify != "auto":
            raise
        warnings.append(
            "SSL certificate verification failed for TradingView; retried with it disabled."
        )
        requests.packages.urllib3.disable_warnings()  # type: ignore[attr-defined]
        response = requests.post(
            "https://scanner.tradingview.com/india/scan",
            json=body,
            headers=TRADINGVIEW_HEADERS,
            timeout=25,
            verify=False,
        )
    if response.status_code in {403, 429}:
        # Blocked from this host; the panel simply goes without these fields.
        _TRADINGVIEW_REFUSED = True
        return rows
    if response.status_code != 200:
        raise RuntimeError(f"TradingView scan failed: HTTP {response.status_code}")
    for row in (response.json() or {}).get("data") or []:
        values = row.get("d") or []
        rows[str(row.get("s") or "").upper()] = dict(zip(columns, values))
    return rows


def tradingview_prefetch(
    symbols: list[str],
    ssl_verify: str,
    warnings: list[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Fetch scanner rows for many symbols in one request, for the next scans to reuse."""
    tickers = [ticker for ticker in (tradingview_ticker(symbol) for symbol in symbols) if ticker]
    if not tickers:
        return {}
    rows = tradingview_scan(tickers, TRADINGVIEW_COLUMNS, ssl_verify, warnings or [])
    fetched_at = time.time()
    column_key = tuple(TRADINGVIEW_COLUMNS)
    with _TRADINGVIEW_PREFETCH_LOCK:
        for ticker in tickers:
            row = rows.get(ticker.upper())
            if row:
                _TRADINGVIEW_PREFETCH[ticker.upper()] = (fetched_at, column_key, row)
    return rows


def tradingview_fundamentals(
    symbol: str,
    ssl_verify: str,
    warnings: list[str],
) -> dict[str, Any] | None:
    """Fundamentals and consensus estimates, or None when it does not list the symbol."""
    ticker_symbol = tradingview_ticker(symbol)
    if not ticker_symbol:
        return None
    row = tradingview_scan([ticker_symbol], TRADINGVIEW_COLUMNS, ssl_verify, warnings).get(
        ticker_symbol.upper()
    )
    if not row:
        # A company quoted on only one exchange still answers under its own prefix.
        swap = "BSE:" if ticker_symbol.startswith("NSE:") else "NSE:"
        alternate = swap + ticker_symbol.split(":", 1)[1]
        row = tradingview_scan([alternate], TRADINGVIEW_COLUMNS, ssl_verify, warnings).get(
            alternate.upper()
        )
    if not row:
        return None

    eps_forward = safe_float(row.get("earnings_per_share_forecast_next_fy"))
    fundamentals: dict[str, Any] = {
        "market_cap": safe_float(row.get("market_cap_basic")),
        "trailing_pe": safe_float(row.get("price_earnings_ttm")),
        "price_to_book": safe_float(row.get("price_book_fq")),
        "dividend_yield": safe_float(row.get("dividends_yield")),  # already a percentage
        "return_on_equity": scale_or_none(row.get("return_on_equity"), 0.01),
        "return_on_assets": scale_or_none(row.get("return_on_assets"), 0.01),
        "debt_to_equity": scale_or_none(row.get("debt_to_equity"), 100),  # shown as a percentage
        "current_ratio": safe_float(row.get("current_ratio")),
        "profit_margin": scale_or_none(row.get("net_margin"), 0.01),
        "operating_margin": scale_or_none(row.get("operating_margin"), 0.01),
        "revenue_growth": scale_or_none(row.get("total_revenue_yoy_growth_fy"), 0.01),
        "earnings_growth": None,
        "book_value": safe_float(row.get("book_value_per_share_fq")),
        "eps_trailing": safe_float(row.get("earnings_per_share_diluted_ttm")),
        "eps_forward": eps_forward,
    }
    return {
        "company_name": "",
        "currency": "INR",
        "fundamentals": {k: v for k, v in fundamentals.items() if v is not None},
    }


STOCKANALYSIS_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml",
}


def stockanalysis_estimate_period(html: str) -> str | None:
    """The fiscal year the page's earliest estimate column covers, e.g. "FY2027E".

    The column header carries it as title="FY 2027 analyst estimate"; the visible text is
    the fallback. It is the same column the "EPS This Year" card reads.
    """
    match = re.search(r'title="FY (\d{4}) analyst estimate"', html)
    if not match:
        match = re.search(r"FY (\d{4})E", html)
    return f"FY{match.group(1)}E" if match else None


def stockanalysis_estimate_currency(html: str) -> str | None:
    """The currency the forecast page's estimate column is quoted in.

    The page's embedded payload splits its currencies: price and dividend follow the
    listing while ``financial`` is what the forecast table uses. INFY's NSE page reports
    ``financial:"USD"``, so its EPS card is a dollar figure even though the quote is rupees.
    """
    match = re.search(r'curr:\{[^{}]*?financial:\s*"([A-Z]{3})"', html)
    return match.group(1) if match else None


def stockanalysis_get(url: str, ssl_verify: str, warnings: list[str]) -> requests.Response:
    """GET a stockanalysis.com page, retrying without certificate checks in auto mode."""
    verify = ssl_verify != "off"
    try:
        return requests.get(url, headers=STOCKANALYSIS_HEADERS, timeout=25, verify=verify)
    except requests.exceptions.SSLError:
        if ssl_verify != "auto":
            raise
        warnings.append(
            "SSL certificate verification failed for stockanalysis.com; retried with it disabled."
        )
        requests.packages.urllib3.disable_warnings()  # type: ignore[attr-defined]
        return requests.get(url, headers=STOCKANALYSIS_HEADERS, timeout=25, verify=False)


def stockanalysis_forward_estimate(
    symbol: str,
    ssl_verify: str,
    warnings: list[str],
) -> dict[str, Any] | None:
    """Consensus forward EPS and its fiscal year from stockanalysis.com.

    Used when TradingView is blocked. Its "EPS This Year" card is the fiscal year still
    open (FY2027E ending March 2027 for an NSE name in December), which is the same year
    TradingView's next-FY estimate covers and what a forward multiple conventionally means.
    "EPS Next Year" sits a year further out, so reading it would price every stock on
    FY2028 earnings.
    """
    base = symbol.split(".")[0].upper()
    if not base or base.startswith("^"):
        return None
    primary = "BSE" if symbol.upper().endswith(".BO") else "NSE"
    # A company is usually forecast only under its main listing, so the other exchange is
    # asked when the requested one has no page (RESPONIND.BO has no BSE page at all).
    exchanges = [primary, "NSE" if primary == "BSE" else "BSE"]
    response = None
    for exchange in exchanges:
        candidate = stockanalysis_get(
            f"https://stockanalysis.com/quote/{exchange}/{base}/forecast/", ssl_verify, warnings
        )
        if candidate.status_code == 404:
            continue
        if candidate.status_code != 200:
            raise RuntimeError(
                f"stockanalysis.com forecast page failed: HTTP {candidate.status_code}"
            )
        response = candidate
        break
    if response is None:
        # No page on either exchange: stockanalysis publishes no analyst estimates for
        # this company, so there is no forecast to read and the tiles stay blank.
        warnings.append(f"stockanalysis.com publishes no forecast for {symbol}.")
        return None
    match = re.search(
        r"EPS This Year.{0,300}?text-2xl[^>]*>\s*(-?[\d,]+(?:\.\d+)?)",
        response.text,
        re.S,
    )
    if not match:
        warnings.append(f"stockanalysis.com carries no forward EPS for {symbol}.")
        return None
    eps = safe_float(match.group(1).replace(",", ""))
    if eps is None:
        return None
    return {
        "eps": eps,
        "period": stockanalysis_estimate_period(response.text),
        "currency": stockanalysis_estimate_currency(response.text),
    }


def make_yfinance_ticker(symbol: str, ssl_verify: str, warnings: list[str]) -> yf.Ticker:
    if ssl_verify in {"auto", "off"}:
        session = curl_requests.Session(impersonate="chrome")
        session.verify = False
        warnings.append(
            "yfinance fundamentals use SSL verification disabled in auto/off mode "
            "to handle the local certificate chain."
        )
        return yf.Ticker(symbol, session=session)
    return yf.Ticker(symbol)


def _bharatstock_quota_key() -> str:
    return "quota:" + time.strftime("%Y-%m-%d", time.gmtime())


def _bharatstock_quota_ttl() -> int:
    """Seconds until the next UTC midnight, when the free plan's counter resets."""
    now = dt.datetime.now(dt.timezone.utc)
    midnight = (now + dt.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((midnight - now).total_seconds()) + 60


def _bharatstock_quota_used() -> int:
    used, _ = cache_get("bharatstock", _bharatstock_quota_key())
    return int(used) if isinstance(used, (int, float)) else 0


def _bharatstock_quota_store(count: int) -> None:
    cache_set("bharatstock", _bharatstock_quota_key(), int(count), ttl_seconds=_bharatstock_quota_ttl())


def _bharatstock_take_quota() -> bool:
    """Reserve one request against today's budget, or answer False when it is spent."""
    if not BHARATSTOCK_API_KEY or _BHARATSTOCK_DISABLED:
        return False
    with _BHARATSTOCK_LOCK:
        used = _bharatstock_quota_used()
        if used >= BHARATSTOCK_DAILY_CAP:
            return False
        _bharatstock_quota_store(used + 1)
        return True


def bharatstock_get(
    path: str,
    params: dict[str, Any] | None,
    ssl_verify: str,
    warnings: list[str],
) -> requests.Response:
    """GET from BharatStock, retrying without certificate checks in auto mode."""
    verify = ssl_verify != "off"
    url = BHARATSTOCK_BASE + path
    headers = {"X-API-Key": BHARATSTOCK_API_KEY, "Accept": "application/json"}
    try:
        return requests.get(url, params=params, headers=headers, timeout=20, verify=verify)
    except requests.exceptions.SSLError:
        if ssl_verify != "auto":
            raise
        warnings.append(
            "SSL certificate verification failed for BharatStock; retried with it disabled."
        )
        requests.packages.urllib3.disable_warnings()  # type: ignore[attr-defined]
        return requests.get(url, params=params, headers=headers, timeout=20, verify=False)


def bharatstock_ttm_eps(symbol: str, ssl_verify: str, warnings: list[str]) -> float | None:
    """TTM EPS from BharatStock, or None when the key is missing or the budget is spent.

    BharatStock builds its trailing EPS from four consecutive quarters that share one
    reporting basis and end at the latest reported quarter, so it tracks the consensus
    figure where Tickertape's TTM window has run low (COFORGE, M&M). It answers a
    documented API from cloud hosts, where TradingView does not.
    """
    global _BHARATSTOCK_DISABLED, _BHARATSTOCK_QUOTA_WARNED
    if not BHARATSTOCK_API_KEY:
        return None
    base = symbol.split(".")[0].upper()
    if not base or base.startswith("^"):
        return None
    if not _bharatstock_take_quota():
        if not _BHARATSTOCK_QUOTA_WARNED:
            _BHARATSTOCK_QUOTA_WARNED = True
            warnings.append(
                "BharatStock's daily request budget is spent; the TTM EPS falls back to Tickertape."
            )
        return None
    exchange = "BSE" if symbol.upper().endswith(".BO") else "NSE"
    response = bharatstock_get(f"/stocks/{base}", {"exchange": exchange}, ssl_verify, warnings)
    if response.status_code == 401:
        # The key is wrong or retired; stop asking so it costs one request, not one per stock.
        _BHARATSTOCK_DISABLED = True
        warnings.append("BharatStock rejected the API key; the TTM EPS falls back to Tickertape.")
        return None
    if response.status_code == 404:
        return None
    if response.status_code == 429:
        # The upstream counter is spent even though ours is not; treat today as fully used.
        _bharatstock_quota_store(BHARATSTOCK_DAILY_CAP)
        return None
    if response.status_code != 200:
        raise RuntimeError(f"BharatStock quote failed: HTTP {response.status_code}")
    payload = response.json() or {}
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    metrics = (data or {}).get("metrics") or {}
    eps = safe_float(metrics.get("diluted_eps"))
    if eps is None:
        eps = safe_float(metrics.get("eps"))
    if eps is None:
        # Some filings carry no per-share line, but the trailing profit over the share
        # count still divides into one.
        eps = divide_or_none(
            safe_float(metrics.get("net_profit_ttm")),
            safe_float(metrics.get("shares_outstanding")),
        )
    return eps


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analyze Indian stocks with fundamentals + technicals."
    )
    parser.add_argument(
        "stock",
        help="Stock symbol/company name (examples: TCS, INFY, RELIANCE, Tata Motors)",
    )
    parser.add_argument("--period", default="2y", help="History period (default: 2y)")
    parser.add_argument("--interval", default="1d", help="Data interval (default: 1d)")
    parser.add_argument(
        "--chart",
        action="store_true",
        help="Generate a chart image in ./charts/",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print final output in JSON format",
    )
    parser.add_argument(
        "--output",
        help="Optional path to save JSON output",
    )
    parser.add_argument(
        "--ssl-verify",
        choices=["auto", "on", "off"],
        default="auto",
        help=(
            "Yahoo SSL verification mode. auto retries without verification only "
            "when a certificate-chain error occurs."
        ),
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Bypass SQLite local cache and fetch fresh market data.",
    )
    return parser.parse_args()


def _serialize_history(df: pd.DataFrame) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for idx, row in df.iterrows():
        records.append(
            {
                "date": idx.isoformat(),
                "Open": safe_float(row.get("Open")),
                "High": safe_float(row.get("High")),
                "Low": safe_float(row.get("Low")),
                "Close": safe_float(row.get("Close")),
                "Adj Close": safe_float(row.get("Adj Close")),
                "Volume": safe_float(row.get("Volume")),
            }
        )
    return records


def _deserialize_history(records: list[dict[str, Any]]) -> pd.DataFrame:
    df = pd.DataFrame(records)
    if df.empty:
        return df
    df["Date"] = pd.to_datetime(df["date"], format="ISO8601")
    if df["Date"].dt.tz is not None:
        df["Date"] = df["Date"].dt.tz_localize(None)
    df = df.drop(columns=["date"]).set_index("Date").sort_index()
    return df.dropna(subset=["Close"]).copy()


def symbol_candidates(
    query: str,
    ssl_verify: str = "auto",
    warnings: list[str] | None = None,
    use_cache: bool = True,
) -> list[str]:
    raw = query.strip()
    if not raw:
        return []
    warnings = warnings if warnings is not None else []

    if "." in raw:
        return [raw.upper()]

    cache_key = raw.lower()
    if use_cache:
        cached, _ = cache_get("search", cache_key)
        if isinstance(cached, list) and cached:
            return cached

    cleaned = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
    candidates: list[str] = []

    def _is_analyzable(sym: str) -> bool:
        return sym.endswith((".NS", ".BO")) or (sym.startswith("^") and not sym.startswith("^DHAN_"))

    fuzzy_hits = fuzzy_search_stocks(raw, limit=6, include_remote=False)
    for hit in fuzzy_hits:
        if hit["score"] >= 95.0 and _is_analyzable(hit["symbol"]):
            candidates.append(hit["symbol"])

    if cleaned:
        candidates.extend([f"{cleaned}.NS", f"{cleaned}.BO"])

    for hit in fuzzy_hits:
        if hit["score"] >= 62.0 and _is_analyzable(hit["symbol"]):
            candidates.append(hit["symbol"])

    try:
        payload = yahoo_get_json(
            "https://query1.finance.yahoo.com/v1/finance/search",
            {"q": f"{raw} india", "quotesCount": 10, "newsCount": 0},
            ssl_verify,
            warnings,
        )
        for quote in payload.get("quotes", []) or []:
            symbol = str(quote.get("symbol", "")).upper()
            if not symbol:
                continue
            if symbol.endswith(".NS") or symbol.endswith(".BO"):
                candidates.append(symbol)
    except Exception:
        pass

    # Preserve order and drop duplicates.
    seen = set()
    uniq = []
    for item in candidates:
        if item not in seen and _is_analyzable(item):
            seen.add(item)
            uniq.append(item)
    uniq = uniq[:4]

    if uniq:
        cache_set("search", cache_key, uniq)
    return uniq


def fetch_yahoo_history(
    symbol: str,
    period: str,
    interval: str,
    ssl_verify: str,
    warnings: list[str],
    use_cache: bool = True,
) -> pd.DataFrame:
    cache_key = f"{symbol.upper()}:{period}:{interval}"
    if use_cache:
        cached, _ = cache_get("history", cache_key)
        if isinstance(cached, list) and cached:
            return _deserialize_history(cached)

    if interval == "1d" and has_dhan_credentials():
        meta = get_instrument_meta(symbol)
        if meta and meta.get("dhan_security_id") and meta.get("dhan_segment"):
            dhan_df = fetch_dhan_daily_history(
                meta["dhan_security_id"],
                meta["dhan_segment"],
                meta.get("dhan_instrument") or "EQUITY",
                period=period,
            )
            if dhan_df is not None and not dhan_df.empty:
                cache_set("history", cache_key, _serialize_history(dhan_df))
                return dhan_df

    payload = yahoo_get_json(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
        {"range": period, "interval": interval, "events": "div,splits"},
        ssl_verify,
        warnings,
    )
    chart = payload.get("chart", {})
    error = chart.get("error")
    if error:
        raise RuntimeError(str(error.get("description") or error))

    results = chart.get("result") or []
    if not results:
        raise RuntimeError("Yahoo chart response did not include price history.")

    result = results[0]
    meta = result.get("meta") or {}
    timestamps = result.get("timestamp") or []
    quote = ((result.get("indicators") or {}).get("quote") or [{}])[0]
    adjclose = ((result.get("indicators") or {}).get("adjclose") or [{}])[0].get("adjclose")

    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    is_daily_plus = interval.endswith(("d", "wk", "mo"))

    rows = []
    for idx, ts in enumerate(timestamps):
        ist_dt = dt.datetime.fromtimestamp(float(ts), tz=ist).replace(tzinfo=None)
        bar_dt = pd.Timestamp(ist_dt.date()) if is_daily_plus else pd.Timestamp(ist_dt)
        row = {
            "Date": bar_dt,
            "Open": safe_float((quote.get("open") or [None])[idx]),
            "High": safe_float((quote.get("high") or [None])[idx]),
            "Low": safe_float((quote.get("low") or [None])[idx]),
            "Close": safe_float((quote.get("close") or [None])[idx]),
            "Adj Close": safe_float((adjclose or [None] * len(timestamps))[idx]) if adjclose else None,
            "Volume": safe_float((quote.get("volume") or [None])[idx]),
        }
        rows.append(row)

    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.set_index("Date").sort_index()
        df = df[~df.index.duplicated(keep="last")]

    # Yahoo often leaves today's bar Close as None (or omits today's bar) while putting today's
    # live/closing price in meta.regularMarketPrice — fill/append it before dropna().
    reg_price = safe_float(meta.get("regularMarketPrice"))
    if reg_price is not None:
        reg_time = meta.get("regularMarketTime")
        if reg_time:
            reg_ist = dt.datetime.fromtimestamp(float(reg_time), tz=ist).replace(tzinfo=None)
            market_ts = pd.Timestamp(reg_ist.date()) if is_daily_plus else pd.Timestamp(reg_ist)
        elif not df.empty:
            market_ts = df.index[-1]
        else:
            market_ts = pd.Timestamp(dt.datetime.now(ist).date())

        reg_open = safe_float(meta.get("regularMarketOpen"))
        reg_high = safe_float(meta.get("regularMarketDayHigh"))
        reg_low = safe_float(meta.get("regularMarketDayLow"))
        reg_vol = safe_float(meta.get("regularMarketVolume"))

        if df.empty or market_ts > df.index[-1]:
            new_row = pd.DataFrame(
                [
                    {
                        "Open": reg_open or reg_price,
                        "High": max(v for v in (reg_high, reg_price) if v is not None),
                        "Low": min(v for v in (reg_low, reg_price) if v is not None),
                        "Close": reg_price,
                        "Adj Close": reg_price,
                        "Volume": reg_vol or 0.0,
                    }
                ],
                index=[market_ts],
            )
            df = new_row if df.empty else pd.concat([df, new_row]).sort_index()
        elif market_ts == df.index[-1]:
            cur_close = safe_float(df.loc[market_ts, "Close"])
            if cur_close is None or is_daily_plus:
                df.loc[market_ts, "Close"] = reg_price
                df.loc[market_ts, "Adj Close"] = reg_price
                if safe_float(df.loc[market_ts, "Open"]) is None:
                    df.loc[market_ts, "Open"] = reg_open or reg_price
                cur_high = safe_float(df.loc[market_ts, "High"])
                df.loc[market_ts, "High"] = max(v for v in (cur_high, reg_high, reg_price) if v is not None)
                cur_low = safe_float(df.loc[market_ts, "Low"])
                df.loc[market_ts, "Low"] = min(v for v in (cur_low, reg_low, reg_price) if v is not None)
                if safe_float(df.loc[market_ts, "Volume"]) is None and reg_vol is not None:
                    df.loc[market_ts, "Volume"] = reg_vol

    if df.empty:
        raise RuntimeError("Yahoo chart response was empty.")

    clean_df = df.dropna(subset=["Close"]).copy()
    if not clean_df.empty:
        cache_set("history", cache_key, _serialize_history(clean_df))
    return clean_df


def fetch_best_ticker(
    candidates: list[str],
    period: str,
    interval: str,
    ssl_verify: str = "auto",
    warnings: list[str] | None = None,
    use_cache: bool = True,
) -> tuple[str, yf.Ticker | None, pd.DataFrame]:
    best: tuple[str, yf.Ticker | None, pd.DataFrame] | None = None
    warnings = warnings if warnings is not None else []

    for symbol in candidates:
        ticker: yf.Ticker | None = None
        try:
            hist = fetch_yahoo_history(symbol, period, interval, ssl_verify, warnings, use_cache=use_cache)
        except Exception:
            try:
                ticker = make_yfinance_ticker(symbol, ssl_verify, warnings)
                hist = ticker.history(period=period, interval=interval, auto_adjust=False)
                if hist is not None and not hist.empty:
                    clean = hist.dropna(subset=["Close"]).copy()
                    if not clean.empty:
                        cache_set("history", f"{symbol.upper()}:{period}:{interval}", _serialize_history(clean))
            except Exception:
                continue

        if hist is None or hist.empty:
            continue

        hist = hist.dropna(subset=["Close"]).copy()
        if hist.empty:
            continue

        if best is None or len(hist) > len(best[2]):
            best = (symbol, ticker, hist)

    if best is None:
        raise ValueError(
            "No data found. Try NSE/BSE symbol directly (example: TCS.NS, INFY.NS)."
        )
    return best


def calculate_rsi(close: pd.Series, length: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / length, min_periods=length, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / length, min_periods=length, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def detect_demand_supply_zones(df: pd.DataFrame, lookback: int = 180) -> dict[str, Any]:
    recent = df.tail(min(lookback, len(df))).copy()
    if len(recent) < 20:
        return {
            "demand_zones": [],
            "supply_zones": [],
            "nearest_demand_zone": None,
            "nearest_supply_zone": None,
        }

    latest_close = safe_float(recent["Close"].iloc[-1])
    atr = safe_float(recent["ATR14"].dropna().iloc[-1]) if not recent["ATR14"].dropna().empty else None
    zone_pad = max((atr or latest_close * 0.02 if latest_close else 1) * 0.35, 0.01)
    avg_volume = safe_float(recent["Vol20Avg"].dropna().iloc[-1]) or safe_float(recent["Volume"].mean()) or 1
    index_positions = {idx: pos for pos, idx in enumerate(recent.index)}

    def make_zone(idx: Any, zone_type: str) -> dict[str, Any] | None:
        row = recent.loc[idx]
        low = safe_float(row.get("Low"))
        high = safe_float(row.get("High"))
        close = safe_float(row.get("Close"))
        volume = safe_float(row.get("Volume")) or 0
        if low is None or high is None or close is None:
            return None

        if zone_type == "demand":
            zone_low = low
            zone_high = min(close + zone_pad, high)
        else:
            zone_low = max(close - zone_pad, low)
            zone_high = high

        touches = int(((recent["Low"] <= zone_high) & (recent["High"] >= zone_low)).sum())
        age = len(recent) - index_positions[idx] - 1
        recency_score = max(0.2, 1 - (age / len(recent)))
        volume_score = min(2.0, volume / avg_volume) if avg_volume else 1.0
        strength = round((touches * 0.35) + recency_score + (volume_score * 0.45), 2)

        return {
            "type": zone_type,
            "low": round(zone_low, 2),
            "high": round(zone_high, 2),
            "mid": round((zone_low + zone_high) / 2, 2),
            "date": idx.strftime("%Y-%m-%d"),
            "touches": touches,
            "strength": strength,
            "distance_pct": None if latest_close is None else round((((zone_low + zone_high) / 2) / latest_close) - 1, 4),
        }

    demand_candidates: list[dict[str, Any]] = []
    supply_candidates: list[dict[str, Any]] = []
    pivot_span = 3
    for pos in range(pivot_span, len(recent) - pivot_span):
        window = recent.iloc[pos - pivot_span : pos + pivot_span + 1]
        idx = recent.index[pos]
        row = recent.iloc[pos]
        if row["Low"] == window["Low"].min():
            zone = make_zone(idx, "demand")
            if zone:
                demand_candidates.append(zone)
        if row["High"] == window["High"].max():
            zone = make_zone(idx, "supply")
            if zone:
                supply_candidates.append(zone)

    def cluster(candidates: list[dict[str, Any]], zone_type: str) -> list[dict[str, Any]]:
        candidates = sorted(candidates, key=lambda item: item["strength"], reverse=True)
        zones: list[dict[str, Any]] = []
        for candidate in candidates:
            overlaps = any(
                candidate["low"] <= zone["high"] and candidate["high"] >= zone["low"]
                for zone in zones
            )
            if overlaps:
                continue
            if latest_close is not None:
                if zone_type == "demand" and candidate["mid"] > latest_close * 1.03:
                    continue
                if zone_type == "supply" and candidate["mid"] < latest_close * 0.97:
                    continue
            zones.append(candidate)
            if len(zones) == 3:
                break
        return sorted(zones, key=lambda item: abs(item["distance_pct"] or 0))

    demand_zones = cluster(demand_candidates, "demand")
    supply_zones = cluster(supply_candidates, "supply")

    return {
        "demand_zones": demand_zones,
        "supply_zones": supply_zones,
        "nearest_demand_zone": demand_zones[0] if demand_zones else None,
        "nearest_supply_zone": supply_zones[0] if supply_zones else None,
    }


def calculate_technicals(hist: pd.DataFrame) -> dict[str, Any]:
    df = hist.copy()
    df["SMA20"] = df["Close"].rolling(20).mean()
    df["SMA50"] = df["Close"].rolling(50).mean()
    df["SMA200"] = df["Close"].rolling(200).mean()
    df["RSI14"] = calculate_rsi(df["Close"], 14)

    ema12 = df["Close"].ewm(span=12, adjust=False).mean()
    ema26 = df["Close"].ewm(span=26, adjust=False).mean()
    df["MACD"] = ema12 - ema26
    df["MACDSignal"] = df["MACD"].ewm(span=9, adjust=False).mean()
    df["MACDHist"] = df["MACD"] - df["MACDSignal"]

    prev_close = df["Close"].shift(1)
    tr = pd.concat(
        [
            (df["High"] - df["Low"]).abs(),
            (df["High"] - prev_close).abs(),
            (df["Low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    df["ATR14"] = tr.rolling(14).mean()
    df["Vol20Avg"] = df["Volume"].rolling(20).mean()

    latest = df.iloc[-1]
    lookback = min(60, len(df))
    support = safe_float(df["Low"].tail(lookback).min())
    resistance = safe_float(df["High"].tail(lookback).max())
    pivot = safe_float((latest["High"] + latest["Low"] + latest["Close"]) / 3.0)
    zones = detect_demand_supply_zones(df)

    return {
        "latest_close": safe_float(latest["Close"]),
        "sma20": safe_float(latest.get("SMA20")),
        "sma50": safe_float(latest.get("SMA50")),
        "sma200": safe_float(latest.get("SMA200")),
        "rsi14": safe_float(latest.get("RSI14")),
        "macd": safe_float(latest.get("MACD")),
        "macd_signal": safe_float(latest.get("MACDSignal")),
        "macd_hist": safe_float(latest.get("MACDHist")),
        "atr14": safe_float(latest.get("ATR14")),
        "volume": safe_float(latest.get("Volume")),
        "volume_20_avg": safe_float(latest.get("Vol20Avg")),
        "support_60d": support,
        "resistance_60d": resistance,
        "pivot": pivot,
        "demand_zones": zones["demand_zones"],
        "supply_zones": zones["supply_zones"],
        "nearest_demand_zone": zones["nearest_demand_zone"],
        "nearest_supply_zone": zones["nearest_supply_zone"],
        "hist_with_indicators": df,
    }


def extract_fundamentals(
    symbol: str,
    ticker: yf.Ticker | None,
    ssl_verify: str = "auto",
    warnings: list[str] | None = None,
    use_cache: bool = True,
    price: float | None = None,
) -> tuple[str, str, dict[str, Any]]:
    warnings = warnings if warnings is not None else []
    cache_key = FUNDAMENTALS_CACHE_PREFIX + symbol.upper()
    if use_cache:
        cached, _ = cache_get("fundamentals", cache_key)
        if isinstance(cached, dict) and "fundamentals" in cached:
            return (
                str(cached.get("company_name") or symbol),
                str(cached.get("currency") or "INR"),
                cached["fundamentals"],
            )

    fundamentals: dict[str, Any] = {key: None for key in FUNDAMENTAL_KEYS}
    company_name = ""
    currency = "INR"

    try:
        primary = tickertape_fundamentals(symbol, ssl_verify, warnings)
    except Exception as exc:
        warnings.append(f"Tickertape fundamentals failed. ({exc})")
        primary = None
    if primary:
        company_name = str(primary.get("company_name") or "")
        currency = str(primary.get("currency") or "INR")
        fundamentals.update(
            {
                key: value
                for key, value in (primary.get("fundamentals") or {}).items()
                if value is not None
            }
        )

    # Tickertape never carries consensus estimates, so every symbol gets them here, and
    # the rest of its fields also cover the listings Tickertape's index does not reach.
    try:
        # An optional enrichment source: a host it refuses just gets a partly filled panel,
        # so its failures are not worth a warning on every stock.
        estimates = tradingview_fundamentals(symbol, ssl_verify, [])
    except Exception:
        estimates = None
    if estimates:
        company_name = company_name or str(estimates.get("company_name") or "")
        estimate_fields = estimates.get("fundamentals") or {}
        # TradingView's TTM EPS tracks Yahoo's own trailing figure across the desk, while
        # Tickertape's TTM window ran under it for a few names (COFORGE 44.44 against
        # 50.95, M&M 161.35 against 172.66), so its TTM earnings replace Tickertape's
        # whenever the scanner answers. Everything else still only fills a gap.
        if estimate_fields.get("eps_trailing") is not None:
            fundamentals["eps_trailing"] = estimate_fields["eps_trailing"]
        for key, value in estimate_fields.items():
            if fundamentals.get(key) is None:
                fundamentals[key] = value

    # TradingView refuses some cloud hosts, so its TTM EPS never arrives there and
    # Tickertape's lower trailing window stands. BharatStock answers a documented API
    # from cloud hosts, so it fills the TTM earnings when TradingView did not answer.
    if estimates is None:
        try:
            bharatstock_eps = bharatstock_ttm_eps(symbol, ssl_verify, warnings)
        except Exception as exc:
            warnings.append(f"BharatStock fundamentals failed. ({exc})")
            bharatstock_eps = None
        if bharatstock_eps is not None:
            fundamentals["eps_trailing"] = bharatstock_eps

    # TradingView refuses some cloud hosts outright, so one more keyless source is
    # asked for the estimate before the panel gives up on those two fields.
    if fundamentals.get("eps_forward") is None:
        try:
            estimate = stockanalysis_forward_estimate(symbol, ssl_verify, warnings)
        except Exception as exc:
            warnings.append(f"stockanalysis.com fundamentals failed. ({exc})")
            estimate = None
        if estimate:
            estimate_currency = str(estimate.get("currency") or "").upper()
            quote_currency = (
                "INR"
                if symbol.upper().endswith((".NS", ".BO"))
                else str(currency or "").upper()
            )
            if estimate_currency and quote_currency and estimate_currency != quote_currency:
                # Dividing a dollar estimate by a rupee price is not a multiple at all:
                # INFY would read a 1,461 forward PE. The tiles stay blank and say why.
                fundamentals["eps_forward_note"] = (
                    f"{estimate_currency} estimate, quote in {quote_currency}"
                )
                warnings.append(
                    f"stockanalysis.com publishes {symbol}'s analyst estimates in "
                    f"{estimate_currency} while the quote is in {quote_currency}; forward "
                    f"EPS and forward PE are left blank rather than mixing currencies."
                )
            else:
                fundamentals["eps_forward"] = estimate["eps"]
                # Named so the panel can say which year's estimate the two tiles use.
                fundamentals["eps_forward_period"] = estimate.get("period")

    # Yahoo can only add forward estimates here, and some cloud hosts are refused by it
    # outright, so it is consulted only when nothing else answered for this symbol.
    if not any(value is not None for value in fundamentals.values()):
        if ticker is None:
            ticker = make_yfinance_ticker(symbol, ssl_verify, warnings)
        try:
            info = ticker.info or {}
        except Exception as exc:
            warnings.append(f"yfinance fundamentals fallback failed. ({exc})")
            info = {}
        for key, info_key in YFINANCE_INFO_FIELDS.items():
            if fundamentals.get(key) is None:
                fundamentals[key] = safe_float(info.get(info_key))
        company_name = company_name or str(
            info.get("longName") or info.get("shortName") or info.get("displayName") or ""
        )

    company_name = company_name or symbol

    # One basis for each pair, whatever answered: the analysed close divided by the very
    # EPS the panel shows, so the multiple and the earnings beside it always agree. A
    # source's own multiple is kept only when no close or EPS is there to rebuild it.
    reconciled_trailing_pe = trailing_pe_from(price, fundamentals.get("eps_trailing"))
    if reconciled_trailing_pe is not None:
        fundamentals["trailing_pe"] = reconciled_trailing_pe
    fundamentals["forward_pe"] = forward_pe_from(price, fundamentals.get("eps_forward"))

    if any(value is not None for value in fundamentals.values()):
        cache_set(
            "fundamentals",
            cache_key,
            {"company_name": company_name, "currency": currency, "fundamentals": fundamentals},
        )
    else:
        # Caching an all-empty result would hold the panel blank for the whole TTL
        # (six hours) even after the data source starts answering again.
        warnings.append(
            "Fundamentals were unavailable from every source just now; not cached, so "
            "the next analysis retries."
        )
    return company_name, currency, fundamentals


def score_fundamentals(fund: dict[str, Any]) -> tuple[int, list[str]]:
    score = 0
    notes: list[str] = []

    pe = fund.get("trailing_pe")
    if pe is not None:
        if 0 < pe <= 25:
            score += 1
            notes.append("Valuation (PE) is reasonable.")
        elif pe > 45:
            score -= 1
            notes.append("PE is high versus conservative thresholds.")

    pb = fund.get("price_to_book")
    if pb is not None:
        if 0 < pb <= 5:
            score += 1
            notes.append("Price-to-book is healthy.")
        elif pb > 10:
            score -= 1
            notes.append("Price-to-book is stretched.")

    dte = fund.get("debt_to_equity")
    if dte is not None:
        if dte <= 100:
            score += 1
            notes.append("Debt-to-equity is manageable.")
        elif dte > 200:
            score -= 1
            notes.append("Leverage is elevated.")

    roe = fund.get("return_on_equity")
    if roe is not None:
        if roe >= 0.15:
            score += 1
            notes.append("ROE is strong.")
        elif roe < 0.08:
            score -= 1
            notes.append("ROE is weak.")

    pm = fund.get("profit_margin")
    if pm is not None:
        if pm >= 0.10:
            score += 1
            notes.append("Profit margins are healthy.")
        elif pm < 0.03:
            score -= 1
            notes.append("Profit margins are thin.")

    eg = fund.get("earnings_growth")
    if eg is not None:
        if eg >= 0.10:
            score += 1
            notes.append("Earnings are growing.")
        elif eg < 0:
            score -= 1
            notes.append("Earnings growth is negative.")

    if not notes:
        notes.append("Limited fundamentals available from data source.")
    return score, notes


def score_technicals(tech: dict[str, Any]) -> tuple[int, list[str]]:
    score = 0
    notes: list[str] = []

    close = tech.get("latest_close")
    sma50 = tech.get("sma50")
    sma200 = tech.get("sma200")
    rsi = tech.get("rsi14")
    macd = tech.get("macd")
    macd_signal = tech.get("macd_signal")
    volume = tech.get("volume")
    vol_avg = tech.get("volume_20_avg")
    nearest_demand = tech.get("nearest_demand_zone")
    nearest_supply = tech.get("nearest_supply_zone")

    if close is not None and sma50 is not None:
        if close > sma50:
            score += 1
            notes.append("Price is above 50-day moving average.")
        else:
            score -= 1
            notes.append("Price is below 50-day moving average.")

    if sma50 is not None and sma200 is not None:
        if sma50 > sma200:
            score += 1
            notes.append("Medium trend is above long-term trend.")
        else:
            score -= 1
            notes.append("Medium trend is below long-term trend.")

    if rsi is not None:
        if rsi < 30:
            score += 1
            notes.append("RSI indicates oversold conditions.")
        elif 45 <= rsi <= 65:
            score += 1
            notes.append("RSI is in a constructive range.")
        elif rsi > 70:
            score -= 1
            notes.append("RSI indicates overbought conditions.")

    if macd is not None and macd_signal is not None:
        if macd > macd_signal:
            score += 1
            notes.append("MACD is above signal line.")
        else:
            score -= 1
            notes.append("MACD is below signal line.")

    if volume is not None and vol_avg is not None and vol_avg > 0:
        if volume > 1.2 * vol_avg:
            score += 1
            notes.append("Recent volume confirms momentum.")

    if close is not None and nearest_demand:
        demand_high = nearest_demand.get("high")
        demand_low = nearest_demand.get("low")
        if demand_low is not None and demand_high is not None:
            if demand_low <= close <= demand_high * 1.03:
                score += 1
                notes.append("Price is near a recent demand zone.")

    if close is not None and nearest_supply:
        supply_low = nearest_supply.get("low")
        supply_high = nearest_supply.get("high")
        if supply_low is not None and supply_high is not None:
            if supply_low * 0.97 <= close <= supply_high:
                score -= 1
                notes.append("Price is close to a recent supply zone.")

    if not notes:
        notes.append("Limited technical data available for scoring.")
    return score, notes


def build_recommendation(
    current_price: float,
    tech: dict[str, Any],
    fundamental_score: int,
    technical_score: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    combined = (0.45 * fundamental_score) + (0.55 * technical_score)
    support = tech.get("support_60d") or current_price * 0.95
    resistance = tech.get("resistance_60d") or current_price * 1.08
    atr = tech.get("atr14") or (0.03 * current_price)

    if combined >= 1.5:
        action = "BUY"
        confidence = "Moderate to High"
        buy_low = max(support, current_price - 1.0 * atr)
        buy_high = min(current_price * 1.02, resistance * 0.98)
    elif combined <= -1.5:
        action = "SELL"
        confidence = "Moderate"
        buy_low = None
        buy_high = None
    else:
        action = "HOLD"
        confidence = "Moderate"
        buy_low = max(support, current_price - 1.2 * atr)
        buy_high = current_price * 0.99

    target_1 = max(current_price + 1.5 * atr, resistance * 0.98)
    target_2 = max(current_price + 3.0 * atr, resistance * 1.05)
    stop_loss = min(current_price - 1.8 * atr, support * 0.98)

    recommendation = {
        "action": action,
        "confidence": confidence,
        "entry_buy_range": (
            None if buy_low is None else [round(buy_low, 2), round(max(buy_low, buy_high), 2)]
        ),
        "hold_target_3_6m": [round(target_1, 2), round(target_2, 2)],
        "sell_targets_if_holding": {
            "take_profit_1": round(target_1, 2),
            "take_profit_2": round(target_2, 2),
            "stop_loss": round(stop_loss, 2),
        },
        "method_note": "Rule-based model using fundamentals + trend/momentum indicators.",
    }

    scoring = {
        "fundamental_score": fundamental_score,
        "technical_score": technical_score,
        "combined_weighted_score": round(combined, 2),
    }
    return recommendation, scoring


def create_chart(df: pd.DataFrame, symbol: str) -> str:
    import matplotlib.pyplot as plt

    out_dir = Path("charts")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{symbol.replace('.', '_')}_analysis.png"

    recent = df.tail(220).copy()
    fig, axes = plt.subplots(2, 1, figsize=(12, 8), sharex=True, gridspec_kw={"height_ratios": [3, 1]})
    ax_price, ax_rsi = axes

    ax_price.plot(recent.index, recent["Close"], label="Close", linewidth=1.4)
    ax_price.plot(recent.index, recent["SMA20"], label="SMA20", linewidth=1.0)
    ax_price.plot(recent.index, recent["SMA50"], label="SMA50", linewidth=1.0)
    ax_price.plot(recent.index, recent["SMA200"], label="SMA200", linewidth=1.0)
    ax_price.set_title(f"{symbol} Price + Moving Averages")
    ax_price.grid(alpha=0.25)
    ax_price.legend(loc="upper left")

    ax_rsi.plot(recent.index, recent["RSI14"], label="RSI14", color="tab:orange", linewidth=1.2)
    ax_rsi.axhline(70, color="red", linestyle="--", linewidth=0.8)
    ax_rsi.axhline(30, color="green", linestyle="--", linewidth=0.8)
    ax_rsi.set_ylim(0, 100)
    ax_rsi.grid(alpha=0.25)
    ax_rsi.legend(loc="upper left")

    plt.tight_layout()
    fig.savefig(out_path, dpi=140)
    plt.close(fig)
    return str(out_path.resolve())


def calculate_historical_movements(df: pd.DataFrame) -> dict[str, Any]:
    close = df["Close"].dropna()
    if close.empty:
        return {}

    latest = safe_float(close.iloc[-1])
    movements: dict[str, Any] = {
        "returns": {},
        "latest_date": close.index[-1].strftime("%Y-%m-%d"),
    }
    windows = {
        "1w": 5,
        "1m": 21,
        "3m": 63,
        "6m": 126,
        "1y": 252,
    }
    for label, days in windows.items():
        if len(close) > days and latest is not None:
            base = safe_float(close.iloc[-days - 1])
            movements["returns"][label] = None if not base else round((latest / base) - 1, 4)
        else:
            movements["returns"][label] = None

    daily_returns = close.pct_change().dropna()
    if not daily_returns.empty:
        best_idx = daily_returns.idxmax()
        worst_idx = daily_returns.idxmin()
        running_high = close.cummax()
        drawdowns = (close / running_high) - 1
        movements.update(
            {
                "annualized_volatility": round(float(daily_returns.std() * math.sqrt(252)), 4),
                "max_drawdown": round(float(drawdowns.min()), 4),
                "best_day": {
                    "date": best_idx.strftime("%Y-%m-%d"),
                    "return": round(float(daily_returns.loc[best_idx]), 4),
                },
                "worst_day": {
                    "date": worst_idx.strftime("%Y-%m-%d"),
                    "return": round(float(daily_returns.loc[worst_idx]), 4),
                },
            }
        )

    lookback_52w = close.tail(min(252, len(close)))
    high_52w = safe_float(lookback_52w.max())
    low_52w = safe_float(lookback_52w.min())
    if latest is not None:
        movements["week_52"] = {
            "high": high_52w,
            "low": low_52w,
            "distance_from_high": None if not high_52w else round((latest / high_52w) - 1, 4),
            "distance_from_low": None if not low_52w else round((latest / low_52w) - 1, 4),
        }
    return movements


def build_chart_data(df: pd.DataFrame, limit: int = 260) -> list[dict[str, Any]]:
    cols = [
        "Open",
        "High",
        "Low",
        "Close",
        "SMA20",
        "SMA50",
        "SMA200",
        "RSI14",
        "Volume",
    ]
    available = [col for col in cols if col in df.columns]
    recent = df.tail(limit)
    rows: list[dict[str, Any]] = []
    for idx, row in recent.iterrows():
        item = {"date": idx.strftime("%Y-%m-%d")}
        for col in available:
            key = col.lower()
            item[key] = safe_float(row.get(col))
        rows.append(item)
    return rows


def resample_ohlcv(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    resampled = df.resample(rule).agg(
        {
            "Open": "first",
            "High": "max",
            "Low": "min",
            "Close": "last",
            "Volume": "sum",
        }
    )
    return resampled.dropna(subset=["Open", "High", "Low", "Close"]).copy()


def build_timeframe_charts(df: pd.DataFrame) -> dict[str, Any]:
    frames = {
        "daily": {"label": "Daily", "df": df.copy(), "limit": 180},
        "weekly": {"label": "Weekly", "df": resample_ohlcv(df, "W-FRI"), "limit": 140},
        "monthly": {"label": "Monthly", "df": resample_ohlcv(df, "ME"), "limit": 96},
    }
    output: dict[str, Any] = {}

    for key, config in frames.items():
        frame_df = config["df"]
        if frame_df.empty:
            output[key] = {
                "label": config["label"],
                "candles": [],
                "demand_zones": [],
                "supply_zones": [],
                "nearest_demand_zone": None,
                "nearest_supply_zone": None,
            }
            continue

        technical = calculate_technicals(frame_df)
        indicator_df = technical.pop("hist_with_indicators")
        output[key] = {
            "label": config["label"],
            "candles": build_chart_data(indicator_df, int(config["limit"])),
            "demand_zones": technical["demand_zones"],
            "supply_zones": technical["supply_zones"],
            "nearest_demand_zone": technical["nearest_demand_zone"],
            "nearest_supply_zone": technical["nearest_supply_zone"],
            "trend": {
                "sma20": technical["sma20"],
                "sma50": technical["sma50"],
                "sma200": technical["sma200"],
                "rsi14": technical["rsi14"],
            },
        }

    return output


def fetch_news(
    symbol: str,
    company_name: str,
    ssl_verify: str,
    warnings: list[str],
    limit: int = 8,
    use_cache: bool = True,
) -> list[dict[str, Any]]:
    cache_key = f"{symbol.upper()}:{limit}"
    if use_cache:
        cached, _ = cache_get("news", cache_key)
        if isinstance(cached, list):
            return cached[:limit]

    news: list[dict[str, Any]] = []
    try:
        text = yahoo_get_text(
            "https://feeds.finance.yahoo.com/rss/2.0/headline",
            {"s": symbol, "region": "US", "lang": "en-US"},
            ssl_verify,
            warnings,
        )
        root = ET.fromstring(text)
        for item in root.findall(".//item"):
            published = item.findtext("pubDate")
            parsed = None
            if published:
                try:
                    parsed_tuple = email.utils.parsedate_tz(published)
                    if parsed_tuple:
                        parsed = time.strftime(
                            "%Y-%m-%d %H:%M",
                            time.localtime(email.utils.mktime_tz(parsed_tuple)),
                        )
                except Exception:
                    parsed = published
            news.append(
                {
                    "title": item.findtext("title"),
                    "publisher": "Yahoo Finance",
                    "link": item.findtext("link"),
                    "published": parsed,
                }
            )
    except Exception:
        pass

    if news:
        result_news = news[:limit]
        cache_set("news", cache_key, result_news)
        return result_news

    try:
        payload = yahoo_get_json(
            "https://query1.finance.yahoo.com/v1/finance/search",
            {"q": f'"{company_name}" India stock', "quotesCount": 0, "newsCount": limit},
            ssl_verify,
            warnings,
        )
        for item in payload.get("news", []) or []:
            published = item.get("providerPublishTime")
            news.append(
                {
                    "title": item.get("title"),
                    "publisher": item.get("publisher"),
                    "link": item.get("link"),
                    "published": (
                        time.strftime("%Y-%m-%d %H:%M", time.localtime(published))
                        if published
                        else None
                    ),
                }
            )
    except Exception as exc:
        warnings.append(f"News fetch failed. ({exc})")

    result_news = news[:limit]
    if result_news:
        cache_set("news", cache_key, result_news)
    return result_news


def _result_from_payload(payload: dict[str, Any], cache_meta: dict[str, Any]) -> AnalysisResult:
    return AnalysisResult(
        query=str(payload.get("query") or ""),
        symbol=str(payload.get("symbol") or ""),
        company_name=str(payload.get("company_name") or ""),
        currency=str(payload.get("currency") or "INR"),
        current_price=float(payload["current_price"]),
        fundamentals=payload.get("fundamentals") or {},
        technicals=payload.get("technicals") or {},
        scoring=payload.get("scoring") or {},
        recommendation=payload.get("recommendation") or {},
        news=payload.get("news") or [],
        historical_movements=payload.get("historical_movements") or {},
        chart_data=payload.get("chart_data") or [],
        timeframe_charts=payload.get("timeframe_charts") or {},
        data_warnings=payload.get("data_warnings") or [],
        chart_path=payload.get("chart_path"),
        cache=cache_meta,
    )


def analyze(
    stock_query: str,
    period: str,
    interval: str,
    with_chart: bool,
    ssl_verify: str = "auto",
    use_cache: bool = True,
) -> AnalysisResult:
    analysis_key = f"{stock_query.strip().upper()}:{period}:{interval}:{ssl_verify}"
    if use_cache and not with_chart:
        cached_payload, cache_meta = cache_get("analysis", analysis_key)
        if isinstance(cached_payload, dict) and cached_payload.get("symbol"):
            record_recent_search(cached_payload)
            return _result_from_payload(cached_payload, cache_meta)

    data_warnings: list[str] = []
    candidates = symbol_candidates(stock_query, ssl_verify, data_warnings, use_cache=use_cache)
    if not candidates:
        raise ValueError("Could not derive a valid symbol. Try e.g. RELIANCE, TCS.NS.")

    symbol, ticker, hist = fetch_best_ticker(
        candidates, period, interval, ssl_verify, data_warnings, use_cache=use_cache
    )
    technicals = calculate_technicals(hist)
    current_price = technicals["latest_close"]
    company_name, currency, fundamentals = extract_fundamentals(
        symbol, ticker, ssl_verify, data_warnings, use_cache=use_cache, price=current_price
    )
    if current_price is None:
        raise ValueError("Missing current price from historical dataset.")

    f_score, f_notes = score_fundamentals(fundamentals)
    t_score, t_notes = score_technicals(technicals)
    recommendation, scoring = build_recommendation(current_price, technicals, f_score, t_score)

    chart_path = None
    if with_chart:
        chart_path = create_chart(technicals["hist_with_indicators"], symbol)

    historical_movements = calculate_historical_movements(technicals["hist_with_indicators"])
    chart_data = build_chart_data(technicals["hist_with_indicators"])
    timeframe_charts = build_timeframe_charts(technicals["hist_with_indicators"])
    news = fetch_news(symbol, company_name, ssl_verify, data_warnings, use_cache=use_cache)

    technicals.pop("hist_with_indicators", None)
    scoring["fundamental_notes"] = f_notes
    scoring["technical_notes"] = t_notes

    result = AnalysisResult(
        query=stock_query,
        symbol=symbol,
        company_name=company_name,
        currency=currency,
        current_price=current_price,
        fundamentals=fundamentals,
        technicals=technicals,
        scoring=scoring,
        recommendation=recommendation,
        news=news,
        historical_movements=historical_movements,
        chart_data=chart_data,
        timeframe_charts=timeframe_charts,
        data_warnings=list(dict.fromkeys(data_warnings)),
        chart_path=chart_path,
    )
    payload = result_to_payload(result)
    cache_meta = cache_set("analysis", analysis_key, payload)
    result.cache = cache_meta
    record_recent_search(payload)
    chg_pct = None
    daily_candles = (timeframe_charts.get("daily") or {}).get("candles") or chart_data or []
    if len(daily_candles) >= 2 and daily_candles[-2].get("close"):
        prev_c = float(daily_candles[-2]["close"])
        if prev_c:
            chg_pct = round(((float(current_price) / prev_c) - 1.0) * 100.0, 2)
    price_rounded = round(float(current_price), 2)
    upsert_instrument(
        symbol,
        company_name,
        ref_price=price_rounded,
        ref_change_pct=chg_pct,
        source="analyzed",
    )
    cache_set(
        "quote",
        symbol.upper(),
        {"price": price_rounded, "change_pct": chg_pct, "source": "analysis"},
        ttl_seconds=120,
    )
    return result


def result_to_payload(result: AnalysisResult) -> dict[str, Any]:
    return {
        "query": result.query,
        "symbol": result.symbol,
        "company_name": result.company_name,
        "currency": result.currency,
        "current_price": result.current_price,
        "fundamentals": result.fundamentals,
        "technicals": result.technicals,
        "scoring": result.scoring,
        "recommendation": result.recommendation,
        "news": result.news,
        "historical_movements": result.historical_movements,
        "chart_data": result.chart_data,
        "timeframe_charts": result.timeframe_charts,
        "data_warnings": result.data_warnings,
        "chart_path": result.chart_path,
        "cache": result.cache,
    }


def zone_distance_score(zone: dict[str, Any] | None) -> float:
    if not zone:
        return 0.0
    distance = zone.get("distance_pct")
    if distance is None:
        return 0.0
    distance = abs(float(distance))
    if distance <= 0.025:
        return 1.2
    if distance <= 0.06:
        return 0.7
    return 0.0


def watchlist_notes(
    fundamentals: dict[str, Any],
    technicals: dict[str, Any],
    recommendation: dict[str, Any],
    horizon: str,
) -> list[str]:
    notes: list[str] = []
    if horizon == "short":
        if technicals.get("macd") is not None and technicals.get("macd_signal") is not None:
            if technicals["macd"] > technicals["macd_signal"]:
                notes.append("MACD is above signal line.")
        if technicals.get("nearest_demand_zone"):
            notes.append("Price is near/above a recent demand zone.")
        if technicals.get("rsi14") is not None and 40 <= technicals["rsi14"] <= 65:
            notes.append("RSI is in a tradable momentum range.")
        if recommendation.get("entry_buy_range"):
            notes.append("Has a defined entry range and stop level.")
    else:
        if fundamentals.get("return_on_equity") is not None and fundamentals["return_on_equity"] >= 0.15:
            notes.append("ROE is strong.")
        if fundamentals.get("profit_margin") is not None and fundamentals["profit_margin"] >= 0.10:
            notes.append("Profit margin is healthy.")
        if fundamentals.get("trailing_pe") is not None and 0 < fundamentals["trailing_pe"] <= 35:
            notes.append("Valuation is within the model's acceptable range.")
        if technicals.get("sma50") is not None and technicals.get("sma200") is not None:
            if technicals["sma50"] > technicals["sma200"]:
                notes.append("Medium-term trend is above long-term trend.")
    return notes[:4] or ["Ranks well on the combined model score."]


def evaluate_watchlist_symbol(
    symbol: str,
    ssl_verify: str = "auto",
    use_cache: bool = True,
) -> dict[str, Any]:
    warnings: list[str] = []
    hist = fetch_yahoo_history(symbol, "2y", "1d", ssl_verify, warnings, use_cache=use_cache)
    technicals = calculate_technicals(hist)
    current_price = technicals["latest_close"]
    company_name, currency, fundamentals = extract_fundamentals(
        symbol, None, ssl_verify, warnings, use_cache=use_cache, price=current_price
    )
    if current_price is None:
        raise ValueError(f"Missing current price for {symbol}")

    fundamental_score, _ = score_fundamentals(fundamentals)
    technical_score, _ = score_technicals(technicals)
    recommendation, scoring = build_recommendation(
        current_price,
        technicals,
        fundamental_score,
        technical_score,
    )
    movements = calculate_historical_movements(technicals["hist_with_indicators"])

    rsi = technicals.get("rsi14")
    macd_bonus = (
        0.8
        if technicals.get("macd") is not None
        and technicals.get("macd_signal") is not None
        and technicals["macd"] > technicals["macd_signal"]
        else -0.3
    )
    rsi_bonus = 0.7 if rsi is not None and 40 <= rsi <= 65 else (-0.7 if rsi is not None and rsi > 72 else 0)
    demand_bonus = zone_distance_score(technicals.get("nearest_demand_zone"))
    supply_penalty = zone_distance_score(technicals.get("nearest_supply_zone")) * 0.8
    volume_bonus = (
        0.5
        if technicals.get("volume")
        and technicals.get("volume_20_avg")
        and technicals["volume"] > 1.15 * technicals["volume_20_avg"]
        else 0
    )
    returns = movements.get("returns", {})
    one_month = returns.get("1m") or 0
    short_momentum = max(-1.0, min(1.0, one_month * 5))
    short_score = (
        technical_score * 1.35
        + macd_bonus
        + rsi_bonus
        + demand_bonus
        + volume_bonus
        + short_momentum
        - supply_penalty
    )

    valuation_bonus = 0.0
    pe = fundamentals.get("trailing_pe")
    if pe is not None:
        if 0 < pe <= 25:
            valuation_bonus += 1.0
        elif pe > 50:
            valuation_bonus -= 1.0
    roe_bonus = 1.0 if fundamentals.get("return_on_equity") is not None and fundamentals["return_on_equity"] >= 0.15 else 0.0
    margin_bonus = 0.7 if fundamentals.get("profit_margin") is not None and fundamentals["profit_margin"] >= 0.10 else 0.0
    debt_penalty = -0.7 if fundamentals.get("debt_to_equity") is not None and fundamentals["debt_to_equity"] > 200 else 0.0
    trend_bonus = (
        0.8
        if technicals.get("sma50") is not None
        and technicals.get("sma200") is not None
        and technicals["sma50"] > technicals["sma200"]
        else -0.3
    )
    long_score = (
        fundamental_score * 1.25
        + technical_score * 0.45
        + valuation_bonus
        + roe_bonus
        + margin_bonus
        + debt_penalty
        + trend_bonus
    )

    technicals.pop("hist_with_indicators", None)
    entry = recommendation.get("entry_buy_range")
    targets = recommendation.get("hold_target_3_6m") or []
    sell_targets = recommendation.get("sell_targets_if_holding") or {}

    return {
        "symbol": symbol,
        "company_name": company_name,
        "currency": currency,
        "current_price": current_price,
        "action": recommendation["action"],
        "entry_buy_range": entry,
        "target": targets[-1] if targets else None,
        "stop_loss": sell_targets.get("stop_loss"),
        "short_score": round(short_score, 2),
        "long_score": round(long_score, 2),
        "combined_score": round((short_score * 0.45) + (long_score * 0.55), 2),
        "fundamental_score": scoring["fundamental_score"],
        "technical_score": scoring["technical_score"],
        "rsi14": technicals.get("rsi14"),
        "sma50": technicals.get("sma50"),
        "sma200": technicals.get("sma200"),
        "nearest_demand_zone": technicals.get("nearest_demand_zone"),
        "nearest_supply_zone": technicals.get("nearest_supply_zone"),
        "returns": returns,
        "short_notes": watchlist_notes(fundamentals, technicals, recommendation, "short"),
        "long_notes": watchlist_notes(fundamentals, technicals, recommendation, "long"),
    }


def build_watchlist(
    ssl_verify: str = "auto",
    universe: list[str] | None = None,
    limit: int = 8,
    use_cache: bool = True,
) -> dict[str, Any]:
    cache_key = f"{ssl_verify}:{limit}"
    if use_cache and universe is None:
        cached_payload, cache_meta = cache_get("watchlist", cache_key)
        if isinstance(cached_payload, dict) and "short_term" in cached_payload:
            payload = dict(cached_payload)
            payload["cached"] = True
            payload["cache"] = cache_meta
            return payload

    symbols = universe or DEFAULT_WATCHLIST_UNIVERSE
    # One scanner request for the whole desk, so the per-symbol fundamentals calls do not
    # each ask TradingView separately. A refused scanner just leaves the per-symbol path
    # to fall back as it did before.
    try:
        tradingview_prefetch(symbols, ssl_verify)
    except Exception:
        pass
    candidates: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            executor.submit(evaluate_watchlist_symbol, symbol, ssl_verify, use_cache): symbol
            for symbol in symbols
        }
        for future in as_completed(futures):
            symbol = futures[future]
            try:
                candidates.append(future.result())
            except Exception as exc:
                failures.append({"symbol": symbol, "error": str(exc)})

    short_term = sorted(candidates, key=lambda item: item["short_score"], reverse=True)[:limit]
    long_term = sorted(candidates, key=lambda item: item["long_score"], reverse=True)[:limit]
    balanced = sorted(candidates, key=lambda item: item["combined_score"], reverse=True)[:limit]

    payload = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "universe_count": len(symbols),
        "analyzed_count": len(candidates),
        "failed_count": len(failures),
        "short_term": short_term,
        "long_term": long_term,
        "balanced": balanced,
        "failures": failures[:8],
        "method_note": (
            "Short-term ranks technical momentum, demand-zone proximity, RSI, MACD, "
            "volume and risk levels. Long-term ranks fundamentals, valuation, ROE, "
            "margins and trend quality."
        ),
    }
    if universe is None:
        cache_meta = cache_set("watchlist", cache_key, payload)
        payload["cached"] = False
        payload["cache"] = cache_meta
    return payload


def print_report(result: AnalysisResult) -> None:
    rec = result.recommendation
    tech = result.technicals
    fund = result.fundamentals
    score = result.scoring

    print("=" * 72)
    print(f"Stock Analyzer Report: {result.company_name} ({result.symbol})")
    print(f"Query: {result.query}")
    print(f"Current Price: {fmt_num(result.current_price)} {result.currency}")
    print("=" * 72)

    print("\nRecommendation")
    print(f"- Action: {rec['action']} ({rec['confidence']})")
    if rec["entry_buy_range"] is not None:
        lo, hi = rec["entry_buy_range"]
        print(f"- Buy Range: {fmt_num(lo)} - {fmt_num(hi)} {result.currency}")
    else:
        print("- Buy Range: N/A (model prefers exit/avoid at current setup)")
    print(
        "- Hold Target (3-6 months): "
        f"{fmt_num(rec['hold_target_3_6m'][0])} - {fmt_num(rec['hold_target_3_6m'][1])} {result.currency}"
    )
    print(
        "- Seller Targets: "
        f"TP1 {fmt_num(rec['sell_targets_if_holding']['take_profit_1'])}, "
        f"TP2 {fmt_num(rec['sell_targets_if_holding']['take_profit_2'])}, "
        f"SL {fmt_num(rec['sell_targets_if_holding']['stop_loss'])} {result.currency}"
    )

    print("\nTechnical Snapshot")
    print(
        f"- SMA20/SMA50/SMA200: {fmt_num(tech['sma20'])} / {fmt_num(tech['sma50'])} / {fmt_num(tech['sma200'])}"
    )
    print(f"- RSI(14): {fmt_num(tech['rsi14'])}")
    print(f"- MACD vs Signal: {fmt_num(tech['macd'])} vs {fmt_num(tech['macd_signal'])}")
    print(f"- Support/Resistance (60d): {fmt_num(tech['support_60d'])} / {fmt_num(tech['resistance_60d'])}")
    demand = tech.get("nearest_demand_zone") or {}
    supply = tech.get("nearest_supply_zone") or {}
    print(
        f"- Nearest Demand Zone: {fmt_num(demand.get('low'))} - {fmt_num(demand.get('high'))} "
        f"(strength {fmt_num(demand.get('strength'))})"
    )
    print(
        f"- Nearest Supply Zone: {fmt_num(supply.get('low'))} - {fmt_num(supply.get('high'))} "
        f"(strength {fmt_num(supply.get('strength'))})"
    )
    print(f"- ATR(14): {fmt_num(tech['atr14'])}")

    print("\nFundamental Snapshot")
    print(f"- Market Cap: {fmt_num(fund['market_cap'], 0)}")
    print(f"- Trailing PE / Forward PE: {fmt_num(fund['trailing_pe'])} / {fmt_num(fund['forward_pe'])}")
    print(f"- Price to Book: {fmt_num(fund['price_to_book'])}")
    print(f"- Debt to Equity: {fmt_num(fund['debt_to_equity'])}")
    print(f"- ROE / ROA: {fmt_pct(fund['return_on_equity'])} / {fmt_pct(fund['return_on_assets'])}")
    print(f"- Profit Margin: {fmt_pct(fund['profit_margin'])}")
    print(f"- Revenue Growth / Earnings Growth: {fmt_pct(fund['revenue_growth'])} / {fmt_pct(fund['earnings_growth'])}")

    hist = result.historical_movements
    returns = hist.get("returns", {})
    print("\nPast Movement")
    print(
        f"- Returns 1W/1M/3M/6M/1Y: "
        f"{fmt_pct(returns.get('1w'))} / {fmt_pct(returns.get('1m'))} / "
        f"{fmt_pct(returns.get('3m'))} / {fmt_pct(returns.get('6m'))} / "
        f"{fmt_pct(returns.get('1y'))}"
    )
    week_52 = hist.get("week_52", {})
    print(f"- 52W High/Low: {fmt_num(week_52.get('high'))} / {fmt_num(week_52.get('low'))}")
    print(
        f"- Volatility / Max Drawdown: "
        f"{fmt_pct(hist.get('annualized_volatility'))} / {fmt_pct(hist.get('max_drawdown'))}"
    )

    if result.news:
        print("\nLatest News")
        for item in result.news[:5]:
            published = item.get("published") or "N/A"
            print(f"- {published} | {item.get('title')}")

    print("\nScoring")
    print(
        f"- Fundamental Score: {score['fundamental_score']} | "
        f"Technical Score: {score['technical_score']} | "
        f"Combined: {score['combined_weighted_score']}"
    )
    print("- Fundamental Notes:")
    for item in score["fundamental_notes"]:
        print(f"  - {item}")
    print("- Technical Notes:")
    for item in score["technical_notes"]:
        print(f"  - {item}")

    if result.chart_path:
        print(f"\nChart saved: {result.chart_path}")

    if result.data_warnings:
        print("\nData Warnings")
        for warning in result.data_warnings:
            print(f"- {warning}")

    print(
        "\nDisclaimer: This is a rule-based informational model, not personal financial advice. "
        "Please validate with your own research/risk limits."
    )


def main() -> None:
    args = parse_args()
    result = analyze(
        args.stock,
        args.period,
        args.interval,
        args.chart,
        args.ssl_verify,
        use_cache=not args.no_cache,
    )
    payload = result_to_payload(result)

    if args.output:
        output_path = Path(args.output).expanduser().resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(payload, indent=2))

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print_report(result)


if __name__ == "__main__":
    main()
