"""SQLite-backed multi-asset Indian market catalog and fuzzy/brand search engine."""

from __future__ import annotations

import csv
import difflib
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


# Curated NSE/BSE multi-asset catalog:
# (symbol, company_name, exchange, category, sector, brands_or_aliases, ref_price, ref_change_pct)
SEED_INSTRUMENTS: list[tuple[str, str, str, str, str, str, float | None, float | None]] = [
    # Stocks
    ("RELIANCE.NS", "Reliance Industries Limited", "NSE", "Stocks", "Energy", "ril,jio,jiomart,trends,hamleys,mukesh ambani", 1284.50, 1.18),
    ("TCS.NS", "Tata Consultancy Services Limited", "NSE", "Stocks", "IT", "tata consultancy,software,tcs ion", 2572.50, 0.84),
    ("HDFCBANK.NS", "HDFC Bank Limited", "NSE", "Stocks", "Banking", "hdfc bank,payzapp,millennia", 1742.80, 0.62),
    ("ICICIBANK.NS", "ICICI Bank Limited", "NSE", "Stocks", "Banking", "icici bank,imobile", 1298.40, -0.34),
    ("BHARTIARTL.NS", "Bharti Airtel Limited", "NSE", "Stocks", "Telecom", "airtel,wynk,xstream,bharti telecom", 1624.15, 1.45),
    ("INFY.NS", "Infosys Limited", "NSE", "Stocks", "IT", "infosys,infy,finacle,edgeverve", 1889.60, -0.52),
    ("SBIN.NS", "State Bank of India", "NSE", "Stocks", "Banking", "sbi,yono,state bank india", 836.25, 0.91),
    ("ITC.NS", "ITC Limited", "NSE", "Stocks", "FMCG", "aashirvaad,sunfeast,yippee,classmate,fiama,vivel,bingo,savlon,gold flake", 476.90, 0.42),
    ("NESTLEIND.NS", "Nestle India Limited", "NSE", "Stocks", "FMCG", "maggi,nescafe,kitkat,munch,milkybar,cerelac,lactogen,everyday", 2248.30, 1.09),
    ("HINDUNILVR.NS", "Hindustan Unilever Limited", "NSE", "Stocks", "FMCG", "hul,dove,surf excel,lifebuoy,lux,lakme,kissan,knorr,brook bond,taj mahal,rin,vim", 2465.00, -0.28),
    ("TITAN.NS", "Titan Company Limited", "NSE", "Stocks", "Consumer", "tanishq,fastrack,sonata,caratlane,mia,eyecare,skinn", 3312.75, 1.64),
    ("TATAMOTORS.NS", "Tata Motors Limited", "NSE", "Stocks", "Automobile", "nexon,harrier,safari,punch,tiago,jaguar,land rover,jlr", 818.45, -1.12),
    ("EICHERMOT.NS", "Eicher Motors Limited", "NSE", "Stocks", "Automobile", "royal enfield,bullet,classic 350,himalayan,hunter", 4892.20, 1.92),
    ("BAJAJ-AUTO.NS", "Bajaj Auto Limited", "NSE", "Stocks", "Automobile", "pulsar,chetak,dominar,ktm,triumph", 9140.50, 0.55),
    ("TRENT.NS", "Trent Limited", "NSE", "Stocks", "Retail", "zudio,westside,star bazaar,zara india", 6480.00, 2.34),
    ("ZOMATO.NS", "Zomato Limited", "NSE", "Stocks", "Consumer Tech", "zomato,blinkit,hyperpure,district", 268.40, 2.85),
    ("ETERNAL.NS", "Eternal Limited", "NSE", "Stocks", "Consumer Tech", "eternal,zomato,blinkit,district", 268.40, 2.85),
    ("PIDILITIND.NS", "Pidilite Industries Limited", "NSE", "Stocks", "Chemicals", "fevicol,fevikwik,dr fixit,m-seal,fevicryl", 3085.10, 0.37),
    ("ASIANPAINT.NS", "Asian Paints Limited", "NSE", "Stocks", "Paints", "asian paints,royale,apex,tractor emulsion", 2514.60, -0.89),
    ("BRITANNIA.NS", "Britannia Industries Limited", "NSE", "Stocks", "FMCG", "good day,marie gold,bourbon,little hearts,jim jam,milk bikis", 4985.00, 0.61),
    ("MARICO.NS", "Marico Limited", "NSE", "Stocks", "FMCG", "parachute,saffola,livon,set wet,beardo", 632.80, 0.74),
    ("COLPAL.NS", "Colgate-Palmolive (India) Limited", "NSE", "Stocks", "FMCG", "colgate,palmolive,maxfresh", 2790.20, -0.19),
    ("DABUR.NS", "Dabur India Limited", "NSE", "Stocks", "FMCG", "chyawanprash,real juice,vatika,hajmola,odonil,red paste", 524.15, 0.29),
    ("VBL.NS", "Varun Beverages Limited", "NSE", "Stocks", "Beverages", "pepsi,mountain dew,sting,tropicana,mirinda,aquafina,7up", 598.40, 1.51),
    ("TATACONSUM.NS", "Tata Consumer Products Limited", "NSE", "Stocks", "FMCG", "tata tea,tata salt,tetley,starbucks india,himalayan water,sampann", 968.90, 0.44),
    ("JUBLFOOD.NS", "Jubilant FoodWorks Limited", "NSE", "Stocks", "Consumer", "dominos,dunkin,popeyes", 662.30, 1.23),
    ("PAGEIND.NS", "Page Industries Limited", "NSE", "Stocks", "Apparel", "jockey,speedo", 45210.00, -0.46),
    ("DMART.NS", "Avenue Supermarts Limited", "NSE", "Stocks", "Retail", "dmart,d-mart,avenue supermarts", 3810.50, -0.63),
    ("NYKAA.NS", "FSN E-Commerce Ventures Limited", "NSE", "Stocks", "Retail", "nykaa,nykaa fashion,dot & key", 174.85, 1.72),
    ("PAYTM.NS", "One 97 Communications Limited", "NSE", "Stocks", "Fintech", "paytm,one97", 892.40, 3.15),
    ("POLICYBZR.NS", "PB Fintech Limited", "NSE", "Stocks", "Fintech", "policybazaar,paisabazaar", 1842.60, 1.48),
    ("NAUKRI.NS", "Info Edge (India) Limited", "NSE", "Stocks", "Consumer Tech", "naukri,99acres,jeevansathi,shiksha", 7895.00, 0.94),
    ("LT.NS", "Larsen & Toubro Limited", "NSE", "Stocks", "Infrastructure", "l&t,larsen toubro", 3612.40, 0.77),
    ("BAJFINANCE.NS", "Bajaj Finance Limited", "NSE", "Stocks", "Finance", "bajaj finance,bajaj emi", 6895.00, -0.41),
    ("BAJAJFINSV.NS", "Bajaj Finserv Limited", "NSE", "Stocks", "Finance", "bajaj finserv,allianz", 1648.30, 0.25),
    ("HCLTECH.NS", "HCL Technologies Limited", "NSE", "Stocks", "IT", "hcl tech", 1864.50, 1.11),
    ("MARUTI.NS", "Maruti Suzuki India Limited", "NSE", "Stocks", "Automobile", "maruti,suzuki,swift,baleno,brezza,grand vitara,nexa,arena", 11420.00, 0.68),
    ("M&M.NS", "Mahindra & Mahindra Limited", "NSE", "Stocks", "Automobile", "mahindra,scorpio,thar,xuv700,bolero", 2985.40, 1.38),
    ("SUNPHARMA.NS", "Sun Pharmaceutical Industries Limited", "NSE", "Stocks", "Pharma", "sun pharma,revital,volini", 1814.25, 0.59),
    ("CIPLA.NS", "Cipla Limited", "NSE", "Stocks", "Pharma", "cipla,nicotex,asthalin", 1502.70, -0.22),
    ("DRREDDY.NS", "Dr. Reddy's Laboratories Limited", "NSE", "Stocks", "Pharma", "dr reddy,nise,omez", 1228.50, 0.31),
    ("ADANIENT.NS", "Adani Enterprises Limited", "NSE", "Stocks", "Conglomerate", "adani enterprises", 2480.00, -1.35),
    ("ADANIPORTS.NS", "Adani Ports and SEZ Limited", "NSE", "Stocks", "Logistics", "adani ports,mundra", 1246.80, 0.93),
    ("KOTAKBANK.NS", "Kotak Mahindra Bank Limited", "NSE", "Stocks", "Banking", "kotak,811,kotak mahindra", 1784.20, 0.48),
    ("AXISBANK.NS", "Axis Bank Limited", "NSE", "Stocks", "Banking", "axis bank,freecharge", 1168.40, -0.57),
    ("INDIGO.NS", "InterGlobe Aviation Limited", "NSE", "Stocks", "Aviation", "indigo,6e,interglobe", 4345.00, 1.62),
    ("HAL.NS", "Hindustan Aeronautics Limited", "NSE", "Stocks", "Defence", "hal,tejas,prachand", 4280.60, 2.18),
    ("BEL.NS", "Bharat Electronics Limited", "NSE", "Stocks", "Defence", "bel,bharat electronics", 304.25, 1.84),
    ("NTPC.NS", "NTPC Limited", "NSE", "Stocks", "Power", "ntpc", 374.80, 0.43),
    ("POWERGRID.NS", "Power Grid Corporation of India", "NSE", "Stocks", "Power", "powergrid,power grid", 328.45, -0.15),
    ("COALINDIA.NS", "Coal India Limited", "NSE", "Stocks", "Mining", "coal india", 418.90, 0.64),
    ("TATASTEEL.NS", "Tata Steel Limited", "NSE", "Stocks", "Metals", "tata steel,tiscon", 148.35, -0.74),
    ("JSWSTEEL.NS", "JSW Steel Limited", "NSE", "Stocks", "Metals", "jsw steel", 968.20, 0.52),
    ("WIPRO.NS", "Wipro Limited", "NSE", "Stocks", "IT", "wipro,santoor", 574.60, 0.38),
    ("JIOFIN.NS", "Jio Financial Services Limited", "NSE", "Stocks", "Finance", "jio financial,jfs,blackrock jio", 332.40, 1.15),
    ("TATAPOWER.NS", "Tata Power Company Limited", "NSE", "Stocks", "Power", "tata power,ez charge", 428.70, 0.96),
    ("TATAELXSI.NS", "Tata Elxsi Limited", "NSE", "Stocks", "IT", "tata elxsi", 6740.00, 0.72),
    ("TATACHEM.NS", "Tata Chemicals Limited", "NSE", "Stocks", "Chemicals", "tata chemicals,tata salt", 1042.30, 0.41),
    ("TATACOMM.NS", "Tata Communications Limited", "NSE", "Stocks", "Telecom", "tata communications,vsnl", 1785.60, 0.95),
    ("TATAINVEST.NS", "Tata Investment Corporation Limited", "NSE", "Stocks", "Finance", "tata investment", 6520.00, 1.32),
    ("TATATECH.NS", "Tata Technologies Limited", "NSE", "Stocks", "IT", "tata technologies,tata tech", 924.80, 1.04),
    ("INDHOTEL.NS", "The Indian Hotels Company Limited", "NSE", "Stocks", "Hospitality", "taj hotels,ginger hotels,vivanta,tata hotels", 792.40, 1.48),
    ("IRCTC.NS", "Indian Railway Catering & Tourism Corp", "NSE", "Stocks", "Travel", "irctc,rail neer", 832.15, -0.49),
    ("RVNL.NS", "Rail Vikas Nigam Limited", "NSE", "Stocks", "Infrastructure", "rvnl", 456.80, 1.76),
    ("SUZLON.NS", "Suzlon Energy Limited", "NSE", "Stocks", "Renewables", "suzlon,wind", 64.85, 2.41),
    ("DLF.NS", "DLF Limited", "NSE", "Stocks", "Real Estate", "dlf,cyberhub", 842.30, 0.87),
    ("HAVELLS.NS", "Havells India Limited", "NSE", "Stocks", "Consumer Durables", "havells,lloyd,crabtree", 1684.50, 0.44),
    ("VOLTAS.NS", "Voltas Limited", "NSE", "Stocks", "Consumer Durables", "voltas,beko,ac", 1742.10, 1.05),
    ("DIXON.NS", "Dixon Technologies (India) Limited", "NSE", "Stocks", "Electronics", "dixon", 15640.00, 2.12),
    ("TCS.BO", "Tata Consultancy Services Limited (BSE)", "BSE", "Stocks", "IT", "tata consultancy,bse", 2571.80, 0.81),
    ("RELIANCE.BO", "Reliance Industries Limited (BSE)", "BSE", "Stocks", "Energy", "ril,jio,bse", 1284.10, 1.14),

    # Indices
    ("^NSEI", "NIFTY 50 Index", "NSE", "Indices", "Benchmark", "nifty,nifty 50,nse index", 24188.65, 0.68),
    ("^BSESN", "BSE SENSEX Index", "BSE", "Indices", "Benchmark", "sensex,bse 30,bse index", 79842.10, 0.62),
    ("^NSEBANK", "NIFTY Bank Index", "NSE", "Indices", "Banking Index", "banknifty,nifty bank", 52140.30, 0.94),
    ("^CNXIT", "NIFTY IT Index", "NSE", "Indices", "IT Index", "nifty it,cnxit", 43280.15, -0.31),
    ("^CNXMIDCAP", "NIFTY Midcap 100 Index", "NSE", "Indices", "Midcap Index", "nifty midcap,midcap 100", 56410.80, 1.12),
    ("^INDIAVIX", "India VIX Volatility Index", "NSE", "Indices", "Volatility", "vix,india vix,volatility", 13.84, -3.42),

    # ETFs
    ("NIFTYBEES.NS", "Nippon India ETF Nifty 50 BeES", "NSE", "ETFs", "Index ETF", "niftybees,nifty etf,nippon nifty", 268.45, 0.66),
    ("BANKBEES.NS", "Nippon India ETF Bank BeES", "NSE", "ETFs", "Banking ETF", "bankbees,banknifty etf", 532.10, 0.91),
    ("GOLDBEES.NS", "Nippon India ETF Gold BeES", "NSE", "ETFs", "Commodity ETF", "goldbees,gold etf,sovereign gold", 64.18, 0.44),
    ("SILVERBEES.NS", "Nippon India Silver ETF", "NSE", "ETFs", "Commodity ETF", "silverbees,silver etf", 89.72, -0.38),
    ("JUNIORBEES.NS", "Nippon India ETF Nifty Next 50 Junior BeES", "NSE", "ETFs", "Index ETF", "juniorbees,nifty next 50 etf", 748.90, 0.88),
    ("ITBEES.NS", "Nippon India ETF Nifty IT", "NSE", "ETFs", "Sector ETF", "itbees,it etf", 45.12, -0.29),
    ("LIQUIDBEES.NS", "Nippon India ETF Liquid BeES", "NSE", "ETFs", "Liquid ETF", "liquidbees,cash etf,margin pledge", 1000.01, 0.01),
    ("CPSEETF.NS", "CPSE Exchange Traded Fund", "NSE", "ETFs", "PSU ETF", "cpse etf,psu etf", 92.40, 1.07),

    # F&O
    ("NIFTY-FUT.NFO", "NIFTY 50 Current Month Futures", "NSE", "F&O", "Index Futures", "nifty fut,nifty futures,fno", 24235.00, 0.72),
    ("BANKNIFTY-FUT.NFO", "BANKNIFTY Current Month Futures", "NSE", "F&O", "Index Futures", "banknifty fut,bank nifty futures,fno", 52280.50, 0.98),
    ("NIFTY-24200CE.NFO", "NIFTY 24200 Call Option (Weekly)", "NSE", "F&O", "Index Options", "nifty ce,24200 call,nifty option", 184.25, 18.40),
    ("BANKNIFTY-52000PE.NFO", "BANKNIFTY 52000 Put Option (Weekly)", "NSE", "F&O", "Index Options", "banknifty pe,52000 put,banknifty option", 212.60, -14.20),
    ("RELIANCE-FUT.NFO", "Reliance Industries Stock Futures", "NSE", "F&O", "Stock Futures", "reliance fut,ril futures,jio fno", 1291.40, 1.21),
    ("TCS-FUT.NFO", "TCS Current Month Stock Futures", "NSE", "F&O", "Stock Futures", "tcs fut,tcs futures", 2584.00, 0.88),
    ("HDFCBANK-FUT.NFO", "HDFC Bank Stock Futures", "NSE", "F&O", "Stock Futures", "hdfcbank fut,hdfc futures", 1751.20, 0.65),

    # Mutual Funds
    ("PPFAS-FLEXI.MF", "Parag Parikh Flexi Cap Fund Direct Growth", "NSE", "Mutual Funds", "Flexi Cap", "parag parikh,ppfas,flexi cap", 86.42, 0.54),
    ("HDFC-MIDCAP.MF", "HDFC Mid-Cap Opportunities Fund Direct Growth", "NSE", "Mutual Funds", "Mid Cap", "hdfc midcap,mid cap opportunities", 198.35, 0.89),
    ("SBI-SMALLCAP.MF", "SBI Small Cap Fund Direct Growth", "NSE", "Mutual Funds", "Small Cap", "sbi small cap,sbi mf", 186.14, 1.02),
    ("NIPPON-SMALL.MF", "Nippon India Small Cap Fund Direct Growth", "NSE", "Mutual Funds", "Small Cap", "nippon small cap,nippon mf", 179.68, 1.18),
    ("QUANT-SMALL.MF", "Quant Small Cap Fund Direct Growth", "NSE", "Mutual Funds", "Small Cap", "quant small cap,quant mf", 274.50, -0.64),
    ("UTI-NIFTY50.MF", "UTI Nifty 50 Index Fund Direct Growth", "NSE", "Mutual Funds", "Index Fund", "uti nifty,nifty index fund", 168.92, 0.67),
    ("MIRAE-LARGECAP.MF", "Mirae Asset Large Cap Fund Direct Growth", "NSE", "Mutual Funds", "Large Cap", "mirae asset,large cap mf", 114.28, 0.49),
]

CATEGORIES = ("All", "Stocks", "F&O", "ETFs", "Mutual Funds", "Indices")

_INSTRUMENT_LOCK = threading.Lock()
_SEEDED_PATHS: set[str] = set()
_CATALOG_SYNCED_PATHS: set[str] = set()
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
        ]:
            if col_name not in cols:
                conn.execute(f"ALTER TABLE instruments ADD COLUMN {col_name} {col_def}")

        now = time.time()
        conn.executemany(
            """
            INSERT INTO instruments (
                symbol, ticker, name, exchange, category, sector, aliases, ref_price, ref_change_pct, source, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'seed', ?)
            ON CONFLICT(symbol) DO UPDATE SET
                category = excluded.category,
                sector = CASE WHEN excluded.sector != '' THEN excluded.sector ELSE instruments.sector END,
                aliases = CASE WHEN excluded.aliases != '' THEN excluded.aliases ELSE instruments.aliases END,
                ref_price = COALESCE(instruments.ref_price, excluded.ref_price),
                ref_change_pct = COALESCE(instruments.ref_change_pct, excluded.ref_change_pct)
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


def sync_nse_master_catalog(
    *,
    force: bool = False,
    ssl_verify: str = "auto",
    db_path: Path | None = None,
) -> int:
    """Download official NSE equity + ETF master lists into SQLite instruments (7-day TTL)."""
    db_key = str(db_path or "default")
    if not force and db_key in _CATALOG_SYNCED_PATHS:
        return 0

    if not force:
        cached_flag, _ = cache_get("catalog", "nse_master_v1", db_path=db_path)
        if cached_flag:
            _CATALOG_SYNCED_PATHS.add(db_key)
            return 0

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
    return len(rows_to_insert)


def _load_instruments(db_path: Path | None = None) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    try:
        _ensure_instruments_table(conn, str(db_path or "default"))
        rows = conn.execute(
            """
            SELECT symbol, ticker, name, exchange, category, sector, aliases, ref_price, ref_change_pct, source
            FROM instruments
            ORDER BY ticker ASC
            """
        ).fetchall()

        # Enrich with latest analyzed price/change from SQLite analysis cache if available
        cached_prices: dict[str, tuple[float, float | None]] = {}
        try:
            cache_rows = conn.execute(
                """
                SELECT value_json FROM kv_cache
                WHERE namespace = 'analysis' AND expires_at > ?
                """,
                (time.time(),),
            ).fetchall()
            for crow in cache_rows:
                payload = json.loads(crow["value_json"])
                sym = payload.get("symbol")
                price = payload.get("current_price")
                candles = (payload.get("timeframe_charts") or {}).get("daily", {}).get("candles") or []
                chg_pct = None
                if len(candles) >= 2 and candles[-2].get("close") and price:
                    prev = float(candles[-2]["close"])
                    if prev:
                        chg_pct = round(((float(price) / prev) - 1) * 100, 2)
                if sym and price is not None:
                    cached_prices[sym] = (float(price), chg_pct)
        except Exception:
            pass

        result = []
        for row in rows:
            item = dict(row)
            if item["symbol"] in cached_prices:
                live_p, live_chg = cached_prices[item["symbol"]]
                item["ref_price"] = live_p
                if live_chg is not None:
                    item["ref_change_pct"] = live_chg
            result.append(item)
        return result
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


def _is_subsequence(needle: str, haystack: str) -> bool:
    if not needle:
        return False
    it = iter(haystack)
    return all(ch in it for ch in needle)


def _match_brand(query: str, aliases_csv: str, name_lower: str) -> str | None:
    """Return the matched consumer brand label if the query hits a known brand alias."""
    q_clean = query.strip().lower()
    q_norm = _normalize(query)
    if not q_norm or not aliases_csv:
        return None

    for raw_alias in aliases_csv.split(","):
        alias = raw_alias.strip()
        if not alias:
            continue
        alias_norm = _normalize(alias)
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


def score_instrument(query: str, inst: dict[str, Any]) -> tuple[float, str, str | None]:
    """Return (score 0..100, match_type, brand_match) using multi-signal fuzzy matching."""
    q_raw = query.strip().lower()
    q_norm = _normalize(query)
    if not q_norm:
        return 0.0, "", None

    ticker_raw = str(inst["ticker"]).lower()
    ticker_norm = _normalize(ticker_raw)
    symbol_norm = _normalize(inst["symbol"])
    name_raw = str(inst["name"]).lower()
    name_norm = _normalize(name_raw)
    aliases_csv = str(inst.get("aliases") or "").lower()
    aliases_space = aliases_csv.replace(",", " ")
    aliases_norm = _normalize(aliases_space)

    brand_match = _match_brand(query, aliases_csv, name_raw)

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

    # 4. Token prefix in company name / aliases
    words = [w for w in re.split(r"[^a-z0-9]+", f"{name_raw} {aliases_space}") if w]
    q_tokens = [t for t in re.split(r"[^a-z0-9]+", q_raw) if t]
    if q_tokens and all(any(w.startswith(t) for w in words) for t in q_tokens):
        return 88.0, "name", None

    # 5. Contiguous substring
    if q_norm in ticker_norm:
        return 83.0, "ticker-part", None
    if q_raw in name_raw or q_raw in aliases_space:
        return 80.0, "name", None

    # 6. Subsequence match on ticker (e.g. "tatamtr" -> TATAMOTORS)
    if len(q_norm) >= 3 and _is_subsequence(q_norm, ticker_norm):
        compactness = len(q_norm) / max(len(ticker_norm), 1)
        return round(68.0 + 14.0 * compactness, 1), "fuzzy-subseq", None

    # 7. Typo tolerance via edit distance + SequenceMatcher (fast-filtered for 2700+ symbols)
    best_fuzzy = 0.0
    if len(q_norm) >= 3:
        q_set = set(q_norm)
        if abs(len(q_norm) - len(ticker_norm)) <= 5 and len(q_set & set(ticker_norm)) >= 2:
            dist_ticker = _levenshtein(q_norm, ticker_norm)
            max_len = max(len(q_norm), len(ticker_norm), 1)
            edit_sim = 1.0 - (dist_ticker / max_len)
            seq_ticker = difflib.SequenceMatcher(None, q_norm, ticker_norm).ratio()
            best_fuzzy = max(best_fuzzy, max(edit_sim, seq_ticker) * 82.0)

        for word in words:
            if len(word) < 3 or abs(len(q_norm) - len(word)) > 4:
                continue
            if len(q_set & set(word)) < 2:
                continue
            dist_w = _levenshtein(q_norm, word)
            sim_w = max(
                1.0 - (dist_w / max(len(q_norm), len(word))),
                difflib.SequenceMatcher(None, q_norm, word).ratio(),
            )
            best_fuzzy = max(best_fuzzy, sim_w * 79.0)

        if len(q_norm) >= 5 and len(q_set & set(name_norm[:16])) >= 3:
            seq_name = difflib.SequenceMatcher(None, q_norm, name_norm[: max(len(q_norm) + 4, 12)]).ratio()
            best_fuzzy = max(best_fuzzy, seq_name * 74.0)

    if best_fuzzy >= 56.0:
        return round(best_fuzzy, 1), "fuzzy", None

    if len(q_norm) >= 5 and (_is_subsequence(q_norm, aliases_norm) or _is_subsequence(q_norm, name_norm)):
        return 54.0, "fuzzy", None

    return 0.0, "", None


def _fetch_live_quote(symbol: str, ssl_verify: str = "auto", db_path: Path | None = None) -> tuple[float | None, float | None]:
    """Fetch regularMarketPrice and regularMarketChangePercent via Yahoo v8 chart (5m SQLite TTL)."""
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
                params={"range": "2d", "interval": "1d"},
                headers=_NSE_HEADERS,
                timeout=2.5,
                verify=verify,
            )
        except requests.exceptions.SSLError:
            if ssl_verify != "auto":
                raise
            requests.packages.urllib3.disable_warnings()  # type: ignore[attr-defined]
            resp = requests.get(
                url,
                params={"range": "2d", "interval": "1d"},
                headers=_NSE_HEADERS,
                timeout=2.5,
                verify=False,
            )
        resp.raise_for_status()
        meta = (((resp.json().get("chart") or {}).get("result") or [{}])[0]).get("meta") or {}
        price = meta.get("regularMarketPrice")
        chg = meta.get("regularMarketChangePercent")
        if chg is None and price is not None and meta.get("chartPreviousClose"):
            prev = float(meta["chartPreviousClose"])
            if prev:
                chg = ((float(price) / prev) - 1.0) * 100.0
        if price is not None:
            price_f = round(float(price), 2)
            chg_f = round(float(chg), 2) if chg is not None else None
            cache_set("quote", cache_key, {"price": price_f, "change_pct": chg_f}, ttl_seconds=300, db_path=db_path)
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
    """Enrich top search rows with live Yahoo price and % change (cached 5m in SQLite)."""
    targets = [
        item for item in results[:max_items]
        if item.get("price") is None and (
            item["symbol"].endswith(".NS") or item["symbol"].endswith(".BO") or item["symbol"].startswith("^")
        )
    ]
    if not targets:
        return results

    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = {
            executor.submit(_fetch_live_quote, item["symbol"], ssl_verify, db_path): item
            for item in targets
        }
        for future, item in futures.items():
            try:
                price, chg = future.result(timeout=3.0)
                if price is not None:
                    item["price"] = price
                    item["change_pct"] = chg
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
        sync_nse_master_catalog(ssl_verify=ssl_verify, db_path=db_path)

    raw = query.strip()
    cat_filter = category.strip() if category else "All"
    instruments = _load_instruments(db_path)

    if cat_filter and cat_filter.lower() != "all":
        instruments = [i for i in instruments if str(i.get("category") or "Stocks").lower() == cat_filter.lower()]

    if not raw:
        popular_order = [
            "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "NESTLEIND.NS",
            "^NSEI", "NIFTYBEES.NS", "NIFTY-FUT.NFO", "PPFAS-FLEXI.MF",
            "INFY.NS", "ICICIBANK.NS", "SBIN.NS", "TATAMOTORS.NS",
        ]
        rank_map = {sym: idx for idx, sym in enumerate(popular_order)}
        ordered = sorted(instruments, key=lambda i: (rank_map.get(i["symbol"], 999), i["ticker"]))
        return [
            {
                "symbol": inst["symbol"],
                "ticker": inst["ticker"],
                "name": inst["name"],
                "exchange": inst["exchange"],
                "category": inst.get("category") or "Stocks",
                "sector": inst["sector"],
                "price": inst.get("ref_price"),
                "change_pct": inst.get("ref_change_pct"),
                "score": 100.0,
                "match_type": "popular",
                "brand_match": None,
                "source": "sqlite",
            }
            for inst in ordered[:limit]
        ]

    scored: list[dict[str, Any]] = []
    seen_symbols: set[str] = set()
    for inst in instruments:
        score, match_type, brand_match = score_instrument(raw, inst)
        if score > 0:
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
                    "score": score,
                    "match_type": match_type,
                    "brand_match": brand_match,
                    "source": "sqlite",
                }
            )
            seen_symbols.add(inst["symbol"])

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
