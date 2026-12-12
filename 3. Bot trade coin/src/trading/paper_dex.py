import logging
import uuid
import asyncio
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from config.settings import settings

logger = logging.getLogger("PaperDEX")


class PaperDEXSimulator:
    """
    High-Fidelity Cardano DEX Paper Trading Simulator.
    Models:
    - Fixed 2.0 ADA Batcher fee
    - Fixed 0.20 ADA Cardano network fee
    - 20-40 second eUTxO block confirmation delay
    - AMM Constant Product Slippage (x * y = k)
    """

    def __init__(self):
        self.initial_ada = settings.PAPER_INITIAL_ADA
        self.ada_balance = settings.PAPER_INITIAL_ADA
        self.usdc_balance = 0.0
        self.night_balance = settings.PAPER_INITIAL_NIGHT
        self.batcher_fee_ada = settings.CARDANO_DEX_BATCHER_FEE_ADA  # 2.0 ADA
        self.network_fee_ada = settings.CARDANO_NETWORK_FEE_ADA      # 0.20 ADA
        self.open_positions: Dict[str, Dict[str, Any]] = {}

    def reset(self, initial_ada: Optional[float] = None) -> None:
        """Reset DEX paper simulator to clean initial capital"""
        if initial_ada is not None and initial_ada > 0:
            self.initial_ada = float(initial_ada)
        else:
            self.initial_ada = settings.PAPER_INITIAL_ADA
        self.ada_balance = self.initial_ada
        self.usdc_balance = 0.0
        self.night_balance = 0.0
        self.open_positions = {}

    def get_portfolio_nav_in_ada(self, current_prices_in_ada: Dict[str, float]) -> float:
        """Calculate total wallet portfolio value in ADA"""
        nav = self.ada_balance
        # USDC in ADA
        ada_usdc_price = current_prices_in_ada.get("ADA/USDC", 0.150)
        if ada_usdc_price > 0:
            nav += self.usdc_balance / ada_usdc_price
        # NIGHT in ADA
        night_ada_price = current_prices_in_ada.get("NIGHT/ADA", 0.0)
        if night_ada_price <= 0.0:
            for t in self.open_positions.values():
                if t.get("asset") == "NIGHT/ADA":
                    night_ada_price = t.get("entry_price", 0.0)
                    break
        if self.night_balance > 1e-10 and night_ada_price > 0:
            nav += self.night_balance * night_ada_price
        return nav

    async def execute_swap(
        self,
        pair: str,              # NIGHT/ADA or ADA/USDC
        side: str,              # BUY (spend ADA to get NIGHT) or SELL (spend NIGHT to get ADA)
        amount_in: float,
        pool_reserves: Dict[str, Any],
        stop_loss: float,
        take_profit: float,
        simulate_delay: bool = False,
        close_reason: str = "AI_SELL_SIGNAL",
    ) -> Dict[str, Any]:
        """
        Execute AMM swap on Cardano DEX.
        Deducts batcher fee + network fee and computes AMM slippage.
        - BUY opens a Spot position and stores exact `amount_out` (no dust).
        - SELL uses Spot FIFO Close: closes oldest open BUY positions for `pair`,
          deducting both entry and exit Cardano fees in Realized PnL.
        """
        total_fee_ada = self.batcher_fee_ada + self.network_fee_ada

        if self.ada_balance < total_fee_ada:
            return {
                "success": False,
                "error": f"Ví Cardano không đủ {total_fee_ada} ADA để trả phí mạng và Batcher.",
            }

        reserve_quote = pool_reserves.get("reserve_quote", 2_500_000.0)
        reserve_base = pool_reserves.get("reserve_base", 2_500_000.0)
        fee_factor = 0.997  # 0.3% pool fee

        if side == "BUY":  # Spend ADA (quote), get NIGHT (base)
            if self.ada_balance < (amount_in + total_fee_ada):
                return {
                    "success": False,
                    "error": f"Số dư ADA không đủ: Cần {amount_in + total_fee_ada:.2f} ADA (gồm phí {total_fee_ada} ADA), có {self.ada_balance:.2f} ADA.",
                }

            reserve_in = reserve_quote
            reserve_out = reserve_base
            amount_in_with_fee = amount_in * fee_factor
            amount_out = (amount_in_with_fee * reserve_out) / (reserve_in + amount_in_with_fee)

            ideal_out = amount_in * (reserve_out / reserve_in)
            slippage_pct = ((ideal_out - amount_out) / ideal_out) * 100.0 if ideal_out > 0 else 0.0
            effective_price = amount_in / amount_out if amount_out > 0 else 0.0

            if simulate_delay:
                await asyncio.sleep(2.0)

            trade_id = f"dex_{uuid.uuid4().hex[:10]}"

            # Dual-layer safety guardrail for SL/TP
            rr_mult = getattr(settings, "TAKE_PROFIT_RR_RATIO", 2.0)
            if take_profit <= effective_price * 1.005 or take_profit >= effective_price * 5.0:
                take_profit = effective_price * (1.0 + (rr_mult * 0.03))
            if stop_loss >= effective_price * 0.995 or stop_loss <= effective_price * 0.3 or stop_loss <= 0:
                stop_loss = effective_price * 0.96

            self.ada_balance -= (amount_in + total_fee_ada)
            self.night_balance += amount_out

            position = {
                "trade_id": trade_id,
                "market_type": "DEX",
                "asset": pair,
                "side": "BUY",
                "entry_price": effective_price,
                "quantity": amount_out,  # Exact match with night_balance (zero dust)
                "cost_basis": amount_in,
                "stop_loss": round(stop_loss, 6),
                "take_profit": round(take_profit, 6),
                "fee_paid": total_fee_ada,
                "slippage": round(slippage_pct, 3),
                "status": "OPEN",
                "entry_time": datetime.now(timezone.utc),
            }
            self.open_positions[trade_id] = position
            return {"success": True, "trade": position}

        elif side == "SELL":  # Spot FIFO Close: spend NIGHT (base), get ADA (quote)
            matching_open = [
                (tid, t) for tid, t in self.open_positions.items()
                if t.get("asset") == pair and t.get("side") == "BUY" and t.get("quantity", 0.0) > 1e-10
            ]
            matching_open.sort(key=lambda item: item[1].get("entry_time") or datetime.min.replace(tzinfo=timezone.utc))

            total_open_qty = sum(t["quantity"] for _, t in matching_open)
            if total_open_qty <= 1e-10:
                return {
                    "success": False,
                    "error": f"Không có vị thế BUY `{pair}` nào đang mở để bán (Spot FIFO).",
                }

            qty_to_sell = min(amount_in, total_open_qty) if amount_in > 0 else total_open_qty

            # AMM swap: base (NIGHT) in -> quote (ADA) out
            reserve_in = reserve_base
            reserve_out = reserve_quote
            amount_in_with_fee = qty_to_sell * fee_factor
            total_ada_out = (amount_in_with_fee * reserve_out) / (reserve_in + amount_in_with_fee)

            ideal_out = qty_to_sell * (reserve_out / reserve_in)
            slippage_pct = ((ideal_out - total_ada_out) / ideal_out) * 100.0 if ideal_out > 0 else 0.0
            effective_exit_price = total_ada_out / qty_to_sell if qty_to_sell > 0 else 0.0

            if simulate_delay:
                await asyncio.sleep(2.0)

            remaining = qty_to_sell
            now = datetime.now(timezone.utc)
            closed_trades: List[Dict[str, Any]] = []
            updated_open_trades: List[Dict[str, Any]] = []

            for tid, trade in matching_open:
                if remaining <= 1e-10:
                    break
                open_qty = trade["quantity"]
                close_qty = min(open_qty, remaining)
                is_full = close_qty >= (open_qty - 1e-10)

                if is_full:
                    close_qty = open_qty
                    alloc_cost = trade["cost_basis"]
                    alloc_entry_fee = trade["fee_paid"]
                    del self.open_positions[tid]
                else:
                    ratio = close_qty / open_qty
                    alloc_cost = trade["cost_basis"] * ratio
                    alloc_entry_fee = trade["fee_paid"] * ratio
                    trade["quantity"] = open_qty - close_qty
                    trade["cost_basis"] = trade["cost_basis"] - alloc_cost
                    trade["fee_paid"] = trade["fee_paid"] - alloc_entry_fee
                    updated_open_trades.append(trade)

                slice_share = close_qty / qty_to_sell
                slice_ada_out = total_ada_out * slice_share
                slice_exit_fee = total_fee_ada * slice_share
                slice_net_ada = slice_ada_out - slice_exit_fee
                slice_total_fee = alloc_entry_fee + slice_exit_fee
                slice_pnl_ada = slice_net_ada - (alloc_cost + alloc_entry_fee)
                slice_pnl_pct = (slice_pnl_ada / alloc_cost) * 100.0 if alloc_cost > 0 else 0.0

                self.night_balance = max(0.0, self.night_balance - close_qty)
                if self.night_balance < 1e-10:
                    self.night_balance = 0.0
                self.ada_balance += slice_net_ada

                if is_full:
                    trade["exit_price"] = effective_exit_price
                    trade["exit_time"] = now
                    trade["status"] = "CLOSED"
                    trade["close_reason"] = close_reason
                    trade["fee_paid"] = slice_total_fee
                    trade["pnl"] = slice_pnl_ada
                    trade["pnl_pct"] = round(slice_pnl_pct, 2)
                    closed_trades.append(trade)
                else:
                    closed_slice = {
                        "trade_id": f"{tid}_p{uuid.uuid4().hex[:4]}",
                        "market_type": "DEX",
                        "asset": pair,
                        "side": "BUY",
                        "entry_price": trade["entry_price"],
                        "exit_price": effective_exit_price,
                        "quantity": close_qty,
                        "cost_basis": alloc_cost,
                        "stop_loss": trade["stop_loss"],
                        "take_profit": trade["take_profit"],
                        "fee_paid": slice_total_fee,
                        "slippage": round(slippage_pct, 3),
                        "pnl": slice_pnl_ada,
                        "pnl_pct": round(slice_pnl_pct, 2),
                        "status": "CLOSED",
                        "entry_time": trade["entry_time"],
                        "exit_time": now,
                        "close_reason": close_reason,
                    }
                    closed_trades.append(closed_slice)

                remaining -= close_qty

            return {
                "success": True,
                "is_fifo_close": True,
                "trade": closed_trades[0],
                "closed_trades": closed_trades,
                "updated_open_trades": updated_open_trades,
            }

        return {"success": False, "error": f"Invalid side {side}"}

    def check_open_positions(self, current_prices: Dict[str, float]) -> List[Dict[str, Any]]:
        """Evaluate open DEX positions for TP/SL triggers"""
        closed_trades = []
        for trade_id, trade in list(self.open_positions.items()):
            symbol = trade["asset"]
            cur_price = current_prices.get(symbol)
            if not cur_price:
                continue

            sl = trade["stop_loss"]
            tp = trade["take_profit"]
            qty = trade["quantity"]
            side = trade["side"]

            hit_reason = None
            if side == "BUY":
                if cur_price >= tp:
                    hit_reason = "TAKE_PROFIT"
                elif cur_price <= sl:
                    hit_reason = "STOP_LOSS"

            if hit_reason:
                # Sell tokens back to ADA (deduct BOTH entry fee and exit fee in PnL)
                revenue_ada = cur_price * qty
                exit_fee = self.batcher_fee_ada + self.network_fee_ada
                net_ada = revenue_ada - exit_fee
                entry_fee = trade["fee_paid"]
                total_fee = entry_fee + exit_fee
                pnl_ada = net_ada - (trade["cost_basis"] + entry_fee)
                pnl_pct = (pnl_ada / trade["cost_basis"]) * 100.0 if trade["cost_basis"] > 0 else 0.0

                self.night_balance = max(0.0, self.night_balance - qty)
                if self.night_balance < 1e-10:
                    self.night_balance = 0.0
                self.ada_balance += net_ada

                trade["exit_price"] = cur_price
                trade["exit_time"] = datetime.now(timezone.utc)
                trade["status"] = "CLOSED"
                trade["close_reason"] = hit_reason
                trade["fee_paid"] = total_fee
                trade["pnl"] = pnl_ada
                trade["pnl_pct"] = round(pnl_pct, 2)

                closed_trades.append(trade)
                del self.open_positions[trade_id]

        return closed_trades
