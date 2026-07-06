# Indian Stock Analyzer (NSE/BSE)

This project analyzes Indian market stocks using:
- Fundamental signals (valuation, margins, growth, leverage, returns)
- Technical signals (SMA trend, RSI, MACD, ATR, support/resistance)
- Rule-based recommendation (BUY / HOLD / SELL) with price levels

## Setup

```bash
cd "/Users/ansh.goyal/Documents/New project 2"
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Usage

### Run the local UI

```bash
source .venv/bin/activate
python web_app.py --host 0.0.0.0 --port 8001
```

Open:

```text
http://127.0.0.1:8001
```

### 1) Analyze by symbol

```bash
python stock_analyzer.py TCS
python stock_analyzer.py RELIANCE --chart
python stock_analyzer.py INFY.NS --period 2y --interval 1d
```

### 2) Analyze by company name

```bash
python stock_analyzer.py "Tata Motors"
```

### 3) JSON output

```bash
python stock_analyzer.py TCS --json
python stock_analyzer.py HDFCBANK --json --output reports/hdfc.json
```

## Output Includes

- Action: BUY / HOLD / SELL
- Entry buy range
- Hold target (3-6 month range)
- Seller targets (TP1, TP2, stop-loss)
- Technical snapshot
- Fundamental snapshot
- Latest Yahoo Finance news
- Past movement history (1W, 1M, 3M, 6M, 1Y, volatility, drawdown)
- Scoring notes for decision transparency

If `--chart` is used, chart is saved under `charts/`.

## Notes

- Data source: Yahoo Finance via `yfinance`.
- For Indian stocks, `.NS` (NSE) / `.BO` (BSE) symbols are preferred.
- The default SSL mode is `auto`, which retries Yahoo requests without certificate verification if your local network has a self-signed certificate chain.
- Recommendation is rule-based and informational only.
