"""Bộ Backtest 2 Tầng (Single-Pair + LTF và Multi-Pair Portfolio Replay) theo đặc tả v4.4.

Kiến trúc 1 chiều: chỉ import stdlib, numpy/pandas và src.core (không I/O, không execution/telegram_ui).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import pandas as pd

from src.core import analysis as core_analysis
from src.core import risk_manager as rm
from src.core import sd_engine as sd
from src.core.models import Signal, Zone

_TIMEFRAME_DELTAS: Dict[str, pd.Timedelta] = {
    "1m": pd.Timedelta(minutes=1),
    "3m": pd.Timedelta(minutes=3),
    "5m": pd.Timedelta(minutes=5),
    "15m": pd.Timedelta(minutes=15),
    "30m": pd.Timedelta(minutes=30),
    "1h": pd.Timedelta(hours=1),
    "2h": pd.Timedelta(hours=2),
    "4h": pd.Timedelta(hours=4),
    "6h": pd.Timedelta(hours=6),
    "8h": pd.Timedelta(hours=8),
    "12h": pd.Timedelta(hours=12),
    "1d": pd.Timedelta(days=1),
    "1w": pd.Timedelta(weeks=1),
}
_FUNDING_PERIOD_NS = 8 * 3600 * 1_000_000_000
_SPLIT_TP1_WEIGHT = 0.6


@dataclass
class BacktestConfig:
    initial_capital: float = 1000.0
    spot_ratio: float = 0.75
    futures_ratio: float = 0.25
    compound_mode: str = "COMPOUND"
    target_leverage: int = 3
    fee_maker: float = 0.0008
    fee_taker: float = 0.001
    slippage_sl: float = 0.0005
    funding_rate_8h: float = 0.0001
    default_tp_mode: str = "SPLIT_TP"
    sl_buffer_atr: float = 0.15
    min_net_rr: float = 1.8
    warmup_bars: int = 60
    max_pending_bars: int = 12
    min_notional: float = 10.0
    max_exposure_pct: float = rm.DEFAULT_MAX_EXPOSURE_PCT
    correlation_cap_pct: float = rm.DEFAULT_CORRELATION_CAP_PCT
    daily_loss_limit_pct: float = rm.DEFAULT_DAILY_LOSS_LIMIT_PCT
    loss_streak_limit: int = rm.DEFAULT_LOSS_STREAK_LIMIT
    window_bars: int = 400
    allow_counter_trend: bool = True
    allow_box_limit: bool = True
    allowed_engines: Optional[Tuple[str, ...]] = None


@dataclass
class BacktestTrade:
    symbol: str
    timeframe: str
    engine: str
    side: str
    market_type: str          # "SPOT" | "FUTURES"
    mode: str
    tp_mode: str
    entry_ts: object
    exit_ts: object
    entry_price: float
    exit_price: float
    sl: float
    tp1: Optional[float]
    tp2: float
    coin_size: float
    notional: float
    effective_leverage: int
    risk_usdt: float
    gross_pnl_usdt: float
    fees_usdt: float
    funding_usdt: float
    net_pnl_usdt: float
    net_pnl_r: float
    exit_reason: str          # "SL" | "TP" | "TP2" | "TP1_BE" | "END_OF_DATA"
    is_counter_trend: bool = False
    grade: str = ""


@dataclass
class BacktestReport:
    trades: List[BacktestTrade]
    equity_curve: List[Tuple[object, float]]
    initial_capital: float
    final_equity: float
    total_return_pct: float
    total_trades: int
    win_rate_pct: float
    profit_factor: float
    max_drawdown_pct: float
    avg_r: float
    blocked_counts: Dict[str, int] = field(default_factory=dict)


@dataclass
class _PendingOrder:
    signal: Signal
    created_bar: int
    expires_bar: int
    risk_pct: float
    max_alloc_pct: float


@dataclass
class _OpenPosition:
    symbol: str
    timeframe: str
    engine: str
    side: str
    market_type: str
    mode: str
    tp_mode: str
    entry_ts: object
    entry_price: float
    initial_sl: float
    current_sl: float
    tp1: Optional[float]
    tp2: float
    coin_size: float
    remaining_size: float
    notional: float
    required_margin: float
    effective_leverage: int
    risk_usdt: float
    risk_pct: float
    fee_in_rate: float
    entry_fee_usdt: float
    tp1_hit: bool = False
    realized_gross_pnl: float = 0.0
    realized_exit_fees: float = 0.0
    tp1_closed_size: float = 0.0
    is_counter_trend: bool = False
    grade: str = ""


def summarize_report(
    trades: Sequence[BacktestTrade],
    equity_curve: Sequence[Tuple[object, float]],
    initial_capital: float,
    blocked_counts: Optional[Dict[str, int]] = None,
) -> BacktestReport:
    """Tổng hợp chỉ số hiệu suất từ danh sách lệnh và đường vốn."""
    trade_list = list(trades)
    curve_list = list(equity_curve)

    if curve_list:
        final_equity = float(curve_list[-1][1])
    else:
        final_equity = float(initial_capital) + sum(t.net_pnl_usdt for t in trade_list)

    total_return_pct = (
        ((final_equity - initial_capital) / initial_capital) * 100.0
        if initial_capital > 0.0
        else 0.0
    )

    total_trades = len(trade_list)
    wins = [t.net_pnl_usdt for t in trade_list if t.net_pnl_usdt > 0.0]
    losses = [t.net_pnl_usdt for t in trade_list if t.net_pnl_usdt < 0.0]

    win_rate_pct = (len(wins) / total_trades) * 100.0 if total_trades > 0 else 0.0
    sum_win = sum(wins)
    sum_loss = abs(sum(losses))

    if total_trades == 0:
        profit_factor = 0.0
    elif sum_loss == 0.0:
        profit_factor = float("inf") if sum_win > 0.0 else 0.0
    else:
        profit_factor = sum_win / sum_loss

    peak = float(initial_capital) if initial_capital > 0.0 else 0.0
    max_dd = 0.0
    for _, eq in curve_list:
        eq_val = float(eq)
        if eq_val > peak:
            peak = eq_val
        if peak > 0.0:
            dd = ((peak - eq_val) / peak) * 100.0
            if dd > max_dd:
                max_dd = dd

    avg_r = (
        sum(t.net_pnl_r for t in trade_list) / total_trades
        if total_trades > 0
        else 0.0
    )

    return BacktestReport(
        trades=trade_list,
        equity_curve=curve_list,
        initial_capital=float(initial_capital),
        final_equity=final_equity,
        total_return_pct=total_return_pct,
        total_trades=total_trades,
        win_rate_pct=win_rate_pct,
        profit_factor=profit_factor,
        max_drawdown_pct=max_dd,
        avg_r=avg_r,
        blocked_counts=dict(blocked_counts) if blocked_counts else {},
    )


def _to_utc_timestamp(ts: object) -> Optional[pd.Timestamp]:
    if ts is None:
        return None
    if isinstance(ts, pd.Timestamp):
        if ts.tzinfo is not None:
            return ts.tz_convert("UTC")
        return ts.tz_localize("UTC")
    try:
        parsed = pd.Timestamp(ts)
        if pd.isna(parsed):
            return None
        if parsed.tzinfo is not None:
            return parsed.tz_convert("UTC")
        return parsed.tz_localize("UTC")
    except Exception:  # noqa: BLE001
        return None


def _count_funding_events(entry_ts: object, exit_ts: object) -> int:
    """Đếm số mốc Funding 8h (00:00, 08:00, 16:00 UTC) nằm trong (entry_ts, exit_ts]."""
    t0 = _to_utc_timestamp(entry_ts)
    t1 = _to_utc_timestamp(exit_ts)
    if t0 is None or t1 is None or t1 <= t0:
        return 0
    return int((t1.value // _FUNDING_PERIOD_NS) - (t0.value // _FUNDING_PERIOD_NS))


def _calc_funding_usdt(
    market_type: str,
    entry_ts: object,
    exit_ts: object,
    notional: float,
    funding_rate_8h: float,
) -> float:
    if market_type.upper() != "FUTURES" or funding_rate_8h <= 0.0:
        return 0.0
    events = _count_funding_events(entry_ts, exit_ts)
    return float(notional * funding_rate_8h * events)


def _timeframe_delta(timeframe: str) -> Optional[pd.Timedelta]:
    return _TIMEFRAME_DELTAS.get(timeframe.lower())


def _is_valid_signal(sig: Signal, min_net_rr: float) -> bool:
    if sig.net_rr < min_net_rr:
        return False
    if sig.entry <= 0.0 or sig.sl <= 0.0 or sig.tp2 <= 0.0:
        return False
    side = sig.side.lower()
    if side == "long":
        if not (sig.sl < sig.entry < sig.tp2):
            return False
        if sig.tp1 is not None and not (sig.entry < sig.tp1 <= sig.tp2):
            return False
        return True
    if side == "short":
        if not (sig.tp2 < sig.entry < sig.sl):
            return False
        if sig.tp1 is not None and not (sig.tp2 <= sig.tp1 < sig.entry):
            return False
        return True
    return False


def _signal_priority_key(sig: Signal) -> Tuple[int, int, float]:
    """Ưu tiên BOX_DEVIATION -> SD hạng S/A -> BOX_LIMIT."""
    if sig.mode == "BOX_DEVIATION":
        tier = 3
    elif sig.engine == "SD" and sig.grade == "S":
        tier = 2
    elif sig.engine == "SD" and sig.grade == "A":
        tier = 1
    else:
        tier = 0
    return (tier, int(sig.score), float(sig.net_rr))


def _select_best_signal(
    signals: Sequence[Signal],
    min_net_rr: float,
    cfg: Optional[BacktestConfig] = None,
) -> Optional[Signal]:
    valid: List[Signal] = []
    for s in signals:
        if not _is_valid_signal(s, min_net_rr):
            continue
        if cfg is not None:
            if not cfg.allow_counter_trend and s.is_counter_trend:
                continue
            if not cfg.allow_box_limit and s.mode == "BOX_LIMIT":
                continue
            if cfg.allowed_engines is not None and s.engine not in cfg.allowed_engines:
                continue
        valid.append(s)
    if not valid:
        return None
    return max(valid, key=_signal_priority_key)


def _market_type_for_side(side: str) -> str:
    return "SPOT" if side.lower() == "long" else "FUTURES"


def _classify_block_reason(reason: str) -> str:
    low = reason.lower()
    if "max_exposure" in low:
        return "exposure"
    if "correlation_cap" in low:
        return "correlation"
    if "circuit_breaker" in low or "daily_loss" in low or "loss_streak" in low:
        return "circuit_breaker"
    if "insufficient_spot_usdt" in low or "insufficient_futures_usdt" in low:
        return "bucket_funds"
    return low.split(":")[0]


def _finalize_trade(
    pos: _OpenPosition,
    exit_ts: object,
    final_exit_price: float,
    final_exit_fee_rate: float,
    exit_reason: str,
    config: BacktestConfig,
) -> BacktestTrade:
    rem = pos.remaining_size
    if pos.side == "long":
        rem_gross = rem * (final_exit_price - pos.entry_price)
    else:
        rem_gross = rem * (pos.entry_price - final_exit_price)

    rem_fee = rem * final_exit_price * final_exit_fee_rate
    total_gross = pos.realized_gross_pnl + rem_gross
    total_fees = pos.entry_fee_usdt + pos.realized_exit_fees + rem_fee
    funding_usdt = _calc_funding_usdt(
        pos.market_type, pos.entry_ts, exit_ts, pos.notional, config.funding_rate_8h
    )
    net_pnl = total_gross - total_fees - funding_usdt
    net_pnl_r = (net_pnl / pos.risk_usdt) if pos.risk_usdt > 0.0 else 0.0

    if pos.tp1_hit and pos.tp1 is not None and pos.coin_size > 0.0:
        avg_exit = (pos.tp1_closed_size * pos.tp1 + rem * final_exit_price) / pos.coin_size
    else:
        avg_exit = final_exit_price

    return BacktestTrade(
        symbol=pos.symbol,
        timeframe=pos.timeframe,
        engine=pos.engine,
        side=pos.side,
        market_type=pos.market_type,
        mode=pos.mode,
        tp_mode=pos.tp_mode,
        entry_ts=pos.entry_ts,
        exit_ts=exit_ts,
        entry_price=pos.entry_price,
        exit_price=avg_exit,
        sl=pos.initial_sl,
        tp1=pos.tp1,
        tp2=pos.tp2,
        coin_size=pos.coin_size,
        notional=pos.notional,
        effective_leverage=pos.effective_leverage,
        risk_usdt=pos.risk_usdt,
        gross_pnl_usdt=total_gross,
        fees_usdt=total_fees,
        funding_usdt=funding_usdt,
        net_pnl_usdt=net_pnl,
        net_pnl_r=net_pnl_r,
        exit_reason=exit_reason,
        is_counter_trend=pos.is_counter_trend,
        grade=pos.grade,
    )


def _simulate_candle_exit(
    pos: _OpenPosition,
    high: float,
    low: float,
    ts: object,
    config: BacktestConfig,
) -> Optional[BacktestTrade]:
    """Mô phỏng thoát lệnh bảo thủ trên 1 nến (ưu tiên SL chạm trước nếu cùng nến)."""
    is_long = pos.side == "long"
    sl_hit = (low <= pos.current_sl) if is_long else (high >= pos.current_sl)

    # Nhánh SPLIT_TP chưa chạm TP1
    if pos.tp_mode == "SPLIT_TP" and pos.tp1 is not None and not pos.tp1_hit:
        tp1_hit = (high >= pos.tp1) if is_long else (low <= pos.tp1)

        if sl_hit:
            sl_exec = (
                pos.current_sl * (1.0 - config.slippage_sl)
                if is_long
                else pos.current_sl * (1.0 + config.slippage_sl)
            )
            return _finalize_trade(pos, ts, sl_exec, config.fee_taker, "SL", config)

        if tp1_hit:
            qty1 = pos.coin_size * _SPLIT_TP1_WEIGHT
            if is_long:
                pos.realized_gross_pnl += qty1 * (pos.tp1 - pos.entry_price)
            else:
                pos.realized_gross_pnl += qty1 * (pos.entry_price - pos.tp1)
            pos.realized_exit_fees += qty1 * pos.tp1 * config.fee_maker
            pos.tp1_closed_size = qty1
            pos.remaining_size = pos.coin_size - qty1
            pos.tp1_hit = True
            pos.current_sl = rm.breakeven_price(
                pos.entry_price, pos.side, pos.fee_in_rate, config.fee_taker
            )

            # Nếu cùng nến đó vượt luôn TP2 -> chốt nốt 40% tại TP2
            tp2_hit = (high >= pos.tp2) if is_long else (low <= pos.tp2)
            if tp2_hit:
                return _finalize_trade(pos, ts, pos.tp2, config.fee_maker, "TP2", config)
            return None

        return None

    # Nhánh SINGLE_TP hoặc đã chạm TP1 (đang giữ 40% với SL tại BE)
    tp_hit = (high >= pos.tp2) if is_long else (low <= pos.tp2)

    if sl_hit:
        if pos.tp1_hit:
            return _finalize_trade(pos, ts, pos.current_sl, config.fee_taker, "TP1_BE", config)
        sl_exec = (
            pos.current_sl * (1.0 - config.slippage_sl)
            if is_long
            else pos.current_sl * (1.0 + config.slippage_sl)
        )
        return _finalize_trade(pos, ts, sl_exec, config.fee_taker, "SL", config)

    if tp_hit:
        reason = "TP2" if (pos.tp_mode == "SPLIT_TP" and pos.tp1_hit) else "TP"
        return _finalize_trade(pos, ts, pos.tp2, config.fee_maker, reason, config)

    return None


def _simulate_bar_exit(
    pos: _OpenPosition,
    bar_high: float,
    bar_low: float,
    bar_ts: object,
    config: BacktestConfig,
    ltf_bars: Optional[pd.DataFrame] = None,
) -> Optional[BacktestTrade]:
    """Kiểm thoát lệnh trên 1 nến chính; duyệt tuần tự nến phụ LTF nếu có."""
    if ltf_bars is not None and len(ltf_bars) > 0:
        for ltf_ts, row in ltf_bars.iterrows():
            trade = _simulate_candle_exit(
                pos, float(row["high"]), float(row["low"]), ltf_ts, config
            )
            if trade is not None:
                return trade
        return None
    return _simulate_candle_exit(pos, bar_high, bar_low, bar_ts, config)


def _get_ltf_window(
    ltf_df: Optional[pd.DataFrame],
    bar_ts: object,
    bar_end: Optional[object],
) -> Optional[pd.DataFrame]:
    if ltf_df is None or len(ltf_df) == 0:
        return None
    lo = int(ltf_df.index.searchsorted(bar_ts, side="left"))
    if bar_end is not None:
        hi = int(ltf_df.index.searchsorted(bar_end, side="left"))
        return ltf_df.iloc[lo:hi]
    return ltf_df.iloc[lo:]


def _slice_df_window(df: pd.DataFrame, end_idx: int, window_bars: int) -> pd.DataFrame:
    if window_bars > 0:
        start_w = max(0, end_idx + 1 - window_bars)
        return df.iloc[start_w : end_idx + 1]
    return df.iloc[: end_idx + 1]


def _slice_ltf_tail(
    ltf_df: Optional[pd.DataFrame],
    bar_ts: object,
    max_bars: int = 20,
) -> Optional[pd.DataFrame]:
    if ltf_df is None or len(ltf_df) == 0:
        return None
    pos = int(ltf_df.index.searchsorted(bar_ts, side="right"))
    if pos <= 0:
        return ltf_df.iloc[0:0]
    start = max(0, pos - max_bars)
    return ltf_df.iloc[start:pos]


def _precompute_htf_trend(htf_df: Optional[pd.DataFrame]) -> Optional[pd.Series]:
    if htf_df is None or len(htf_df) == 0:
        return None
    try:
        return sd.htf_trend_series(htf_df)
    except Exception:  # noqa: BLE001
        return None


def _lookup_htf_trend(
    trend_series: Optional[pd.Series],
    bar_ts: object,
) -> Optional[str]:
    if trend_series is None or len(trend_series) == 0:
        return None
    pos = int(trend_series.index.searchsorted(bar_ts, side="right")) - 1
    if pos < 0:
        return None
    return str(trend_series.iloc[pos])


def _mark_to_market_pnl(pos: _OpenPosition, mark_price: float) -> float:
    if pos.side == "long":
        unrealized = pos.remaining_size * (mark_price - pos.entry_price)
    else:
        unrealized = pos.remaining_size * (pos.entry_price - mark_price)
    return pos.realized_gross_pnl + unrealized - pos.entry_fee_usdt - pos.realized_exit_fees


def _build_htf_zones(
    htf_df: Optional[pd.DataFrame],
    bar_ts: object,
    cache: Optional[Dict[str, Tuple[object, Optional[List[Zone]]]]] = None,
    cache_key: str = "_default",
) -> Optional[List[Zone]]:
    if htf_df is None or len(htf_df) == 0:
        return None
    pos = int(htf_df.index.searchsorted(bar_ts, side="right"))
    if pos < 20:
        return None
    last_htf_ts = htf_df.index[pos - 1]
    if cache is not None:
        cached = cache.get(cache_key)
        if cached is not None and cached[0] == last_htf_ts:
            return cached[1]
    hist = htf_df.iloc[:pos]
    zones = sd.build_zones(hist, "1d")
    if cache is not None:
        cache[cache_key] = (last_htf_ts, zones)
    return zones


def _open_position_from_signal(
    sig: Signal,
    entry_price: float,
    entry_ts: object,
    fee_in_rate: float,
    sizing: rm.SizingResult,
) -> _OpenPosition:
    market_type = _market_type_for_side(sig.side)
    side_norm = sig.side.lower()
    risk_usdt = sizing.coin_size * sizing.effective_risk_dist
    entry_fee = sizing.coin_size * entry_price * fee_in_rate
    tp_mode = sizing.tp_mode
    tp1 = sig.tp1 if tp_mode == "SPLIT_TP" else None

    return _OpenPosition(
        symbol=sig.symbol,
        timeframe=sig.timeframe,
        engine=sig.engine,
        side=side_norm,
        market_type=market_type,
        mode=sig.mode,
        tp_mode=tp_mode,
        entry_ts=entry_ts,
        entry_price=entry_price,
        initial_sl=sig.sl,
        current_sl=sig.sl,
        tp1=tp1,
        tp2=sig.tp2,
        coin_size=sizing.coin_size,
        remaining_size=sizing.coin_size,
        notional=sizing.notional,
        required_margin=sizing.required_margin,
        effective_leverage=sizing.effective_leverage,
        risk_usdt=risk_usdt,
        risk_pct=sizing.effective_risk_pct,
        fee_in_rate=fee_in_rate,
        entry_fee_usdt=entry_fee,
        is_counter_trend=bool(sig.is_counter_trend),
        grade=str(sig.grade),
    )


def run_single_pair_backtest(
    df: pd.DataFrame,
    symbol: str,
    timeframe: str,
    *,
    ltf_df: Optional[pd.DataFrame] = None,
    htf_df: Optional[pd.DataFrame] = None,
    config: Optional[BacktestConfig] = None,
    risk_pct: float = 1.0,
    max_alloc_pct: float = 25.0,
) -> BacktestReport:
    """Backtest Tầng 1 (Single-Pair + LTF), chống lookahead và khóa 1 vị thế / cặp."""
    cfg = config or BacktestConfig()
    spot_avail = cfg.initial_capital * cfg.spot_ratio
    futures_avail = cfg.initial_capital * cfg.futures_ratio

    trades: List[BacktestTrade] = []
    equity_curve: List[Tuple[object, float]] = []
    blocked_counts: Dict[str, int] = {}

    open_pos: Optional[_OpenPosition] = None
    pending: Optional[_PendingOrder] = None
    tf_delta = _timeframe_delta(timeframe)
    n = len(df)
    htf_trend_ser = _precompute_htf_trend(htf_df)
    htf_zones_cache: Dict[str, Tuple[object, Optional[List[Zone]]]] = {}

    def _current_equity(mark_price: float) -> float:
        eq = spot_avail + futures_avail
        if open_pos is not None:
            eq += open_pos.required_margin + _mark_to_market_pnl(open_pos, mark_price)
        return eq

    def _record_block(reason: str) -> None:
        key = _classify_block_reason(reason)
        blocked_counts[key] = blocked_counts.get(key, 0) + 1

    def _try_open(
        sig: Signal,
        entry_price: float,
        entry_ts: object,
        fee_in_rate: float,
        mark_price: float,
    ) -> Optional[_OpenPosition]:
        nonlocal spot_avail, futures_avail
        market_type = _market_type_for_side(sig.side)
        project_eq = _current_equity(mark_price)
        sizing = rm.compute_position_size(
            entry=entry_price,
            sl=sig.sl,
            side=sig.side,
            market_type=market_type,
            initial_capital=cfg.initial_capital,
            project_equity=project_eq,
            base_risk_pct=risk_pct,
            max_alloc_pct=max_alloc_pct,
            quality_multiplier=sig.quality_multiplier,
            compound_mode=cfg.compound_mode,
            target_leverage=cfg.target_leverage,
            spot_usdt_available=spot_avail,
            futures_usdt_available=futures_avail,
            min_notional=cfg.min_notional,
            requested_tp_mode=sig.tp_mode or cfg.default_tp_mode,
            fee_in=fee_in_rate,
            fee_out=cfg.fee_taker,
            slippage_sl=cfg.slippage_sl,
        )
        if not sizing.approved:
            _record_block(sizing.reason)
            return None

        if market_type == "SPOT":
            spot_avail -= sizing.required_margin
        else:
            futures_avail -= sizing.required_margin

        return _open_position_from_signal(sig, entry_price, entry_ts, fee_in_rate, sizing)

    start_idx = max(int(cfg.warmup_bars), 0)
    for i in range(start_idx, n):
        bar = df.iloc[i]
        bar_ts = df.index[i]
        bar_high = float(bar["high"])
        bar_low = float(bar["low"])
        bar_close = float(bar["close"])
        bar_end = (
            df.index[i + 1]
            if i + 1 < n
            else (bar_ts + tf_delta if isinstance(bar_ts, pd.Timestamp) and tf_delta else None)
        )
        ltf_window = _get_ltf_window(ltf_df, bar_ts, bar_end)

        # 1. Nếu đang mở vị thế -> chỉ cập nhật thoát lệnh (khóa tối đa 1 vị thế / cặp)
        if open_pos is not None:
            closed = _simulate_bar_exit(
                open_pos, bar_high, bar_low, bar_ts, cfg, ltf_bars=ltf_window
            )
            if closed is not None:
                if open_pos.market_type == "SPOT":
                    spot_avail += open_pos.required_margin + closed.net_pnl_usdt
                else:
                    futures_avail += open_pos.required_margin + closed.net_pnl_usdt
                trades.append(closed)
                open_pos = None
            equity_curve.append((bar_ts, _current_equity(bar_close)))
            continue

        # 2. Nếu có lệnh Limit chờ khớp -> kiểm khớp hoặc hết hạn
        if pending is not None:
            if i > pending.expires_bar:
                pending = None
            elif bar_low <= pending.signal.entry <= bar_high:
                opened = _try_open(
                    pending.signal, pending.signal.entry, bar_ts, cfg.fee_maker, bar_close
                )
                pending = None
                if opened is not None:
                    open_pos = opened
                    equity_curve.append((bar_ts, _current_equity(bar_close)))
                    continue

        # 3. Khi không có vị thế mở & không có lệnh chờ -> gọi analyze không lookahead
        if open_pos is None and pending is None:
            df_hist = _slice_df_window(df, i, cfg.window_bars)
            ltf_hist = _slice_ltf_tail(ltf_df, bar_ts)
            htf_zones = _build_htf_zones(htf_df, bar_ts, cache=htf_zones_cache, cache_key=symbol)
            cur_htf_trend = _lookup_htf_trend(htf_trend_ser, bar_ts)
            an = core_analysis.analyze(
                df_hist,
                timeframe,
                symbol,
                htf_zones=htf_zones,
                sl_buffer_atr=cfg.sl_buffer_atr,
                htf_trend=cur_htf_trend,
                ltf_df=ltf_hist,
                default_tp_mode=cfg.default_tp_mode,
            )
            best = _select_best_signal(an.signals, cfg.min_net_rr, cfg=cfg)
            if best is not None:
                if best.mode == "BOX_DEVIATION":
                    opened = _try_open(best, bar_close, bar_ts, cfg.fee_taker, bar_close)
                    if opened is not None:
                        open_pos = opened
                else:
                    pending = _PendingOrder(
                        signal=best,
                        created_bar=i,
                        expires_bar=i + cfg.max_pending_bars,
                        risk_pct=risk_pct,
                        max_alloc_pct=max_alloc_pct,
                    )

        equity_curve.append((bar_ts, _current_equity(bar_close)))

    # Đóng vị thế còn mở ở cuối dữ liệu
    if open_pos is not None and n > 0:
        last_ts = df.index[-1]
        last_close = float(df["close"].iloc[-1])
        closed = _finalize_trade(
            open_pos, last_ts, last_close, cfg.fee_taker, "END_OF_DATA", cfg
        )
        if open_pos.market_type == "SPOT":
            spot_avail += open_pos.required_margin + closed.net_pnl_usdt
        else:
            futures_avail += open_pos.required_margin + closed.net_pnl_usdt
        trades.append(closed)
        open_pos = None
        if equity_curve:
            equity_curve[-1] = (last_ts, spot_avail + futures_avail)
        else:
            equity_curve.append((last_ts, spot_avail + futures_avail))

    return summarize_report(trades, equity_curve, cfg.initial_capital, blocked_counts)


def run_portfolio_backtest(
    pair_dfs: Dict[str, pd.DataFrame],
    timeframe: str,
    *,
    ltf_dfs: Optional[Dict[str, pd.DataFrame]] = None,
    htf_dfs: Optional[Dict[str, pd.DataFrame]] = None,
    pair_risk_cfg: Optional[Dict[str, dict]] = None,
    config: Optional[BacktestConfig] = None,
) -> BacktestReport:
    """Backtest Tầng 2 (Multi-Pair Portfolio Replay) kiểm Exposure, Correlation Cap & Circuit Breaker."""
    cfg = config or BacktestConfig()
    ltf_map = ltf_dfs or {}
    htf_map = htf_dfs or {}
    risk_map = pair_risk_cfg or {}

    spot_avail = cfg.initial_capital * cfg.spot_ratio
    futures_avail = cfg.initial_capital * cfg.futures_ratio

    trades: List[BacktestTrade] = []
    equity_curve: List[Tuple[object, float]] = []
    blocked_counts: Dict[str, int] = {}

    open_positions: Dict[str, _OpenPosition] = {}
    pending_orders: Dict[str, _PendingOrder] = {}
    last_close_by_sym: Dict[str, float] = {}

    # Ánh xạ nhanh (symbol -> {ts: int_pos})
    pos_index_by_sym: Dict[str, Dict[object, int]] = {}
    all_ts_set = set()
    for sym, df in pair_dfs.items():
        pos_index_by_sym[sym] = {ts: idx for idx, ts in enumerate(df.index)}
        all_ts_set.update(df.index)

    timeline = sorted(all_ts_set)
    tf_delta = _timeframe_delta(timeframe)
    htf_trend_by_sym: Dict[str, Optional[pd.Series]] = {
        sym: _precompute_htf_trend(htf_map.get(sym)) for sym in pair_dfs
    }
    htf_zones_cache: Dict[str, Tuple[object, Optional[List[Zone]]]] = {}

    daily_loss_pct = 0.0
    current_utc_date = None
    recent_closed_r: List[float] = []
    circuit_breaker_until: Optional[pd.Timestamp] = None

    def _record_block(reason: str) -> None:
        key = _classify_block_reason(reason)
        blocked_counts[key] = blocked_counts.get(key, 0) + 1

    def _current_equity() -> float:
        eq = spot_avail + futures_avail
        for sym, pos in open_positions.items():
            mark = last_close_by_sym.get(sym, pos.entry_price)
            eq += pos.required_margin + _mark_to_market_pnl(pos, mark)
        return eq

    def _pair_risk_params(sym: str) -> Tuple[float, float]:
        rc = risk_map.get(sym, {})
        return float(rc.get("risk_pct", 1.0)), float(rc.get("max_alloc_pct", 25.0))

    def _try_open_portfolio(
        sym: str,
        sig: Signal,
        entry_price: float,
        entry_ts: object,
        fee_in_rate: float,
    ) -> Optional[_OpenPosition]:
        nonlocal spot_avail, futures_avail, circuit_breaker_until

        ts_utc = _to_utc_timestamp(entry_ts)
        if circuit_breaker_until is not None and ts_utc is not None:
            if ts_utc < circuit_breaker_until:
                _record_block("circuit_breaker")
                return None
            # Hết 24h khóa -> mở lại và xóa chuỗi thua cũ
            circuit_breaker_until = None
            recent_closed_r.clear()

        market_type = _market_type_for_side(sig.side)
        base_risk_pct, max_alloc_pct = _pair_risk_params(sym)
        project_eq = _current_equity()

        sizing = rm.compute_position_size(
            entry=entry_price,
            sl=sig.sl,
            side=sig.side,
            market_type=market_type,
            initial_capital=cfg.initial_capital,
            project_equity=project_eq,
            base_risk_pct=base_risk_pct,
            max_alloc_pct=max_alloc_pct,
            quality_multiplier=sig.quality_multiplier,
            compound_mode=cfg.compound_mode,
            target_leverage=cfg.target_leverage,
            spot_usdt_available=spot_avail,
            futures_usdt_available=futures_avail,
            min_notional=cfg.min_notional,
            requested_tp_mode=sig.tp_mode or cfg.default_tp_mode,
            fee_in=fee_in_rate,
            fee_out=cfg.fee_taker,
            slippage_sl=cfg.slippage_sl,
        )
        if not sizing.approved:
            _record_block(sizing.reason)
            return None

        open_notional = sum(p.notional for p in open_positions.values())
        same_side_risk = sum(
            p.risk_pct for p in open_positions.values() if p.side == sig.side.lower()
        )
        guard = rm.check_project_guards(
            project_equity=project_eq,
            open_notional=open_notional,
            new_notional=sizing.notional,
            same_side_open_risk_pct=same_side_risk,
            new_risk_pct=sizing.effective_risk_pct,
            daily_loss_pct=daily_loss_pct,
            recent_closed_r=recent_closed_r,
            max_exposure_pct=cfg.max_exposure_pct,
            correlation_cap_pct=cfg.correlation_cap_pct,
            daily_loss_limit_pct=cfg.daily_loss_limit_pct,
            loss_streak_limit=cfg.loss_streak_limit,
        )
        if not guard.allowed:
            _record_block(guard.reason)
            if (
                ("daily_loss_circuit_breaker" in guard.reason or "loss_streak_circuit_breaker" in guard.reason)
                and ts_utc is not None
            ):
                circuit_breaker_until = ts_utc + pd.Timedelta(hours=24)
            return None

        if market_type == "SPOT":
            spot_avail -= sizing.required_margin
        else:
            futures_avail -= sizing.required_margin

        return _open_position_from_signal(sig, entry_price, entry_ts, fee_in_rate, sizing)

    ordered_symbols = list(pair_dfs.keys())
    any_warmup_reached = False

    for ts in timeline:
        ts_utc = _to_utc_timestamp(ts)
        if ts_utc is not None:
            utc_date = ts_utc.date()
            if current_utc_date is None or utc_date != current_utc_date:
                current_utc_date = utc_date
                daily_loss_pct = 0.0
            if circuit_breaker_until is not None and ts_utc >= circuit_breaker_until:
                circuit_breaker_until = None
                recent_closed_r.clear()

        # Cập nhật giá đóng cửa mới nhất của các cặp có nến tại ts
        active_syms_at_ts: List[Tuple[str, int]] = []
        for sym in ordered_symbols:
            idx = pos_index_by_sym[sym].get(ts)
            if idx is not None:
                df = pair_dfs[sym]
                last_close_by_sym[sym] = float(df["close"].iloc[idx])
                if idx >= cfg.warmup_bars:
                    active_syms_at_ts.append((sym, idx))
                    any_warmup_reached = True

        if not any_warmup_reached:
            continue

        # 1. Cập nhật thoát lệnh trước cho tất cả vị thế mở có nến tại ts
        for sym, idx in active_syms_at_ts:
            pos = open_positions.get(sym)
            if pos is None:
                continue
            df = pair_dfs[sym]
            bar = df.iloc[idx]
            bar_end = (
                df.index[idx + 1]
                if idx + 1 < len(df)
                else (ts + tf_delta if isinstance(ts, pd.Timestamp) and tf_delta else None)
            )
            ltf_window = _get_ltf_window(ltf_map.get(sym), ts, bar_end)
            eq_before = _current_equity()
            closed = _simulate_bar_exit(
                pos, float(bar["high"]), float(bar["low"]), ts, cfg, ltf_bars=ltf_window
            )
            if closed is not None:
                if pos.market_type == "SPOT":
                    spot_avail += pos.required_margin + closed.net_pnl_usdt
                else:
                    futures_avail += pos.required_margin + closed.net_pnl_usdt
                trades.append(closed)
                del open_positions[sym]

                if closed.net_pnl_usdt < 0.0 and eq_before > 0.0:
                    daily_loss_pct += (abs(closed.net_pnl_usdt) / eq_before) * 100.0
                recent_closed_r.append(closed.net_pnl_r)

                # Kiểm ngay Circuit Breaker sau khi đóng lệnh
                cb_check = rm.check_project_guards(
                    project_equity=_current_equity(),
                    open_notional=0.0,
                    new_notional=0.0,
                    same_side_open_risk_pct=0.0,
                    new_risk_pct=0.0,
                    daily_loss_pct=daily_loss_pct,
                    recent_closed_r=recent_closed_r,
                    max_exposure_pct=cfg.max_exposure_pct,
                    correlation_cap_pct=cfg.correlation_cap_pct,
                    daily_loss_limit_pct=cfg.daily_loss_limit_pct,
                    loss_streak_limit=cfg.loss_streak_limit,
                )
                if not cb_check.allowed and ts_utc is not None:
                    if (
                        "daily_loss_circuit_breaker" in cb_check.reason
                        or "loss_streak_circuit_breaker" in cb_check.reason
                    ):
                        circuit_breaker_until = ts_utc + pd.Timedelta(hours=24)

        # 2. Kiểm khớp lệnh chờ & quét tín hiệu mới cho các cặp chưa có vị thế mở
        for sym, idx in active_syms_at_ts:
            if sym in open_positions:
                continue
            df = pair_dfs[sym]
            bar = df.iloc[idx]
            bar_high = float(bar["high"])
            bar_low = float(bar["low"])
            bar_close = float(bar["close"])

            pend = pending_orders.get(sym)
            if pend is not None:
                if idx > pend.expires_bar:
                    del pending_orders[sym]
                elif bar_low <= pend.signal.entry <= bar_high:
                    opened = _try_open_portfolio(
                        sym, pend.signal, pend.signal.entry, ts, cfg.fee_maker
                    )
                    del pending_orders[sym]
                    if opened is not None:
                        open_positions[sym] = opened
                        continue

            if sym not in open_positions and sym not in pending_orders:
                df_hist = _slice_df_window(df, idx, cfg.window_bars)
                ltf_hist = _slice_ltf_tail(ltf_map.get(sym), ts)
                htf_zones = _build_htf_zones(htf_map.get(sym), ts, cache=htf_zones_cache, cache_key=sym)
                cur_htf_trend = _lookup_htf_trend(htf_trend_by_sym.get(sym), ts)
                an = core_analysis.analyze(
                    df_hist,
                    timeframe,
                    sym,
                    htf_zones=htf_zones,
                    sl_buffer_atr=cfg.sl_buffer_atr,
                    htf_trend=cur_htf_trend,
                    ltf_df=ltf_hist,
                    default_tp_mode=cfg.default_tp_mode,
                )
                best = _select_best_signal(an.signals, cfg.min_net_rr, cfg=cfg)
                if best is not None:
                    if best.mode == "BOX_DEVIATION":
                        opened = _try_open_portfolio(sym, best, bar_close, ts, cfg.fee_taker)
                        if opened is not None:
                            open_positions[sym] = opened
                    else:
                        base_risk_pct, max_alloc_pct = _pair_risk_params(sym)
                        pending_orders[sym] = _PendingOrder(
                            signal=best,
                            created_bar=idx,
                            expires_bar=idx + cfg.max_pending_bars,
                            risk_pct=base_risk_pct,
                            max_alloc_pct=max_alloc_pct,
                        )

        equity_curve.append((ts, _current_equity()))

    # Đóng tất cả vị thế còn mở khi kết thúc dữ liệu
    if open_positions and timeline:
        last_ts = timeline[-1]
        for sym in list(open_positions.keys()):
            pos = open_positions.pop(sym)
            last_close = last_close_by_sym.get(sym, pos.entry_price)
            closed = _finalize_trade(
                pos, last_ts, last_close, cfg.fee_taker, "END_OF_DATA", cfg
            )
            if pos.market_type == "SPOT":
                spot_avail += pos.required_margin + closed.net_pnl_usdt
            else:
                futures_avail += pos.required_margin + closed.net_pnl_usdt
            trades.append(closed)
        if equity_curve:
            equity_curve[-1] = (last_ts, spot_avail + futures_avail)
        else:
            equity_curve.append((last_ts, spot_avail + futures_avail))

    return summarize_report(trades, equity_curve, cfg.initial_capital, blocked_counts)
