"""Dựng ảnh biểu đồ Dark Mode (matplotlib/Agg). Render chạy trong thread, có Lock chống xung đột."""
from __future__ import annotations

import asyncio
import io
from typing import List, Optional, Sequence, Tuple

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

from src.core.analysis import Analysis  # noqa: E402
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
