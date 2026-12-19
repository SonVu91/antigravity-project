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


