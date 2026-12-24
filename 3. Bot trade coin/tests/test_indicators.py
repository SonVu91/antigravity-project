import numpy as np
import pandas as pd
import pytest

from src.core import indicators as ind


def make_df(n=120, seed=1):
    rng = np.random.default_rng(seed)
    close = 100 + np.cumsum(rng.normal(0, 1, n))
    open_ = np.r_[close[0], close[:-1]]
    high = np.maximum(open_, close) + rng.uniform(0.1, 1, n)
    low = np.minimum(open_, close) - rng.uniform(0.1, 1, n)
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close,
                         "volume": rng.uniform(50, 150, n)})


def test_rma_matches_wilder_recursion():
    s = pd.Series(np.arange(1.0, 61.0))
    out = ind.rma(s, 14)
    ref = np.zeros(len(s))
    ref[0] = s.iloc[0]
    for t in range(1, len(s)):
        ref[t] = ref[t - 1] * (13 / 14) + s.iloc[t] / 14
    assert out.iloc[:13].isna().all()
    np.testing.assert_allclose(out.iloc[13:].to_numpy(), ref[13:], rtol=1e-12)


def test_atr_uses_wilder_and_ema_uses_span():
    df = make_df()
    tr = ind.true_range(df)
    np.testing.assert_allclose(ind.atr(df).dropna().to_numpy(),
                               tr.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean().dropna().to_numpy())
    np.testing.assert_allclose(ind.ema(df["close"], 50).to_numpy(),
                               df["close"].ewm(span=50, adjust=False).mean().to_numpy())


def test_adx_bounds_and_strong_trend():
    close = np.arange(100.0, 300.0)
    df = pd.DataFrame({"open": close - 0.5, "high": close + 0.5, "low": close - 1, "close": close,
                       "volume": 1.0})
    a = ind.adx(df)
    assert a["adx"].dropna().between(0, 100 + 1e-9).all()
    assert a["adx"].iloc[-1] > 50
    assert a["plus_di"].iloc[-1] > a["minus_di"].iloc[-1]


def test_pivots_basic_and_last_r_bars_nan():
    high = [1, 2, 3, 10, 3, 2, 1, 1.5, 1.2, 1.1, 1, 1.1, 1.2]
    df = pd.DataFrame({"high": high, "low": [h - 0.5 for h in high]})
    p = ind.pivots(df, 3, 3)
    assert p["pivot_high"].iloc[3] == 10
    assert p["pivot_high"].iloc[-3:].isna().all()
    assert p["pivot_high"].notna().sum() == 1


def test_pivots_non_repainting():
    df = make_df(200)
    full = ind.pivots(df, 5, 5)
    for cut in (80, 120, 160):
        part = ind.pivots(df.iloc[:cut], 5, 5)
        # má»i pivot Ä‘Ã£ xÃ¡c nháº­n á»Ÿ dá»¯ liá»‡u cáº¯t khÃ´ng Ä‘á»•i khi cÃ³ thÃªm náº¿n tÆ°Æ¡ng lai
        pd.testing.assert_series_equal(part["pivot_high"], full["pivot_high"].iloc[:cut][:cut].where(
            np.arange(cut) < cut - 5), check_names=False)
        pd.testing.assert_series_equal(part["pivot_low"], full["pivot_low"].iloc[:cut].where(
            np.arange(cut) < cut - 5), check_names=False)


def test_confirmed_pivots_delay_right_bars():
    high = [1, 2, 3, 10, 3, 2, 1, 1.5, 1.2, 1.1, 1, 1.1, 1.2]
    df = pd.DataFrame({"high": high, "low": [h - 0.5 for h in high]})
    c = ind.confirmed_pivots(df, 3, 3)
    assert np.isnan(c["pivot_high"].iloc[5])
    assert c["pivot_high"].iloc[6] == 10
    assert c["pivot_high"].iloc[-1] == 10


def test_pivot_params():
    assert ind.PIVOT_PARAMS["15m"] == (5, 5) and ind.PIVOT_PARAMS["1h"] == (5, 5)
    for tf in ("4h", "1d", "1w"):
        assert ind.PIVOT_PARAMS[tf] == (3, 3)
    assert ind.RANGE_PIVOT_PARAMS == (2, 2)


def test_compute_ratio_metrics():
    assert ind.compute_ratio_metrics(pd.Series([1.0] * 5)) is None
    # Chuỗi đi ngang rồi giảm mạnh -> Z-score < -1.5 và RSI thấp
    vals = [1.0] * 25 + [0.6]
    m = ind.compute_ratio_metrics(pd.Series(vals))
    assert m is not None
    assert m["value"] == pytest.approx(0.6)
    assert m["sma20"] == pytest.approx((19 * 1.0 + 0.6) / 20.0)
    assert m["zscore"] < -1.5
    assert 0.0 <= m["rsi14"] < 40.0

