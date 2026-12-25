"""Dựng ảnh biểu đồ Dark Mode (matplotlib/Agg). Render chạy trong thread, có Lock chống xung đột."""
from __future__ import annotations

import asyncio
import io
import math
from typing import List, Optional, Sequence, Tuple

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

from src.core.analysis import Analysis  # noqa: E402
from src.core.analytics import EquityPoint, ProjectMetrics  # noqa: E402
from src.core.models import Signal, Zone  # noqa: E402

BG, FG, GRID = "#0e1117", "#d0d4dc", "#1f2430"
UP, DOWN = "#26a69a", "#ef5350"
DEMAND_C, SUPPLY_C, BOX_C = "#2ecc71", "#e74c3c", "#ffd54f"
N_BARS = 120

_render_lock: Optional[asyncio.Lock] = None


def _lock() -> asyncio.Lock:
    global _render_lock
    if _render_lock is None:
        _render_lock = asyncio.Lock()
    return _render_lock


def fmt_price(p: float) -> str:
    ap = abs(p)
    if ap >= 10_000:
        return f"{p:,.1f}"
    if ap >= 100:
        return f"{p:,.2f}"
    if ap >= 1:
        return f"{p:.3f}"
    if ap >= 0.1:
        return f"{p:.4f}"
    if ap >= 0.01:
        return f"{p:.5f}"
    if ap >= 0.0001:
        return f"{p:.6f}"
    return f"{p:.4g}"


def _style_ax(ax) -> None:
    ax.set_facecolor(BG)
    ax.tick_params(colors=FG, labelsize=8)
    for s in ax.spines.values():
        s.set_color(GRID)
    ax.grid(True, color=GRID, linewidth=0.6)
    ax.yaxis.tick_right()


def _draw_panel(ax, df: pd.DataFrame, an: Analysis, signal: Optional[Signal] = None,
                n_bars: int = N_BARS, ref_price: Optional[float] = None) -> None:
    """Vẽ nến + vùng S&D (tối đa 6) + Range Box nét đứt (+ Entry/SL/TP nếu có signal)."""
    offset = max(0, len(df) - n_bars)
    view = df.iloc[offset:]
    n = len(view)
    _style_ax(ax)
    o, h, l, c = (view[k].to_numpy() for k in ("open", "high", "low", "close"))
    x = range(n)
    for i in x:
        col = UP if c[i] >= o[i] else DOWN
        ax.vlines(i, l[i], h[i], color=col, linewidth=0.8, zorder=3)
        ax.add_patch(Rectangle((i - 0.35, min(o[i], c[i])), 0.7, max(abs(c[i] - o[i]), 1e-12),
                               facecolor=col, edgecolor=col, zorder=4))
    lo_p, hi_p = float(l.min()), float(h.max())
    pad = (hi_p - lo_p) * 0.06 or hi_p * 0.01
    ext = 10  # chừa khoảng trống bên phải cho nhãn

    zones: List[Zone] = an.top_zones
    for z in zones:
        if z.high < lo_p - pad or z.low > hi_p + pad:  # ngoài khung nhìn -> bỏ (tránh nhãn tràn sang panel khác)
            continue
        col = DEMAND_C if z.kind == "demand" else SUPPLY_C
        x0 = max(z.start_idx - offset, 0)
        ax.add_patch(Rectangle((x0 - 0.5, z.low), n + ext - x0, z.height, facecolor=col,
                               edgecolor=col, alpha=0.22, linewidth=0.8, zorder=1))
        tag = "D" if z.kind == "demand" else "S"
        ax.text(n + ext - 0.5, (z.high + z.low) / 2, f"{tag}-{z.grade} {z.score}", color=col,
                fontsize=7, va="center", ha="right", zorder=6, clip_on=True)

    if an.box is not None:
        b = an.box
        x0 = max(b.start_idx - offset, 0)
        ax.add_patch(Rectangle((x0 - 0.5, b.low), n + ext - x0, b.height, fill=False, edgecolor=BOX_C,
                               linestyle="--", linewidth=1.2, zorder=5))
        ax.text(x0, b.high, f"RANGE {b.width_pct:.1f}%", color=BOX_C, fontsize=7, va="bottom", zorder=6)

    if signal is not None:
        lines = [("E", signal.entry, "#4fc3f7"), ("SL", signal.sl, "#ff5252")]
        if signal.tp_mode == "SINGLE_TP" or signal.tp1 is None:
            lines.append(("TP", signal.tp2, "#00e676"))
        else:
            lines.append(("TP1", signal.tp1, "#a5d6a7"))
            lines.append(("TP2", signal.tp2, "#00e676"))
        for name, price, col in lines:
            ax.axhline(price, color=col, linewidth=0.9, linestyle="--", alpha=0.85, zorder=5)
            ax.text(0, price, f" {name} {fmt_price(price)}", color=col, fontsize=7.5,
                    va="bottom", ha="left", zorder=7, clip_on=True)
            lo_p, hi_p = min(lo_p, price), max(hi_p, price)
        pad = (hi_p - lo_p) * 0.06

    display_price = ref_price if ref_price is not None else an.last_close
    ax.set_xlim(-1, n + ext)
    ax.set_ylim(lo_p - pad, hi_p + pad)
    ax.axhline(display_price, color="#9e9e9e", linewidth=0.7, linestyle=":", zorder=2)
    step = max(1, n // 8)
    ticks = list(range(0, n, step))
    fmt = "%d/%m" if an.timeframe in ("1d", "1w") else "%d/%m %H:%M"
    ax.set_xticks(ticks)
    ax.set_xticklabels([view.index[i].strftime(fmt) for i in ticks], rotation=0)
    ax.set_title(f"{an.symbol} · {an.timeframe} · {fmt_price(display_price)} · {an.trend}",
                 color=FG, fontsize=10, loc="left")


def _to_png(fig) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, facecolor=BG, bbox_inches="tight")
    return buf.getvalue()


def _render_single(df: pd.DataFrame, an: Analysis, signal: Optional[Signal]) -> bytes:
    fig = None
    try:
        fig, ax = plt.subplots(figsize=(11, 6.2), facecolor=BG)
        _draw_panel(ax, df, an, signal)
        return _to_png(fig)
    finally:
        if fig is not None:
            plt.close(fig)


def _render_mtf(panels: Sequence[Tuple[pd.DataFrame, Analysis]]) -> bytes:
    fig = None
    try:
        fig, axes = plt.subplots(len(panels), 1, figsize=(11, 4.6 * len(panels)), facecolor=BG)
        axes = [axes] if len(panels) == 1 else list(axes)
        ref_price = panels[-1][1].last_close if panels else None
        for ax, (df, an) in zip(axes, panels):
            _draw_panel(ax, df, an, None, n_bars=90, ref_price=ref_price)
        fig.tight_layout()
        return _to_png(fig)
    finally:
        if fig is not None:
            plt.close(fig)


def _render_equity_curve(
    project_id: str,
    points: Sequence[EquityPoint],
    metrics: ProjectMetrics,
) -> bytes:
    """Vẽ biểu đồ Equity Curve (trên) và Drawdown % (dưới) theo phong cách Dark Mode."""
    fig = None
    try:
        fig, (ax_eq, ax_dd) = plt.subplots(
            2,
            1,
            figsize=(11, 6.4),
            facecolor=BG,
            sharex=True,
            gridspec_kw={"height_ratios": [3, 1]},
        )
        _style_ax(ax_eq)
        _style_ax(ax_dd)

        if not points:
            xs = [0]
            equities = [float(metrics.current_equity_usdt)]
            dds = [0.0]
            labels = ["Start"]
            ax_eq.scatter(xs, equities, color=UP, s=42, zorder=5)
            ax_eq.axhline(equities[0], color="#9e9e9e", linewidth=0.8, linestyle="--", alpha=0.7)
            ax_eq.text(
                0.5,
                0.5,
                "Chưa có dữ liệu giao dịch đóng",
                transform=ax_eq.transAxes,
                color="#9e9e9e",
                fontsize=10,
                ha="center",
                va="center",
            )
            ax_dd.scatter(xs, dds, color=DOWN, s=28, zorder=5)
        elif len(points) == 1:
            pt = points[0]
            xs = [0]
            equities = [float(pt.equity_usdt)]
            dds = [-abs(float(pt.drawdown_pct))]
            labels = [pt.ts.strftime("%d/%m %H:%M")]
            ax_eq.scatter(xs, equities, color=UP, s=48, zorder=5)
            ax_eq.axhline(equities[0], color=UP, linewidth=1.0, linestyle="--", alpha=0.75)
            ax_dd.scatter(xs, dds, color=DOWN, s=30, zorder=5)
        else:
            xs = list(range(len(points)))
            equities = [float(p.equity_usdt) for p in points]
            dds = [-abs(float(p.drawdown_pct)) for p in points]
            labels = [p.ts.strftime("%d/%m %H:%M") for p in points]
            ax_eq.plot(xs, equities, color=UP, linewidth=1.8, zorder=4)
            ax_eq.fill_between(xs, equities, min(equities), color=UP, alpha=0.10, zorder=2)
            ax_eq.axhline(equities[0], color="#9e9e9e", linewidth=0.8, linestyle=":", alpha=0.7)
            ax_dd.plot(xs, dds, color=DOWN, linewidth=1.2, zorder=4)
            ax_dd.fill_between(xs, dds, 0.0, color=DOWN, alpha=0.25, zorder=2)

        lo_e, hi_e = min(equities), max(equities)
        pad_e = (hi_e - lo_e) * 0.12 if hi_e > lo_e else max(abs(hi_e) * 0.05, 1.0)
        ax_eq.set_ylim(lo_e - pad_e, hi_e + pad_e)
        ax_eq.set_ylabel("Equity (USDT)", color=FG, fontsize=8.5)

        min_dd = min(dds) if dds else 0.0
        ax_dd.axhline(0.0, color=GRID, linewidth=0.8)
        ax_dd.set_ylim(min(min_dd * 1.15, -1.0), 0.5)
        ax_dd.set_ylabel("DD (%)", color=FG, fontsize=8.5)

        n = len(xs)
        ax_dd.set_xlim(-0.5, max(n - 0.5, 0.5))
        step = max(1, n // 8)
        ticks = list(range(0, n, step))
        if (n - 1) not in ticks:
            ticks.append(n - 1)
        ax_dd.set_xticks(ticks)
        ax_dd.set_xticklabels([labels[i] for i in ticks], rotation=0)

        pf_txt = "∞" if math.isinf(metrics.profit_factor) else f"{metrics.profit_factor:.2f}"
        ax_eq.set_title(
            f"{project_id} · Equity ${metrics.current_equity_usdt:,.2f} · "
            f"TWR {metrics.twr_roi_pct:+.2f}% · MaxDD {metrics.max_drawdown_pct:.2f}% · PF {pf_txt}",
            color=FG,
            fontsize=10,
            loc="left",
        )
        fig.tight_layout()
        return _to_png(fig)
    finally:
        if fig is not None:
            plt.close(fig)


# ------------------------------------------------------------------ API bất đồng bộ
async def render_lookup_chart(df: pd.DataFrame, an: Analysis) -> bytes:
    """Ảnh tra cứu: nến + tối đa 6 vùng S&D mạnh nhất + Range Box nét đứt + E/SL/TP nếu có tín hiệu."""
    best_sig = max(an.signals, key=lambda s: s.net_rr) if an.signals else None
    async with _lock():
        return await asyncio.to_thread(_render_single, df, an, best_sig)


async def render_signal_chart(df: pd.DataFrame, an: Analysis, signal: Signal) -> bytes:
    """Ảnh thẻ kèo: vẽ rõ Entry / SL / TP1 / TP2."""
    async with _lock():
        return await asyncio.to_thread(_render_single, df, an, signal)


async def render_mtf_chart(panels: Sequence[Tuple[pd.DataFrame, Analysis]]) -> bytes:
    """Ảnh ghép đa khung (1w + 1d + 4h), mỗi phần tử là (df, Analysis) theo thứ tự từ trên xuống."""
    async with _lock():
        return await asyncio.to_thread(_render_mtf, list(panels))


async def render_equity_curve_chart(
    project_id: str,
    points: Sequence[EquityPoint],
    metrics: ProjectMetrics,
) -> bytes:
    """Ảnh đường cong vốn Equity Curve & Drawdown % cho báo cáo /report."""
    async with _lock():
        return await asyncio.to_thread(_render_equity_curve, project_id, list(points), metrics)
