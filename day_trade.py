"""NSE day-trading pre-trade stack: setups, opening-range entry, exit plan,
Time Machine odds, position sizing and limit checks.

The method is ported from the MIT-licensed day-trader-skill pack
(github.com/anshgoyal1/day-trader-skill, (c) Jake Schincariol) and retargeted to
this app: NSE sessions (09:15-15:30 IST, 75 five-minute bars) on the same
Yahoo/Dhan history plus SQLite cache that stock_analyzer already uses.

Everything here is planning arithmetic on public bars. It places no orders.
"""

from __future__ import annotations

import datetime as dt
import math
import random
from typing import Any, Iterable

import pandas as pd

from cache_db import paper_trade_stats
from stock_analyzer import fetch_yahoo_history, safe_float, symbol_candidates


IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
SESSION_START_MIN = 9 * 60 + 15        # 09:15 IST
SESSION_END_MIN = 15 * 60 + 30         # 15:30 IST
BAR_MINUTES = 5
SESSION_BARS = 75                      # 09:15 .. 15:25 starts
DEFAULT_OR_MINUTES = 15
DEFAULT_FLAT_BY = "15:15"
DEFAULT_BUDGET = 100_000.0
DEFAULT_MAX_LOSS = 1_000.0
MAX_REPLAYS = 20_000
MIN_SESSION_BARS = 60                  # Yahoo routinely drops one or two bars

UNAVAILABLE = "not enough intraday history"


class DayTradeError(RuntimeError):
    """Raised when the bars needed for a plan are missing."""


def _num(value: Any) -> float | None:
    return safe_float(value)


def _round(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(float(value), digits)


# ---------------------------------------------------------------- bars & sessions


def parse_bars(history: pd.DataFrame) -> list[dict[str, Any]]:
    """Turn an IST-indexed intraday history frame into NSE session bars.

    Bars outside 09:15-15:25 and bars whose close is missing are dropped; a bar
    starting at 15:25 is kept because it completes exactly at the 15:30 close.
    """
    if history is None or history.empty:
        return []

    bars: list[dict[str, Any]] = []
    for idx, row in history.iterrows():
        stamp = idx.to_pydatetime() if isinstance(idx, pd.Timestamp) else idx
        if not isinstance(stamp, dt.datetime):
            continue
        local = stamp.replace(tzinfo=IST) if stamp.tzinfo is None else stamp.astimezone(IST)
        minutes = local.hour * 60 + local.minute
        if minutes < SESSION_START_MIN or minutes + BAR_MINUTES > SESSION_END_MIN:
            continue
        close = _num(row.get("Close"))
        if close is None or close <= 0:
            continue
        open_ = _num(row.get("Open")) or close
        high = _num(row.get("High")) or max(open_, close)
        low = _num(row.get("Low")) or min(open_, close)
        bars.append(
            {
                "date": local.date().isoformat(),
                "slot": (minutes - SESSION_START_MIN) // BAR_MINUTES,
                "start": local.strftime("%H:%M"),
                "o": open_,
                "h": max(high, open_, close),
                "l": min(low, open_, close),
                "c": close,
                "v": _num(row.get("Volume")) or 0.0,
            }
        )

    # Yahoo occasionally repeats a timestamp (partial bar); keep the latest copy.
    deduped: dict[tuple[str, int], dict[str, Any]] = {}
    for bar in bars:
        deduped[(bar["date"], bar["slot"])] = bar
    return [deduped[key] for key in sorted(deduped)]


def split_sessions(bars: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """{date: bars ordered by slot}."""
    sessions: dict[str, dict[int, dict[str, Any]]] = {}
    for bar in bars:
        sessions.setdefault(bar["date"], {})[bar["slot"]] = bar
    return {day: [slots[k] for k in sorted(slots)] for day, slots in sessions.items()}


def slot_sessions(bars: Iterable[dict[str, Any]]) -> dict[str, dict[int, dict[str, Any]]]:
    """{date: {slot: bar}} so a missing bar cannot shift the clock."""
    out: dict[str, dict[int, dict[str, Any]]] = {}
    for bar in bars:
        out.setdefault(bar["date"], {})[bar["slot"]] = bar
    return out


def usable_sessions(
    sessions_by_slot: dict[str, dict[int, dict[str, Any]]],
    before: str | None = None,
) -> list[dict[int, dict[str, Any]]]:
    """Past sessions complete enough to simulate, oldest first."""
    out = []
    for day in sorted(sessions_by_slot):
        if before and day >= before:
            continue
        slots = sessions_by_slot[day]
        if len(slots) >= MIN_SESSION_BARS:
            out.append(slots)
    return out


def latest_session(sessions: dict[str, list[dict[str, Any]]]) -> tuple[str | None, list[dict[str, Any]]]:
    if not sessions:
        return None, []
    day = max(sessions)
    return day, sessions[day]


def opening_range(day_bars: list[dict[str, Any]], or_minutes: int = DEFAULT_OR_MINUTES) -> dict[str, Any] | None:
    """High/low of the first `or_minutes` of the session."""
    slots = max(1, or_minutes // BAR_MINUTES)
    window = [bar for bar in day_bars if bar["slot"] < slots]
    if len(window) < slots:
        return None
    high = max(bar["h"] for bar in window)
    low = min(bar["l"] for bar in window)
    if high <= low:
        return None
    return {
        "high": _round(high),
        "low": _round(low),
        "mid": _round((high + low) / 2),
        "minutes": slots * BAR_MINUTES,
        "bars": len(window),
        "opens_at": window[0]["start"],
    }


def entry_signal(
    day_bars: list[dict[str, Any]],
    or_range: dict[str, Any],
    or_minutes: int = DEFAULT_OR_MINUTES,
) -> dict[str, Any]:
    """First completed bar that closes above the opening-range high."""
    slots = max(1, or_minutes // BAR_MINUTES)
    for bar in day_bars:
        if bar["slot"] < slots:
            continue
        if bar["c"] > (or_range["high"] or 0):
            return {
                "state": "triggered",
                "price": _round(bar["c"]),
                "time": bar["start"],
                "slot": bar["slot"],
                "rule": "orb",
                "detail": f"first 5m close above the {or_range['minutes']}m range high {or_range['high']}",
            }
    last = day_bars[-1]
    finished = last["slot"] >= SESSION_BARS - 1
    return {
        "state": "expired" if finished else "waiting",
        "price": _round(last["c"]),
        "time": last["start"],
        "slot": last["slot"],
        "rule": "orb",
        "detail": (
            "session ended without a close above the range high"
            if finished
            else f"no 5m close above {or_range['high']} yet"
        ),
    }


def atr(day_bars: list[dict[str, Any]], length: int = 14) -> float | None:
    if len(day_bars) < 2:
        return None
    ranges = []
    for prev, cur in zip(day_bars, day_bars[1:]):
        ranges.append(max(cur["h"] - cur["l"], abs(cur["h"] - prev["c"]), abs(cur["l"] - prev["c"])))
    window = ranges[-length:]
    if not window:
        return None
    return sum(window) / len(window)


# ---------------------------------------------------------------- the plan


def plan_exit(
    entry: float,
    *,
    or_range: dict[str, Any] | None = None,
    stop_rule: str = "or_mid",
    stop_param: float | None = None,
    target_r: float = 2.0,
    atr_value: float | None = None,
    flat_by: str = DEFAULT_FLAT_BY,
) -> dict[str, Any]:
    """Stop and target fixed before the trade, exactly as the pack does."""
    rule = (stop_rule or "or_mid").lower()
    if rule == "or_mid" and or_range:
        stop = or_range["mid"]
    elif rule == "or_low" and or_range:
        stop = or_range["low"]
    elif rule == "or_high" and or_range:
        stop = or_range["high"]
    elif rule == "pct" and stop_param:
        stop = entry * (1 - stop_param / 100.0)
    elif rule == "atr" and atr_value and stop_param:
        stop = entry - stop_param * atr_value
    elif rule == "price" and stop_param:
        stop = stop_param
    else:
        raise DayTradeError(f"unknown stop rule {stop_rule!r} (or-mid, or-low, or-high, pct:N, atr:K, price:X)")

    stop = float(stop)
    risk = entry - stop
    if risk <= 0.01:
        raise DayTradeError("stop is above the entry; a long plan needs a stop below it")

    target = entry + max(0.1, float(target_r)) * risk
    return {
        "entry": _round(entry),
        "stop": _round(stop),
        "target": _round(target),
        "risk_per_share": _round(risk),
        "reward_per_share": _round(target - entry),
        "rr": _round((target - entry) / risk, 2),
        "stop_rule": rule,
        "target_r": _round(target_r, 2),
        "flat_by": flat_by,
        "side": "buy",
    }


def size_position(
    plan: dict[str, Any] | None,
    *,
    budget: float = DEFAULT_BUDGET,
    max_loss: float = DEFAULT_MAX_LOSS,
) -> dict[str, Any] | None:
    """Whole shares that keep the loss at the stop inside max_loss."""
    if not plan:
        return None
    entry = float(plan["entry"])
    risk = float(plan["risk_per_share"])
    if entry <= 0 or risk <= 0:
        return None
    by_risk = int(math.floor(max_loss / risk))
    by_cash = int(math.floor(budget / entry))
    shares = max(0, min(by_risk, by_cash))
    capital = shares * entry
    return {
        "shares": shares,
        "capital": _round(capital),
        "loss_at_stop": _round(shares * risk),
        "budget": _round(budget),
        "max_loss": _round(max_loss),
        "binding": "max loss" if by_risk <= by_cash else "budget",
        "notes": (
            [] if shares
            else ["Budget or max loss is too small for one share at this price."]
        ),
    }


def risk_check(
    plan: dict[str, Any] | None,
    sizing: dict[str, Any] | None,
    *,
    max_loss: float = DEFAULT_MAX_LOSS,
    daily_loss_limit: float = 3 * DEFAULT_MAX_LOSS,
    max_trades_per_day: int = 3,
    min_rr: float = 1.5,
    trades_today: int = 0,
    pnl_today: float = 0.0,
    entry_window: tuple[str, str] = ("09:30", "14:45"),
    entry_time: str | None = None,
) -> dict[str, Any]:
    """PASS or BLOCK with a reason for every limit, before any order exists."""
    checks: list[dict[str, Any]] = []

    def add(rule: str, ok: bool, detail: str) -> None:
        checks.append({"rule": rule, "ok": bool(ok), "detail": detail})

    if not plan or not sizing:
        return {
            "verdict": "BLOCK",
            "checks": [{"rule": "plan", "ok": False, "detail": "no triggered entry, so there is nothing to size"}],
        }

    add("max loss", sizing["loss_at_stop"] <= max_loss,
        f"loss at stop Rs {sizing['loss_at_stop']:.2f} vs limit Rs {max_loss:.2f}")
    add("daily loss limit", pnl_today > -daily_loss_limit,
        f"today's P&L Rs {pnl_today:.2f} vs limit -Rs {daily_loss_limit:.2f}")
    add("trades per day", trades_today < max_trades_per_day,
        f"{trades_today} taken, limit {max_trades_per_day}")
    add("reward to risk", (plan.get("rr") or 0) >= min_rr,
        f"{plan.get('rr')}R target vs {min_rr}R minimum")
    add("position size", sizing["shares"] > 0, f"{sizing['shares']} share(s) affordable")
    if entry_time:
        start, end = entry_window
        inside = start <= entry_time <= end
        add("entry window", inside, f"entry at {entry_time}, allowed {start}-{end}")

    blocked = [check for check in checks if not check["ok"]]
    return {
        "verdict": "BLOCK" if blocked else "PASS",
        "checks": checks,
        "reason": f"{blocked[0]['rule']}: {blocked[0]['detail']}" if blocked else "",
        "limits": {
            "max_loss": _round(max_loss),
            "daily_loss_limit": _round(daily_loss_limit),
            "max_trades_per_day": int(max_trades_per_day),
            "min_rr": min_rr,
            "trades_today": int(trades_today),
            "pnl_today": _round(pnl_today),
        },
        "source": "paper trade log (SQLite)",
    }


# ---------------------------------------------------------------- time machine


def _bar_shapes(pool: Iterable[dict[int, dict[str, Any]]]) -> dict[int, list[tuple[float, float, float]]]:
    """Per slot: (close/open - 1, high/open - 1, low/open - 1) from past sessions."""
    shapes: dict[int, list[tuple[float, float, float]]] = {}
    for session in pool:
        for bar in session.values():
            base = bar["o"]
            if base <= 0:
                continue
            shapes.setdefault(bar["slot"], []).append(
                (bar["c"] / base - 1.0, bar["h"] / base - 1.0, bar["l"] / base - 1.0)
            )
    return shapes


def simulate(
    pool: list[dict[int, dict[str, Any]]],
    entry: float,
    stop: float,
    target: float,
    *,
    entry_slot: int,
    replays: int = 10_000,
    seed: int = 19,
    window: int = 2,
) -> dict[str, Any]:
    """Replay the rest of the session from the stock's own past bars.

    Each five-minute bar is drawn from the same time of day (+/- `window` bars)
    across the pool's sessions, so the odds come from this stock's behaviour at
    this hour, not from a normal distribution.
    """
    shapes = _bar_shapes(pool)
    if not shapes or entry <= 0:
        raise DayTradeError(UNAVAILABLE)

    # One sample bag per slot, built once: at 10,000 replays this is the whole
    # difference between ~0.5s and ~70M list operations.
    bags: dict[int, list[tuple[float, float, float]]] = {}
    for slot in range(SESSION_BARS):
        bag: list[tuple[float, float, float]] = []
        for near in range(slot - window, slot + window + 1):
            bag.extend(shapes.get(near) or [])
        if bag:
            bags[slot] = bag

    replays = max(1, min(int(replays), MAX_REPLAYS))
    rng = random.Random(seed)
    target_first = stop_first = neither = 0

    for _ in range(replays):
        price = entry
        outcome = None
        for slot in range(entry_slot + 1, SESSION_BARS):
            samples = bags.get(slot)
            if not samples:
                continue
            close_r, high_r, low_r = samples[rng.randrange(len(samples))]
            high = price * (1.0 + high_r)
            low = price * (1.0 + low_r)
            if low <= stop:
                outcome = "stop"
                break
            if high >= target:
                outcome = "target"
                break
            price = price * (1.0 + close_r)
        if outcome == "target":
            target_first += 1
        elif outcome == "stop":
            stop_first += 1
        else:
            neither += 1

    def pct(count: int) -> float:
        return round(100.0 * count / replays, 1)

    return {
        "replays": replays,
        "seed": seed,
        "window": window,
        "sessions": len(pool),
        "bars_pooled": sum(len(session) for session in pool),
        "target_first_pct": pct(target_first),
        "stop_first_pct": pct(stop_first),
        "open_at_close_pct": pct(neither),
        "verdict": _odds_verdict(pct(target_first), pct(neither)),
    }


def _odds_verdict(target_pct: float, open_pct: float) -> str:
    decisive = 100.0 - open_pct
    if decisive < 30:
        return "mostly unfinished: the window rarely resolves inside the session"
    if target_pct >= decisive * 0.6:
        return "the target came first more often than not"
    if target_pct <= decisive * 0.4:
        return "the stop came first more often than not"
    return "close to a coin flip"


def opening_range_slots(
    slots: dict[int, dict[str, Any]],
    or_minutes: int = DEFAULT_OR_MINUTES,
) -> dict[str, Any] | None:
    need = max(1, or_minutes // BAR_MINUTES)
    window = [slots[k] for k in range(need) if k in slots]
    if len(window) < need:
        return None
    high = max(bar["h"] for bar in window)
    low = min(bar["l"] for bar in window)
    if high <= low:
        return None
    return {
        "high": _round(high),
        "low": _round(low),
        "mid": _round((high + low) / 2),
        "minutes": need * BAR_MINUTES,
        "bars": len(window),
        "opens_at": window[0]["start"],
    }


def history_replay(
    sessions_by_slot: dict[str, dict[int, dict[str, Any]]],
    plan: dict[str, Any],
    *,
    or_minutes: int = DEFAULT_OR_MINUTES,
) -> dict[str, Any]:
    """Run the same opening-range rule on every earlier usable session."""
    need = max(1, or_minutes // BAR_MINUTES)
    fired = wins = losses = open_ = 0
    for day in sorted(sessions_by_slot):
        slots = sessions_by_slot[day]
        if len(slots) < MIN_SESSION_BARS:
            continue
        or_range = opening_range_slots(slots, or_minutes)
        if not or_range:
            continue

        trigger = None
        for slot in range(need, SESSION_BARS):
            bar = slots.get(slot)
            if bar and bar["c"] > or_range["high"]:
                trigger = bar
                break
        if trigger is None:
            continue

        try:
            historical = plan_exit(
                float(trigger["c"]),
                or_range=or_range,
                stop_rule="or_mid",
                target_r=float(plan.get("target_r") or 2.0),
            )
        except DayTradeError:
            continue
        fired += 1
        outcome = "open"
        for slot in range(trigger["slot"] + 1, SESSION_BARS):
            bar = slots.get(slot)
            if bar is None:
                continue
            if bar["l"] <= historical["stop"]:
                outcome = "stop"
                break
            if bar["h"] >= historical["target"]:
                outcome = "target"
                break
        if outcome == "target":
            wins += 1
        elif outcome == "stop":
            losses += 1
        else:
            open_ += 1

    return {
        "fired": fired,
        "target_first": wins,
        "stop_first": losses,
        "open_at_close": open_,
        "hit_rate_pct": round(100.0 * wins / fired, 1) if fired else None,
    }


# ---------------------------------------------------------------- daily setups


def _sma(values: list[float], length: int) -> float | None:
    if len(values) < length:
        return None
    return sum(values[-length:]) / length


def rsi(closes: list[float], length: int = 14) -> float | None:
    """Wilder's RSI."""
    if len(closes) <= length:
        return None
    gains, losses = [], []
    for prev, cur in zip(closes, closes[1:]):
        change = cur - prev
        gains.append(max(change, 0.0))
        losses.append(max(-change, 0.0))
    avg_gain = sum(gains[:length]) / length
    avg_loss = sum(losses[:length]) / length
    for i in range(length, len(gains)):
        avg_gain = (avg_gain * (length - 1) + gains[i]) / length
        avg_loss = (avg_loss * (length - 1) + losses[i]) / length
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - 100.0 / (1.0 + rs)


def daily_setups(closes: list[float]) -> list[dict[str, Any]]:
    """Pre-market setups from daily closes, mirroring the pack's scanner rules."""
    setups: list[dict[str, Any]] = []
    if len(closes) < 21:
        return setups

    last = closes[-1]
    prior20 = closes[-21:-1]
    if prior20 and last > max(prior20):
        setups.append({"setup": "breakout_20d", "detail": f"closed above the 20-day range top {max(prior20):.2f}"})

    if len(closes) >= 16:
        run_window = closes[-15:-5]
        last5 = closes[-5:]
        if run_window and run_window[0] > 0 and last5 and min(last5) > 0:
            run_up = run_window[-1] / run_window[0] - 1.0
            tight = (max(last5) - min(last5)) / min(last5)
            if run_up > 0.10 and tight <= 0.05:
                setups.append(
                    {
                        "setup": "bull_flag",
                        "detail": f"up {run_up * 100:.1f}% in 10 sessions, last 5 inside {tight * 100:.1f}%",
                    }
                )

    ma20 = _sma(closes, 20)
    prev_ma20 = _sma(closes[:-1], 20)
    if ma20 and prev_ma20 and closes[-2] < prev_ma20 and last > ma20:
        setups.append({"setup": "reclaim_ma20", "detail": f"closed back above the 20-day average {ma20:.2f}"})

    value = rsi(closes)
    if value is not None:
        if value < 30:
            setups.append({"setup": "oversold", "detail": f"RSI 14 at {value:.1f}"})
        if len(closes) >= 2:
            previous = rsi(closes[:-1])
            if previous is not None and previous < 30 and last > closes[-2]:
                setups.append({"setup": "oversold_bounce", "detail": f"RSI was {previous:.1f}, closed up"})

    return setups


def scan_symbol(symbol: str, *, ssl_verify: str = "auto", use_cache: bool = True) -> dict[str, Any]:
    history = fetch_yahoo_history(symbol, "1y", "1d", ssl_verify, [], use_cache=use_cache)
    closes = [float(value) for value in history["Close"].dropna().tolist()]
    if len(closes) < 21:
        raise DayTradeError("not enough daily closes")
    change_pct = None
    if len(closes) >= 2 and closes[-2]:
        change_pct = round((closes[-1] / closes[-2] - 1.0) * 100.0, 2)
    return {
        "symbol": symbol,
        "ticker": symbol.rsplit(".", 1)[0],
        "price": _round(closes[-1]),
        "change_pct": change_pct,
        "rsi": _round(rsi(closes), 1),
        "setups": daily_setups(closes),
    }


def scan_daily_setups(
    symbols: Iterable[str],
    *,
    limit: int = 25,
    ssl_verify: str = "auto",
    use_cache: bool = True,
    only_with_setups: bool = True,
) -> dict[str, Any]:
    from concurrent.futures import ThreadPoolExecutor

    wanted = [s.strip().upper() for s in symbols if s and s.strip()][: max(1, limit)]
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            executor.submit(scan_symbol, symbol, ssl_verify=ssl_verify, use_cache=use_cache): symbol
            for symbol in wanted
        }
        for future, symbol in futures.items():
            try:
                rows.append(future.result())
            except Exception as exc:  # noqa: BLE001 - one bad symbol must not sink the scan
                errors.append({"symbol": symbol, "error": str(exc)[:160]})

    if only_with_setups:
        rows = [row for row in rows if row["setups"]]
    rows.sort(key=lambda row: (len(row["setups"]), row["symbol"]), reverse=True)
    return {"scanned": len(wanted), "hits": len(rows), "results": rows, "errors": errors}


# ---------------------------------------------------------------- the whole pre-trade stack


def build_day_trade_plan(
    query: str,
    *,
    budget: float = DEFAULT_BUDGET,
    max_loss: float = DEFAULT_MAX_LOSS,
    stop_rule: str = "or_mid",
    target_r: float = 2.0,
    or_minutes: int = DEFAULT_OR_MINUTES,
    daily_loss_limit: float | None = None,
    max_trades_per_day: int = 3,
    flat_by: str = DEFAULT_FLAT_BY,
    replays: int = 10_000,
    seed: int = 19,
    window: int = 2,
    ssl_verify: str = "auto",
    use_cache: bool = True,
) -> dict[str, Any]:
    """Setups -> opening range -> entry -> stop/target -> odds -> size -> risk."""
    cleaned = (query or "").strip()
    if not cleaned:
        raise DayTradeError("a symbol is required")

    warnings: list[str] = []
    candidates = symbol_candidates(cleaned, ssl_verify=ssl_verify, warnings=warnings, use_cache=use_cache)
    if not candidates:
        raise DayTradeError(f"could not resolve {cleaned!r} to an NSE/BSE symbol")

    symbol = candidates[0]
    intraday = None
    for candidate in candidates[:3]:
        try:
            intraday = fetch_yahoo_history(candidate, "1mo", "5m", ssl_verify, warnings, use_cache=use_cache)
            symbol = candidate
            break
        except Exception:  # noqa: BLE001 - try the next candidate symbol
            continue
    if intraday is None or intraday.empty:
        raise DayTradeError(f"no 5-minute history available for {cleaned!r}")

    bars = parse_bars(intraday)
    sessions = split_sessions(bars)
    if not sessions:
        raise DayTradeError("5-minute bars did not land inside NSE hours")

    # The newest session may still be inside its first 15 minutes; fall back to
    # the latest one that actually has a complete opening range.
    session_date: str | None = None
    day_bars: list[dict[str, Any]] = []
    or_range: dict[str, Any] | None = None
    for day in sorted(sessions, reverse=True):
        candidate_range = opening_range(sessions[day], or_minutes)
        if candidate_range:
            session_date, day_bars, or_range = day, sessions[day], candidate_range
            break
    if or_range is None or session_date is None:
        raise DayTradeError(f"the {or_minutes:g}-minute opening range is incomplete")

    signal = entry_signal(day_bars, or_range, or_minutes)
    plan = None
    if signal["state"] == "triggered":
        plan = plan_exit(
            float(signal["price"]),
            or_range=or_range,
            stop_rule=stop_rule,
            stop_param=None,
            target_r=target_r,
            atr_value=atr(day_bars),
            flat_by=flat_by,
        )

    by_slot = slot_sessions(bars)
    pool = usable_sessions(by_slot, before=session_date)
    time_machine: dict[str, Any] = {"available": False, "reason": UNAVAILABLE}
    if plan and pool:
        try:
            time_machine = {"available": True, **simulate(
                pool,
                float(plan["entry"]),
                float(plan["stop"]),
                float(plan["target"]),
                entry_slot=int(signal["slot"]),
                replays=replays,
                seed=seed,
                window=window,
            )}
            time_machine["history"] = history_replay(by_slot, plan, or_minutes=or_minutes)
        except DayTradeError as exc:
            time_machine = {"available": False, "reason": str(exc)}

    sizing = size_position(plan, budget=budget, max_loss=max_loss)
    # Daily-loss and trades-per-day come from the paper trade log, so a PASS
    # reflects trades actually taken today instead of a hardcoded zero.
    paper = paper_trade_stats()
    loss_limit = daily_loss_limit if daily_loss_limit is not None else 3 * max_loss
    risk = risk_check(
        plan,
        sizing,
        max_loss=max_loss,
        daily_loss_limit=loss_limit,
        max_trades_per_day=max_trades_per_day,
        trades_today=paper["trades_today"],
        pnl_today=paper["realized_pnl_today"],
        entry_time=signal["time"] if plan else None,
    )

    try:
        daily = fetch_yahoo_history(symbol, "1y", "1d", ssl_verify, warnings, use_cache=use_cache)
        closes = [float(value) for value in daily["Close"].dropna().tolist()]
        setups = daily_setups(closes)
    except Exception:  # noqa: BLE001 - setups are a bonus, not the plan
        setups = []

    now = dt.datetime.now(IST)
    return {
        "symbol": symbol,
        "session_date": session_date,
        "market_open": session_date == now.date().isoformat() and now.time() < dt.time(15, 30),
        "session_bars": len(day_bars),
        "session_complete": len(day_bars) >= MIN_SESSION_BARS,
        "last_price": _round(day_bars[-1]["c"]),
        "daily_setups": setups,
        "opening_range": or_range,
        "entry": signal,
        "plan": plan,
        "time_machine": time_machine,
        "sizing": sizing,
        "risk": risk,
        "paper": {
            **paper,
            "daily_loss_limit": _round(loss_limit),
            "max_trades_per_day": max_trades_per_day,
        },
        "notes": [
            "Plan only: this app has no order path and cannot place a trade.",
            "A stop is a plan, not a guarantee; gaps and halts can fill past it.",
            f"Flat by {flat_by} IST, before the 15:30 close.",
        ]
        + ([f"Resolved {cleaned!r} to {symbol}."] if cleaned.upper() != symbol else []),
        "warnings": warnings[:4],
        "attribution": "Method ported from day-trader-skill (MIT, github.com/anshgoyal1/day-trader-skill).",
    }
