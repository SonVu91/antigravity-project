"""Unit tests cho src/core/risk_manager.py (đặc tả v4.4 Mục 5.2)."""
from __future__ import annotations

import pytest

from src.core.risk_manager import (
    DEFAULT_FEE_IN,
    DEFAULT_FEE_OUT,
    DEFAULT_SLIPPAGE_SL,
    breakeven_price,
    check_global_account_cap,
    check_project_guards,
    compute_position_size,
    floor_to_step,
    resolve_tp_mode,
    safe_futures_leverage,
    sizing_base,
)
from src.core.sd_engine import effective_risk_dist


def test_floor_to_step_precision_and_non_positive_step():
    # Tránh sai số float kiểu 0.3 / 0.1 = 2.9999999999999996
    assert floor_to_step(0.3, 0.1) == pytest.approx(0.3)
    assert floor_to_step(1.299, 0.05) == pytest.approx(1.25)
    assert floor_to_step(99.99, 1.0) == pytest.approx(99.0)
    assert floor_to_step(12.345, 0.0) == pytest.approx(12.345)
    assert floor_to_step(12.345, -0.1) == pytest.approx(12.345)
    assert floor_to_step(-5.0, 0.1) == 0.0


def test_sizing_base_compound_vs_fixed_base():
    # Khi equity > initial
    assert sizing_base(1000.0, 1500.0, "COMPOUND") == 1500.0
    assert sizing_base(1000.0, 1500.0, "FIXED_BASE") == 1000.0

    # Khi equity < initial: cả hai thu hẹp về equity
    assert sizing_base(1000.0, 800.0, "COMPOUND") == 800.0
    assert sizing_base(1000.0, 800.0, "FIXED_BASE") == 800.0

    # Khi equity âm: kẹp về 0
    assert sizing_base(1000.0, -50.0, "COMPOUND") == 0.0
    assert sizing_base(1000.0, -50.0, "FIXED_BASE") == 0.0


def test_quality_multiplier_scales_risk_and_max_alloc_and_no_leverage_in_max_size():
    # SL rất sát (0.5%) để raw_size > max_size, buộc chạm trần Max_Alloc%
    res_spot_s = compute_position_size(
        entry=100.0,
        sl=99.5,
        side="long",
        market_type="SPOT",
        initial_capital=1000.0,
        project_equity=1000.0,
        base_risk_pct=1.0,
        max_alloc_pct=20.0,
        quality_multiplier=1.0,
        spot_usdt_available=1000.0,
    )
    res_spot_a = compute_position_size(
        entry=100.0,
        sl=99.5,
        side="long",
        market_type="SPOT",
        initial_capital=1000.0,
        project_equity=1000.0,
        base_risk_pct=1.0,
        max_alloc_pct=20.0,
        quality_multiplier=0.75,
        spot_usdt_available=1000.0,
    )
    res_fut_a = compute_position_size(
        entry=100.0,
        sl=100.5,
        side="short",
        market_type="FUTURES",
        initial_capital=1000.0,
        project_equity=1000.0,
        base_risk_pct=1.0,
        max_alloc_pct=20.0,
        quality_multiplier=0.75,
        target_leverage=3,
        futures_usdt_available=1000.0,
    )

    assert res_spot_s.approved and res_spot_a.approved and res_fut_a.approved
    assert res_spot_a.effective_risk_pct == pytest.approx(0.75)
    assert res_spot_a.effective_max_alloc_pct == pytest.approx(15.0)
    assert res_spot_s.notional == pytest.approx(200.0)
    assert res_spot_a.notional == pytest.approx(150.0)
    # Futures target_leverage=3 KHÔNG nhân leverage vào max_size -> notional vẫn bị khóa 150.0
    assert res_fut_a.effective_leverage == 3
    assert res_fut_a.notional == pytest.approx(150.0)
    assert res_fut_a.required_margin == pytest.approx(50.0)


def test_okx_futures_contract_size_and_qty_step():
    # Ví dụ OKX ADA-USDT-SWAP: 1 contract = 10 ADA, bước lệnh 1 contract
    entry, sl = 0.5, 0.525  # SL 5% -> 3x an toàn (5% <= 21.67%)
    eff_dist = effective_risk_dist(entry, sl, DEFAULT_FEE_IN, DEFAULT_FEE_OUT, DEFAULT_SLIPPAGE_SL)
    raw_coin = (1000.0 * 0.01) / eff_dist  # ~373.308 ADA
    expected_contracts = floor_to_step(raw_coin / 10.0, 1.0)  # 37 contracts
    expected_coin = expected_contracts * 10.0  # 370 ADA

    res = compute_position_size(
        entry=entry,
        sl=sl,
        side="short",
        market_type="FUTURES",
        initial_capital=1000.0,
        project_equity=1000.0,
        base_risk_pct=1.0,
        max_alloc_pct=25.0,
        target_leverage=3,
        futures_usdt_available=250.0,
        contract_size=10.0,
        qty_step=1.0,
    )
    assert res.approved is True
    assert res.order_qty == pytest.approx(expected_contracts)
    assert res.coin_size == pytest.approx(expected_coin)
    assert res.notional == pytest.approx(expected_coin * entry)
    assert res.required_margin == pytest.approx((expected_coin * entry) / 3.0)


def test_breakeven_price_both_sides():
    entry = 100.0
    be_long = breakeven_price(entry, "long", fee_in=0.001, fee_out=0.001)
    be_short = breakeven_price(entry, "short", fee_in=0.001, fee_out=0.001)

    assert be_long > entry
    assert be_short < entry
    assert be_long == pytest.approx(100.0 * 1.001 / 0.999)
    assert be_short == pytest.approx(100.0 * 0.999 / 1.001)


def test_safe_futures_leverage_auto_step_down_and_reject():
    # 0.65 / 3 = 0.21666..., 0.65 / 2 = 0.325, 0.65 / 1 = 0.65
    assert safe_futures_leverage(100.0, 120.0, target_leverage=3) == 3  # 20% <= 21.66%
    assert safe_futures_leverage(100.0, 125.0, target_leverage=3) == 2  # 25% -> hạ 2x
    assert safe_futures_leverage(100.0, 140.0, target_leverage=3) == 1  # 40% -> hạ 1x
    assert safe_futures_leverage(100.0, 170.0, target_leverage=3) is None  # 70% -> từ chối
    assert safe_futures_leverage(100.0, 100.0, target_leverage=3) is None  # SL% == 0
    assert safe_futures_leverage(0.0, 90.0, target_leverage=3) is None

    # Tích hợp vào compute_position_size: SL 25% tự hạ xuống 2x; SL 70% từ chối
    res_2x = compute_position_size(
        entry=100.0,
        sl=125.0,
        side="short",
        market_type="FUTURES",
        initial_capital=1000.0,
        project_equity=1000.0,
        base_risk_pct=1.0,
        max_alloc_pct=25.0,
        target_leverage=3,
        futures_usdt_available=500.0,
    )
    assert res_2x.approved is True
    assert res_2x.effective_leverage == 2

    res_reject = compute_position_size(
        entry=100.0,
        sl=170.0,
        side="short",
        market_type="FUTURES",
        initial_capital=1000.0,
        project_equity=1000.0,
        base_risk_pct=1.0,
        max_alloc_pct=25.0,
        target_leverage=3,
        futures_usdt_available=500.0,
    )
    assert res_reject.approved is False
    assert "safety" in res_reject.reason


def test_isolated_spot_and_futures_buckets_and_min_notional():
    # Spot dư tiền nhưng Futures thiếu -> từ chối Short Futures
    res_fut_short = compute_position_size(
        entry=100.0,
        sl=105.0,
        side="short",
        market_type="FUTURES",
        initial_capital=1000.0,
        project_equity=1000.0,
        base_risk_pct=1.0,
        max_alloc_pct=25.0,
        target_leverage=3,
        spot_usdt_available=1000.0,
        futures_usdt_available=10.0,  # không đủ ký quỹ (~64 USDT)
    )
    assert res_fut_short.approved is False
    assert res_fut_short.reason == "insufficient_futures_usdt"

    # Futures dư tiền nhưng Spot thiếu -> từ chối Long Spot
    res_spot_long = compute_position_size(
        entry=100.0,
        sl=95.0,
        side="long",
        market_type="SPOT",
        initial_capital=1000.0,
        project_equity=1000.0,
        base_risk_pct=1.0,
        max_alloc_pct=25.0,
        spot_usdt_available=50.0,  # không đủ (~190 USDT)
        futures_usdt_available=1000.0,
    )
    assert res_spot_long.approved is False
    assert res_spot_long.reason == "insufficient_spot_usdt"

    # Notional < min_notional -> từ chối
    res_dust = compute_position_size(
        entry=100.0,
        sl=90.0,
        side="long",
        market_type="SPOT",
        initial_capital=50.0,
        project_equity=50.0,
        base_risk_pct=1.0,
        max_alloc_pct=25.0,
        spot_usdt_available=50.0,
        min_notional=10.0,
    )
    assert res_dust.approved is False
    assert res_dust.reason == "below_min_notional"


def test_resolve_tp_mode_fallback_to_single_tp():
    # min_notional = 10 -> 1.2 * min_notional = 12.0
    # notional = 25 -> chân 40% = 10.0 < 12.0 -> fallback SINGLE_TP
    assert resolve_tp_mode("SPLIT_TP", coin_size=0.25, entry=100.0, min_notional=10.0) == "SINGLE_TP"
    # notional = 30 -> chân 40% = 12.0 >= 12.0 -> giữ SPLIT_TP
    assert resolve_tp_mode("SPLIT_TP", coin_size=0.30, entry=100.0, min_notional=10.0) == "SPLIT_TP"
    # Yêu cầu SINGLE_TP thì luôn giữ SINGLE_TP
    assert resolve_tp_mode("SINGLE_TP", coin_size=1.0, entry=100.0, min_notional=10.0) == "SINGLE_TP"

    # Kiểm tích hợp trong compute_position_size
    res = compute_position_size(
        entry=100.0,
        sl=96.0,
        side="long",
        market_type="SPOT",
        initial_capital=100.0,
        project_equity=100.0,
        base_risk_pct=1.0,
        max_alloc_pct=25.0,
        spot_usdt_available=100.0,
        min_notional=10.0,
        requested_tp_mode="SPLIT_TP",
    )
    assert res.approved is True
    assert res.notional < 30.0
    assert res.tp_mode == "SINGLE_TP"


def test_project_guards_circuit_breaker_exposure_and_correlation():
    # 3 lệnh liên tiếp <= -0.3R -> khóa
    g_streak = check_project_guards(
        project_equity=1000.0,
        open_notional=200.0,
        new_notional=100.0,
        same_side_open_risk_pct=0.5,
        new_risk_pct=0.5,
        daily_loss_pct=1.0,
        recent_closed_r=[1.2, -0.3, -0.5, -1.0],
    )
    assert g_streak.allowed is False
    assert "loss_streak" in g_streak.reason

    # Có 1 lệnh hòa vốn (-0.1R hoặc 0.0R) xen giữa -> KHÔNG khóa
    g_be_minus = check_project_guards(
        project_equity=1000.0,
        open_notional=200.0,
        new_notional=100.0,
        same_side_open_risk_pct=0.5,
        new_risk_pct=0.5,
        daily_loss_pct=1.0,
        recent_closed_r=[-0.8, -0.9, -0.1, -0.5, -0.6],
    )
    assert g_be_minus.allowed is True

    g_be_zero = check_project_guards(
        project_equity=1000.0,
        open_notional=200.0,
        new_notional=100.0,
        same_side_open_risk_pct=0.5,
        new_risk_pct=0.5,
        daily_loss_pct=1.0,
        recent_closed_r=[-1.0, -1.0, 0.0, -0.4, -0.3],
    )
    assert g_be_zero.allowed is True

    # Vượt Max Exposure (> 75%) -> khóa
    g_exp = check_project_guards(
        project_equity=1000.0,
        open_notional=600.0,
        new_notional=200.0,
        same_side_open_risk_pct=0.5,
        new_risk_pct=0.5,
        daily_loss_pct=0.0,
        recent_closed_r=[],
    )
    assert g_exp.allowed is False
    assert "max_exposure" in g_exp.reason

    # Vượt Correlation Cap (> 2.0%) -> khóa
    g_corr = check_project_guards(
        project_equity=1000.0,
        open_notional=200.0,
        new_notional=100.0,
        same_side_open_risk_pct=1.5,
        new_risk_pct=1.0,
        daily_loss_pct=0.0,
        recent_closed_r=[],
    )
    assert g_corr.allowed is False
    assert "correlation_cap" in g_corr.reason

    # Đạt Daily Loss Limit (>= 3.0%) -> khóa
    g_daily = check_project_guards(
        project_equity=1000.0,
        open_notional=100.0,
        new_notional=100.0,
        same_side_open_risk_pct=0.5,
        new_risk_pct=0.5,
        daily_loss_pct=3.0,
        recent_closed_r=[],
    )
    assert g_daily.allowed is False
    assert "daily_loss" in g_daily.reason


def test_global_account_cap():
    ok = check_global_account_cap(
        total_same_side_risk_pct=3.0,
        new_risk_pct=1.0,
        total_daily_loss_pct=4.5,
    )
    assert ok.allowed is True

    over_risk = check_global_account_cap(
        total_same_side_risk_pct=3.5,
        new_risk_pct=1.0,
        total_daily_loss_pct=2.0,
    )
    assert over_risk.allowed is False
    assert "global_same_side_risk_cap" in over_risk.reason

    over_loss = check_global_account_cap(
        total_same_side_risk_pct=1.0,
        new_risk_pct=0.5,
        total_daily_loss_pct=5.0,
    )
    assert over_loss.allowed is False
    assert "global_daily_loss_cap" in over_loss.reason
