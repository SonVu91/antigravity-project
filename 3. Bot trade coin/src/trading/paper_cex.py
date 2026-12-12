import logging
import uuid
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from config.settings import settings
from src.database.db_session import get_session
from src.database.models import PaperTrade, PortfolioBalance

logger = logging.getLogger("PaperCEX")


class PaperCEXSimulator:
    """
    Realistic Centralized Exchange (CEX) Paper Trading Simulator.
    Applies 0.075% Taker fee and orderbook-based slippage.
    """

    def __init__(self):
        self.initial_usdt = settings.PAPER_INITIAL_USDT
        self.usdt_balance = settings.PAPER_INITIAL_USDT
        self.holdings: Dict[str, float] = {
            "ADA": 0.0,
            "NIGHT": 0.0,
        }
        self.taker_fee_pct = settings.CEX_TAKER_FEE_PCT  # 0.075%
        self.open_trades: Dict[str, Dict[str, Any]] = {}

    def reset(self, initial_usdt: Optional[float] = None) -> None:
        """Reset CEX paper simulator to clean initial capital"""
        if initial_usdt is not None and initial_usdt > 0:
            self.initial_usdt = float(initial_usdt)
        else:
            self.initial_usdt = settings.PAPER_INITIAL_USDT
        self.usdt_balance = self.initial_usdt
        self.holdings = {
            "ADA": 0.0,
            "NIGHT": 0.0,
        }
        self.open_trades = {}

    def get_portfolio_nav(self, current_prices: Dict[str, float]) -> float:
        """Calculate total Net Asset Value (NAV) in USDT"""
        nav = self.usdt_balance
        for asset, qty in self.holdings.items():
            if qty <= 1e-10:
                continue
            price = current_prices.get(f"{asset}/USDT", current_prices.get(asset, 0.0))
            if price <= 0.0:
                # Fallback to entry_price of open trade for this asset
                for t in self.open_trades.values():
                    if t.get("asset", "").startswith(f"{asset}/"):
                        price = t.get("entry_price", 0.0)
                        break
            nav += qty * price
        return nav

    def execute_order(
        self,
        symbol: str,  # e.g., ADA/USDT or NIGHT/USDT
        side: str,    # BUY or SELL
        price: float,
        quantity: float,
        stop_loss: float,
        take_profit: float,
        orderbook_depth: Optional[Dict[str, Any]] = None,
        close_reason: str = "AI_SELL_SIGNAL",
    ) -> Dict[str, Any]:
        """
        Execute paper trade on CEX with fee and slippage modeling.
        - BUY opens a Spot position and deducts (gross_cost + entry_fee) from usdt_balance.
        - SELL uses Spot FIFO Close: closes oldest open BUY positions for `symbol`,
          computes exact 2-way fee Realized PnL, and prevents double-selling.
        """
        base_asset = symbol.split("/")[0]

        # Calculate realistic slippage (0.05% default + depth factor)
        slippage_pct = 0.0005  # 0.05%
        if orderbook_depth:
            # If large quantity, increase slippage slightly
            slippage_pct = min(0.003, 0.0005 + (quantity * price / 50000.0) * 0.0005)

        fill_price = price * (1.0 + slippage_pct) if side == "BUY" else price * (1.0 - slippage_pct)
        gross_cost = fill_price * quantity
        fee = gross_cost * self.taker_fee_pct

        trade_id = f"cex_{uuid.uuid4().hex[:10]}"

        # Dual-layer safety guardrail for SL/TP:
        # Prevents inverted, missing, or cross-denomination SL/TP from triggering instant liquidation/TP
        if side == "BUY":
            rr_mult = getattr(settings, "TAKE_PROFIT_RR_RATIO", 2.0)
            if take_profit <= fill_price * 1.005 or take_profit >= fill_price * 5.0:
                take_profit = fill_price * (1.0 + (rr_mult * 0.03))
            if stop_loss >= fill_price * 0.995 or stop_loss <= fill_price * 0.3 or stop_loss <= 0:
                stop_loss = fill_price * 0.96
        elif side == "SELL":
            if stop_loss <= fill_price * 1.005 or stop_loss >= fill_price * 3.0 or stop_loss <= 0:
                stop_loss = fill_price * 1.04
            if take_profit >= fill_price * 0.995 or take_profit <= 0:
                take_profit = fill_price * 0.92

        if side == "BUY":
            total_required = gross_cost + fee
            if self.usdt_balance < total_required:
                return {
                    "success": False,
                    "error": f"Số dư USDT không đủ. Cần {total_required:.2f} USDT, hiện có {self.usdt_balance:.2f} USDT.",
                }

            self.usdt_balance -= total_required
            self.holdings[base_asset] = self.holdings.get(base_asset, 0.0) + quantity

            trade_record = {
                "trade_id": trade_id,
                "market_type": "CEX",
                "asset": symbol,
                "side": "BUY",
                "entry_price": fill_price,
                "quantity": quantity,
                "cost_basis": gross_cost,
                "stop_loss": round(stop_loss, 6),
                "take_profit": round(take_profit, 6),
                "fee_paid": fee,
                "slippage": round(slippage_pct * 100.0, 3),
                "status": "OPEN",
                "entry_time": datetime.now(timezone.utc),
            }
            self.open_trades[trade_id] = trade_record
            return {"success": True, "trade": trade_record}

        elif side == "SELL":
            # Spot FIFO Close: only sell against existing open BUY positions for this symbol
            matching_open = [
                (tid, t) for tid, t in self.open_trades.items()
                if t.get("asset") == symbol and t.get("side") == "BUY" and t.get("quantity", 0.0) > 1e-10
            ]
            matching_open.sort(key=lambda item: item[1].get("entry_time") or datetime.min.replace(tzinfo=timezone.utc))

            total_open_qty = sum(t["quantity"] for _, t in matching_open)
            if total_open_qty <= 1e-10:
                return {
                    "success": False,
                    "error": f"Không có vị thế BUY `{symbol}` nào đang mở để bán (Spot FIFO).",
                }

            qty_to_close = min(quantity, total_open_qty) if quantity > 0 else total_open_qty
            remaining = qty_to_close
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
                    del self.open_trades[tid]
                else:
                    ratio = close_qty / open_qty
                    alloc_cost = trade["cost_basis"] * ratio
                    alloc_entry_fee = trade["fee_paid"] * ratio
                    trade["quantity"] = open_qty - close_qty
                    trade["cost_basis"] = trade["cost_basis"] - alloc_cost
                    trade["fee_paid"] = trade["fee_paid"] - alloc_entry_fee
                    updated_open_trades.append(trade)

                gross_rev = fill_price * close_qty
                exit_fee = gross_rev * self.taker_fee_pct
                net_rev = gross_rev - exit_fee
                total_fee = alloc_entry_fee + exit_fee
                net_pnl = net_rev - (alloc_cost + alloc_entry_fee)
                pnl_pct = (net_pnl / alloc_cost) * 100.0 if alloc_cost > 0 else 0.0

                self.holdings[base_asset] = max(0.0, self.holdings.get(base_asset, 0.0) - close_qty)
                if self.holdings[base_asset] < 1e-10:
                    self.holdings[base_asset] = 0.0
                self.usdt_balance += net_rev

                if is_full:
                    trade["exit_price"] = fill_price
                    trade["exit_time"] = now
                    trade["status"] = "CLOSED"
                    trade["close_reason"] = close_reason
                    trade["fee_paid"] = total_fee
                    trade["pnl"] = net_pnl
                    trade["pnl_pct"] = round(pnl_pct, 2)
                    closed_trades.append(trade)
                else:
                    closed_slice = {
                        "trade_id": f"{tid}_p{uuid.uuid4().hex[:4]}",
                        "market_type": "CEX",
                        "asset": symbol,
                        "side": "BUY",
                        "entry_price": trade["entry_price"],
                        "exit_price": fill_price,
                        "quantity": close_qty,
                        "cost_basis": alloc_cost,
                        "stop_loss": trade["stop_loss"],
                        "take_profit": trade["take_profit"],
                        "fee_paid": total_fee,
                        "slippage": round(slippage_pct * 100.0, 3),
                        "pnl": net_pnl,
                        "pnl_pct": round(pnl_pct, 2),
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
        """
        Evaluate open positions against latest market prices for Take-Profit or Stop-Loss.
        """
        closed_trades = []
        for trade_id, trade in list(self.open_trades.items()):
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
            elif side == "SELL":
                if cur_price <= tp:
                    hit_reason = "TAKE_PROFIT"
                elif cur_price >= sl:
                    hit_reason = "STOP_LOSS"

            if hit_reason:
                gross_rev = cur_price * qty
                exit_fee = gross_rev * self.taker_fee_pct
                net_rev = gross_rev - exit_fee
                entry_fee = trade["fee_paid"]
                total_fee = entry_fee + exit_fee
                net_pnl = net_rev - (trade["cost_basis"] + entry_fee)
                pnl_pct = (net_pnl / trade["cost_basis"]) * 100.0 if trade["cost_basis"] > 0 else 0.0

                base_asset = symbol.split("/")[0]
                self.holdings[base_asset] = max(0.0, self.holdings.get(base_asset, 0.0) - qty)
                if self.holdings[base_asset] < 1e-10:
                    self.holdings[base_asset] = 0.0
                self.usdt_balance += net_rev

                trade["exit_price"] = cur_price
                trade["exit_time"] = datetime.now(timezone.utc)
                trade["status"] = "CLOSED"
                trade["close_reason"] = hit_reason
                trade["fee_paid"] = total_fee
                trade["pnl"] = net_pnl
                trade["pnl_pct"] = round(pnl_pct, 2)

                closed_trades.append(trade)
                del self.open_trades[trade_id]

        return closed_trades
