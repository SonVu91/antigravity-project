import numpy as np
import pandas as pd
import pytest

from src.core import range_engine as rg
from src.core.models import RangeBox


def build_box_df(box_len=45, trending=False):
    rows = []
    price = 100.0
    for _ in range(20):  # ná»n pháº³ng
        rows.append((price, price + 0.3, price - 0.3, price))
    for _ in range(15):  # nhá»‹p Ä‘áº©y máº¡nh 100 -> 125
        nxt = price + (25 / 15)
        rows.append((price, nxt + 0.3, price - 0.2, nxt))
        price = nxt
    # há»™p: sÃ³ng tam giÃ¡c 125 <-> 133
    for i in range(box_len):
        step = i % 10
        nxt = 125 + 1.6 * (step if step <= 5 else 10 - step)
        rows.append((price, max(price, nxt) + 0.5 if False else max(price, nxt) + 0.0, min(price, nxt), nxt))
        price = nxt
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"])
    # rÃ¢u Ä‘á»“ng Ä‘á»u Â±0.5 Ä‘á»ƒ Ä‘á»‰nh/Ä‘Ã¡y báº±ng nhau
    df.loc[20 + 15:, "high"] = df.loc[20 + 15:, ["open", "close"]].max(axis=1) + 0.5
    df.loc[20 + 15:, "low"] = df.loc[20 + 15:, ["open", "close"]].min(axis=1) - 0.5
    df["volume"] = 100.0
    if trending:
        c = np.arange(100.0, 100.0 + len(df) * 2, 2.0)
        df = pd.DataFrame({"open": c - 1, "high": c + 1, "low": c - 1.5, "close": c, "volume": 100.0})
    return df


def test_find_range_box_freeze_levels():
    df = build_box_df()
    box = rg.find_range_box(df, "4h", "BTC")
    assert box is not None
    assert box.high == pytest.approx(133.5)
    assert box.low == pytest.approx(124.5)
    assert box.width_pct >= 4.5
    assert box.status == "ACTIVE"


def test_no_box_in_trend():
    assert rg.find_range_box(build_box_df(trending=True), "4h", "BTC") is None


def test_width_filter_per_coin():
    df = build_box_df()
    assert rg.find_range_box(df, "4h", "BTC") is not None
    assert rg.find_range_box(df, "4h", "NIGHT") is None  # cáº§n >= 10%


def test_pre_impulse_required():
    from src.core import indicators as ind
    df = build_box_df()
    atr_ = ind.atr(df).to_numpy()
    assert rg.pre_impulse_ok(df, 36, atr_, "4h")       # sau nhịp đẩy 100 -> 125
    assert not rg.pre_impulse_ok(df, 12, atr_, "4h")   # đoạn phẳng + không đủ nến
    flat = df.iloc[:20]
    assert not rg.pre_impulse_ok(flat, 20, ind.atr(flat).to_numpy(), "4h")

def test_min_box_width_table():
    assert rg.min_box_width("ADA", "1d") == 14.0
    assert rg.min_box_width("NIGHT", "4h") == 10.0


def _box():
    return RangeBox("4h", 133.5, 124.5, 30, 60, atr=3.0, width_pct=7.2)


def test_box_limit_coordinates():
    b = _box()
    s = rg.box_limit_signal(b, "BTC/USDT", "long")
    assert s is not None and s.mode == "BOX_LIMIT"
    assert s.entry == pytest.approx(124.5 + 0.12 * 9)
    assert s.tp2 == pytest.approx(133.5 - 0.12 * 9)
    assert s.sl == pytest.approx(124.5 - 0.6 * 3)
    sh = rg.box_limit_signal(b, "BTC/USDT", "short")
    assert sh.entry == pytest.approx(133.5 - 0.12 * 9) and sh.sl == pytest.approx(133.5 + 1.8)
    assert s.project_id is None


def test_box_deviation_requires_close_back_inside():
    b = _box()
    ok = pd.DataFrame([{"open": 125, "high": 125.5, "low": 123.5, "close": 125.0}])
    s = rg.box_deviation_signal(b, ok, "BTC/USDT")
    assert s and s.side == "long" and s.mode == "BOX_DEVIATION"
    assert s.sl == pytest.approx(123.5 - 0.2 * 3)
    assert s.tp2 == pytest.approx(124.5 + 0.85 * 9)
    closed_outside = pd.DataFrame([{"open": 125, "high": 125.5, "low": 123.0, "close": 123.5}])
    assert rg.box_deviation_signal(b, closed_outside, "BTC/USDT") is None
    sh = pd.DataFrame([{"open": 132, "high": 134.5, "low": 131.5, "close": 133.0}])
    assert rg.box_deviation_signal(b, sh, "BTC/USDT").side == "short"


def test_box_broken_and_cycles():
    b = _box()
    rows = [(128, 134, 127, 133), (130, 131, 124, 125), (127, 134, 126, 133), (128, 129, 124, 125)]
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"])
    df = pd.concat([pd.DataFrame([(128, 129, 127, 128)] * 61, columns=df.columns), df], ignore_index=True)
    rg.update_box(b, df)
    assert b.cycles == 3 and b.status == "ACTIVE"
    assert not rg.cycle_allowed(b)  # 4h cap = 3
    brk = pd.concat([df, pd.DataFrame([(133, 136, 132, 135.5)], columns=df.columns)], ignore_index=True)
    b2 = _box()
    rg.update_box(b2, brk)
    assert b2.status == "BROKEN"


def test_box_single_tp_and_metadata():
    b = _box()
    s = rg.box_limit_signal(b, "BTC/USDT", "long", htf_trend="bearish")
    assert s is not None
    assert s.tp1 is None and s.tp_mode == "SINGLE_TP"
    assert s.grade_label == "Box Vòng 1/3"
    assert s.is_counter_trend and s.quality_multiplier == 0.5
    assert s.expected_profit_pct == pytest.approx((s.tp2 - s.entry) / s.entry * 100.0)
    assert s.tp2_rr == pytest.approx(s.net_rr)


def test_range_quality_multiplier_rules():
    b_r1 = _box()  # 4h cap=3, cycles=0 (Vòng 1/3)
    s_lim_ok = rg.box_limit_signal(b_r1, "BTC/USDT", "long", htf_trend="bullish")
    s_lim_ct = rg.box_limit_signal(b_r1, "BTC/USDT", "long", htf_trend="bearish")
    assert s_lim_ok is not None and s_lim_ok.quality_multiplier == 0.75
    assert s_lim_ct is not None and s_lim_ct.quality_multiplier == 0.5

    ltf_ok = pd.DataFrame([{"open": 125, "high": 125.5, "low": 123.5, "close": 125.0}])
    s_dev_r1 = rg.box_deviation_signal(b_r1, ltf_ok, "BTC/USDT", htf_trend="bullish")
    s_dev_ct = rg.box_deviation_signal(b_r1, ltf_ok, "BTC/USDT", htf_trend="bearish")
    assert s_dev_r1 is not None and s_dev_r1.quality_multiplier == 1.0
    assert s_dev_ct is not None and s_dev_ct.quality_multiplier == 0.5

    b_last = RangeBox("4h", 133.5, 124.5, 30, 60, atr=3.0, width_pct=7.2, cycles=2)  # Vòng 3/3 (vòng cuối)
    s_dev_last = rg.box_deviation_signal(b_last, ltf_ok, "BTC/USDT", htf_trend="bullish")
    assert s_dev_last is not None and s_dev_last.quality_multiplier == 0.5


def test_range_regime_ok():
    # Đi ngang ổn định -> ADX_14 < 20 -> True
    closes = [100.0 + 2.0 * np.sin(i / 2.0) for i in range(60)]
    sideways_df = pd.DataFrame({
        "open": closes,
        "high": [c + 1.0 for c in closes],
        "low": [c - 1.0 for c in closes],
        "close": closes,
        "volume": 100.0,
    })
    assert rg.range_regime_ok(sideways_df) is True
    # ADX mạnh đang dốc xuống từ > 30 -> True
    falling_from_high = build_box_df(box_len=45, trending=False).iloc[:-4]
    assert rg.range_regime_ok(falling_from_high) is True
    # Xu hướng tăng mạnh -> ADX > 25 -> False
    trend_df = build_box_df(box_len=45, trending=True)
    assert rg.range_regime_ok(trend_df) is False


def test_find_active_range_box_counts_cycles():
    base = build_box_df(box_len=45, trending=False)
    # Sau khi hộp hình thành, giá dao động chạm biên trên -> biên dưới -> biên trên để tạo >= 1 vòng
    extra_rows = [
        (128.0, 133.0, 127.0, 132.5, 100.0),
        (132.5, 132.8, 124.8, 125.5, 100.0),
        (125.5, 133.0, 125.2, 132.2, 100.0),
    ]
    df = pd.concat([base, pd.DataFrame(extra_rows, columns=base.columns)], ignore_index=True)
    box = rg.find_active_range_box(df, "4h", "BTC", lookback_end=20)
    assert box is not None
    assert box.status == "ACTIVE"
    assert box.cycles >= 1


