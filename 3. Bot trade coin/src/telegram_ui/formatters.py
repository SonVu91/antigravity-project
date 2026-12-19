"""Định dạng caption/tin nhắn Telegram (HTML). Caption luôn <= 950 ký tự."""
from __future__ import annotations

import html
from typing import Iterable, List, Optional

from src.core.analysis import Analysis, zone_distance_pct
from src.core.models import Signal, Zone

CAPTION_LIMIT = 950
CALLBACK_LIMIT = 64


def fmt_price(p: float) -> str:
    return f"{p:,.2f}" if abs(p) >= 100 else f"{p:.4f}" if abs(p) >= 1 else f"{p:.6g}"


def fit_caption(lines: Iterable[str], limit: int = CAPTION_LIMIT) -> str:
    """Ghép các dòng; nếu vượt giới hạn thì bỏ dần dòng cuối (không cắt giữa thẻ HTML)."""
    lines = list(lines)
    text = "\n".join(lines)
    if len(text) <= limit:
        return text
    while lines and len("\n".join(lines + ["…"])) > limit:
        lines.pop()
    return "\n".join(lines + ["…"])


_TREND_ICON = {"bullish": "🟢 Tăng", "bearish": "🔴 Giảm", "sideway": "⚪ Sideway"}


def _zone_line(z: Zone, last: float) -> str:
    icon = "🟩" if z.kind == "demand" else "🟥"
    kind = "Demand" if z.kind == "demand" else "Supply"
    d = zone_distance_pct(z, last)
    dist = f"{d:+.1f}%" if d == d else "-"
    return f"{icon} {kind} [{z.grade}·{z.score}] {fmt_price(z.low)}–{fmt_price(z.high)} ({dist})"


def lookup_caption(an: Analysis, exchange: str, synthetic: bool = False) -> str:
    esc = html.escape
    head = f"<b>{esc(an.symbol)}</b> · {an.timeframe} · {esc(exchange)}{' (chéo)' if synthetic else ''}"
    lines: List[str] = [head,
                        f"Giá: <b>{fmt_price(an.last_close)}</b> · Xu hướng: {_TREND_ICON.get(an.trend, an.trend)}"]
    strong = an.strong_zones(3) or an.top_zones[:3]
    if strong:
        lines.append("<b>Top vùng S&amp;D:</b>")
        lines += [_zone_line(z, an.last_close) for z in strong]
    else:
        lines.append("Không có vùng S&amp;D hợp lệ.")
    if an.box is not None:
        b = an.box
        lines.append(f"📦 Range Box: {fmt_price(b.low)}–{fmt_price(b.high)} ({b.width_pct:.1f}%) · vòng {b.cycles}")
    best = sorted(an.signals, key=lambda s: s.net_rr, reverse=True)[:2]
    for s in best:
        lines.append(signal_line(s))
    lines.append("<i>SCANNER_ONLY · không phải lời khuyên đầu tư</i>")
    return fit_caption(lines)


def signal_line(s: Signal) -> str:
    arrow = "🔼 LONG" if s.side == "long" else "🔽 SHORT"
    tag = s.mode if s.engine == "RANGE" else f"S&amp;D {s.grade}"
    return (f"{arrow} {tag}: E {fmt_price(s.entry)} · SL {fmt_price(s.sl)} · "
            f"TP1 {fmt_price(s.tp1)} · TP2 {fmt_price(s.tp2)} · R:R {s.net_rr:.1f}")


def mtf_caption(symbol: str, exchange: str, analyses: List[Analysis]) -> str:
    lines = [f"<b>{html.escape(symbol)}</b> · MTF ({'+'.join(a.timeframe for a in analyses)}) · {html.escape(exchange)}",
             f"Giá: <b>{fmt_price(analyses[-1].last_close)}</b>"]
    for a in analyses:
        lines.append(f"<b>{a.timeframe}</b> {_TREND_ICON.get(a.trend, a.trend)}")
    top = sorted((z for a in analyses for z in a.strong_zones(3)), key=lambda z: z.score, reverse=True)[:3]
    if top:
        lines.append("<b>Top 3 vùng S/A:</b>")
        lines += [f"{z.timeframe} " + _zone_line(z, analyses[-1].last_close) for z in top]
    else:
        lines.append("Chưa có vùng hạng S/A.")
    return fit_caption(lines)


def radar_text(title: str, items: List[tuple]) -> str:
    """items: (symbol, timeframe, Signal)."""
    lines = [f"<b>{html.escape(title)}</b>"]
    if not items:
        lines.append("Không có kèo đạt bộ lọc (hạng S/A, Net R:R ≥ 1.8).")
    for sym, tf, s in items:
        lines.append(f"• <b>{html.escape(sym)}</b> {tf} — {signal_line(s)}")
    lines.append("<i>SCANNER_ONLY</i>")
    return "\n".join(lines)[:4000]


def watchlist_text(pairs_cfg: dict) -> str:
    lines = ["<b>Watchlist</b>"]
    for sym, c in pairs_cfg.get("watchlist", {}).items():
        extra = " (cặp chéo)" if c.get("synthetic") else ""
        lines.append(f"• {html.escape(sym)}{extra}")
    lines.append("Khung: " + ", ".join(pairs_cfg.get("timeframes", [])))
    return "\n".join(lines)


def help_text() -> str:
    return (
        "<b>📖 BẢNG LỆNH</b>\n"
        "<b>Tra cứu (Topic 1)</b>\n"
        "<code>?btc,d1</code> · <code>?ada,4h</code> — S&amp;D + Range Box\n"
        "<code>?night,ada,d1</code> — cặp chéo\n"
        "<code>?kas,usdt,d1,mexc</code> — ép sàn (binance/okx/bybit/mexc)\n"
        "<code>?ada,mtf</code> · <code>?night,ada,mtf</code> — ảnh ghép 1w+1d+4h\n"
        "Khung: 15m, 1h, 4h/h4, 1d/d1, 1w/w1\n"
        "<b>Radar</b>\n"
        "/plan — quét tức thì Watchlist\n"
        "/watchlist — danh sách theo dõi\n"
        "<b>Hệ thống (Topic 2)</b>\n"
        "/status — sức khỏe bot\n"
        "/help — bảng lệnh này\n"
        "<i>Chế độ SCANNER_ONLY: chưa đặt lệnh. Radar tự động 07:30 &amp; 20:00 (giờ VN).</i>"
    )


def status_text(info: dict) -> str:
    lines = ["<b>🩺 Trạng thái</b>"]
    for k, v in info.items():
        lines.append(f"• {html.escape(str(k))}: {html.escape(str(v))}")
    return "\n".join(lines)


def mtf_callback(base: str, quote: str, exchange: Optional[str]) -> str:
    """callback_data <= 64 byte, dạng `mtf:NIGHT:ADA:mexc`."""
    data = f"mtf:{base}:{quote}:{exchange or ''}"
    if len(data.encode("utf-8")) > CALLBACK_LIMIT:
        raise ValueError("callback_data vượt 64 byte")
    return data
