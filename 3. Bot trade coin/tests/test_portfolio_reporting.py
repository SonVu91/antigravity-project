import os
import unittest
import asyncio
from datetime import datetime, timezone

# Use isolated test database so production sentinel.db is never polluted
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./data/test_sentinel.db"

from src.database.db_session import init_db, get_session
from src.database.models import PaperTrade, PortfolioBalance
from src.trading.strategy_executor import StrategyExecutor
from src.trading.portfolio_reporter import PortfolioReporter


class TestPortfolioReporting(unittest.TestCase):
    def setUp(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        async def clean():
            await init_db()
            async with get_session() as session:
                from sqlalchemy import text
                await session.execute(text("DELETE FROM paper_trades"))
                await session.execute(text("DELETE FROM portfolio_balances"))
        self.loop.run_until_complete(clean())
        self.executor = StrategyExecutor()
        self.reporter = PortfolioReporter(self.executor)

    def tearDown(self):
        self.loop.close()

    def test_01_initial_portfolio_summary(self):
        """Test initial portfolio summary with default balances"""
        summary = self.loop.run_until_complete(self.reporter.get_portfolio_summary())

        # CEX initial: 10,000 USDT
        self.assertEqual(summary["cex"]["usdt_available"], 10000.0)
        self.assertEqual(summary["cex"]["ada_holding"], 0.0)
        self.assertEqual(summary["cex"]["night_holding"], 0.0)
        self.assertEqual(summary["cex"]["nav_usdt"], 10000.0)

        # DEX initial: 10,000 ADA
        self.assertEqual(summary["dex"]["ada_available"], 10000.0)
        self.assertEqual(summary["dex"]["night_holding"], 0.0)
        self.assertEqual(summary["dex"]["nav_ada"], 10000.0)
        # 10,000 ADA * 0.150 USD = 1,500 USD
        self.assertEqual(summary["dex"]["nav_usd"], 1500.0)

        # Combined Total NAV: 10,000 + 1,500 = 11,500 USD
        self.assertEqual(summary["combined"]["total_nav_usd"], 11500.0)

    def test_02_format_telegram_report_on_execute(self):
        """Test formatting report after executing a manual trade"""
        res = self.loop.run_until_complete(
            self.executor.execute_manual_trade("ADA/USDT", side="BUY", amount=1000.0)
        )
        self.assertEqual(res["status"], "EXECUTED")
        trade = res["trade"]

        report = self.loop.run_until_complete(
            self.reporter.format_telegram_report(trigger_type="EXECUTE", trade_info=trade)
        )

        self.assertIn("📊 *TỔNG QUAN TÀI SẢN & HIỆU SUẤT*", report)
        self.assertIn("🏦 *CEX:*", report)
        self.assertIn("1,000.0 ADA", report)  # Coin holding breakdown
        self.assertIn("🥞 *Cardano DEX:*", report)
        self.assertIn("🌐 *Tổng NAV hợp nhất:*", report)
        self.assertIn("⏳ *PnL tạm tính (Unrealized):*", report)
        self.assertIn("🎯 *Lãi/Lỗ đã chốt (Realized):*", report)

    def test_03_format_telegram_report_on_close(self):
        """Test formatting report when closing a position"""
        # 1. Open trade
        res = self.loop.run_until_complete(
            self.executor.execute_manual_trade("ADA/USDT", side="BUY", amount=500.0)
        )
        trade = res["trade"]

        # 2. Close trade at profit
        ok, msg = self.executor.close_single_trade(trade["trade_id"], current_price=1.00)
        self.assertTrue(ok)
        closed_trade = self.executor.last_closed_trade
        self.assertIsNotNone(closed_trade)
        self.assertGreater(closed_trade["pnl"], 0)

        # Sync to DB
        self.loop.run_until_complete(self.reporter.record_closed_trade_in_db(closed_trade))

        report = self.loop.run_until_complete(
            self.reporter.format_telegram_report(trigger_type="CLOSE", trade_info=closed_trade)
        )

        self.assertIn("Lệnh vừa chốt", report)
        self.assertIn("Win Rate:", report)
        self.assertIn("W - ", report)

    def test_04_database_balances_sync(self):
        """Test synchronizing balances to portfolio_balances DB table"""
        self.loop.run_until_complete(
            self.executor.execute_manual_trade("ADA/USDT", side="BUY", amount=200.0)
        )
        self.loop.run_until_complete(self.reporter.sync_database())

        async def check_db():
            async with get_session() as session:
                from sqlalchemy import select
                stmt = select(PortfolioBalance)
                res = await session.execute(stmt)
                records = res.scalars().all()
                self.assertGreaterEqual(len(records), 5)
                currencies = {r.currency: r.total_balance for r in records if r.account_type == "CEX"}
                self.assertEqual(currencies["ADA"], 200.0)

        self.loop.run_until_complete(check_db())

    def test_05_btc_holdings_and_nav_accuracy(self):
        """Test buying BTC, ensuring it appears under Giữ (Holdings) and NAV is fully valued"""
        # Execute manual BTC buy
        res = self.loop.run_until_complete(
            self.executor.execute_manual_trade(
                symbol="BTC/USDT",
                side="BUY",
                amount=0.02,
                current_price=60000.0,
            )
        )
        self.assertEqual(res["status"], "EXECUTED")
        self.assertAlmostEqual(self.executor.cex_sim.holdings.get("BTC", 0.0), 0.02, places=4)

        current_prices = {"BTC/USDT": 60000.0, "ADA/USDT": 0.85, "NIGHT/ADA": 0.125}
        summary = self.loop.run_until_complete(self.reporter.get_portfolio_summary(current_prices))

        # CEX NAV must reflect free cash + 0.02 * 60,000 (~1,200 USDT)
        self.assertIn("0.02", summary["cex"]["holdings_str"])
        self.assertIn("BTC", summary["cex"]["holdings_str"])
        # Free USDT cash is ~8,799 USDT + 1,200 BTC value = ~9,999 USDT (minus fee)
        self.assertGreater(summary["cex"]["nav_usdt"], 9990.0)

        report = self.loop.run_until_complete(
            self.reporter.format_telegram_report(trigger_type="EXECUTE", trade_info=res["trade"], current_prices=current_prices)
        )
        self.assertIn("0.02", report)
        self.assertIn("BTC", report)
        self.assertNotIn("0.0 ADA", report)  # Unheld assets are hidden

    def test_06_detailed_orders_report(self):
        """Test detailed orders book card formatting and action buttons"""
        # Open BTC position
        self.loop.run_until_complete(
            self.executor.execute_manual_trade(
                symbol="BTC/USDT",
                side="BUY",
                amount=0.02,
                current_price=60000.0,
            )
        )
        # Price increases to 61,000 -> Mark-to-market unrealized profit includes entry fee (~$0.90):
        # (61,000 - 60,030) * 0.02 - (60,030 * 0.02 * 0.00075) = 19.40 - 0.90045 = +$18.50
        current_prices = {"BTC/USDT": 61000.0, "ADA/USDT": 0.85}
        msg, keyboard = self.executor.format_detailed_orders_report(current_prices)

        self.assertIn("SỔ LỆNH CHI TIẾT CÁC VỊ THẾ ĐANG CHẠY", msg)
        self.assertIn("BTC/USDT", msg)
        self.assertIn("0.0200 BTC", msg)
        self.assertIn("+$18.50", msg)
        self.assertIn("🟢", msg)

        # Check action buttons
        btn_texts = [btn.text for row in keyboard for btn in row]
        self.assertTrue(any("Đóng #1 BTC/USDT" in t for t in btn_texts))
        self.assertTrue(any("ĐÓNG TẤT CẢ VỊ THẾ" in t for t in btn_texts))
        self.assertTrue(any("LÀM MỚI SỔ LỆNH" in t for t in btn_texts))

    def test_07_cex_spot_fifo_close_and_accounting_invariant(self):
        """Verify CEX Spot FIFO SELL prevents double-selling and maintains exact NAV == Initial + Realized + Unrealized"""
        # 1. SELL with no open BUY must fail
        fail_res = self.loop.run_until_complete(
            self.executor.execute_manual_trade("ADA/USDT", side="SELL", amount=100.0, current_price=0.20)
        )
        self.assertEqual(fail_res["status"], "FAILED")

        # 2. Open two BUY positions: 1000 ADA @ 0.20 and 1000 ADA @ 0.22
        r1 = self.loop.run_until_complete(
            self.executor.execute_manual_trade("ADA/USDT", side="BUY", amount=1000.0, current_price=0.20)
        )
        r2 = self.loop.run_until_complete(
            self.executor.execute_manual_trade("ADA/USDT", side="BUY", amount=1000.0, current_price=0.22)
        )
        self.assertEqual(r1["status"], "EXECUTED")
        self.assertEqual(r2["status"], "EXECUTED")
        self.assertEqual(len(self.executor.cex_sim.open_trades), 2)

        # Check invariant while both open
        prices = {"ADA/USDT": 0.25, "NIGHT/ADA": 0.125}
        summary = self.loop.run_until_complete(self.reporter.get_portfolio_summary(prices))
        self.assertAlmostEqual(
            summary["cex"]["nav_usdt"],
            10000.0 + summary["cex"]["realized_usdt"] + summary["cex"]["unrealized_usdt"],
            places=6,
        )

        # 3. SELL 1500 ADA @ 0.25 -> closes trade 1 fully (1000) + trade 2 partially (500), leaving 500 open
        sell_res = self.loop.run_until_complete(
            self.executor.execute_manual_trade("ADA/USDT", side="SELL", amount=1500.0, current_price=0.25)
        )
        self.assertEqual(sell_res["status"], "EXECUTED")
        self.assertTrue(sell_res["is_fifo_close"])
        self.assertEqual(len(sell_res["closed_trades"]), 2)
        self.assertEqual(len(self.executor.cex_sim.open_trades), 1)
        self.assertAlmostEqual(self.executor.cex_sim.holdings["ADA"], 500.0, places=6)

        # Check invariant after partial FIFO close
        summary = self.loop.run_until_complete(self.reporter.get_portfolio_summary(prices))
        self.assertAlmostEqual(
            summary["cex"]["nav_usdt"],
            10000.0 + summary["cex"]["realized_usdt"] + summary["cex"]["unrealized_usdt"],
            places=6,
        )

        # 4. Close remaining 500 ADA at SL (0.15) -> 0 open, 0 holdings, exact NAV == 10000 + Realized
        rem_id = list(self.executor.cex_sim.open_trades.keys())[0]
        ok, _ = self.executor.close_single_trade(rem_id, current_price=0.15)
        self.assertTrue(ok)
        self.loop.run_until_complete(self.reporter.record_closed_trade_in_db(self.executor.last_closed_trade))

        summary = self.loop.run_until_complete(self.reporter.get_portfolio_summary({"ADA/USDT": 0.15}))
        self.assertEqual(len(self.executor.cex_sim.open_trades), 0)
        self.assertEqual(self.executor.cex_sim.holdings["ADA"], 0.0)
        self.assertAlmostEqual(summary["cex"]["unrealized_usdt"], 0.0, places=6)
        self.assertAlmostEqual(summary["cex"]["nav_usdt"], 10000.0 + summary["cex"]["realized_usdt"], places=6)
        # 2 wins (at 0.25) and 1 loss (at 0.15) -> 66.7% win rate
        self.assertEqual(summary["combined"]["win_count"], 2)
        self.assertEqual(summary["combined"]["loss_count"], 1)
        self.assertAlmostEqual(summary["combined"]["win_rate"], 200.0 / 3.0, places=4)

    def test_08_dex_two_way_fee_and_zero_dust(self):
        """Verify DEX deducts BOTH entry (2.2) & exit (2.2) fees in PnL and leaves 0.0 NIGHT dust"""
        res = self.loop.run_until_complete(
            self.executor.execute_manual_trade("NIGHT/ADA", side="BUY", amount=200.0, current_price=0.125)
        )
        self.assertEqual(res["status"], "EXECUTED")
        trade = res["trade"]
        self.assertEqual(trade["fee_paid"], 2.2)

        # Invariant while open
        prices = {"ADA/USDT": 0.15, "NIGHT/ADA": 0.130}
        summary = self.loop.run_until_complete(self.reporter.get_portfolio_summary(prices))
        self.assertAlmostEqual(
            summary["dex"]["nav_ada"],
            10000.0 + summary["dex"]["realized_ada"] + summary["dex"]["unrealized_ada"],
            places=6,
        )

        # Trigger SL close via check_open_positions
        sl_price = trade["stop_loss"] * 0.99
        closed = self.executor.dex_sim.check_open_positions({"NIGHT/ADA": sl_price})
        self.assertEqual(len(closed), 1)
        self.assertAlmostEqual(closed[0]["fee_paid"], 4.4, places=4)  # 2.2 entry + 2.2 exit
        self.assertEqual(self.executor.dex_sim.night_balance, 0.0)  # Zero dust!

        self.loop.run_until_complete(self.reporter.record_closed_trade_in_db(closed[0]))
        self.loop.run_until_complete(self.reporter.sync_database())

        summary = self.loop.run_until_complete(self.reporter.get_portfolio_summary({"ADA/USDT": 0.15, "NIGHT/ADA": sl_price}))
        self.assertEqual(summary["dex"]["nav_ada"], summary["dex"]["ada_available"])  # No dust discrepancy!
        self.assertAlmostEqual(summary["dex"]["nav_ada"], 10000.0 + summary["dex"]["realized_ada"], places=6)

    def test_09_persistence_across_restart_and_reset_capital(self):
        """Verify state persists across StrategyExecutor restarts and reset_capital restores clean state"""
        # Open 1 CEX and 1 DEX trade
        self.loop.run_until_complete(
            self.executor.execute_manual_trade("ADA/USDT", side="BUY", amount=500.0, current_price=0.20)
        )
        self.loop.run_until_complete(
            self.executor.execute_manual_trade("NIGHT/ADA", side="BUY", amount=200.0, current_price=0.125)
        )
        orig_usdt = self.executor.cex_sim.usdt_balance
        orig_ada = self.executor.dex_sim.ada_balance
        orig_night = self.executor.dex_sim.night_balance

        # Simulate bot restart with brand new StrategyExecutor
        restarted = StrategyExecutor()
        self.loop.run_until_complete(restarted.load_state_from_db())

        self.assertAlmostEqual(restarted.cex_sim.usdt_balance, orig_usdt, places=6)
        self.assertAlmostEqual(restarted.dex_sim.ada_balance, orig_ada, places=6)
        self.assertAlmostEqual(restarted.dex_sim.night_balance, orig_night, places=6)
        self.assertEqual(len(restarted.cex_sim.open_trades), 1)
        self.assertEqual(len(restarted.dex_sim.open_positions), 1)

        # Reset capital to custom values (5000 USDT, 8000 ADA)
        reset_res = self.loop.run_until_complete(restarted.reset_capital(initial_usdt=5000.0, initial_ada=8000.0))
        self.assertEqual(reset_res["initial_usdt"], 5000.0)
        self.assertEqual(reset_res["initial_ada"], 8000.0)
        self.assertEqual(len(restarted.cex_sim.open_trades), 0)
        self.assertEqual(len(restarted.dex_sim.open_positions), 0)

        # Verify custom capital also persists across another restart
        restarted2 = StrategyExecutor()
        self.loop.run_until_complete(restarted2.load_state_from_db())
        self.assertEqual(restarted2.cex_sim.initial_usdt, 5000.0)
        self.assertEqual(restarted2.cex_sim.usdt_balance, 5000.0)
        self.assertEqual(restarted2.dex_sim.initial_ada, 8000.0)
        self.assertEqual(restarted2.dex_sim.ada_balance, 8000.0)

    def test_10_manual_dex_trade_uses_live_price_no_fake_158pct_tp(self):
        """Regression test for +158.36% bug: manual DEX trade at 0.326892 must fill near 0.326892, not 0.125"""
        live_price = 0.326892
        live_reserves = {
            "price": live_price,
            "reserve_base": 5_000_000.0,
            "reserve_quote": 5_000_000.0 * live_price,
            "is_live": True,
        }
        res = self.loop.run_until_complete(
            self.executor.execute_manual_trade(
                symbol="NIGHT/ADA",
                side="BUY",
                amount=200.0,
                market_type="DEX",
                current_price=live_price,
                pool_reserves=live_reserves,
            )
        )
        self.assertEqual(res["status"], "EXECUTED")
        trade = res["trade"]
        # Fill price must be ~0.327 (NOT 0.125!) and quantity ~610 NIGHT (NOT 1594!)
        self.assertAlmostEqual(trade["entry_price"], live_price, delta=0.005)
        self.assertLess(trade["quantity"], 620.0)
        self.assertGreater(trade["quantity"], 600.0)
        # Immediate TP/SL check at live_price must NOT trigger instant TAKE_PROFIT
        closed = self.executor.dex_sim.check_open_positions({"NIGHT/ADA": live_price})
        self.assertEqual(len(closed), 0)

    def test_11_zone_deduplication_and_max_open_per_pair(self):
        """Verify max 1 order per S&D zone_id and max 3 concurrent open orders per pair"""
        import uuid
        def make_sig(zone_id):
            return {
                "signal_id": f"sig_{zone_id}_{uuid.uuid4().hex[:6]}",
                "asset": "ADA/USDT",
                "market_type": "CEX",
                "action": "BUY",
                "confidence_score": 0.85,
                "zone_id": zone_id,
                "reasoning": {"summary": "S&D Demand"},
                "suggested_params": {"entry_price": 0.20, "stop_loss": 0.19, "take_profit": 0.23},
            }

        # 1st entry on zone_A -> EXECUTED
        r1 = self.loop.run_until_complete(self.executor.process_signal(make_sig("zone_A"), {}))
        self.assertEqual(r1["status"], "EXECUTED")

        # Duplicate entry on zone_A -> SKIPPED
        r_dup = self.loop.run_until_complete(self.executor.process_signal(make_sig("zone_A"), {}))
        self.assertEqual(r_dup["status"], "SKIPPED")

        # Different zones B and C -> EXECUTED (up to max_open_per_pair = 3)
        r2 = self.loop.run_until_complete(self.executor.process_signal(make_sig("zone_B"), {}))
        r3 = self.loop.run_until_complete(self.executor.process_signal(make_sig("zone_C"), {}))
        self.assertEqual(r2["status"], "EXECUTED")
        self.assertEqual(r3["status"], "EXECUTED")

        # 4th zone D -> SKIPPED (exceeds max_open_per_pair = 3)
        r4 = self.loop.run_until_complete(self.executor.process_signal(make_sig("zone_D"), {}))
        self.assertEqual(r4["status"], "SKIPPED")


if __name__ == "__main__":
    unittest.main()
