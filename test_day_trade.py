"""Offline checks for the day-trade engine (synthetic bars, no network)."""

from __future__ import annotations

import datetime as dt
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

import cache_db
import day_trade as dts
import stock_analyzer as sa


DAY = "2026-12-04"


def bar(slot: int, close: float, *, high: float | None = None, low: float | None = None, open_: float | None = None,
        day: str = DAY) -> dict:
    minutes = dts.SESSION_START_MIN + slot * dts.BAR_MINUTES
    open_ = close if open_ is None else open_
    return {
        "date": day,
        "slot": slot,
        "start": f"{minutes // 60:02d}:{minutes % 60:02d}",
        "o": open_,
        "h": max(open_, close) if high is None else high,
        "l": min(open_, close) if low is None else low,
        "c": close,
        "v": 1000.0,
    }


def flat_session(day: str, close: float = 100.0, spread: float = 0.4) -> list[dict]:
    return [bar(slot, close, high=close + spread, low=close - spread, day=day) for slot in range(dts.SESSION_BARS)]


class ParseBarsTest(unittest.TestCase):
    def test_keeps_only_complete_nse_session_bars(self):
        index = [
            dt.datetime(2026, 12, 4, 8, 0),    # pre-open
            dt.datetime(2026, 12, 4, 9, 15),
            dt.datetime(2026, 12, 4, 15, 25),
            dt.datetime(2026, 12, 4, 15, 30),  # after the close
        ]
        frame = pd.DataFrame(
            {"Open": [100, 101, 102, 103], "High": [101, 102, 103, 104],
             "Low": [99, 100, 101, 102], "Close": [100, 101, 102, 103], "Volume": [1, 1, 1, 1]},
            index=index,
        )
        bars = dts.parse_bars(frame)
        self.assertEqual([b["slot"] for b in bars], [0, 74])

    def test_drops_bars_without_a_close(self):
        frame = pd.DataFrame(
            {"Open": [100.0, 101.0], "High": [101.0, 102.0], "Low": [99.0, 100.0],
             "Close": [100.0, None], "Volume": [1.0, 1.0]},
            index=[dt.datetime(2026, 12, 4, 9, 15), dt.datetime(2026, 12, 4, 9, 20)],
        )
        self.assertEqual(len(dts.parse_bars(frame)), 1)


class OpeningRangeTest(unittest.TestCase):
    def setUp(self):
        self.bars = [
            bar(0, 100.0, high=102.0, low=99.0),
            bar(1, 100.5, high=101.8, low=99.4),
            bar(2, 101.0, high=101.5, low=99.9),
        ] + [bar(slot, 101.2) for slot in range(3, 12)]

    def test_range_from_first_three_bars(self):
        or_range = dts.opening_range(self.bars)
        self.assertEqual(or_range["high"], 102.0)
        self.assertEqual(or_range["low"], 99.0)
        self.assertEqual(or_range["mid"], 100.5)
        self.assertEqual(or_range["bars"], 3)

    def test_incomplete_range_is_none(self):
        self.assertIsNone(dts.opening_range(self.bars[:2]))

    def test_waiting_until_a_close_above_the_high(self):
        signal = dts.entry_signal(self.bars, dts.opening_range(self.bars))
        self.assertEqual(signal["state"], "waiting")

    def test_triggers_on_first_close_above_the_high(self):
        bars = self.bars + [bar(12, 102.6), bar(13, 103.4)]
        signal = dts.entry_signal(bars, dts.opening_range(bars))
        self.assertEqual(signal["state"], "triggered")
        self.assertEqual(signal["price"], 102.6)
        self.assertEqual(signal["time"], "10:15")

    def test_expires_when_the_session_ends_quietly(self):
        bars = [bar(slot, 100.0, high=101.0, low=99.0) for slot in range(dts.SESSION_BARS)]
        self.assertEqual(dts.entry_signal(bars, dts.opening_range(bars))["state"], "expired")


class PlanTest(unittest.TestCase):
    def test_or_mid_stop_and_two_r_target(self):
        plan = dts.plan_exit(103.0, or_range={"high": 102.0, "low": 99.0, "mid": 100.5}, target_r=2.0)
        self.assertEqual(plan["stop"], 100.5)
        self.assertEqual(plan["risk_per_share"], 2.5)
        self.assertEqual(plan["target"], 108.0)
        self.assertEqual(plan["rr"], 2.0)

    def test_stop_above_entry_is_rejected(self):
        with self.assertRaises(dts.DayTradeError):
            dts.plan_exit(100.0, or_range={"low": 99.0, "mid": 101.0, "high": 104.0})

    def test_atr_and_percent_stops(self):
        atr_plan = dts.plan_exit(100.0, stop_rule="atr", stop_param=2, atr_value=1.5)
        self.assertEqual(atr_plan["stop"], 97.0)
        pct_plan = dts.plan_exit(100.0, stop_rule="pct", stop_param=1.0)
        self.assertEqual(pct_plan["stop"], 99.0)


class SizingTest(unittest.TestCase):
    plan = {"entry": 100.0, "stop": 99.0, "risk_per_share": 1.0, "target": 102.0, "rr": 2.0}

    def test_risk_cap_binds(self):
        sizing = dts.size_position(self.plan, budget=100_000, max_loss=500)
        self.assertEqual(sizing["shares"], 500)
        self.assertEqual(sizing["loss_at_stop"], 500.0)
        self.assertEqual(sizing["binding"], "max loss")

    def test_budget_binds_when_it_is_the_smaller_number(self):
        sizing = dts.size_position(self.plan, budget=10_000, max_loss=500)
        self.assertEqual(sizing["shares"], 100)
        self.assertEqual(sizing["binding"], "budget")

    def test_too_small_for_one_share(self):
        sizing = dts.size_position(self.plan, budget=50, max_loss=500)
        self.assertEqual(sizing["shares"], 0)
        self.assertTrue(sizing["notes"])


class RiskTest(unittest.TestCase):
    plan = {"entry": 100.0, "stop": 99.0, "risk_per_share": 1.0, "target": 103.0, "rr": 3.0}
    sizing = {"shares": 100, "capital": 10_000.0, "loss_at_stop": 100.0}

    def test_pass_when_every_limit_holds(self):
        result = dts.risk_check(self.plan, self.sizing, max_loss=200, entry_time="10:15")
        self.assertEqual(result["verdict"], "PASS")

    def test_block_when_the_stop_loss_breaks_the_limit(self):
        result = dts.risk_check(self.plan, self.sizing, max_loss=50, entry_time="10:15")
        self.assertEqual(result["verdict"], "BLOCK")
        self.assertIn("max loss", result["reason"])

    def test_block_outside_the_entry_window(self):
        result = dts.risk_check(self.plan, self.sizing, max_loss=200, entry_time="15:20")
        self.assertEqual(result["verdict"], "BLOCK")

    def test_block_without_a_plan(self):
        self.assertEqual(dts.risk_check(None, None)["verdict"], "BLOCK")

    def test_block_when_the_daily_loss_limit_is_hit(self):
        result = dts.risk_check(
            self.plan, self.sizing, max_loss=200, daily_loss_limit=100, pnl_today=-100.0, entry_time="10:15"
        )
        self.assertEqual(result["verdict"], "BLOCK")
        self.assertIn("daily loss", result["reason"])

    def test_block_when_trades_per_day_is_reached(self):
        result = dts.risk_check(
            self.plan, self.sizing, max_loss=200, max_trades_per_day=2, trades_today=2, entry_time="10:15"
        )
        self.assertEqual(result["verdict"], "BLOCK")
        self.assertIn("trades per day", result["reason"])

    def test_limits_are_reported_back(self):
        result = dts.risk_check(self.plan, self.sizing, max_loss=200, trades_today=1, pnl_today=-50.0)
        self.assertEqual(result["limits"]["trades_today"], 1)
        self.assertEqual(result["limits"]["pnl_today"], -50.0)


class PaperLogTest(unittest.TestCase):
    """The log the daily-loss and trades-per-day checks read from."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sa-paper-")
        self.previous = os.environ.get("STOCK_ANALYZER_CACHE_DB")
        os.environ["STOCK_ANALYZER_CACHE_DB"] = os.path.join(self.tmp, "paper.db")

    def tearDown(self):
        if self.previous is None:
            os.environ.pop("STOCK_ANALYZER_CACHE_DB", None)
        else:
            os.environ["STOCK_ANALYZER_CACHE_DB"] = self.previous
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_open_trade_shows_up_in_todays_stats(self):
        trade = cache_db.record_paper_trade("TCS.NS", 10, 100.0, 98.0, 104.0)
        self.assertEqual(trade["status"], "open")
        stats = cache_db.paper_trade_stats()
        self.assertEqual(stats["trades_today"], 1)
        self.assertEqual(stats["open_trades"], 1)
        self.assertEqual(stats["open_capital"], 1000.0)
        self.assertEqual(stats["realized_pnl_today"], 0.0)

    def test_closing_books_the_pnl_for_today(self):
        trade = cache_db.record_paper_trade("TCS.NS", 10, 100.0, 98.0, 104.0)
        closed = cache_db.close_paper_trade(trade["id"], 103.0)
        self.assertEqual(closed["status"], "closed")
        self.assertEqual(closed["pnl"], 30.0)
        stats = cache_db.paper_trade_stats()
        self.assertEqual(stats["realized_pnl_today"], 30.0)
        self.assertEqual(stats["open_trades"], 0)

    def test_losses_are_negative(self):
        trade = cache_db.record_paper_trade("TCS.NS", 10, 100.0, 98.0)
        closed = cache_db.close_paper_trade(trade["id"], 98.0)
        self.assertEqual(closed["pnl"], -20.0)
        self.assertEqual(cache_db.paper_trade_stats()["realized_pnl_today"], -20.0)

    def test_log_rejects_impossible_trades(self):
        with self.assertRaises(ValueError):
            cache_db.record_paper_trade("TCS.NS", 10, 100.0, 101.0)  # stop above entry
        with self.assertRaises(ValueError):
            cache_db.record_paper_trade("TCS.NS", 0, 100.0, 99.0)
        with self.assertRaises(ValueError):
            cache_db.record_paper_trade("", 10, 100.0, 99.0)

    def test_a_trade_cannot_be_closed_twice(self):
        trade = cache_db.record_paper_trade("TCS.NS", 5, 100.0, 99.0)
        cache_db.close_paper_trade(trade["id"], 98.0)
        with self.assertRaises(ValueError):
            cache_db.close_paper_trade(trade["id"], 105.0)


class FundamentalsCachingTest(unittest.TestCase):
    """An empty fundamentals fetch froze the panel for six hours once it was cached."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sa-fund-")
        self.previous = os.environ.get("STOCK_ANALYZER_CACHE_DB")
        os.environ["STOCK_ANALYZER_CACHE_DB"] = os.path.join(self.tmp, "fund.db")

    def tearDown(self):
        if self.previous is None:
            os.environ.pop("STOCK_ANALYZER_CACHE_DB", None)
        else:
            os.environ["STOCK_ANALYZER_CACHE_DB"] = self.previous
        shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def _ticker() -> mock.Mock:
        ticker = mock.Mock()
        ticker.ticker = "FAKE.NS"
        ticker.info = {}
        return ticker

    def test_all_empty_fundamentals_are_not_cached(self):
        with mock.patch.object(sa, "tickertape_fundamentals", side_effect=RuntimeError("HTTP 503")):
            _, _, fund = sa.extract_fundamentals("FAKE.NS", self._ticker())

        self.assertTrue(all(value is None for value in fund.values()))
        cached, _ = cache_db.cache_get(
            "fundamentals", sa.FUNDAMENTALS_CACHE_PREFIX + "FAKE.NS"
        )
        self.assertIsNone(cached)

    def test_a_full_fetch_is_still_cached(self):
        source = {
            "company_name": "Fake Ltd",
            "currency": "INR",
            "fundamentals": {
                "market_cap": 1e10,
                "trailing_pe": 20.0,
                "return_on_equity": 0.2,
                "dividend_yield": 0.45,
            },
        }
        with mock.patch.object(sa, "tickertape_fundamentals", return_value=source):
            name, currency, fund = sa.extract_fundamentals("FAKE.NS", self._ticker())

        self.assertEqual(name, "Fake Ltd")
        self.assertEqual(currency, "INR")
        self.assertEqual(fund["trailing_pe"], 20.0)
        cached, _ = cache_db.cache_get(
            "fundamentals", sa.FUNDAMENTALS_CACHE_PREFIX + "FAKE.NS"
        )
        self.assertIsNotNone(cached)
        self.assertEqual(cached["fundamentals"]["return_on_equity"], 0.2)


class TickertapeSidTest(unittest.TestCase):
    """Tickertape's search refuses text under three characters, so LT needs a name."""

    @staticmethod
    def _response(payload: dict) -> mock.Mock:
        response = mock.Mock()
        response.status_code = 200
        response.json.return_value = payload
        return response

    def test_a_two_letter_ticker_is_searched_by_company_name(self):
        payload = {"data": {"stocks": [{"ticker": "LT", "sid": "LART"}]}}
        with mock.patch.object(sa, "tickertape_get", return_value=self._response(payload)) as get:
            sid = sa.tickertape_sid("LT.NS", "auto", [])

        self.assertEqual(sid, "LART")
        self.assertEqual(get.call_args[0][1]["text"], "Larsen")

    def test_a_three_letter_ticker_is_still_searched_directly(self):
        payload = {"data": {"stocks": [{"ticker": "BEL", "sid": "BAEL"}]}}
        with mock.patch.object(sa, "tickertape_get", return_value=self._response(payload)) as get:
            sid = sa.tickertape_sid("BEL.NS", "auto", [])

        self.assertEqual(sid, "BAEL")
        self.assertEqual(get.call_args[0][1]["text"], "BEL")


class TradingViewFundamentalsTest(unittest.TestCase):
    """Tickertape has no consensus estimates, so these come from TradingView."""

    ROW = {
        "name": "RELIANCE",
        "close": 1333.0,
        "market_cap_basic": 18147134882812.0,
        "price_earnings_ttm": 21.97,
        "price_book_fq": 1.91,
        "dividends_yield": 0.4489,
        "return_on_equity": 9.01473581587147,
        "return_on_assets": 3.80669446930548,
        "debt_to_equity": 0.42918284971262305,
        "current_ratio": 1.13495151528144,
        "net_margin": 6.84801836146295,
        "operating_margin": 11.2129524375059,
        "total_revenue_yoy_growth_fy": 9.654971853513636,
        "book_value_per_share_fq": 697.85266,
        "earnings_per_share_diluted_ttm": 60.675,
        "earnings_per_share_forecast_next_fy": 69.518182,
    }

    def test_estimates_are_rebased_into_the_panels_units(self):
        with mock.patch.object(sa, "tradingview_scan", return_value={"NSE:RELIANCE": self.ROW}):
            source = sa.tradingview_fundamentals("RELIANCE.NS", "auto", [])

        fund = source["fundamentals"]
        # The multiple is derived by the caller from the panel's own close, not here.
        self.assertNotIn("forward_pe", fund)
        self.assertAlmostEqual(fund["eps_forward"], 69.518182, places=4)
        self.assertAlmostEqual(fund["return_on_equity"], 0.0901473582, places=6)
        self.assertAlmostEqual(fund["debt_to_equity"], 42.91828497, places=4)
        self.assertAlmostEqual(fund["profit_margin"], 0.06848018, places=6)
        self.assertAlmostEqual(fund["dividend_yield"], 0.4489, places=4)  # already a percent

    def test_a_bse_listing_falls_back_to_its_other_exchange(self):
        asked = []

        def scan(tickers, columns, ssl_verify, warnings):
            asked.append(tickers[0])
            # Only the NSE row exists, so the BSE-quoted symbol has to try both.
            return {tickers[0]: self.ROW} if tickers[0] == "NSE:RESPONIND" else {}

        with mock.patch.object(sa, "tradingview_scan", side_effect=scan):
            source = sa.tradingview_fundamentals("RESPONIND.BO", "auto", [])

        self.assertEqual(asked, ["BSE:RESPONIND", "NSE:RESPONIND"])
        self.assertIsNotNone(source)
        self.assertIn("eps_forward", source["fundamentals"])

    def test_the_still_open_fiscal_year_eps_and_its_year_are_parsed(self):
        # "This Year" is FY2027E in December, the same year TradingView's next-FY estimate
        # covers; "Next Year" is FY2028E and must not be used. The year comes from the
        # estimate column header so the panel can name it.
        page = (
            '<th title="FY 2027 analyst estimate">FY 2027E</th>'
            '<th title="FY 2028 analyst estimate">FY 2028E</th>'
            '<div class="text-base">EPS This Year</div> <div class="mt-1 flex">'
            '<div class="flex items-baseline text-2xl font-semibold text-gray-800">68.73 '
            "<!--[0--><div class=\"ml-2\">from 32.40</div>"
            '<div class="text-base">EPS Next Year</div> <div class="mt-1 flex">'
            '<div class="flex items-baseline text-2xl font-semibold text-gray-800">73.30 '
            "<!--[0--><div class=\"ml-2\">from 68.73</div>"
        )
        response = mock.Mock(status_code=200, text=page)
        with mock.patch.object(sa.requests, "get", return_value=response):
            estimate = sa.stockanalysis_forward_estimate("RELIANCE.NS", "auto", [])

        self.assertAlmostEqual(estimate["eps"], 68.73, places=2)
        self.assertEqual(estimate["period"], "FY2027E")

    def test_a_bse_page_that_404s_falls_back_to_the_nse_page(self):
        page = (
            '<th title="FY 2027 analyst estimate">FY 2027E</th>'
            '<div class="text-base">EPS This Year</div> <div class="mt-1 flex">'
            '<div class="flex items-baseline text-2xl font-semibold text-gray-800">4.12 '
            "<!--[0--><div class=\"ml-2\">from 3.67</div>"
        )
        asked = []

        def get(url, **kwargs):
            asked.append(url)
            if "/BSE/" in url:
                return mock.Mock(status_code=404, text="")
            return mock.Mock(status_code=200, text=page)

        with mock.patch.object(sa.requests, "get", side_effect=get):
            estimate = sa.stockanalysis_forward_estimate("RESPONIND.BO", "auto", [])

        self.assertEqual([u.split("/quote/")[1].split("/")[0] for u in asked], ["BSE", "NSE"])
        self.assertAlmostEqual(estimate["eps"], 4.12, places=2)
        self.assertEqual(estimate["period"], "FY2027E")

    def test_a_company_without_a_forecast_page_is_reported_not_raised(self):
        # RESPONIND has no /forecast/ page on either exchange, so there is nothing to read.
        with mock.patch.object(
            sa.requests, "get", return_value=mock.Mock(status_code=404, text="")
        ):
            warnings: list[str] = []
            estimate = sa.stockanalysis_forward_estimate("RESPONIND.BO", "auto", warnings)

        self.assertIsNone(estimate)
        self.assertTrue(any("no forecast" in w for w in warnings))

    def test_the_estimate_currency_comes_from_the_pages_currency_block(self):
        # The embedded payload separates the listing's currencies from the one the
        # forecast table uses; INFY's NSE page says financial:"USD" over an INR quote.
        page = (
            'curr:{main:"INR",price:"INR",dividend:"INR",financial:"USD"}'
            '<div class="text-base">EPS This Year</div> <div class="mt-1 flex">'
            '<div class="flex items-baseline text-2xl font-semibold text-gray-800">0.86 '
            "<!--[0--><div class=\"ml-2\">from 0.83</div>"
        )
        response = mock.Mock(status_code=200, text=page)
        with mock.patch.object(sa.requests, "get", return_value=response):
            estimate = sa.stockanalysis_forward_estimate("INFY.NS", "auto", [])

        self.assertEqual(estimate["currency"], "USD")
        self.assertAlmostEqual(estimate["eps"], 0.86, places=2)

    def test_a_dollar_estimate_is_blanked_instead_of_divided_by_a_rupee_price(self):
        # 0.86 is INFY's FY2027E EPS in USD. Dividing it by a ~1,254 rupee close is what
        # produced a 1,461 forward PE, so both tiles stay blank and carry the reason.
        tickertape = {
            "company_name": "Infosys",
            "currency": "INR",
            "fundamentals": {"trailing_pe": 16.1, "eps_trailing": 71.89},
        }
        warnings: list[str] = []
        with mock.patch.object(sa, "tickertape_fundamentals", return_value=tickertape), \
                mock.patch.object(sa, "tradingview_fundamentals", return_value=None), \
                mock.patch.object(
                    sa,
                    "stockanalysis_forward_estimate",
                    return_value={"eps": 0.86, "period": "FY2027E", "currency": "USD"},
                ):
            _, _, fund = sa.extract_fundamentals(
                "INFY.NS", None, ssl_verify="auto", warnings=warnings, use_cache=False,
                price=1254.6,
            )

        self.assertIsNone(fund["eps_forward"])
        self.assertIsNone(fund["forward_pe"])
        self.assertEqual(fund["eps_forward_note"], "USD estimate, quote in INR")
        self.assertTrue(any("in USD while the quote is in INR" in w for w in warnings))

    def test_an_estimate_in_the_quote_currency_is_still_used(self):
        tickertape = {
            "company_name": "TCS",
            "currency": "INR",
            "fundamentals": {"trailing_pe": 18.7},
        }
        with mock.patch.object(sa, "tickertape_fundamentals", return_value=tickertape), \
                mock.patch.object(sa, "tradingview_fundamentals", return_value=None), \
                mock.patch.object(
                    sa,
                    "stockanalysis_forward_estimate",
                    return_value={"eps": 153.92, "period": "FY2027E", "currency": "INR"},
                ):
            _, _, fund = sa.extract_fundamentals(
                "TCS.NS", None, use_cache=False, price=2691.8
            )

        self.assertAlmostEqual(fund["eps_forward"], 153.92, places=2)
        self.assertAlmostEqual(fund["forward_pe"], 2691.8 / 153.92, places=4)
        self.assertIsNone(fund["eps_forward_note"])

    def test_a_missing_estimate_falls_to_stockanalysis_and_the_price_sets_pe(self):
        tickertape = {
            "company_name": "Reliance",
            "currency": "INR",
            "fundamentals": {"trailing_pe": 21.9},
        }
        with mock.patch.object(sa, "tickertape_fundamentals", return_value=tickertape), \
                mock.patch.object(sa, "tradingview_fundamentals", return_value=None), \
                mock.patch.object(
                    sa,
                    "stockanalysis_forward_estimate",
                    return_value={"eps": 68.73, "period": "FY2027E"},
                ):
            _, _, fund = sa.extract_fundamentals(
                "RELIANCE.NS", None, use_cache=False, price=1333.0
            )

        self.assertAlmostEqual(fund["eps_forward"], 68.73, places=2)
        self.assertAlmostEqual(fund["forward_pe"], 1333.0 / 68.73, places=4)
        self.assertEqual(fund["eps_forward_period"], "FY2027E")

    def _tickertape_payload(self, ratios):
        payload = {"data": {"slug": "indusind-bank-INBK", "info": {"name": "IndusInd Bank"},
                            "ratios": ratios}}
        response = mock.Mock(status_code=200)
        response.json.return_value = payload
        return response

    def test_the_ttm_eps_comes_from_tickertapes_ttm_multiple(self):
        # ratios.eps is the last fiscal year's EPS (11.41, the post-derivatives-loss year)
        # while ttmPe is a TTM multiple, so the TTM EPS is the payload's own price over it.
        ratios = {
            "lastPrice": 932.0,
            "ttmPe": 24.198330875743135,
            "pe": 81.65188472170372,
            "eps": 11.415254891536161,
            "bps": 843.78,
        }
        with mock.patch.object(sa, "tickertape_sid", return_value="INBK"), \
                mock.patch.object(sa, "tickertape_get", return_value=self._tickertape_payload(ratios)), \
                mock.patch.object(sa, "tickertape_statement_ratios", return_value={}):
            source = sa.tickertape_fundamentals("INDUSINDBK.NS", "auto", [])

        self.assertAlmostEqual(source["fundamentals"]["eps_trailing"], 932.0 / 24.198330875743135, places=4)
        self.assertAlmostEqual(source["fundamentals"]["trailing_pe"], 24.198330875743135, places=6)

    def test_a_payload_without_a_ttm_multiple_keeps_the_fiscal_year_eps(self):
        ratios = {"pe": 81.65188472170372, "eps": 11.415254891536161}
        with mock.patch.object(sa, "tickertape_sid", return_value="INBK"), \
                mock.patch.object(sa, "tickertape_get", return_value=self._tickertape_payload(ratios)), \
                mock.patch.object(sa, "tickertape_statement_ratios", return_value={}):
            source = sa.tickertape_fundamentals("INDUSINDBK.NS", "auto", [])

        self.assertAlmostEqual(source["fundamentals"]["eps_trailing"], 11.415254891536161, places=6)
        self.assertAlmostEqual(source["fundamentals"]["trailing_pe"], 81.65188472170372, places=6)

    def test_the_trailing_eps_is_kept_and_its_multiple_is_rebuilt_from_the_close(self):
        # Tickertape's own 24.2 multiple was struck on its 932 snapshot price; the panel
        # shows 942.45, so the multiple has to be the close over the EPS tile beside it.
        tickertape = {
            "company_name": "IndusInd Bank",
            "currency": "INR",
            "fundamentals": {"trailing_pe": 24.198330875743135, "eps_trailing": 38.515},
        }
        with mock.patch.object(sa, "tickertape_fundamentals", return_value=tickertape), \
                mock.patch.object(sa, "tradingview_fundamentals", return_value=None), \
                mock.patch.object(sa, "stockanalysis_forward_estimate", return_value=None):
            _, _, fund = sa.extract_fundamentals(
                "INDUSINDBK.NS", None, use_cache=False, price=942.45
            )

        self.assertAlmostEqual(fund["eps_trailing"], 38.515, places=6)
        self.assertAlmostEqual(fund["trailing_pe"], 942.45 / 38.515, places=4)

    def test_tradingviews_ttm_eps_replaces_tickertapes_lower_basis(self):
        # COFORGE: Tickertape's TTM window gives 44.44, TradingView 50.95 and Yahoo 50.97.
        tickertape = {
            "company_name": "Coforge",
            "currency": "INR",
            "fundamentals": {"trailing_pe": 50.675, "eps_trailing": 44.44},
        }
        estimates = {
            "company_name": "",
            "currency": "INR",
            "fundamentals": {"trailing_pe": 44.56, "eps_trailing": 50.95},
        }
        with mock.patch.object(sa, "tickertape_fundamentals", return_value=tickertape), \
                mock.patch.object(sa, "tradingview_fundamentals", return_value=estimates), \
                mock.patch.object(sa, "stockanalysis_forward_estimate", return_value=None):
            _, _, fund = sa.extract_fundamentals(
                "COFORGE.NS", None, use_cache=False, price=2252.0
            )

        self.assertAlmostEqual(fund["eps_trailing"], 50.95, places=6)
        self.assertAlmostEqual(fund["trailing_pe"], 2252.0 / 50.95, places=4)

    def test_without_a_close_the_sources_own_trailing_multiple_is_kept(self):
        tickertape = {
            "company_name": "Fake Ltd",
            "currency": "INR",
            "fundamentals": {"trailing_pe": 20.0, "eps_trailing": 10.0},
        }
        with mock.patch.object(sa, "tickertape_fundamentals", return_value=tickertape), \
                mock.patch.object(sa, "tradingview_fundamentals", return_value=None), \
                mock.patch.object(sa, "stockanalysis_forward_estimate", return_value=None):
            _, _, fund = sa.extract_fundamentals("FAKE.NS", None, use_cache=False)

        self.assertEqual(fund["trailing_pe"], 20.0)

    def test_the_trailing_multiple_needs_a_price_and_a_profit(self):
        self.assertAlmostEqual(sa.trailing_pe_from(2266.0, 44.44), 2266.0 / 44.44)
        self.assertIsNone(sa.trailing_pe_from(2266.0, None))
        self.assertIsNone(sa.trailing_pe_from(None, 44.44))
        self.assertIsNone(sa.trailing_pe_from(2266.0, -8.12))

    def test_bharatstock_fills_the_ttm_eps_when_tradingview_is_refused(self):
        # On Render TradingView answers 403, so BharatStock supplies the TTM earnings:
        # its four-quarter basis gives COFORGE about 50.95, not Tickertape's 44.44.
        tickertape = {
            "company_name": "Coforge",
            "currency": "INR",
            "fundamentals": {"trailing_pe": 50.675, "eps_trailing": 44.44},
        }
        with mock.patch.object(sa, "tickertape_fundamentals", return_value=tickertape), \
                mock.patch.object(sa, "tradingview_fundamentals", return_value=None), \
                mock.patch.object(sa, "bharatstock_ttm_eps", return_value=50.95), \
                mock.patch.object(sa, "stockanalysis_forward_estimate", return_value=None):
            _, _, fund = sa.extract_fundamentals(
                "COFORGE.NS", None, use_cache=False, price=2252.0
            )

        self.assertAlmostEqual(fund["eps_trailing"], 50.95, places=6)
        self.assertAlmostEqual(fund["trailing_pe"], 2252.0 / 50.95, places=4)

    def test_bharatstock_prefers_diluted_eps_and_charges_one_request(self):
        response = mock.Mock(status_code=200)
        response.json.return_value = {
            "data": {"ticker": "COFORGE", "metrics": {"diluted_eps": 50.95, "eps": 50.10}}
        }
        with mock.patch.object(sa, "BHARATSTOCK_API_KEY", "bsk_live_test"), \
                mock.patch.object(sa, "_bharatstock_quota_used", return_value=0), \
                mock.patch.object(sa, "_bharatstock_quota_store") as store, \
                mock.patch.object(sa, "bharatstock_get", return_value=response):
            eps = sa.bharatstock_ttm_eps("COFORGE.NS", "auto", [])

        self.assertAlmostEqual(eps, 50.95, places=6)
        store.assert_called_once_with(1)

    def test_bharatstock_needs_a_key(self):
        with mock.patch.object(sa, "BHARATSTOCK_API_KEY", ""), \
                mock.patch.object(sa, "bharatstock_get") as get:
            self.assertIsNone(sa.bharatstock_ttm_eps("COFORGE.NS", "auto", []))
        get.assert_not_called()

    def test_bharatstock_stops_at_the_daily_cap(self):
        with mock.patch.object(sa, "BHARATSTOCK_API_KEY", "bsk_live_test"), \
                mock.patch.object(sa, "BHARATSTOCK_DAILY_CAP", 5), \
                mock.patch.object(sa, "_bharatstock_quota_used", return_value=5), \
                mock.patch.object(sa, "bharatstock_get") as get:
            self.assertIsNone(sa.bharatstock_ttm_eps("COFORGE.NS", "auto", []))
        get.assert_not_called()

    def test_bharatstock_turns_off_on_a_bad_key(self):
        with mock.patch.object(sa, "BHARATSTOCK_API_KEY", "bsk_live_bad"), \
                mock.patch.object(sa, "_bharatstock_quota_used", return_value=0), \
                mock.patch.object(sa, "_bharatstock_quota_store"), \
                mock.patch.object(sa, "_BHARATSTOCK_DISABLED", False), \
                mock.patch.object(sa, "bharatstock_get", return_value=mock.Mock(status_code=401)):
            self.assertIsNone(sa.bharatstock_ttm_eps("COFORGE.NS", "auto", []))
            self.assertTrue(sa._BHARATSTOCK_DISABLED)

    def test_a_watchlist_prefetch_asks_the_scanner_once_for_every_symbol(self):
        columns = len(sa.TRADINGVIEW_COLUMNS)
        response = mock.Mock(status_code=200)
        response.json.return_value = {
            "data": [
                {"s": "NSE:TCS", "d": [1.0] * columns},
                {"s": "NSE:INFY", "d": [2.0] * columns},
                {"s": "NSE:M&M", "d": [3.0] * columns},
            ]
        }
        with mock.patch.object(sa, "_TRADINGVIEW_PREFETCH", {}), \
                mock.patch.object(sa, "_TRADINGVIEW_REFUSED", False), \
                mock.patch.object(sa, "requests") as requests_mock:
            requests_mock.post.return_value = response
            rows = sa.tradingview_prefetch(["TCS.NS", "INFY.NS", "M&M.NS"], "auto")

        requests_mock.post.assert_called_once()
        asked = requests_mock.post.call_args.kwargs["json"]["symbols"]["tickers"]
        self.assertEqual(asked, ["NSE:TCS", "NSE:INFY", "NSE:M&M"])
        self.assertEqual(set(rows), {"NSE:TCS", "NSE:INFY", "NSE:M&M"})

    def test_a_prefetched_row_is_reused_instead_of_asking_again(self):
        row = {column: 1.0 for column in sa.TRADINGVIEW_COLUMNS}
        with mock.patch.object(
            sa,
            "_TRADINGVIEW_PREFETCH",
            {"NSE:TCS": (sa.time.time(), tuple(sa.TRADINGVIEW_COLUMNS), row)},
        ), mock.patch.object(sa, "requests") as requests_mock:
            source = sa.tradingview_fundamentals("TCS.NS", "auto", [])

        requests_mock.post.assert_not_called()
        self.assertAlmostEqual(source["fundamentals"]["eps_trailing"], 1.0)

    def test_forward_pe_always_divides_the_panel_close_by_the_panel_eps(self):
        # Every source reports its own multiple against its own close; the panel must show
        # one that equals the price it displays over the EPS tile beside it.
        self.assertAlmostEqual(sa.forward_pe_from(1333.0, 69.518182), 1333.0 / 69.518182)
        self.assertIsNone(sa.forward_pe_from(1333.0, None))
        self.assertIsNone(sa.forward_pe_from(None, 69.518182))
        self.assertIsNone(sa.forward_pe_from(1333.0, -12.71))

    def test_a_refused_scanner_is_quiet_and_not_asked_again(self):
        refused = mock.Mock(status_code=403, text="")
        with mock.patch.object(sa.requests, "post", return_value=refused) as post, \
                mock.patch.object(sa, "_TRADINGVIEW_REFUSED", False):
            warnings: list[str] = []
            self.assertIsNone(sa.tradingview_fundamentals("RELIANCE.NS", "auto", warnings))
            self.assertIsNone(sa.tradingview_fundamentals("TCS.NS", "auto", warnings))

        self.assertEqual(warnings, [])
        self.assertEqual(post.call_count, 1)  # the second symbol did not call it again

    def test_a_forecast_loss_leaves_forward_pe_empty(self):
        tickertape = {
            "company_name": "Swiggy",
            "currency": "INR",
            "fundamentals": {"market_cap": 4.9e11},
        }
        with mock.patch.object(sa, "tickertape_fundamentals", return_value=tickertape), \
                mock.patch.object(sa, "tradingview_fundamentals", return_value=None), \
                mock.patch.object(
                    sa,
                    "stockanalysis_forward_estimate",
                    return_value={"eps": -12.71, "period": "FY2027E"},
                ):
            _, _, fund = sa.extract_fundamentals("SWIGGY.NS", None, use_cache=False, price=178.0)

        self.assertAlmostEqual(fund["eps_forward"], -12.71, places=2)
        self.assertIsNone(fund["forward_pe"])
        # The year is still named even when a forecast loss leaves the multiple blank.
        self.assertEqual(fund["eps_forward_period"], "FY2027E")

    def test_tickertape_gaps_are_filled_without_calling_yahoo(self):
        tickertape = {
            "company_name": "Bajaj Housing Finance",
            "currency": "INR",
            "fundamentals": {"trailing_pe": 23.6, "price_to_book": 2.7},
        }
        estimates = {
            "company_name": "",
            "currency": "INR",
            # The source's own multiple is stale versus the close on screen and is ignored.
            "fundamentals": {"forward_pe": 99.0, "eps_forward": 3.68, "trailing_pe": 99.0},
        }
        with mock.patch.object(sa, "tickertape_fundamentals", return_value=tickertape), \
                mock.patch.object(sa, "tradingview_fundamentals", return_value=estimates), \
                mock.patch.object(sa, "make_yfinance_ticker", side_effect=AssertionError("yahoo")):
            name, _, fund = sa.extract_fundamentals(
                "BAJAJHFL.NS", None, use_cache=False, price=79.488
            )

        self.assertEqual(name, "Bajaj Housing Finance")
        self.assertAlmostEqual(fund["forward_pe"], 79.488 / 3.68, places=4)
        self.assertEqual(fund["eps_forward"], 3.68)
        self.assertEqual(fund["trailing_pe"], 23.6)  # the first source wins


class BackupRoundTripTest(unittest.TestCase):
    """A redeploy wipes data/, so export and restore have to survive it exactly."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sa-backup-")
        self.previous = os.environ.get("STOCK_ANALYZER_CACHE_DB")
        os.environ["STOCK_ANALYZER_CACHE_DB"] = os.path.join(self.tmp, "backup.db")

    def tearDown(self):
        if self.previous is None:
            os.environ.pop("STOCK_ANALYZER_CACHE_DB", None)
        else:
            os.environ["STOCK_ANALYZER_CACHE_DB"] = self.previous
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_backup_restores_into_a_wiped_database(self):
        cache_db.record_paper_trade("TCS.NS", 10, 100.0, 98.0, 104.0)
        closed = cache_db.record_paper_trade("INFY.NS", 5, 1500.0, 1480.0)
        cache_db.close_paper_trade(closed["id"], 1520.0)
        cache_db.set_dhan_credentials("1100123456", "token-abc")

        backup = cache_db.export_backup()
        self.assertEqual(backup["format"], cache_db.BACKUP_FORMAT)
        self.assertEqual(len(backup["paper_trades"]), 2)
        self.assertEqual(backup["dhan"], {"client_id": "1100123456", "access_token": "token-abc"})

        # The same file against the empty database a fresh deploy starts with.
        fresh = Path(self.tmp) / "fresh.db"
        result = cache_db.import_backup(backup, db_path=fresh)
        self.assertEqual(result["trades_imported"], 2)
        self.assertEqual(result["trades_invalid"], 0)
        self.assertTrue(result["dhan_restored"])

        trades = {trade["symbol"]: trade for trade in cache_db.list_paper_trades(db_path=fresh)}
        self.assertEqual(trades["TCS.NS"]["status"], "open")
        self.assertAlmostEqual(trades["TCS.NS"]["entry"], 100.0)
        self.assertEqual(trades["INFY.NS"]["status"], "closed")
        self.assertAlmostEqual(trades["INFY.NS"]["pnl"], 100.0)  # (1520 - 1500) * 5
        self.assertEqual(cache_db.paper_trade_stats(db_path=fresh)["open_trades"], 1)

    def test_restoring_the_same_file_twice_adds_nothing(self):
        cache_db.record_paper_trade("TCS.NS", 10, 100.0, 98.0)
        backup = cache_db.export_backup()
        first = cache_db.import_backup(backup)
        second = cache_db.import_backup(backup)
        self.assertEqual((first["trades_imported"], first["trades_skipped"]), (0, 1))
        self.assertEqual((second["trades_imported"], second["trades_skipped"]), (0, 1))
        self.assertEqual(len(cache_db.list_paper_trades()), 1)

    def test_a_credential_free_backup_still_moves_the_log(self):
        cache_db.record_paper_trade("TCS.NS", 10, 100.0, 98.0)
        cache_db.set_dhan_credentials("1100123456", "token-abc")
        backup = cache_db.export_backup(include_credentials=False)
        self.assertIsNone(backup["dhan"])
        self.assertNotIn("token-abc", str(backup))
        result = cache_db.import_backup(backup, db_path=Path(self.tmp) / "fresh.db")
        self.assertEqual(result["trades_imported"], 1)
        self.assertFalse(result["dhan_restored"])

    def test_junk_rows_and_foreign_files_are_reported(self):
        with self.assertRaises(ValueError):
            cache_db.import_backup({"format": "something-else", "paper_trades": []})
        with self.assertRaises(ValueError):
            cache_db.import_backup([1, 2, 3])
        result = cache_db.import_backup(
            {
                "format": cache_db.BACKUP_FORMAT,
                "version": 1,
                "paper_trades": [
                    {"symbol": "TCS.NS", "shares": "lots", "entry": 100, "stop": 99, "opened_at": 1},
                    {"symbol": "INFY.NS", "shares": 5, "entry": 1500, "stop": 1480, "opened_at": 1},
                ],
            }
        )
        self.assertEqual((result["trades_invalid"], result["trades_imported"]), (1, 1))


class TimeMachineTest(unittest.TestCase):
    def test_replays_are_deterministic_and_complete(self):
        pool = [
            {b["slot"]: b for b in flat_session(f"2026-11-{day:02d}", close=100 + day * 0.1)}
            for day in range(2, 12)
        ]
        first = dts.simulate(pool, 100.0, 99.0, 101.0, entry_slot=3, replays=500, seed=19)
        second = dts.simulate(pool, 100.0, 99.0, 101.0, entry_slot=3, replays=500, seed=19)
        self.assertEqual(first["replays"], 500)
        self.assertAlmostEqual(
            first["target_first_pct"] + first["stop_first_pct"] + first["open_at_close_pct"], 100.0, places=1
        )
        self.assertEqual(first["target_first_pct"], second["target_first_pct"])

    def test_empty_pool_is_an_error(self):
        with self.assertRaises(dts.DayTradeError):
            dts.simulate([], 100.0, 99.0, 101.0, entry_slot=3)

    def test_history_replay_counts_earlier_setups(self):
        sessions = {}
        for day in ("2026-11-27", "2026-11-28"):
            bars = [bar(slot, 100.0, high=100.4, low=99.6, day=day) for slot in range(dts.SESSION_BARS)]
            bars[0] = bar(0, 100.0, high=102.0, low=99.0, day=day)
            bars[3] = bar(3, 103.0, high=103.2, low=102.8, day=day)
            for slot in range(4, dts.SESSION_BARS):
                price = 104.0 + (slot - 4) * 0.3
                bars[slot] = bar(slot, price, high=price + 0.2, low=price - 0.2, day=day)
            sessions[day] = {b["slot"]: b for b in bars}
        result = dts.history_replay(sessions, {"target_r": 2.0})
        self.assertEqual(result["fired"], 2)
        self.assertEqual(result["target_first"], 2)


class DailySetupsTest(unittest.TestCase):
    def test_breakout_of_the_twenty_day_range(self):
        closes = [100 + i * 0.1 for i in range(20)] + [105.0]
        setups = [s["setup"] for s in dts.daily_setups(closes)]
        self.assertIn("breakout_20d", setups)

    def test_oversold_rsi(self):
        closes = [200 - i * 2.0 for i in range(25)]
        setups = [s["setup"] for s in dts.daily_setups(closes)]
        self.assertIn("oversold", setups)

    def test_short_history_has_no_setups(self):
        self.assertEqual(dts.daily_setups([100.0] * 10), [])


class CorsAndOriginTest(unittest.TestCase):
    def _dispatch(self, method, path, headers=None, body=b""):
        import email.parser
        import io
        import web_app

        raw_headers = "\r\n".join(f"{k}: {v}" for k, v in (headers or {}).items()) + "\r\n\r\n"
        handler = web_app.AnalyzerHandler.__new__(web_app.AnalyzerHandler)
        handler.request_version = "HTTP/1.1"
        handler.command = method
        handler.path = path
        handler.requestline = f"{method} {path} HTTP/1.1"
        handler.client_address = ("127.0.0.1", 12345)
        handler.headers = email.parser.Parser().parsestr(raw_headers)
        handler.rfile = io.BytesIO(body)
        handler.wfile = io.BytesIO()
        handler.close_connection = True
        handler._headers_buffer = []
        getattr(handler, f"do_{method}")()
        raw_resp = handler.wfile.getvalue()
        head_bytes, _, resp_body = raw_resp.partition(b"\r\n\r\n")
        lines = head_bytes.decode("latin1").split("\r\n")
        status = int(lines[0].split(" ", 2)[1])
        resp_headers = email.parser.Parser().parsestr("\r\n".join(lines[1:]))
        return status, resp_headers, resp_body

    def test_github_pages_cors_preflight_and_get(self):
        status, headers, body = self._dispatch(
            "GET", "/healthz", headers={"Origin": "https://anshgoyal1.github.io"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), "https://anshgoyal1.github.io")
        self.assertEqual(headers.get("Vary"), "Origin")
        self.assertEqual(body, b'{"status": "ok"}')

        opt_status, opt_headers, _ = self._dispatch(
            "OPTIONS",
            "/api/dhan/config",
            headers={
                "Origin": "https://anshgoyal1.github.io",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Private-Network": "true",
            },
        )
        self.assertEqual(opt_status, 204)
        self.assertEqual(opt_headers.get("Access-Control-Allow-Origin"), "https://anshgoyal1.github.io")
        self.assertEqual(opt_headers.get("Access-Control-Allow-Private-Network"), "true")

    def test_untrusted_origin_receives_no_cors_and_cannot_write(self):
        status, headers, _ = self._dispatch(
            "GET", "/healthz", headers={"Origin": "https://evil.example"}
        )
        self.assertEqual(status, 200)
        self.assertIsNone(headers.get("Access-Control-Allow-Origin"))

        post_status, _, _ = self._dispatch(
            "POST",
            "/api/cache/clear",
            headers={
                "Host": "127.0.0.1:8001",
                "Origin": "https://evil.example",
                "Content-Type": "application/json",
                "Content-Length": "2",
            },
            body=b"{}",
        )
        self.assertEqual(post_status, 403)

    def test_public_host_write_still_requires_write_token_from_github_pages(self):
        import web_app

        orig_hosts = web_app.ALLOWED_PUBLIC_HOSTS
        orig_token = web_app.WRITE_TOKEN
        try:
            web_app.ALLOWED_PUBLIC_HOSTS = frozenset({"trade.example.com"})
            web_app.WRITE_TOKEN = "secret-xyz"
            unauth_status, _, _ = self._dispatch(
                "POST",
                "/api/cache/clear?namespace=nonexistent",
                headers={
                    "Host": "trade.example.com",
                    "Origin": "https://anshgoyal1.github.io",
                    "Content-Type": "application/json",
                    "Content-Length": "2",
                },
                body=b"{}",
            )
            self.assertEqual(unauth_status, 401)

            auth_status, auth_headers, _ = self._dispatch(
                "POST",
                "/api/cache/clear?namespace=nonexistent",
                headers={
                    "Host": "trade.example.com",
                    "Origin": "https://anshgoyal1.github.io",
                    "Content-Type": "application/json",
                    "Content-Length": "2",
                    "X-Write-Token": "secret-xyz",
                },
                body=b"{}",
            )
            self.assertEqual(auth_status, 200)
            self.assertEqual(auth_headers.get("Access-Control-Allow-Origin"), "https://anshgoyal1.github.io")
        finally:
            web_app.ALLOWED_PUBLIC_HOSTS = orig_hosts
            web_app.WRITE_TOKEN = orig_token


class RenderStartupTest(unittest.TestCase):
    def test_defer_catalog_sync_env_flags(self):
        import os
        import web_app

        orig_defer = os.environ.get("DEFER_CATALOG_SYNC")
        orig_render = os.environ.get("RENDER")
        try:
            os.environ.pop("DEFER_CATALOG_SYNC", None)
            os.environ.pop("RENDER", None)
            self.assertFalse(web_app._should_defer_catalog_sync())

            os.environ["RENDER"] = "true"
            self.assertTrue(web_app._should_defer_catalog_sync())

            os.environ["DEFER_CATALOG_SYNC"] = "0"
            self.assertFalse(web_app._should_defer_catalog_sync())

            os.environ.pop("RENDER", None)
            os.environ["DEFER_CATALOG_SYNC"] = "1"
            self.assertTrue(web_app._should_defer_catalog_sync())
        finally:
            if orig_defer is None:
                os.environ.pop("DEFER_CATALOG_SYNC", None)
            else:
                os.environ["DEFER_CATALOG_SYNC"] = orig_defer
            if orig_render is None:
                os.environ.pop("RENDER", None)
            else:
                os.environ["RENDER"] = orig_render

    def test_lazy_module_loader_resolves_dhan_and_search(self):
        import web_app

        status = web_app._mod("dhan_client").get_dhan_status()
        self.assertIn("configured", status)
        self.assertIs(web_app._mod("stock_search"), web_app._mod("stock_search"))


if __name__ == "__main__":
    unittest.main()
