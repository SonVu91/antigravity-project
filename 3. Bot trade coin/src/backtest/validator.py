"""Kiểm định thống kê Backtest (Walk-Forward, Sensitivity, Monte Carlo & cổng nghiệm thu v4.4).

Tham chiếu: docs/tech-documentv4.4.md#L151-L153
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import numpy as np
import pandas as pd

from src.backtest.sd_backtester import (
    BacktestConfig,
    BacktestReport,
    BacktestTrade,
    run_portfolio_backtest,
    run_single_pair_backtest,
)
from src.data.downloader import DEFAULT_DATA_DIR, load_historical

# Ngưỡng nghiệm thu cứng theo đặc tả v4.4
MIN_TRADES: int = 150
MIN_PROFIT_FACTOR: float = 1.35
MAX_DRAWDOWN_PCT: float = 15.0
MAX_MC_P95_DD_PCT: float = 20.0

DEFAULT_CLI_SYMBOLS: tuple[str, ...] = ("BTC/USDT", "ADA/USDT", "NIGHT/USDT")


@dataclass
class MonteCarloResult:
    n_runs: int
    median_dd_pct: float
    p95_dd_pct: float
    p99_dd_pct: float
    median_return_pct: float
    profitable_runs_pct: float


@dataclass
class WalkForwardFold:
    fold_idx: int
    oos_start: object
    oos_end: object
    trades: int
    profit_factor: float
    return_pct: float
    max_dd_pct: float


@dataclass
class WalkForwardResult:
    folds: List[WalkForwardFold]
    total_oos_trades: int
    oos_profit_factor: float
    oos_return_pct: float
    passed: bool


@dataclass
class SensitivityRow:
    param_name: str
    param_value: float
    trades: int
    profit_factor: float
    max_dd_pct: float
    return_pct: float


@dataclass
class AcceptanceVerdict:
    passed: bool
    checks: Dict[str, bool]
    summary: str


def _calc_trade_metrics(
    trades: Sequence[BacktestTrade],
    initial_capital: float,
) -> tuple[float, float, float]:
    """Trả về (profit_factor, return_pct, max_dd_pct) từ danh sách lệnh đóng theo thứ tự thời gian."""
    if not trades:
        return 0.0, 0.0, 0.0

    pnls = [float(t.net_pnl_usdt) for t in trades]
    sum_win = sum(p for p in pnls if p > 0.0)
    sum_loss = abs(sum(p for p in pnls if p < 0.0))

    if sum_loss == 0.0:
        profit_factor = float("inf") if sum_win > 0.0 else 0.0
    else:
        profit_factor = sum_win / sum_loss

    total_pnl = sum(pnls)
    return_pct = (total_pnl / initial_capital) * 100.0 if initial_capital > 0.0 else 0.0

    eq = float(initial_capital)
    peak = eq
    max_dd = 0.0
    for p in pnls:
        eq += p
        if eq > peak:
            peak = eq
        if peak > 0.0:
            dd = ((peak - eq) / peak) * 100.0
            if dd > max_dd:
                max_dd = dd

    return profit_factor, return_pct, max_dd


def _to_utc_ts(ts: object) -> Optional[pd.Timestamp]:
    if ts is None:
        return None
    if isinstance(ts, pd.Timestamp):
        return ts.tz_convert("UTC") if ts.tzinfo is not None else ts.tz_localize("UTC")
    try:
        parsed = pd.Timestamp(ts)
        if pd.isna(parsed):
            return None
        return parsed.tz_convert("UTC") if parsed.tzinfo is not None else parsed.tz_localize("UTC")
    except Exception:  # noqa: BLE001
        return None


def monte_carlo_simulation(
    trades: Sequence[BacktestTrade],
    initial_capital: float = 1000.0,
    n_runs: int = 1000,
    seed: int = 42,
) -> MonteCarloResult:
    """Mô phỏng Monte Carlo (permutation) xáo trộn thứ tự `net_pnl_usdt` để đo rủi ro Max Drawdown."""
    runs = max(0, int(n_runs))
    if not trades or runs == 0:
        return MonteCarloResult(
            n_runs=runs,
            median_dd_pct=0.0,
            p95_dd_pct=0.0,
            p99_dd_pct=0.0,
            median_return_pct=0.0,
            profitable_runs_pct=0.0,
        )

    pnls = np.array([float(t.net_pnl_usdt) for t in trades], dtype=float)
    rng = np.random.default_rng(seed)
    init_cap = float(initial_capital)

    max_dds = np.empty(runs, dtype=float)
    returns = np.empty(runs, dtype=float)

    for i in range(runs):
        perm = rng.permutation(pnls)
        equity = np.empty(len(perm) + 1, dtype=float)
        equity[0] = init_cap
        np.cumsum(perm, out=equity[1:])
        equity[1:] += init_cap

        peaks = np.maximum.accumulate(equity)
        with np.errstate(divide="ignore", invalid="ignore"):
            drawdowns = np.where(peaks > 0.0, (peaks - equity) / peaks * 100.0, 0.0)
        max_dds[i] = float(np.max(drawdowns))
        returns[i] = ((equity[-1] - init_cap) / init_cap * 100.0) if init_cap > 0.0 else 0.0

    p50_dd, p95_dd, p99_dd = np.percentile(max_dds, [50.0, 95.0, 99.0])
    median_return = float(np.median(returns))
    profitable_pct = float(np.mean(returns > 0.0) * 100.0)

    return MonteCarloResult(
        n_runs=runs,
        median_dd_pct=float(p50_dd),
        p95_dd_pct=float(p95_dd),
        p99_dd_pct=float(p99_dd),
        median_return_pct=median_return,
        profitable_runs_pct=profitable_pct,
    )


def walk_forward_validate(
    df: pd.DataFrame,
    symbol: str,
    timeframe: str,
    *,
    ltf_df: Optional[pd.DataFrame] = None,
    htf_df: Optional[pd.DataFrame] = None,
    n_folds: int = 4,
    train_ratio: float = 0.6,
    config: Optional[BacktestConfig] = None,
) -> WalkForwardResult:
    """Kiểm định Walk-Forward (rolling windows), tách OOS và cấp thêm `warmup_bars` trước mỗi fold."""
    cfg = config or BacktestConfig()
    n_total = len(df)
    k = max(1, int(n_folds))
    ratio = min(max(float(train_ratio), 0.1), 0.95)

    first_oos_start = int(n_total * ratio)
    oos_span = n_total - first_oos_start
    oos_len = oos_span // k

    if n_total < 2 or oos_len < 1:
        return WalkForwardResult(
            folds=[],
            total_oos_trades=0,
            oos_profit_factor=0.0,
            oos_return_pct=0.0,
            passed=False,
        )

    folds: List[WalkForwardFold] = []
    all_oos_trades: List[BacktestTrade] = []

    for fold_idx in range(k):
        oos_start_idx = first_oos_start + fold_idx * oos_len
        oos_end_idx = n_total if fold_idx == k - 1 else (oos_start_idx + oos_len)
        warmup_start_idx = max(0, oos_start_idx - int(cfg.warmup_bars))
        actual_warmup = oos_start_idx - warmup_start_idx

        oos_start_ts = df.index[oos_start_idx]
        oos_end_ts = df.index[oos_end_idx - 1]
        oos_start_utc = _to_utc_ts(oos_start_ts)

        df_slice = df.iloc[warmup_start_idx:oos_end_idx]
        ltf_slice = None
        if ltf_df is not None and len(ltf_df) > 0:
            ltf_slice = ltf_df.loc[
                (ltf_df.index >= df_slice.index[0]) & (ltf_df.index <= oos_end_ts)
            ]
        htf_slice = None
        if htf_df is not None and len(htf_df) > 0:
            htf_slice = htf_df.loc[htf_df.index <= oos_end_ts]

        fold_cfg = replace(cfg, warmup_bars=actual_warmup)
        report = run_single_pair_backtest(
            df_slice,
            symbol,
            timeframe,
            ltf_df=ltf_slice,
            htf_df=htf_slice,
            config=fold_cfg,
        )

        oos_trades: List[BacktestTrade] = []
        for t in report.trades:
            entry_utc = _to_utc_ts(t.entry_ts)
            if oos_start_utc is not None and entry_utc is not None:
                if entry_utc >= oos_start_utc:
                    oos_trades.append(t)
            elif t.entry_ts >= oos_start_ts:
                oos_trades.append(t)

        pf, ret_pct, max_dd = _calc_trade_metrics(oos_trades, cfg.initial_capital)
        folds.append(
            WalkForwardFold(
                fold_idx=fold_idx,
                oos_start=oos_start_ts,
                oos_end=oos_end_ts,
                trades=len(oos_trades),
                profit_factor=pf,
                return_pct=ret_pct,
                max_dd_pct=max_dd,
            )
        )
        all_oos_trades.extend(oos_trades)

    oos_pf, oos_ret_pct, _ = _calc_trade_metrics(all_oos_trades, cfg.initial_capital)
    passed = (oos_ret_pct > 0.0) and (oos_pf >= 1.0)

    return WalkForwardResult(
        folds=folds,
        total_oos_trades=len(all_oos_trades),
        oos_profit_factor=oos_pf,
        oos_return_pct=oos_ret_pct,
        passed=passed,
    )


def sensitivity_analysis(
    df: pd.DataFrame,
    symbol: str,
    timeframe: str,
    param_grid: Dict[str, List[float]],
    *,
    ltf_df: Optional[pd.DataFrame] = None,
    htf_df: Optional[pd.DataFrame] = None,
    base_config: Optional[BacktestConfig] = None,
) -> List[SensitivityRow]:
    """Phân tích độ nhạy tham số: thay lần lượt từng khóa trong `param_grid`, giữ nguyên các khóa khác."""
    cfg = base_config or BacktestConfig()
    valid_fields = {f.name for f in fields(BacktestConfig)}
    rows: List[SensitivityRow] = []

    for param_name, values in param_grid.items():
        if param_name not in valid_fields:
            raise ValueError(f"Tham số '{param_name}' không tồn tại trong BacktestConfig")
        for val in values:
            test_cfg = replace(cfg, **{param_name: val})
            report = run_single_pair_backtest(
                df,
                symbol,
                timeframe,
                ltf_df=ltf_df,
                htf_df=htf_df,
                config=test_cfg,
            )
            rows.append(
                SensitivityRow(
                    param_name=param_name,
                    param_value=float(val),
                    trades=report.total_trades,
                    profit_factor=report.profit_factor,
                    max_dd_pct=report.max_drawdown_pct,
                    return_pct=report.total_return_pct,
                )
            )

    return rows


def evaluate_acceptance(
    report: BacktestReport,
    mc: MonteCarloResult,
    wf: Optional[WalkForwardResult] = None,
) -> AcceptanceVerdict:
    """Cổng nghiệm thu cứng v4.4 cho Backtest + Monte Carlo (+ Walk-Forward nếu cung cấp)."""
    checks: Dict[str, bool] = {
        "min_trades": report.total_trades >= MIN_TRADES,
        "profit_factor": report.profit_factor >= MIN_PROFIT_FACTOR,
        "max_drawdown": report.max_drawdown_pct < MAX_DRAWDOWN_PCT,
        "mc_p95_dd": mc.p95_dd_pct < MAX_MC_P95_DD_PCT,
    }
    if wf is not None:
        checks["walk_forward"] = bool(wf.passed)

    passed = all(checks.values())
    status_tag = "PASS" if passed else "FAIL"
    pf_str = "inf" if np.isinf(report.profit_factor) else f"{report.profit_factor:.2f}"

    lines = [
        f"NGHIEM THU v4.4: {status_tag}",
        f"  [{'PASS' if checks['min_trades'] else 'FAIL'}] min_trades: {report.total_trades} (can >= {MIN_TRADES})",
        f"  [{'PASS' if checks['profit_factor'] else 'FAIL'}] profit_factor: {pf_str} (can >= {MIN_PROFIT_FACTOR:.2f})",
        f"  [{'PASS' if checks['max_drawdown'] else 'FAIL'}] max_drawdown: {report.max_drawdown_pct:.2f}% (can < {MAX_DRAWDOWN_PCT:.2f}%)",
        f"  [{'PASS' if checks['mc_p95_dd'] else 'FAIL'}] mc_p95_dd: {mc.p95_dd_pct:.2f}% (can < {MAX_MC_P95_DD_PCT:.2f}%)",
    ]
    if wf is not None:
        wf_pf_str = "inf" if np.isinf(wf.oos_profit_factor) else f"{wf.oos_profit_factor:.2f}"
        lines.append(
            f"  [{'PASS' if checks['walk_forward'] else 'FAIL'}] walk_forward: "
            f"{wf.total_oos_trades} lenh OOS, PF={wf_pf_str}, Return={wf.oos_return_pct:+.2f}%"
        )

    return AcceptanceVerdict(passed=passed, checks=checks, summary="\n".join(lines))


def _build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Chạy kiểm định Tầng 2 Portfolio Backtest + Monte Carlo + Walk-Forward (chuẩn v4.4)"
    )
    parser.add_argument(
        "--data-dir",
        type=str,
        default=str(DEFAULT_DATA_DIR),
        help="Thư mục chứa file Parquet lịch sử (mặc định: data/historical)",
    )
    parser.add_argument(
        "--timeframe",
        type=str,
        default="4h",
        help="Khung thời gian chính (mặc định: 4h)",
    )
    parser.add_argument(
        "--capital",
        type=float,
        default=1000.0,
        help="Vốn ban đầu USDT (mặc định: 1000)",
    )
    parser.add_argument(
        "--mc-runs",
        type=int,
        default=1000,
        help="Số lần chạy Monte Carlo (mặc định: 1000)",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _build_cli_parser().parse_args(argv)
    data_dir = Path(args.data_dir)
    tf = args.timeframe.strip().lower()
    ltf_tf = "1h" if tf == "4h" else ("15m" if tf == "1h" else None)

    pair_dfs: Dict[str, pd.DataFrame] = {}
    ltf_dfs: Dict[str, pd.DataFrame] = {}
    htf_dfs: Dict[str, pd.DataFrame] = {}

    for sym in DEFAULT_CLI_SYMBOLS:
        df = load_historical(data_dir, sym, tf)
        if df is not None and not df.empty:
            pair_dfs[sym] = df
            if ltf_tf is not None:
                ltf = load_historical(data_dir, sym, ltf_tf)
                if ltf is not None and not ltf.empty:
                    ltf_dfs[sym] = ltf
            if tf != "1d":
                htf = load_historical(data_dir, sym, "1d")
                if htf is not None and not htf.empty:
                    htf_dfs[sym] = htf

    if not pair_dfs:
        print(f"Khong tim thay du lieu Parquet ({tf}) trong {data_dir} cho {list(DEFAULT_CLI_SYMBOLS)}")
        return 1

    cfg = BacktestConfig(initial_capital=float(args.capital))
    report = run_portfolio_backtest(
        pair_dfs,
        tf,
        ltf_dfs=ltf_dfs or None,
        htf_dfs=htf_dfs or None,
        config=cfg,
    )
    mc = monte_carlo_simulation(
        report.trades,
        initial_capital=cfg.initial_capital,
        n_runs=int(args.mc_runs),
    )

    first_sym = next(iter(pair_dfs.keys()))
    wf = walk_forward_validate(
        pair_dfs[first_sym],
        first_sym,
        tf,
        ltf_df=ltf_dfs.get(first_sym),
        htf_df=htf_dfs.get(first_sym),
        config=cfg,
    )
    verdict = evaluate_acceptance(report, mc, wf=wf)

    print(f"=== PORTFOLIO BACKTEST ({', '.join(pair_dfs.keys())}) [{tf}] ===")
    print(
        f"Capital: {report.initial_capital:.2f} -> {report.final_equity:.2f} USDT "
        f"({report.total_return_pct:+.2f}%) | Trades: {report.total_trades} | "
        f"WinRate: {report.win_rate_pct:.2f}% | MaxDD: {report.max_drawdown_pct:.2f}%"
    )
    print(
        f"Monte Carlo ({mc.n_runs} runs): MedianDD={mc.median_dd_pct:.2f}% | "
        f"P95DD={mc.p95_dd_pct:.2f}% | P99DD={mc.p99_dd_pct:.2f}% | "
        f"MedianRet={mc.median_return_pct:+.2f}% | Profitable={mc.profitable_runs_pct:.1f}%"
    )
    print(f"Walk-Forward ({first_sym}): {len(wf.folds)} folds | OOS Trades={wf.total_oos_trades}")
    print(verdict.summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
