"""SQLite-backed multi-asset Indian market catalog and fuzzy/brand search engine."""

from __future__ import annotations

import csv
import datetime as dt
import difflib
import functools
import io
import json
import re
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import requests

from cache_db import _connect, cache_get, cache_set
from dhan_client import DHAN_SCRIP_MASTER_URL, fetch_dhan_ohlc_batch


# Curated NSE/BSE multi-asset catalog:
# (symbol, company_name, exchange, category, sector, brands_or_aliases, ref_price, ref_change_pct)
# Note: ref_price/ref_change_pct are intentionally None for seeds so search always enriches live quotes.
SEED_INSTRUMENTS: list[tuple[str, str, str, str, str, str, float | None, float | None]] = [
    # Stocks
    ("RELIANCE.NS", "Reliance Industries Limited", "NSE", "Stocks", "Energy", "ril,jio,jiomart,trends,hamleys,mukesh ambani", None, None),
    ("TCS.NS", "Tata Consultancy Services Limited", "NSE", "Stocks", "IT", "tata consultancy,software,tcs ion", None, None),
    ("HDFCBANK.NS", "HDFC Bank Limited", "NSE", "Stocks", "Banking", "hdfc bank,payzapp,millennia", None, None),
    ("ICICIBANK.NS", "ICICI Bank Limited", "NSE", "Stocks", "Banking", "icici bank,imobile", None, None),
    ("BHARTIARTL.NS", "Bharti Airtel Limited", "NSE", "Stocks", "Telecom", "airtel,wynk,xstream,bharti telecom", None, None),
    ("INFY.NS", "Infosys Limited", "NSE", "Stocks", "IT", "infosys,infy,finacle,edgeverve", None, None),
    ("SBIN.NS", "State Bank of India", "NSE", "Stocks", "Banking", "sbi,yono,state bank india", None, None),
    ("ITC.NS", "ITC Limited", "NSE", "Stocks", "FMCG", "aashirvaad,sunfeast,yippee,classmate,fiama,vivel,bingo,savlon,gold flake", None, None),
    ("NESTLEIND.NS", "Nestle India Limited", "NSE", "Stocks", "FMCG", "maggi,nescafe,kitkat,munch,milkybar,cerelac,lactogen,everyday", None, None),
    ("HINDUNILVR.NS", "Hindustan Unilever Limited", "NSE", "Stocks", "FMCG", "hul,dove,surf excel,lifebuoy,lux,lakme,kissan,knorr,brook bond,taj mahal,rin,vim", None, None),
    ("TITAN.NS", "Titan Company Limited", "NSE", "Stocks", "Consumer", "tanishq,fastrack,sonata,caratlane,mia,eyecare,skinn", None, None),
    ("TMPV.NS", "Tata Motors Passenger Vehicles Limited", "NSE", "Stocks", "Automobile", "tata motors,nexon,harrier,safari,punch,tiago,jaguar,land rover,jlr", None, None),
    ("TMCV.NS", "Tata Motors Commercial Vehicles Limited", "NSE", "Stocks", "Automobile", "tata motors,tata cv,ace,prima", None, None),
    ("EICHERMOT.NS", "Eicher Motors Limited", "NSE", "Stocks", "Automobile", "royal enfield,bullet,classic 350,himalayan,hunter", None, None),
    ("BAJAJ-AUTO.NS", "Bajaj Auto Limited", "NSE", "Stocks", "Automobile", "pulsar,chetak,dominar,ktm,triumph", None, None),
    ("TRENT.NS", "Trent Limited", "NSE", "Stocks", "Retail", "zudio,westside,star bazaar,zara india", None, None),
    ("ETERNAL.NS", "Eternal Limited (Zomato)", "NSE", "Stocks", "Consumer Tech", "eternal,zomato,blinkit,hyperpure,district", None, None),
    ("PIDILITIND.NS", "Pidilite Industries Limited", "NSE", "Stocks", "Chemicals", "fevicol,fevikwik,dr fixit,m-seal,fevicryl", None, None),
    ("ASIANPAINT.NS", "Asian Paints Limited", "NSE", "Stocks", "Paints", "asian paints,royale,apex,tractor emulsion", None, None),
    ("BRITANNIA.NS", "Britannia Industries Limited", "NSE", "Stocks", "FMCG", "good day,marie gold,bourbon,little hearts,jim jam,milk bikis", None, None),
    ("MARICO.NS", "Marico Limited", "NSE", "Stocks", "FMCG", "parachute,saffola,livon,set wet,beardo", None, None),
    ("COLPAL.NS", "Colgate-Palmolive (India) Limited", "NSE", "Stocks", "FMCG", "colgate,palmolive,maxfresh", None, None),
    ("DABUR.NS", "Dabur India Limited", "NSE", "Stocks", "FMCG", "chyawanprash,real juice,vatika,hajmola,odonil,red paste", None, None),
    ("VBL.NS", "Varun Beverages Limited", "NSE", "Stocks", "Beverages", "pepsi,mountain dew,sting,tropicana,mirinda,aquafina,7up", None, None),
    ("TATACONSUM.NS", "Tata Consumer Products Limited", "NSE", "Stocks", "FMCG", "tata tea,tata salt,tetley,starbucks india,himalayan water,sampann", None, None),
    ("JUBLFOOD.NS", "Jubilant FoodWorks Limited", "NSE", "Stocks", "Consumer", "dominos,dunkin,popeyes", None, None),
    ("PAGEIND.NS", "Page Industries Limited", "NSE", "Stocks", "Apparel", "jockey,speedo", None, None),
    ("DMART.NS", "Avenue Supermarts Limited", "NSE", "Stocks", "Retail", "dmart,d-mart,avenue supermarts", None, None),
    ("NYKAA.NS", "FSN E-Commerce Ventures Limited", "NSE", "Stocks", "Retail", "nykaa,nykaa fashion,dot & key", None, None),
    ("PAYTM.NS", "One 97 Communications Limited", "NSE", "Stocks", "Fintech", "paytm,one97", None, None),
    ("POLICYBZR.NS", "PB Fintech Limited", "NSE", "Stocks", "Fintech", "policybazaar,paisabazaar", None, None),
    ("NAUKRI.NS", "Info Edge (India) Limited", "NSE", "Stocks", "Consumer Tech", "naukri,99acres,jeevansathi,shiksha", None, None),
    ("LT.NS", "Larsen & Toubro Limited", "NSE", "Stocks", "Infrastructure", "l&t,larsen toubro", None, None),
    ("BAJFINANCE.NS", "Bajaj Finance Limited", "NSE", "Stocks", "Finance", "bajaj finance,bajaj emi", None, None),
    ("BAJAJFINSV.NS", "Bajaj Finserv Limited", "NSE", "Stocks", "Finance", "bajaj finserv,allianz", None, None),
    ("HCLTECH.NS", "HCL Technologies Limited", "NSE", "Stocks", "IT", "hcl tech", None, None),
    ("MARUTI.NS", "Maruti Suzuki India Limited", "NSE", "Stocks", "Automobile", "maruti,suzuki,swift,baleno,brezza,grand vitara,nexa,arena", None, None),
    ("M&M.NS", "Mahindra & Mahindra Limited", "NSE", "Stocks", "Automobile", "mahindra,scorpio,thar,xuv700,bolero", None, None),
    ("SUNPHARMA.NS", "Sun Pharmaceutical Industries Limited", "NSE", "Stocks", "Pharma", "sun pharma,revital,volini", None, None),
    ("CIPLA.NS", "Cipla Limited", "NSE", "Stocks", "Pharma", "cipla,nicotex,asthalin", None, None),
    ("DRREDDY.NS", "Dr. Reddy's Laboratories Limited", "NSE", "Stocks", "Pharma", "dr reddy,nise,omez", None, None),
    ("ADANIENT.NS", "Adani Enterprises Limited", "NSE", "Stocks", "Conglomerate", "adani enterprises", None, None),
    ("ADANIPORTS.NS", "Adani Ports and SEZ Limited", "NSE", "Stocks", "Logistics", "adani ports,mundra", None, None),
    ("KOTAKBANK.NS", "Kotak Mahindra Bank Limited", "NSE", "Stocks", "Banking", "kotak,811,kotak mahindra", None, None),
    ("AXISBANK.NS", "Axis Bank Limited", "NSE", "Stocks", "Banking", "axis bank,freecharge", None, None),
    ("INDIGO.NS", "InterGlobe Aviation Limited", "NSE", "Stocks", "Aviation", "indigo,6e,interglobe", None, None),
    ("HAL.NS", "Hindustan Aeronautics Limited", "NSE", "Stocks", "Defence", "hal,tejas,prachand", None, None),
    ("BEL.NS", "Bharat Electronics Limited", "NSE", "Stocks", "Defence", "bel,bharat electronics", None, None),
    ("NTPC.NS", "NTPC Limited", "NSE", "Stocks", "Power", "ntpc", None, None),
    ("POWERGRID.NS", "Power Grid Corporation of India", "NSE", "Stocks", "Power", "powergrid,power grid", None, None),
    ("COALINDIA.NS", "Coal India Limited", "NSE", "Stocks", "Mining", "coal india", None, None),
    ("TATASTEEL.NS", "Tata Steel Limited", "NSE", "Stocks", "Metals", "tata steel,tiscon", None, None),
    ("JSWSTEEL.NS", "JSW Steel Limited", "NSE", "Stocks", "Metals", "jsw steel", None, None),
    ("WIPRO.NS", "Wipro Limited", "NSE", "Stocks", "IT", "wipro,santoor", None, None),
    ("JIOFIN.NS", "Jio Financial Services Limited", "NSE", "Stocks", "Finance", "jio financial,jfs,blackrock jio", None, None),
    ("TATAPOWER.NS", "Tata Power Company Limited", "NSE", "Stocks", "Power", "tata power,ez charge", None, None),
    ("TATAELXSI.NS", "Tata Elxsi Limited", "NSE", "Stocks", "IT", "tata elxsi", None, None),
    ("TATACHEM.NS", "Tata Chemicals Limited", "NSE", "Stocks", "Chemicals", "tata chemicals,tata salt", None, None),
    ("TATACOMM.NS", "Tata Communications Limited", "NSE", "Stocks", "Telecom", "tata communications,vsnl", None, None),
    ("TATAINVEST.NS", "Tata Investment Corporation Limited", "NSE", "Stocks", "Finance", "tata investment", None, None),
    ("TATATECH.NS", "Tata Technologies Limited", "NSE", "Stocks", "IT", "tata technologies,tata tech", None, None),
    ("INDHOTEL.NS", "The Indian Hotels Company Limited", "NSE", "Stocks", "Hospitality", "taj hotels,ginger hotels,vivanta,tata hotels", None, None),
    ("IRCTC.NS", "Indian Railway Catering & Tourism Corp", "NSE", "Stocks", "Travel", "irctc,rail neer", None, None),
    ("RVNL.NS", "Rail Vikas Nigam Limited", "NSE", "Stocks", "Infrastructure", "rvnl", None, None),
    ("SUZLON.NS", "Suzlon Energy Limited", "NSE", "Stocks", "Renewables", "suzlon,wind", None, None),
    ("DLF.NS", "DLF Limited", "NSE", "Stocks", "Real Estate", "dlf,cyberhub", None, None),
    ("HAVELLS.NS", "Havells India Limited", "NSE", "Stocks", "Consumer Durables", "havells,lloyd,crabtree", None, None),
    ("VOLTAS.NS", "Voltas Limited", "NSE", "Stocks", "Consumer Durables", "voltas,beko,ac", None, None),
    ("DIXON.NS", "Dixon Technologies (India) Limited", "NSE", "Stocks", "Electronics", "dixon", None, None),
    ("TCS.BO", "Tata Consultancy Services Limited (BSE)", "BSE", "Stocks", "IT", "tata consultancy,bse", None, None),
    ("RELIANCE.BO", "Reliance Industries Limited (BSE)", "BSE", "Stocks", "Energy", "ril,jio,bse", None, None),

    # Indices
    ("^NSEI", "NIFTY 50 Index", "NSE", "Indices", "Benchmark", "nifty,nifty 50,nse index", None, None),
    ("^BSESN", "BSE SENSEX Index", "BSE", "Indices", "Benchmark", "sensex,bse 30,bse index", None, None),
    ("^NSEBANK", "NIFTY Bank Index", "NSE", "Indices", "Banking Index", "banknifty,nifty bank", None, None),
    ("^CNXIT", "NIFTY IT Index", "NSE", "Indices", "IT Index", "nifty it,cnxit", None, None),
    ("^CNXMIDCAP", "NIFTY Midcap 100 Index", "NSE", "Indices", "Midcap Index", "nifty midcap,midcap 100", None, None),
    ("^INDIAVIX", "India VIX Volatility Index", "NSE", "Indices", "Volatility", "vix,india vix,volatility", None, None),

    # ETFs
    ("NIFTYBEES.NS", "Nippon India ETF Nifty 50 BeES", "NSE", "ETFs", "Index ETF", "niftybees,nifty etf,nippon nifty", None, None),
    ("BANKBEES.NS", "Nippon India ETF Bank BeES", "NSE", "ETFs", "Banking ETF", "bankbees,banknifty etf", None, None),
    ("GOLDBEES.NS", "Nippon India ETF Gold BeES", "NSE", "ETFs", "Commodity ETF", "goldbees,gold etf,sovereign gold", None, None),
    ("SILVERBEES.NS", "Nippon India Silver ETF", "NSE", "ETFs", "Commodity ETF", "silverbees,silver etf", None, None),
    ("JUNIORBEES.NS", "Nippon India ETF Nifty Next 50 Junior BeES", "NSE", "ETFs", "Index ETF", "juniorbees,nifty next 50 etf", None, None),
    ("ITBEES.NS", "Nippon India ETF Nifty IT", "NSE", "ETFs", "Sector ETF", "itbees,it etf", None, None),
    ("LIQUIDBEES.NS", "Nippon India ETF Liquid BeES", "NSE", "ETFs", "Liquid ETF", "liquidbees,cash etf,margin pledge", None, None),
    ("CPSEETF.NS", "CPSE Exchange Traded Fund", "NSE", "ETFs", "PSU ETF", "cpse etf,psu etf", None, None),

    # F&O
    ("NIFTY-FUT.NFO", "NIFTY 50 Current Month Futures", "NSE", "F&O", "Index Futures", "nifty fut,nifty futures,fno", None, None),
    ("BANKNIFTY-FUT.NFO", "BANKNIFTY Current Month Futures", "NSE", "F&O", "Index Futures", "banknifty fut,bank nifty futures,fno", None, None),
    ("NIFTY-24200CE.NFO", "NIFTY 24200 Call Option (Weekly)", "NSE", "F&O", "Index Options", "nifty ce,24200 call,nifty option", None, None),
    ("BANKNIFTY-52000PE.NFO", "BANKNIFTY 52000 Put Option (Weekly)", "NSE", "F&O", "Index Options", "banknifty pe,52000 put,banknifty option", None, None),
    ("RELIANCE-FUT.NFO", "Reliance Industries Stock Futures", "NSE", "F&O", "Stock Futures", "reliance fut,ril futures,jio fno", None, None),
    ("TCS-FUT.NFO", "TCS Current Month Stock Futures", "NSE", "F&O", "Stock Futures", "tcs fut,tcs futures", None, None),
    ("HDFCBANK-FUT.NFO", "HDFC Bank Stock Futures", "NSE", "F&O", "Stock Futures", "hdfcbank fut,hdfc futures", None, None),

    # Mutual Funds
    ("PPFAS-FLEXI.MF", "Parag Parikh Flexi Cap Fund Direct Growth", "NSE", "Mutual Funds", "Flexi Cap", "parag parikh,ppfas,flexi cap", None, None),
    ("HDFC-MIDCAP.MF", "HDFC Mid-Cap Opportunities Fund Direct Growth", "NSE", "Mutual Funds", "Mid Cap", "hdfc midcap,mid cap opportunities", None, None),
    ("SBI-SMALLCAP.MF", "SBI Small Cap Fund Direct Growth", "NSE", "Mutual Funds", "Small Cap", "sbi small cap,sbi mf", None, None),
    ("NIPPON-SMALL.MF", "Nippon India Small Cap Fund Direct Growth", "NSE", "Mutual Funds", "Small Cap", "nippon small cap,nippon mf", None, None),
    ("QUANT-SMALL.MF", "Quant Small Cap Fund Direct Growth", "NSE", "Mutual Funds", "Small Cap", "quant small cap,quant mf", None, None),
    ("UTI-NIFTY50.MF", "UTI Nifty 50 Index Fund Direct Growth", "NSE", "Mutual Funds", "Index Fund", "uti nifty,nifty index fund", None, None),
    ("MIRAE-LARGECAP.MF", "Mirae Asset Large Cap Fund Direct Growth", "NSE", "Mutual Funds", "Large Cap", "mirae asset,large cap mf", None, None),
]

CATEGORIES = ("All", "Stocks", "F&O", "ETFs", "Mutual Funds", "Indices")

_INSTRUMENT_LOCK = threading.Lock()
_SEEDED_PATHS: set[str] = set()
_CATALOG_SYNCED_PATHS: set[str] = set()

# Typing in the search box fires a request per keystroke, so the catalog is kept
# parsed and normalised in memory instead of being rebuilt from SQLite (and every
# cached analysis payload) on each one. Short TTL keeps cached prices fresh.
_CATALOG_CACHE_TTL = 20.0
_CATALOG_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_CATALOG_CACHE_LOCK = threading.Lock()
_SYNC_LOCK = threading.Lock()
_SYNC_IN_PROGRESS = False


def invalidate_catalog_cache(db_path: Path | None = None) -> None:
    """Drop the in-memory search catalog after the instruments table changes."""
    with _CATALOG_CACHE_LOCK:
        if db_path is None:
            _CATALOG_CACHE.clear()
        else:
            _CATALOG_CACHE.pop(str(db_path), None)


def _prepare_instrument(inst: dict[str, Any]) -> dict[str, Any]:
    """Precompute the lowercased/normalised fields the scorer reads for every row."""
    ticker_raw = str(inst.get("ticker") or "").lower()
    name_raw = str(inst.get("name") or "").lower()
    aliases_csv = str(inst.get("aliases") or "").lower()
    aliases_space = aliases_csv.replace(",", " ")
    inst["_ticker_raw"] = ticker_raw
    inst["_ticker_norm"] = _normalize(ticker_raw)
    inst["_symbol_norm"] = _normalize(str(inst.get("symbol") or ""))
    inst["_name_raw"] = name_raw
    inst["_name_norm"] = _normalize(name_raw)
    inst["_aliases_space"] = aliases_space
    inst["_aliases_norm"] = _normalize(aliases_space)
    inst["_alias_pairs"] = tuple(
        (alias, _normalize(alias))
        for alias in (part.strip() for part in aliases_csv.split(","))
        if alias
    )
    inst["_words"] = tuple(
        word for word in re.split(r"[^a-z0-9]+", f"{name_raw} {aliases_space}") if word
    )
    inst["_char_set"] = frozenset(
        f"{inst['_ticker_norm']}{inst['_name_norm'][:40]}{inst['_aliases_norm'][:40]}"
    )
    inst["_word_stems"] = frozenset(word[:3] for word in inst["_words"])
    return inst
_NSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Accept": "text/csv,application/json,*/*",
}
NSE_EQUITY_CSV_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
NSE_ETF_CSV_URL = "https://nsearchives.nseindia.com/content/equities/eq_etfseclist.csv"


def _clean_ticker(symbol: str) -> str:
    return symbol.lstrip("^").rsplit(".", 1)[0]


def _ensure_instruments_table(conn: sqlite3.Connection, db_key: str) -> None:
    if db_key in _SEEDED_PATHS:
        return
    with _INSTRUMENT_LOCK:
        if db_key in _SEEDED_PATHS:
            return
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS instruments (
                symbol TEXT PRIMARY KEY,
                ticker TEXT NOT NULL,
                name TEXT NOT NULL,
                exchange TEXT NOT NULL DEFAULT 'NSE',
                category TEXT NOT NULL DEFAULT 'Stocks',
                sector TEXT NOT NULL DEFAULT '',
                aliases TEXT NOT NULL DEFAULT '',
                ref_price REAL,
                ref_change_pct REAL,
                dhan_security_id TEXT NOT NULL DEFAULT '',
                dhan_segment TEXT NOT NULL DEFAULT '',
                dhan_instrument TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'seed',
                updated_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_instruments_ticker
                ON instruments (ticker);
            """
        )
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(instruments)").fetchall()}
        for col_name, col_def in [
            ("category", "TEXT NOT NULL DEFAULT 'Stocks'"),
            ("ref_price", "REAL"),
            ("ref_change_pct", "REAL"),
            ("dhan_security_id", "TEXT NOT NULL DEFAULT ''"),
            ("dhan_segment", "TEXT NOT NULL DEFAULT ''"),
            ("dhan_instrument", "TEXT NOT NULL DEFAULT ''"),
        ]:
            if col_name not in cols:
                conn.execute(f"ALTER TABLE instruments ADD COLUMN {col_name} {col_def}")

        conn.execute("DELETE FROM instruments WHERE symbol IN ('ZOMATO.NS', 'TATAMOTORS.NS')")
        conn.execute("UPDATE instruments SET ref_price = NULL, ref_change_pct = NULL WHERE source = 'seed'")
        now = time.time()
        conn.executemany(
            """
            INSERT INTO instruments (
                symbol, ticker, name, exchange, category, sector, aliases, ref_price, ref_change_pct, source, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'seed', ?)
            ON CONFLICT(symbol) DO UPDATE SET
                name = CASE WHEN excluded.name != '' THEN excluded.name ELSE instruments.name END,
                category = excluded.category,
                sector = CASE WHEN excluded.sector != '' THEN excluded.sector ELSE instruments.sector END,
                aliases = CASE WHEN excluded.aliases != '' THEN excluded.aliases ELSE instruments.aliases END
            """,
            [
                (
                    sym,
                    _clean_ticker(sym),
                    name,
                    exchange,
                    category,
                    sector,
                    aliases,
                    ref_price,
                    ref_chg,
                    now,
                )
                for sym, name, exchange, category, sector, aliases, ref_price, ref_chg in SEED_INSTRUMENTS
            ],
        )
        conn.commit()
        _SEEDED_PATHS.add(db_key)


def upsert_instrument(
    symbol: str,
    name: str,
    *,
    exchange: str | None = None,
    category: str = "Stocks",
    sector: str = "",
    aliases: str = "",
    ref_price: float | None = None,
    ref_change_pct: float | None = None,
    source: str = "learned",
    db_path: Path | None = None,
) -> None:
    """Persist or update a discovered NSE/BSE instrument in SQLite."""
    clean_sym = symbol.strip().upper()
    if not clean_sym:
        return
    ticker = _clean_ticker(clean_sym)
    exch = exchange or ("BSE" if clean_sym.endswith(".BO") or clean_sym == "^BSESN" else "NSE")
    conn = _connect(db_path)
    try:
        _ensure_instruments_table(conn, str(db_path or "default"))
        with _INSTRUMENT_LOCK:
            conn.execute(
                """
                INSERT INTO instruments (
                    symbol, ticker, name, exchange, category, sector, aliases, ref_price, ref_change_pct, source, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    name = CASE WHEN excluded.name != '' AND excluded.name != excluded.symbol THEN excluded.name ELSE instruments.name END,
                    sector = CASE WHEN excluded.sector != '' THEN excluded.sector ELSE instruments.sector END,
                    aliases = CASE WHEN excluded.aliases != '' THEN excluded.aliases ELSE instruments.aliases END,
                    ref_price = COALESCE(excluded.ref_price, instruments.ref_price),
                    ref_change_pct = COALESCE(excluded.ref_change_pct, instruments.ref_change_pct),
                    updated_at = excluded.updated_at
                """,
                (
                    clean_sym,
                    ticker,
                    name or clean_sym,
                    exch,
                    category,
                    sector,
                    aliases,
                    ref_price,
                    ref_change_pct,
                    source,
                    time.time(),
                ),
            )
            conn.commit()
        invalidate_catalog_cache(db_path)
    finally:
        conn.close()


def _fetch_csv_rows(url: str, ssl_verify: str = "auto") -> list[dict[str, str]]:
    verify = ssl_verify != "off"
    try:
        resp = requests.get(url, headers=_NSE_HEADERS, timeout=10, verify=verify)
        resp.raise_for_status()
    except requests.exceptions.SSLError:
        if ssl_verify != "auto":
            raise
        requests.packages.urllib3.disable_warnings()  # type: ignore[attr-defined]
        resp = requests.get(url, headers=_NSE_HEADERS, timeout=10, verify=False)
        resp.raise_for_status()
    reader = csv.DictReader(io.StringIO(resp.text))
    return [{k.strip(): (v or "").strip() for k, v in row.items() if k} for row in reader]


_INDEX_YAHOO_ALIASES = {
    "NIFTY 50": "^NSEI",
    "NIFTY": "^NSEI",
    "SENSEX": "^BSESN",
    "NIFTY BANK": "^NSEBANK",
    "BANKNIFTY": "^NSEBANK",
    "NIFTY IT": "^CNXIT",
    "NIFTY MIDCAP 100": "^CNXMIDCAP",
    "INDIA VIX": "^INDIAVIX",
}


def sync_dhan_scrip_master(
    *,
    force: bool = False,
    ssl_verify: str = "auto",
    db_path: Path | None = None,
) -> int:
    """Sync public DhanHQ v2 master scrip list (api-scrip-master.csv) into SQLite."""
    db_key = str(db_path or "default")
    if not force:
        cached_flag, _ = cache_get("catalog", "dhan_master_v1", db_path=db_path)
        if cached_flag:
            return 0

    try:
        rows = _fetch_csv_rows(DHAN_SCRIP_MASTER_URL, ssl_verify=ssl_verify)
    except Exception:
        return 0

    now = time.time()
    records: list[tuple[str, str, str, str, str, str, str, str, str, float]] = []
    seen: set[str] = set()

    for row in rows:
        exch = (row.get("SEM_EXM_EXCH_ID") or "").upper()
        seg = (row.get("SEM_SEGMENT") or "").upper()
        inst = (row.get("SEM_INSTRUMENT_NAME") or "").upper()
        sec_id = (row.get("SEM_SMST_SECURITY_ID") or "").strip()
        trading_sym = (row.get("SEM_TRADING_SYMBOL") or "").strip().upper()
        custom_sym = (row.get("SEM_CUSTOM_SYMBOL") or "").strip()
        sym_name = (row.get("SM_SYMBOL_NAME") or "").strip()
        series = (row.get("SEM_SERIES") or "").strip().upper()

        if not sec_id or not trading_sym:
            continue

        symbol = ""
        ticker = trading_sym
        category = "Stocks"
        dhan_seg = ""
        dhan_inst = inst or "EQUITY"
        display_name = sym_name or custom_sym or trading_sym

        if exch == "NSE" and seg == "E" and series in {"EQ", "BE", "BZ", "SM", "ST"}:
            symbol = f"{trading_sym}.NS"
            dhan_seg = "NSE_EQ"
            category = "ETFs" if "ETF" in display_name.upper() or "BEES" in trading_sym else "Stocks"
        elif exch == "BSE" and seg == "E" and series in {"A", "B", "T", "X", "XT", "M", "MT"}:
            symbol = f"{trading_sym}.BO"
            dhan_seg = "BSE_EQ"
        elif exch in {"NSE", "BSE"} and (seg == "I" or inst == "INDEX"):
            yahoo_sym = _INDEX_YAHOO_ALIASES.get(trading_sym)
            symbol = yahoo_sym or f"^DHAN_{exch}_{sec_id}"
            category = "Indices"
            dhan_seg = "IDX_I"
            dhan_inst = "INDEX"
        elif exch == "NSE" and seg == "D" and inst in {"FUTIDX", "FUTSTK"} and "NSETEST" not in trading_sym:
            symbol = f"{trading_sym}.NFO"
            category = "F&O"
            dhan_seg = "NSE_FNO"
            display_name = custom_sym or trading_sym
        else:
            continue

        if symbol in seen:
            continue
        seen.add(symbol)
        records.append(
            (symbol, ticker, display_name, exch, category, sec_id, dhan_seg, dhan_inst, "dhan_master", now)
        )

    if not records:
        return 0

    conn = _connect(db_path)
    try:
        _ensure_instruments_table(conn, db_key)
        with _INSTRUMENT_LOCK:
            conn.executemany(
                """
                INSERT INTO instruments (
                    symbol, ticker, name, exchange, category, dhan_security_id, dhan_segment, dhan_instrument, source, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    dhan_security_id = CASE WHEN excluded.dhan_security_id != '' THEN excluded.dhan_security_id ELSE instruments.dhan_security_id END,
                    dhan_segment = CASE WHEN excluded.dhan_segment != '' THEN excluded.dhan_segment ELSE instruments.dhan_segment END,
                    dhan_instrument = CASE WHEN excluded.dhan_instrument != '' THEN excluded.dhan_instrument ELSE instruments.dhan_instrument END,
                    updated_at = excluded.updated_at
                """,
                records,
            )
            conn.commit()
    finally:
        conn.close()

    cache_set(
        "catalog",
        "dhan_master_v1",
        {"count": len(records), "synced_at": int(now)},
        ttl_seconds=7 * 24 * 60 * 60,
        db_path=db_path,
    )
    invalidate_catalog_cache(db_path)
    return len(records)


# A cold instance starts an empty catalog, so the first searches would otherwise each
# kick off the same multi-megabyte downloads at once.
_SYNC_RUNNING = threading.Event()


def sync_nse_master_catalog(
    *,
    force: bool = False,
    ssl_verify: str = "auto",
    db_path: Path | None = None,
) -> int:
    """Sync the NSE equity/ETF lists and DhanHQ scrip master, one run at a time."""
    if _SYNC_RUNNING.is_set():
        return 0
    _SYNC_RUNNING.set()
    try:
        return _sync_nse_master_catalog(force=force, ssl_verify=ssl_verify, db_path=db_path)
    finally:
        _SYNC_RUNNING.clear()


def _sync_nse_master_catalog(
    *,
    force: bool = False,
    ssl_verify: str = "auto",
    db_path: Path | None = None,
) -> int:
    """Sync official NSE equity/ETF lists and DhanHQ public scrip master into SQLite (7-day TTL)."""
    db_key = str(db_path or "default")
    if not force and db_key in _CATALOG_SYNCED_PATHS:
        return 0

    dhan_count = sync_dhan_scrip_master(force=force, ssl_verify=ssl_verify, db_path=db_path)

    if not force:
        cached_flag, _ = cache_get("catalog", "nse_master_v1", db_path=db_path)
        if cached_flag:
            _CATALOG_SYNCED_PATHS.add(db_key)
            return dhan_count

    rows_to_insert: list[tuple[str, str, str, str, str, str, str, float]] = []
    now = time.time()

    try:
        for row in _fetch_csv_rows(NSE_EQUITY_CSV_URL, ssl_verify=ssl_verify):
            ticker = (row.get("SYMBOL") or "").upper()
            name = row.get("NAME OF COMPANY") or ""
            if not ticker or not name:
                continue
            rows_to_insert.append((f"{ticker}.NS", ticker, name, "NSE", "Stocks", "", "", now))
    except Exception:
        pass

    try:
        for row in _fetch_csv_rows(NSE_ETF_CSV_URL, ssl_verify=ssl_verify):
            ticker = (row.get("Symbol") or "").upper()
            name = row.get("SecurityName") or row.get("Underlying Asset") or ""
            underlying = row.get("Underlying Asset") or ""
            if not ticker or not name:
                continue
            rows_to_insert.append(
                (f"{ticker}.NS", ticker, name, "NSE", "ETFs", "ETF", underlying.lower(), now)
            )
    except Exception:
        pass

    if not rows_to_insert:
        return 0

    conn = _connect(db_path)
    try:
        _ensure_instruments_table(conn, db_key)
        with _INSTRUMENT_LOCK:
            conn.executemany(
                """
                INSERT OR IGNORE INTO instruments (
                    symbol, ticker, name, exchange, category, sector, aliases, source, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 'nse_master', ?)
                """,
                rows_to_insert,
            )
            conn.commit()
    finally:
        conn.close()

    cache_set(
        "catalog",
        "nse_master_v1",
        {"count": len(rows_to_insert), "synced_at": int(now)},
        ttl_seconds=7 * 24 * 60 * 60,
        db_path=db_path,
    )
    _CATALOG_SYNCED_PATHS.add(db_key)
    invalidate_catalog_cache(db_path)
    return len(rows_to_insert)


def _load_instruments(db_path: Path | None = None) -> list[dict[str, Any]]:
    cache_key = str(db_path or "default")
    with _CATALOG_CACHE_LOCK:
        cached = _CATALOG_CACHE.get(cache_key)
        if cached and time.time() - cached[0] < _CATALOG_CACHE_TTL:
            return cached[1]

    conn = _connect(db_path)
    try:
        _ensure_instruments_table(conn, str(db_path or "default"))
        rows = conn.execute(
            """
            SELECT symbol, ticker, name, exchange, category, sector, aliases,
                   ref_price, ref_change_pct, dhan_security_id, dhan_segment, dhan_instrument, source
            FROM instruments
            ORDER BY ticker ASC
            """
        ).fetchall()

        # Enrich ONLY with fresh cached quotes/analyses from SQLite (never stale seed prices)
        now = time.time()
        live_prices: dict[str, tuple[float, float | None]] = {}
        try:
            cache_rows = conn.execute(
                """
                SELECT namespace, cache_key, value_json FROM kv_cache
                WHERE namespace IN ('analysis', 'quote') AND expires_at > ?
                """,
                (now,),
            ).fetchall()
            for crow in cache_rows:
                ns = crow["namespace"]
                payload = json.loads(crow["value_json"])
                if ns == "quote":
                    sym = str(crow["cache_key"] or "").upper()
                    price = payload.get("price")
                    chg_pct = payload.get("change_pct")
                    if sym and price is not None:
                        live_prices[sym] = (float(price), float(chg_pct) if chg_pct is not None else None)
                else:
                    sym = str(payload.get("symbol") or "").upper()
                    price = payload.get("current_price")
                    candles = (payload.get("timeframe_charts") or {}).get("daily", {}).get("candles") or []
                    chg_pct = None
                    if len(candles) >= 2 and candles[-2].get("close") and price:
                        prev = float(candles[-2]["close"])
                        if prev:
                            chg_pct = round(((float(price) / prev) - 1) * 100, 2)
                    if sym and price is not None and sym not in live_prices:
                        live_prices[sym] = (float(price), chg_pct)
        except Exception:
            pass

        result = []
        for row in rows:
            item = dict(row)
            sym_upper = str(item["symbol"] or "").upper()
            if sym_upper in live_prices:
                live_p, live_chg = live_prices[sym_upper]
                item["ref_price"] = live_p
                item["ref_change_pct"] = live_chg
                item["price_live"] = True
            else:
                item["ref_price"] = None
                item["ref_change_pct"] = None
                item["price_live"] = False
            result.append(_prepare_instrument(item))
        with _CATALOG_CACHE_LOCK:
            _CATALOG_CACHE[cache_key] = (time.time(), result)
        return result
    finally:
        conn.close()


def get_instrument_meta(symbol: str, db_path: Path | None = None) -> dict[str, str] | None:
    """Lookup Dhan security ID, segment, and instrument type for a symbol."""
    conn = _connect(db_path)
    try:
        _ensure_instruments_table(conn, str(db_path or "default"))
        row = conn.execute(
            """
            SELECT symbol, dhan_security_id, dhan_segment, dhan_instrument
            FROM instruments
            WHERE symbol = ?
            """,
            (symbol.strip().upper(),),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def _normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ch_a in enumerate(a, start=1):
        curr = [i]
        for j, ch_b in enumerate(b, start=1):
            cost = 0 if ch_a == ch_b else 1
            curr.append(min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


@functools.lru_cache(maxsize=32)
def _query_parts(query: str) -> tuple[str, str, tuple[str, ...]]:
    """Cache the per-query lowercasing, normalising and tokenising used by every row."""
    q_raw = query.strip().lower()
    return q_raw, _normalize(query), tuple(t for t in re.split(r"[^a-z0-9]+", q_raw) if t)


def _is_subsequence(needle: str, haystack: str) -> bool:
    if not needle:
        return False
    it = iter(haystack)
    return all(ch in it for ch in needle)


def _match_brand(query: str, aliases_csv: str, name_lower: str) -> str | None:
    """Return the matched consumer brand label if the query hits a known brand alias."""
    pairs = tuple(
        (alias, _normalize(alias))
        for alias in (part.strip().lower() for part in (aliases_csv or "").split(","))
        if alias
    )
    return _match_brand_pairs(query, pairs, name_lower)


def _match_brand_pairs(
    query: str, alias_pairs: tuple[tuple[str, str], ...], name_lower: str
) -> str | None:
    """Brand-alias match using the normalised alias pairs precomputed per instrument."""
    q_clean = query.strip().lower()
    q_norm = _normalize(query)
    if not q_norm or not alias_pairs:
        return None

    for alias, alias_norm in alias_pairs:
        # Only label as a brand match when it isn't just repeating the company name word
        if alias in name_lower and q_clean not in alias:
            continue
        if q_clean == alias or alias.startswith(q_clean) and len(q_clean) >= 3:
            if alias not in name_lower:
                return alias.title()
        elif len(q_norm) >= 4:
            sim = difflib.SequenceMatcher(None, q_norm, alias_norm).ratio()
            if sim >= 0.78 and alias not in name_lower:
                return alias.title()
    return None


def score_instrument(
    query: str, inst: dict[str, Any], *, fuzzy: bool = True
) -> tuple[float, str, str | None]:
    """Return (score 0..100, match_type, brand_match) using multi-signal fuzzy matching.

    ``fuzzy=False`` skips only the expensive typo-tolerance step, which cannot beat
    any strong (>=83) match and is therefore optional when enough of those exist.
    """
    q_raw, q_norm, q_tokens = _query_parts(query)
    if not q_norm:
        return 0.0, "", None

    if "_ticker_norm" not in inst:
        inst = _prepare_instrument(dict(inst))

    ticker_raw = inst["_ticker_raw"]
    ticker_norm = inst["_ticker_norm"]
    symbol_norm = inst["_symbol_norm"]
    name_raw = inst["_name_raw"]
    name_norm = inst["_name_norm"]
    aliases_space = inst["_aliases_space"]
    aliases_norm = inst["_aliases_norm"]
    words = inst["_words"]

    brand_match = _match_brand_pairs(query, inst["_alias_pairs"], name_raw)

    # 1. Exact ticker / symbol match
    if q_norm == ticker_norm or q_norm == symbol_norm:
        return 100.0, "exact", None

    # 2. Ticker prefix (always ranks above brand/name matches)
    if ticker_norm.startswith(q_norm):
        ratio = len(q_norm) / max(len(ticker_norm), 1)
        return round(93.0 + 6.0 * ratio, 1), "prefix", brand_match

    # 3. Consumer brand match boost (e.g., "Maggi" -> NESTLEIND)
    if brand_match:
        return 91.0, "brand", brand_match

    # 4. Token prefix in company name / aliases (cheap stem set first, full check after)
    if q_tokens:
        stems = inst["_word_stems"]
        prefix_match = True
        for token in q_tokens:
            if len(token) <= 3:
                if token not in stems:
                    prefix_match = False
                    break
            elif token[:3] not in stems or not any(w.startswith(token) for w in words):
                prefix_match = False
                break
        if prefix_match:
            return 88.0, "name", None

    # 5. Contiguous substring
    if q_norm in ticker_norm:
        return 83.0, "ticker-part", None
    if q_raw in name_raw or q_raw in aliases_space:
        return 80.0, "name", None

    # 6. Subsequence match on ticker (e.g. "tatamtr" -> TATAMOTORS)
    if (
        len(q_norm) >= 3
        and len(q_norm) <= len(ticker_norm)
        and q_norm[0] in ticker_norm
        and _is_subsequence(q_norm, ticker_norm)
    ):
        compactness = len(q_norm) / max(len(ticker_norm), 1)
        return round(68.0 + 14.0 * compactness, 1), "fuzzy-subseq", None

    # 7. Typo tolerance via edit distance + SequenceMatcher. Every expensive call is
    # gated behind a cheap upper bound, because this is the hot path of autocomplete.
    best_fuzzy = 0.0
    if fuzzy and len(q_norm) >= 3:
        q_set = set(q_norm)
        # A row must share most of the query's characters before similarity is worth it.
        if len(q_set & inst["_char_set"]) >= max(2, len(q_set) // 2):
            ticker_chars = q_set & frozenset(ticker_norm)
            if (
                abs(len(q_norm) - len(ticker_norm)) <= 5
                and len(ticker_chars) >= 2
                and len(ticker_chars) * 3 >= len(q_set) * 2
            ):
                max_len = max(len(q_norm), len(ticker_norm), 1)
                edit_sim = 1.0 - (_levenshtein(q_norm, ticker_norm) / max_len)
                best_fuzzy = max(best_fuzzy, edit_sim * 82.0)

            for word in words[:12]:
                if len(word) < 3 or abs(len(q_norm) - len(word)) > 4:
                    continue
                word_chars = q_set & frozenset(word)
                if len(word_chars) < 2 or len(word_chars) * 3 < len(q_set) * 2:
                    continue
                if len(q_norm) >= 5 and word[0] != q_norm[0]:
                    continue
                sim_w = 1.0 - (_levenshtein(q_norm, word) / max(len(q_norm), len(word)))
                best_fuzzy = max(best_fuzzy, sim_w * 79.0)

            # The full-name comparison is covered by the word loop above; comparing the
            # query to every company name window was the most expensive part of a search.

    if best_fuzzy >= 56.0:
        return round(best_fuzzy, 1), "fuzzy", None

    if len(q_norm) >= 5 and (_is_subsequence(q_norm, aliases_norm) or _is_subsequence(q_norm, name_norm)):
        return 54.0, "fuzzy", None

    return 0.0, "", None


def _fetch_live_quote(symbol: str, ssl_verify: str = "auto", db_path: Path | None = None) -> tuple[float | None, float | None]:
    """Fetch regularMarketPrice and 1D % change via Yahoo v8 chart (2m SQLite TTL)."""
    cache_key = symbol.upper()
    cached, _ = cache_get("quote", cache_key, db_path=db_path)
    if isinstance(cached, dict) and cached.get("price") is not None:
        return cached.get("price"), cached.get("change_pct")

    if not (cache_key.endswith(".NS") or cache_key.endswith(".BO") or cache_key.startswith("^")):
        return None, None

    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{cache_key}"
    verify = ssl_verify != "off"
    try:
        try:
            resp = requests.get(
                url,
                params={"range": "5d", "interval": "1d"},
                headers=_NSE_HEADERS,
                timeout=3.0,
                verify=verify,
            )
        except requests.exceptions.SSLError:
            if ssl_verify != "auto":
                raise
            requests.packages.urllib3.disable_warnings()  # type: ignore[attr-defined]
            resp = requests.get(
                url,
                params={"range": "5d", "interval": "1d"},
                headers=_NSE_HEADERS,
                timeout=3.0,
                verify=False,
            )
        resp.raise_for_status()
        res0 = ((resp.json().get("chart") or {}).get("result") or [{}])[0]
        meta = res0.get("meta") or {}
        price = meta.get("regularMarketPrice")
        chg = meta.get("regularMarketChangePercent")

        # Compute accurate 1D % change vs previous trading day's close
        if chg is None and price is not None:
            ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
            reg_time = meta.get("regularMarketTime")
            reg_date = (
                dt.datetime.fromtimestamp(float(reg_time), tz=ist).date()
                if reg_time
                else None
            )
            timestamps = res0.get("timestamp") or []
            closes = (((res0.get("indicators") or {}).get("quote") or [{}])[0]).get("close") or []
            prev_close = None
            for idx in range(len(timestamps) - 1, -1, -1):
                c_val = closes[idx] if idx < len(closes) else None
                if c_val is None:
                    continue
                bar_date = dt.datetime.fromtimestamp(float(timestamps[idx]), tz=ist).date()
                if reg_date is not None and bar_date >= reg_date:
                    continue
                prev_close = float(c_val)
                break
            if prev_close is None:
                prev_close = meta.get("previousClose") or meta.get("chartPreviousClose")
            if prev_close:
                prev_f = float(prev_close)
                if prev_f:
                    chg = ((float(price) / prev_f) - 1.0) * 100.0

        if price is not None:
            price_f = round(float(price), 2)
            chg_f = round(float(chg), 2) if chg is not None else None
            cache_set("quote", cache_key, {"price": price_f, "change_pct": chg_f, "source": "yahoo"}, ttl_seconds=120, db_path=db_path)
            return price_f, chg_f
    except Exception:
        pass
    return None, None


def enrich_search_quotes(
    results: list[dict[str, Any]],
    *,
    ssl_verify: str = "auto",
    max_items: int = 8,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Enrich top search rows via DhanHQ v2 OHLC (if configured) or Yahoo v8 chart (2m TTL)."""
    targets = [
        item for item in results[:max_items]
        if not item.get("price_live") or item.get("price") is None
    ]
    if not targets:
        return results

    dhan_quotes = fetch_dhan_ohlc_batch(targets, db_path=db_path)
    for item in targets:
        if item["symbol"] in dhan_quotes:
            price, chg = dhan_quotes[item["symbol"]]
            item["price"] = price
            item["change_pct"] = chg
            item["price_live"] = True

    yahoo_targets = [
        item for item in targets
        if (not item.get("price_live") or item.get("price") is None) and (
            item["symbol"].endswith(".NS") or item["symbol"].endswith(".BO") or item["symbol"].startswith("^")
        )
    ]
    if not yahoo_targets:
        return results

    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = {
            executor.submit(_fetch_live_quote, item["symbol"], ssl_verify, db_path): item
            for item in yahoo_targets
        }
        for future, item in futures.items():
            try:
                price, chg = future.result(timeout=3.5)
                if price is not None:
                    item["price"] = price
                    item["change_pct"] = chg
                    item["price_live"] = True
            except Exception:
                pass
    return results


def fuzzy_search_stocks(
    query: str,
    *,
    category: str = "All",
    limit: int = 8,
    include_remote: bool = False,
    enrich_quotes: bool = False,
    ssl_verify: str = "auto",
    yahoo_fetcher: Any = None,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Search local SQLite multi-asset instruments (including synced NSE master) with fuzzy & brand matching."""
    if include_remote:
        # A cold instance has an empty catalog; refresh it in the background so the
        # keystroke is answered from what is already known instead of waiting on
        # multi-megabyte downloads (sync_nse_master_catalog ignores duplicate runs).
        threading.Thread(
            target=sync_nse_master_catalog,
            kwargs={"ssl_verify": ssl_verify, "db_path": db_path},
            daemon=True,
        ).start()

    raw = query.strip()
    cat_filter = category.strip() if category else "All"
    instruments = _load_instruments(db_path)

    if cat_filter and cat_filter.lower() != "all":
        instruments = [i for i in instruments if str(i.get("category") or "Stocks").lower() == cat_filter.lower()]

    if not raw:
        popular_order = [
            "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "NESTLEIND.NS",
            "^NSEI", "NIFTYBEES.NS", "NIFTY-FUT.NFO", "PPFAS-FLEXI.MF",
            "INFY.NS", "ICICIBANK.NS", "SBIN.NS", "TMPV.NS",
        ]
        rank_map = {sym: idx for idx, sym in enumerate(popular_order)}
        ordered = sorted(instruments, key=lambda i: (rank_map.get(i["symbol"], 999), i["ticker"]))
        popular_results = [
            {
                "symbol": inst["symbol"],
                "ticker": inst["ticker"],
                "name": inst["name"],
                "exchange": inst["exchange"],
                "category": inst.get("category") or "Stocks",
                "sector": inst["sector"],
                "price": inst.get("ref_price"),
                "change_pct": inst.get("ref_change_pct"),
                "price_live": bool(inst.get("price_live")),
                "dhan_security_id": inst.get("dhan_security_id") or "",
                "dhan_segment": inst.get("dhan_segment") or "",
                "score": 100.0,
                "match_type": "popular",
                "brand_match": None,
                "source": "sqlite",
            }
            for inst in ordered[:limit]
        ]
        if enrich_quotes and popular_results:
            enrich_search_quotes(popular_results, ssl_verify=ssl_verify, max_items=8, db_path=db_path)
        return popular_results

    scored: list[dict[str, Any]] = []
    seen_symbols: set[str] = set()
    pending: list[dict[str, Any]] = []
    strong_matches = 0

    def add_hit(inst: dict[str, Any], score: float, match_type: str, brand_match: str | None) -> None:
        nonlocal strong_matches
        scored.append(
            {
                "symbol": inst["symbol"],
                "ticker": inst["ticker"],
                "name": inst["name"],
                "exchange": inst["exchange"],
                "category": inst.get("category") or "Stocks",
                "sector": inst["sector"],
                "price": inst.get("ref_price"),
                "change_pct": inst.get("ref_change_pct"),
                "price_live": bool(inst.get("price_live")),
                "dhan_security_id": inst.get("dhan_security_id") or "",
                "dhan_segment": inst.get("dhan_segment") or "",
                "score": score,
                "match_type": match_type,
                "brand_match": brand_match,
                "source": "sqlite",
            }
        )
        seen_symbols.add(inst["symbol"])
        if score >= 83.0:
            strong_matches += 1

    for inst in instruments:
        score, match_type, brand_match = score_instrument(raw, inst, fuzzy=False)
        if score > 0:
            add_hit(inst, score, match_type, brand_match)
        else:
            pending.append(inst)

    # Typo tolerance can return at most ~82, so once `limit` stronger matches exist it
    # cannot change the page. Skipping it is what keeps a keystroke fast on free hosting.
    if pending and strong_matches < max(1, int(limit)):
        for inst in pending:
            score, match_type, brand_match = score_instrument(raw, inst, fuzzy=True)
            if score > 0:
                add_hit(inst, score, match_type, brand_match)

    scored.sort(key=lambda item: (-item["score"], len(item["ticker"]), item["ticker"]))

    top_score = scored[0]["score"] if scored else 0.0
    allow_remote = cat_filter.lower() in {"all", "stocks", "etfs", "indices"}
    if include_remote and allow_remote and yahoo_fetcher is not None and len(raw) >= 2 and (len(scored) < 5 or top_score < 85.0):
        cache_key = f"remote_in:{raw.lower()}"
        remote_quotes, _ = cache_get("search", cache_key, db_path=db_path)
        if remote_quotes is None:
            remote_quotes = []
            try:
                payload = yahoo_fetcher(
                    "https://query1.finance.yahoo.com/v1/finance/search",
                    {"q": raw, "region": "IN", "lang": "en-IN", "quotesCount": 15, "newsCount": 0},
                    ssl_verify,
                    [],
                )
                for q in payload.get("quotes", []) or []:
                    sym = str(q.get("symbol") or "").upper()
                    if not (sym.endswith(".NS") or sym.endswith(".BO")):
                        continue
                    q_name = str(q.get("longname") or q.get("shortname") or sym)
                    q_exch = "BSE" if sym.endswith(".BO") else "NSE"
                    q_type = str(q.get("quoteType") or "").upper()
                    q_cat = "ETFs" if q_type == "ETF" else ("Indices" if q_type == "INDEX" else "Stocks")
                    q_sector = str(q.get("sector") or "")
                    remote_quotes.append(
                        {
                            "symbol": sym,
                            "ticker": _clean_ticker(sym),
                            "name": q_name,
                            "exchange": q_exch,
                            "category": q_cat,
                            "sector": q_sector,
                            "price": None,
                            "change_pct": None,
                        }
                    )
                    upsert_instrument(
                        sym,
                        q_name,
                        exchange=q_exch,
                        category=q_cat,
                        sector=q_sector,
                        source="yahoo",
                        db_path=db_path,
                    )
                cache_set("search", cache_key, remote_quotes, db_path=db_path)
            except Exception:
                remote_quotes = []

        for item in remote_quotes or []:
            if item["symbol"] in seen_symbols:
                continue
            if cat_filter.lower() != "all" and item["category"].lower() != cat_filter.lower():
                continue
            r_score, r_type, r_brand = score_instrument(raw, {**item, "aliases": ""})
            scored.append(
                {
                    **item,
                    "score": max(r_score, 72.0),
                    "match_type": r_type or "yahoo",
                    "brand_match": r_brand,
                    "source": "yahoo",
                }
            )
            seen_symbols.add(item["symbol"])

        scored.sort(key=lambda item: (-item["score"], len(item["ticker"]), item["ticker"]))

    final_results = scored[: max(1, int(limit))]
    if enrich_quotes and final_results:
        enrich_search_quotes(final_results, ssl_verify=ssl_verify, max_items=8, db_path=db_path)
    return final_results
