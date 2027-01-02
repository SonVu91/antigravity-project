import numpy as np
import pandas as pd
import pytest

from src.core import sd_engine as sd
from src.core.models import Signal, Zone


def build_demand_df(touch=False):
    rows = []
    price = 100.0
    for i in range(40):  # nền dao động tạo pivot, ATR ~ 2
        nxt = 100 + 2 * np.sin(i / 2)
        rows.append((price, max(price, nxt) + 0.5, min(price, nxt) - 0.5, nxt, 100.0))
        price = nxt
    # Base: thân nhỏ
    base_open = price
    base_close = price + 0.1
    rows.append((base_open, base_close + 0.1, base_open - 0.1, base_close, 100.0))
    # Impulse mạnh, volume lớn
    o = base_close
    rows.append((o, o + 8.2, o - 0.1, o + 8.0, 400.0))
    top = o + 8.0
    for k in range(10):
        rows.append((top, top + 0.6, top - 0.3, top + 0.2, 100.0))
        top += 0.2
    if touch:
        rows.append((top, top + 0.1, base_open - 0.05, top - 0.2, 100.0))
        rows.append((top, top + 1.0, top - 0.2, top + 0.5, 100.0))
    return pd.DataFrame(rows, columns=["open", "high", "low", "close", "volume"])


def test_htf_trend_shifted_and_bullish():
    close = np.arange(100.0, 400.0)
    df = pd.DataFrame({"open": close - 0.5, "high": close + 0.5, "low": close - 1, "close": close, "volume": 1.0})
    tr = sd.htf_trend_series(df)
    assert tr.iloc[0] == "sideway"
    assert tr.iloc[-1] == "bullish"
    flipped = df.copy()
    flipped.loc[flipped.index[-1], "close"] = 1.0  # nến cuối đột biến: chưa ảnh hưởng nhờ shift(1)
    assert sd.htf_trend_series(flipped).iloc[-1] == "bullish"


def test_detect_zone_demand_fresh_with_bos():
    df = build_demand_df()
    zones = sd.build_zones(df, "1h")
    d = [z for z in zones if z.kind == "demand" and z.formed_idx == 41]
    assert d, zones
    z = d[0]
    assert z.touch_count == 0 and z.bos
    assert z.proximal > z.distal
    assert z.score >= 65 and z.grade in ("S", "A")


def test_touch_count_after_retest():
    zones = sd.build_zones(build_demand_df(touch=True), "1h")
    z = [z for z in zones if z.kind == "demand" and z.formed_idx == 41][0]
    assert z.touch_count == 1


def test_score_and_grades():
    z = Zone("demand", "1h", 10, 9, 0, 0, 1, atr=1, impulse_ratio=3.0, touch_count=0, bos=True, flip=True)
    sd.score_zone(z, overlap_ratio=0.6)
    assert z.score == 30 + 25 + 25 + 20 and z.grade == "S"
    z2 = Zone("demand", "1h", 10, 9, 0, 0, 1, atr=1, impulse_ratio=1.5, touch_count=1)
    sd.score_zone(z2, 0.1)
    assert z2.score == 15 + 12 + 0 + 0 or z2.score == 15 + 13
    assert z2.grade == "C"
    assert [sd.grade_from_score(s) for s in (80, 65, 45, 44)] == ["S", "A", "B", "C"]


def _flat_df(n=30, price=120.0):
    return pd.DataFrame({"open": price, "high": price + 0.5, "low": price - 0.5, "close": price, "volume": 1.0},
                        index=range(n))


def _z(prox, dist, touches=0):
    return Zone("demand", "1h", prox, dist, 1, 1, 2, atr=2.0, impulse_ratio=2.0, touch_count=touches, bos=True)


def test_merge_only_when_both_touch_le_1():
    df = _flat_df()
    merged = sd.merge_zones(df, [_z(101, 99, 0), _z(102, 100.5, 1)])
    assert len(merged) == 1
    m = merged[0]
    assert m.proximal == 102 and m.distal == 99
    assert m.touch_count == 0  # tính lại từ dữ liệu giá
    assert m.score > 0
    assert len(sd.merge_zones(df, [_z(101, 99, 0), _z(102, 100.5, 2)])) == 2
    assert len(sd.merge_zones(df, [_z(101, 99, 0), _z(110, 108, 0)])) == 2  # cách xa


def test_merge_rejects_too_thick():
    df = _flat_df()
    assert len(sd.merge_zones(df, [_z(103, 99, 0), _z(106, 101, 0)])) == 2


def test_flip_zone_created_when_demand_broken():
    df = build_demand_df()
    n = len(df)
    last = df.iloc[-1]["close"]
    extra = pd.DataFrame([(last, last + 0.1, 90.0, 92.0, 100.0), (92.0, 93.0, 91.0, 92.5, 100.0)],
                         columns=df.columns)
    z = [z for z in sd.detect_zones(pd.concat([df, extra], ignore_index=True), "1h")
         if z.flip]
    assert z and z[0].kind == "supply"


def test_overlap_ratio():
    z = _z(102, 100)
    assert sd.mtf_overlap_ratio(z, [_z(105, 101)]) == pytest.approx(0.5)
    assert sd.mtf_overlap_ratio(z, [Zone("supply", "1d", 105, 101, 0, 0, 1)]) == 0.0


def test_net_rr_includes_fees_and_blended():
    gross = (110 - 100) / (100 - 95)
    n = sd.net_rr(100, 95, 110)
    assert n < gross
    ref = (10 - 100 * 0.001 - 110 * 0.001) / (5 + 100 * 0.001 + 95 * (0.001 + 0.0005))
    assert n == pytest.approx(ref)
    b = sd.blended_rr(100, 95, 105, 115, w1=0.6)
    assert b == pytest.approx(0.6 * sd.net_rr(100, 95, 105) + 0.4 * sd.net_rr(100, 95, 115))


def test_sl_buffer_default_015_and_configurable():
    z = Zone("demand", "4h", 100, 95, 0, 0, 1, atr=2.0)
    assert sd.build_signal(z, "X", tp2=120).sl == pytest.approx(95 - 0.15 * 2.0)
    assert sd.build_signal(z, "X", tp2=120, sl_buffer_atr=0.3).sl == pytest.approx(95 - 0.6)


def test_tp1_prefers_nearest_b_zone_else_midpoint():
    z = Zone("demand", "4h", 100, 95, 0, 0, 1, atr=2.0)
    far = Zone("supply", "4h", 112, 115, 0, 0, 1, grade="B")
    near = Zone("supply", "4h", 106, 108, 0, 0, 1, grade="B")
    a_grade = Zone("supply", "4h", 103, 105, 0, 0, 1, grade="A")
    wrong_side = Zone("demand", "4h", 104, 102, 0, 0, 1, grade="B")
    assert sd.build_signal(z, "X", tp2=120, b_zones=[far, near, a_grade, wrong_side]).tp1 == 106
    assert sd.build_signal(z, "X", tp2=120, b_zones=[a_grade, wrong_side]).tp1 == 110  # fallback
    zs = Zone("supply", "4h", 100, 105, 0, 0, 1, atr=2.0)
    bd = Zone("demand", "4h", 90, 88, 0, 0, 1, grade="B")
    assert sd.build_signal(zs, "X", tp2=80, b_zones=[bd]).tp1 == 90


def test_build_signal_default_project_none_and_filter():
    z = Zone("demand", "4h", 100, 95, 0, 0, 1, atr=2.0)
    z.score, z.grade = 85, "S"
    sig = sd.build_signal(z, "BTC/USDT", tp2=120)
    assert sig.project_id is None and sig.side == "long"
    assert sig.sl < 95 and sig.net_rr >= 1.8
    assert sd.passes_radar_filter(sig)
    z.grade = "B"
    assert not sd.passes_radar_filter(sd.build_signal(z, "BTC/USDT", tp2=120))


def test_find_tp2_opposing_zone_and_atr_pad_fallback():
    rows = [(100.0, 102.0, 98.0, 100.0, 100.0)] * 25
    rows.append((100.0, 140.0, 99.0, 110.0, 100.0))  # cực trị high = 140
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close", "volume"])
    z = Zone("demand", "4h", 100.0, 95.0, 0, 0, 1, atr=2.0, score=85, grade="S")
    # Vùng cản gần không đủ R:R >= 1.8 -> bỏ qua, chọn vùng cản tiếp theo đạt R:R >= 1.8
    too_close = Zone("supply", "4h", 104.0, 106.0, 0, 0, 1, grade="C")
    valid_opp = Zone("supply", "4h", 118.0, 120.0, 0, 0, 1, grade="C")
    far_opp = Zone("supply", "4h", 130.0, 132.0, 0, 0, 1, grade="A")
    assert sd.find_tp2(z, [z, too_close, valid_opp, far_opp], df) == pytest.approx(118.0)
    # Không có vùng cản đạt R:R -> fallback extreme - 0.3 * ATR_14 (thấp hơn hẳn mũi râu 140)
    fb = sd.find_tp2(z, [z, too_close], df)
    assert fb is not None and 130.0 < fb < 140.0


def test_sd_signal_metadata_and_counter_trend():
    z = Zone("demand", "4h", 100.0, 95.0, 0, 0, 1, atr=2.0, score=85, grade="S")
    s_with = sd.build_signal(z, "BTC/USDT", tp2=120.0, htf_trend="bullish")
    assert s_with.tp_mode == "SPLIT_TP" and s_with.tp1 is not None
    assert s_with.grade_label == "Hạng S (85đ)"
    assert s_with.quality_multiplier == 1.0 and not s_with.is_counter_trend
    assert s_with.expected_profit_pct == pytest.approx(20.0)
    assert s_with.tp2_rr == pytest.approx(s_with.net_rr) and s_with.blended_rr > 0

    s_ct = sd.build_signal(z, "BTC/USDT", tp2=120.0, htf_trend="bearish")
    assert s_ct.is_counter_trend and s_ct.quality_multiplier == 0.5


def test_build_signal_single_tp_mode():
    z = Zone("demand", "4h", 100.0, 95.0, 0, 0, 1, atr=2.0, score=85, grade="S")
    s = sd.build_signal(z, "BTC/USDT", tp2=120.0, htf_trend="bullish", tp_mode="SINGLE_TP")
    assert s.tp_mode == "SINGLE_TP"
    assert s.tp1 is None
    assert s.blended_rr == pytest.approx(s.tp2_rr)


def test_pairs_yaml_locked_sd_config():
    from pathlib import Path
    import yaml

    cfg_path = Path(__file__).resolve().parents[1] / "config" / "pairs.yaml"
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    assert cfg["default_tp_mode"] == "SINGLE_TP"
    assert cfg["sd"]["sl_buffer_atr"] == pytest.approx(0.35)
    assert cfg["sd"]["min_net_rr"] == pytest.approx(2.5)
    assert cfg["sd"]["tier2_enabled"] is True
    assert cfg["sd"]["tier2_min_score"] == 58
    assert cfg["sd"]["tier2_quality_multiplier"] == pytest.approx(0.50)
    assert cfg["auto_trading"]["enabled_engines"] == ["SD"]
    assert cfg["auto_trading"]["timeframes"] == ["4h"]
    for sym in ("BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT", "XRP/USDT", "ADA/USDT", "AVAX/USDT", "SUI/USDT", "DOGE/USDT", "NIGHT/USDT", "NIGHT/ADA"):
        assert sym in cfg["watchlist"]


def test_radar_signals_filters_range_and_min_rr():
    from src.core.analysis import Analysis, radar_signals

    sig_range = Signal(
        symbol="BTC/USDT", timeframe="4h", engine="RANGE", side="long",
        entry=97.0, sl=94.0, tp1=103.0, tp2=106.0, net_rr=2.8,
        grade="A", score=70,
    )
    sig_sd_low_rr = Signal(
        symbol="BTC/USDT", timeframe="4h", engine="SD", side="long",
        entry=97.0, sl=94.0, tp1=None, tp2=104.0, net_rr=2.2,
        grade="S", score=85,
    )
    sig_sd_valid = Signal(
        symbol="BTC/USDT", timeframe="4h", engine="SD", side="long",
        entry=97.0, sl=94.0, tp1=None, tp2=106.0, net_rr=2.6,
        grade="A", score=75,
    )
    an = Analysis(
        symbol="BTC/USDT", timeframe="4h", last_close=100.0, trend="bullish",
        signals=[sig_range, sig_sd_low_rr, sig_sd_valid],
    )
    filtered = radar_signals(an, min_rr=2.5, allowed_engines=("SD",))
    assert filtered == [sig_sd_valid]


def test_tier2_zone_and_near_miss_and_radar_text():
    from src.core.analysis import Analysis, near_miss_zones, radar_signals
    from src.telegram_ui import formatters as fm
    from src.telegram_ui.topic2_handlers import format_signal_card

    z_t2 = Zone("supply", "4h", 104.0, 106.0, 0, 1, 2, atr=1.0, bos=True, touch_count=0, score=64, grade="B")
    z_touched = Zone("supply", "4h", 105.0, 107.0, 0, 1, 2, atr=1.0, bos=True, touch_count=1, score=60, grade="B")
    assert sd.is_tier2_zone(z_t2, min_score=58) is True
    assert sd.is_tier2_zone(z_touched, min_score=58) is False

    sig_t2 = Signal(
        symbol="BTC/USDT", timeframe="4h", engine="SD", side="short",
        entry=104.0, sl=106.35, tp1=None, tp2=95.0, net_rr=3.2,
        grade="B", score=64, grade_label="Tier 2 · B+ (64đ)",
        tp_mode="SINGLE_TP", quality_multiplier=0.35, note="TIER2 dist=+4.0%",
    )
    an = Analysis(
        symbol="BTC/USDT", timeframe="4h", last_close=100.0, trend="sideway",
        zones=[z_t2, z_touched], signals=[sig_t2],
    )
    assert radar_signals(an, min_rr=2.5, allowed_engines=("SD",), allow_tier2=False) == []
    assert radar_signals(an, min_rr=2.5, allowed_engines=("SD",), allow_tier2=True) == [sig_t2]

    near = near_miss_zones(an, min_rr=2.5, allowed_engines=("SD",), allow_tier2=True)
    assert len(near) == 1 and near[0][0] is z_touched

    txt = fm.radar_text(
        "🎯 Radar định kỳ", [], run_mode="PAPER", min_rr=2.5,
        near_misses=[("BTC/USDT", "4h", z_touched, 5.0, "hạng B sát nút")],
        tier2_enabled=True,
    )
    assert "Tier 2 B+ tươi+BOS" in txt
    assert "Vùng tiềm năng sát nút" in txt

    card = format_signal_card(7, "BTC/USDT", "4h", sig_t2)
    assert "TIER 2 TACTICAL (0.35x)" in card


def test_acquire_instance_lock_prevents_duplicate(tmp_path):
    from src.main import acquire_instance_lock

    lock_file = tmp_path / ".bot.lock"
    h1 = acquire_instance_lock(lock_file)
    assert h1 is not None
    try:
        h2 = acquire_instance_lock(lock_file)
        assert h2 is None
    finally:
        h1.close()
    h3 = acquire_instance_lock(lock_file)
    assert h3 is not None
    h3.close()
