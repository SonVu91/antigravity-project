"""Module quản trị rủi ro thuần toán học theo đặc tả v4.4 (không I/O)."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN
from typing import Optional

from .sd_engine import effective_risk_dist

DEFAULT_MAX_EXPOSURE_PCT = 75.0
DEFAULT_CORRELATION_CAP_PCT = 2.0
DEFAULT_DAILY_LOSS_LIMIT_PCT = 3.0
DEFAULT_LOSS_STREAK_LIMIT = 3
LOSS_STREAK_MIN_R = -0.3
FUTURES_SL_SAFETY_NUMERATOR = 0.65
DEFAULT_FEE_IN = 0.001
DEFAULT_FEE_OUT = 0.001
DEFAULT_SLIPPAGE_SL = 0.0005


@dataclass
class SizingResult:
    approved: bool
    reason: str
    coin_size: float
    order_qty: float
    notional: float
    required_margin: float
    effective_leverage: int
    effective_risk_pct: float
    effective_max_alloc_pct: float
    effective_risk_dist: float
    breakeven_price: float
    tp_mode: str


@dataclass
class GuardResult:
    allowed: bool
    reason: str


def floor_to_step(value: float, step: float) -> float:
    """Làm tròn xuống theo bội số step bằng Decimal để tránh sai số float."""
    if step <= 0.0:
        return float(value)
    if value <= 0.0:
        return 0.0
    d_val = Decimal(str(value))
    d_step = Decimal(str(step))
    steps = (d_val / d_step).to_integral_value(rounding=ROUND_DOWN)
    return float(steps * d_step)


def sizing_base(initial_capital: float, project_equity: float, mode: str = "COMPOUND") -> float:
    """Tính vốn gốc dùng để định cỡ lệnh theo chế độ COMPOUND hoặc FIXED_BASE."""
    mode_norm = mode.upper()
    if mode_norm == "COMPOUND":
        return max(float(project_equity), 0.0)
    if mode_norm == "FIXED_BASE":
        return max(min(float(initial_capital), float(project_equity)), 0.0)
    raise ValueError(f"Unsupported compound_mode: {mode}")


def breakeven_price(
    entry: float,
    side: str,
    fee_in: float = DEFAULT_FEE_IN,
    fee_out: float = DEFAULT_FEE_OUT,
) -> float:
    """Tính giá hòa vốn sau phí cho cả 2 chiều long và short."""
    side_norm = side.lower()
    if side_norm == "long":
        return entry * (1.0 + fee_in) / (1.0 - fee_out)
    if side_norm == "short":
        return entry * (1.0 - fee_in) / (1.0 + fee_out)
    raise ValueError(f"Unsupported side: {side}")


def safe_futures_leverage(
    entry: float,
    sl: float,
    target_leverage: int = 3,
) -> Optional[int]:
    """Chọn đòn bẩy Futures cao nhất trong [1..min(target_leverage, 3)] thỏa SL% <= 0.65 / lev."""
    if entry <= 0.0 or target_leverage < 1:
        return None
    sl_pct = abs(entry - sl) / entry
    if sl_pct <= 0.0:
        return None
    max_lev = min(int(target_leverage), 3)
    for lev in range(max_lev, 0, -1):
        if sl_pct <= FUTURES_SL_SAFETY_NUMERATOR / lev:
            return lev
    return None


def resolve_tp_mode(
    requested_tp_mode: str,
    coin_size: float,
    entry: float,
    min_notional: float = 10.0,
    split_tail_weight: float = 0.4,
) -> str:
    """Tự fallback SPLIT_TP -> SINGLE_TP nếu chân 40% nhỏ hơn 1.2 * min_notional."""
    if requested_tp_mode == "SPLIT_TP":
        tail_notional = split_tail_weight * coin_size * entry
        if tail_notional < 1.2 * min_notional:
            return "SINGLE_TP"
    return requested_tp_mode


def compute_position_size(
    *,
    entry: float,
    sl: float,
    side: str,
    market_type: str,
    initial_capital: float,
    project_equity: float,
    base_risk_pct: float,
    max_alloc_pct: float,
    quality_multiplier: float = 1.0,
    compound_mode: str = "COMPOUND",
    target_leverage: int = 3,
    spot_usdt_available: float = 0.0,
    futures_usdt_available: float = 0.0,
    contract_size: float = 1.0,
    qty_step: float = 0.0,
    min_notional: float = 10.0,
    requested_tp_mode: str = "SPLIT_TP",
    fee_in: float = DEFAULT_FEE_IN,
    fee_out: float = DEFAULT_FEE_OUT,
    slippage_sl: float = DEFAULT_SLIPPAGE_SL,
) -> SizingResult:
    """Tính khối lượng ròng, kiểm chống thanh lý, tách ngăn Spot/Futures và fallback TP mode."""
    side_norm = side.lower()
    mkt = market_type.upper()

    eff_risk = base_risk_pct * quality_multiplier
    eff_max_alloc = max_alloc_pct * quality_multiplier

    def _reject(
        reason: str,
        *,
        coin_size: float = 0.0,
        order_qty: float = 0.0,
        notional: float = 0.0,
        required_margin: float = 0.0,
        eff_lev: int = 1,
        eff_dist: float = 0.0,
        be: float = 0.0,
        tp_mode: str = requested_tp_mode,
    ) -> SizingResult:
        return SizingResult(
            approved=False,
            reason=reason,
            coin_size=coin_size,
            order_qty=order_qty,
            notional=notional,
            required_margin=required_margin,
            effective_leverage=eff_lev,
            effective_risk_pct=eff_risk,
            effective_max_alloc_pct=eff_max_alloc,
            effective_risk_dist=eff_dist,
            breakeven_price=be,
            tp_mode=tp_mode,
        )

    if side_norm not in ("long", "short"):
        return _reject(f"invalid_side:{side}")
    if mkt not in ("SPOT", "FUTURES"):
        return _reject(f"invalid_market_type:{market_type}")
    if entry <= 0.0 or sl <= 0.0 or entry == sl:
        return _reject("invalid_entry_or_sl")
    if base_risk_pct <= 0.0 or max_alloc_pct <= 0.0 or quality_multiplier <= 0.0:
        return _reject("invalid_risk_params")

    base = sizing_base(initial_capital, project_equity, compound_mode)
    if base <= 0.0:
        return _reject("non_positive_sizing_base")

    eff_dist = effective_risk_dist(entry, sl, fee_in, fee_out, slippage_sl)
    if eff_dist <= 0.0:
        return _reject("non_positive_risk_dist")

    be = breakeven_price(entry, side_norm, fee_in, fee_out)

    raw_size = (base * (eff_risk / 100.0)) / eff_dist
    max_size = (base * (eff_max_alloc / 100.0)) / entry  # KHÔNG nhân leverage
    coin_size = min(raw_size, max_size)

    if mkt == "FUTURES":
        eff_lev = safe_futures_leverage(entry, sl, target_leverage)
        if eff_lev is None:
            return _reject(
                "sl_exceeds_futures_safety_limit",
                eff_lev=0,
                eff_dist=eff_dist,
                be=be,
            )
        if contract_size <= 0.0:
            return _reject(
                "invalid_contract_size",
                eff_lev=eff_lev,
                eff_dist=eff_dist,
                be=be,
            )
        order_qty = floor_to_step(coin_size / contract_size, qty_step)
        coin_size = order_qty * contract_size
        notional = coin_size * entry
        required_margin = notional / eff_lev
        if required_margin > futures_usdt_available:
            return _reject(
                "insufficient_futures_usdt",
                coin_size=coin_size,
                order_qty=order_qty,
                notional=notional,
                required_margin=required_margin,
                eff_lev=eff_lev,
                eff_dist=eff_dist,
                be=be,
            )
    else:
        eff_lev = 1
        order_qty = floor_to_step(coin_size, qty_step)
        coin_size = order_qty
        notional = coin_size * entry
        required_margin = notional
        if required_margin > spot_usdt_available:
            return _reject(
                "insufficient_spot_usdt",
                coin_size=coin_size,
                order_qty=order_qty,
                notional=notional,
                required_margin=required_margin,
                eff_lev=eff_lev,
                eff_dist=eff_dist,
                be=be,
            )

    if notional < min_notional:
        return _reject(
            "below_min_notional",
            coin_size=coin_size,
            order_qty=order_qty,
            notional=notional,
            required_margin=required_margin,
            eff_lev=eff_lev,
            eff_dist=eff_dist,
            be=be,
        )

    tp_mode = resolve_tp_mode(requested_tp_mode, coin_size, entry, min_notional=min_notional)
    return SizingResult(
        approved=True,
        reason="OK",
        coin_size=coin_size,
        order_qty=order_qty,
        notional=notional,
        required_margin=required_margin,
        effective_leverage=eff_lev,
        effective_risk_pct=eff_risk,
        effective_max_alloc_pct=eff_max_alloc,
        effective_risk_dist=eff_dist,
        breakeven_price=be,
        tp_mode=tp_mode,
    )


def check_project_guards(
    *,
    project_equity: float,
    open_notional: float,
    new_notional: float,
    same_side_open_risk_pct: float,
    new_risk_pct: float,
    daily_loss_pct: float,
    recent_closed_r: list[float],
    max_exposure_pct: float = DEFAULT_MAX_EXPOSURE_PCT,
    correlation_cap_pct: float = DEFAULT_CORRELATION_CAP_PCT,
    daily_loss_limit_pct: float = DEFAULT_DAILY_LOSS_LIMIT_PCT,
    loss_streak_limit: int = DEFAULT_LOSS_STREAK_LIMIT,
) -> GuardResult:
    """Kiểm chốt chặn rủi ro cấp dự án: Exposure, Correlation Cap, Daily Loss & Loss Streak."""
    if project_equity <= 0.0:
        return GuardResult(allowed=False, reason="non_positive_project_equity")

    exposure_pct = ((open_notional + new_notional) / project_equity) * 100.0
    if exposure_pct > max_exposure_pct:
        return GuardResult(
            allowed=False,
            reason=f"max_exposure_exceeded:{exposure_pct:.2f}%>{max_exposure_pct:.2f}%",
        )

    total_same_side_risk = same_side_open_risk_pct + new_risk_pct
    if total_same_side_risk > correlation_cap_pct:
        return GuardResult(
            allowed=False,
            reason=f"correlation_cap_exceeded:{total_same_side_risk:.2f}%>{correlation_cap_pct:.2f}%",
        )

    if daily_loss_pct >= daily_loss_limit_pct:
        return GuardResult(
            allowed=False,
            reason=f"daily_loss_circuit_breaker:{daily_loss_pct:.2f}%>={daily_loss_limit_pct:.2f}%",
        )

    loss_streak = 0
    for r in reversed(recent_closed_r):
        if r <= LOSS_STREAK_MIN_R:
            loss_streak += 1
        else:
            break
    if loss_streak >= loss_streak_limit:
        return GuardResult(
            allowed=False,
            reason=f"loss_streak_circuit_breaker:{loss_streak}>={loss_streak_limit}",
        )

    return GuardResult(allowed=True, reason="OK")


def check_global_account_cap(
    *,
    total_same_side_risk_pct: float,
    new_risk_pct: float,
    total_daily_loss_pct: float,
    global_same_side_risk_cap_pct: float = 4.0,
    global_daily_loss_cap_pct: float = 5.0,
) -> GuardResult:
    """Kiểm chốt chặn rủi ro toàn tài khoản (cộng dồn liên dự án)."""
    combined_risk = total_same_side_risk_pct + new_risk_pct
    if combined_risk > global_same_side_risk_cap_pct:
        return GuardResult(
            allowed=False,
            reason=(
                f"global_same_side_risk_cap_exceeded:"
                f"{combined_risk:.2f}%>{global_same_side_risk_cap_pct:.2f}%"
            ),
        )

    if total_daily_loss_pct >= global_daily_loss_cap_pct:
        return GuardResult(
            allowed=False,
            reason=(
                f"global_daily_loss_cap_exceeded:"
                f"{total_daily_loss_pct:.2f}%>={global_daily_loss_cap_pct:.2f}%"
            ),
        )

    return GuardResult(allowed=True, reason="OK")
