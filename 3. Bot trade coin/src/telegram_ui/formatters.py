"""Định dạng caption/tin nhắn Telegram (HTML). Caption luôn <= 950 ký tự."""
from __future__ import annotations

import html
from typing import Iterable, List, Optional

from src.core.analysis import Analysis, zone_distance_pct
from src.core.macro_regime import MacroRegimeStatus, build_trend_core_plan
from src.core.models import Signal, Zone

CAPTION_LIMIT = 950
CALLBACK_LIMIT = 64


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


def _fmt_mult(m: float) -> str:
    s = f"{m:.2f}".rstrip("0")
    if s.endswith("."):
        s += "0"
    return f"{s}x"


def _ratio_line(rm: dict) -> str:
    z, rsi_, sma20 = rm["zscore"], rm["rsi14"], rm["sma20"]
    note = ""
    if z <= -1.5:
        note = " · 🟢 Vùng tích lũy rẻ"
    elif z >= 1.5:
        note = " · 🔴 Vùng định giá cao"
    return f"⚖️ Tỷ giá: Z={z:+.2f} | RSI={rsi_:.0f} | SMA20={fmt_price(sma20)}{note}"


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


def lookup_caption(
    an: Analysis,
    exchange: str,
    synthetic: bool = False,
    *,
    run_mode: str = "SCANNER_ONLY",
) -> str:
    esc = html.escape
    head = f"<b>{esc(an.symbol)}</b> · {an.timeframe} · {esc(exchange)}{' (chéo)' if synthetic else ''}"
    lines: List[str] = [head,
                        f"Giá: <b>{fmt_price(an.last_close)}</b> · Xu hướng: {_TREND_ICON.get(an.trend, an.trend)}"]
    if an.ratio_metrics:
        lines.append(_ratio_line(an.ratio_metrics))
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
    lines.append(f"<i>{esc(run_mode)} · không phải lời khuyên đầu tư</i>")
    return fit_caption(lines)


def signal_line(s: Signal) -> str:
    arrow = "🔼 LONG" if s.side == "long" else "🔽 SHORT"
    tag = s.mode if s.engine == "RANGE" else "S&amp;D"
    tp2_rr = s.tp2_rr or s.net_rr
    pct = s.expected_profit_pct or (abs(s.tp2 - s.entry) / s.entry * 100.0 if s.entry else 0.0)
    if s.tp_mode == "SINGLE_TP" or s.tp1 is None:
        levels = f"E {fmt_price(s.entry)} · SL {fmt_price(s.sl)} · TP {fmt_price(s.tp2)}"
        rr_txt = f"R:R {tp2_rr:.1f}"
    else:
        levels = (f"E {fmt_price(s.entry)} · SL {fmt_price(s.sl)} · "
                  f"TP1 {fmt_price(s.tp1)} · TP2 {fmt_price(s.tp2)}")
        rr_txt = f"Blended R:R {s.blended_rr:.1f} | TP2 R:R {tp2_rr:.1f}"
    label = html.escape(s.grade_label or (f"Hạng {s.grade} ({s.score}đ)" if s.engine == "SD" else s.mode))
    meta = [label, f"Chất lượng {_fmt_mult(s.quality_multiplier)}"]
    if s.is_counter_trend:
        meta.append("⚠️ Ngược HTF")
    return f"{arrow} {tag}: {levels} · Lãi +{pct:.1f}% · {rr_txt} [{' · '.join(meta)}]"


def mtf_caption(symbol: str, exchange: str, analyses: List[Analysis]) -> str:
    ref_price = analyses[-1].last_close
    lines = [f"<b>{html.escape(symbol)}</b> · MTF ({'+'.join(a.timeframe for a in analyses)}) · {html.escape(exchange)}",
             f"Giá ({analyses[-1].timeframe}): <b>{fmt_price(ref_price)}</b>"]
    if analyses[-1].ratio_metrics:
        lines.append(_ratio_line(analyses[-1].ratio_metrics))
    for a in analyses:
        lines.append(f"<b>{a.timeframe}</b> {_TREND_ICON.get(a.trend, a.trend)}")
    top = sorted((z for a in analyses for z in a.strong_zones(3)), key=lambda z: z.score, reverse=True)[:3]
    if top:
        lines.append("<b>Top 3 vùng S/A:</b>")
        lines += [f"{z.timeframe} " + _zone_line(z, ref_price) for z in top]
    else:
        lines.append("Chưa có vùng hạng S/A.")
    return fit_caption(lines)


def macro_regime_line(st: MacroRegimeStatus) -> str:
    """1 dòng tóm tắt Chu kỳ Vĩ mô gắn lên đầu bản tin Radar."""
    icon = "🟢 BULL" if st.regime == "BULL" else "🔴 BEAR"
    cmp_sym = "&gt;" if st.last_close >= st.ema200 else "&lt;"
    pend = f" · ⏳ Chờ đổi mùa {st.pending_days}/{st.confirm_days}" if st.pending_days > 0 else ""
    trend_txt = f"Trend Core {st.trend_alloc_pct:.0f}%" if st.regime == "BULL" else "Trend Core 0% (USDT)"
    return (
        f"🌍 <b>Chu kỳ vĩ mô:</b> {icon} ({html.escape(st.anchor_symbol)} {fmt_price(st.last_close)} "
        f"{cmp_sym} EMA200 {fmt_price(st.ema200)}, {st.dist_pct:+.1f}%){pend}\n"
        f"   ↳ Phân bổ: <b>{trend_txt}</b> · <b>Bot S&amp;D {st.sd_alloc_pct:.0f}%</b>"
    )


def macro_regime_report(
    st: MacroRegimeStatus,
    *,
    capital_usdt: Optional[float] = None,
    is_switch_alert: bool = False,
) -> str:
    """Báo cáo chi tiết cho lệnh /regime và cảnh báo Chuyển Mùa gửi Topic 2."""
    icon = "🟢 MÙA TĂNG (BULL)" if st.regime == "BULL" else "🔴 MÙA GIẢM / ĐI NGANG (BEAR)"
    head = (
        f"🚨 <b>CẢNH BÁO CHUYỂN MÙA VĨ MÔ → {icon}</b>"
        if is_switch_alert
        else f"🌍 <b>CHU KỲ VĨ MÔ 2 MÙA — {icon}</b>"
    )
    cmp_sym = "&gt;" if st.last_close >= st.ema200 else "&lt;"
    lines = [
        head,
        f"• Neo chuẩn: <b>{html.escape(st.anchor_symbol)}</b> (1D · EMA200 · xác nhận {st.confirm_days} ngày)",
        f"• Giá đóng cửa: <code>{fmt_price(st.last_close)}</code> {cmp_sym} EMA200 <code>{fmt_price(st.ema200)}</code> (<b>{st.dist_pct:+.1f}%</b>)",
    ]
    if st.pending_days > 0:
        next_season = "BEAR" if st.regime == "BULL" else "BULL"
        lines.append(f"• ⏳ Cảnh báo sớm: đã đóng <b>{st.pending_days}/{st.confirm_days}</b> ngày về phía <b>{next_season}</b>")
    lines.append(
        f"• Phân bổ chuẩn: <b>Trend Core Spot {st.trend_alloc_pct:.0f}%</b> · <b>Bot S&amp;D {st.sd_alloc_pct:.0f}%</b>"
    )
    if st.regime == "BULL":
        coins_str = ", ".join(st.trend_core_coins)
        lines.append(f"• Hành động Trend Core: <b>MUA &amp; GIỮ đều {st.trend_alloc_pct:.0f}% vốn</b> ({html.escape(coins_str)})")
        if capital_usdt is not None and capital_usdt > 0:
            plan = build_trend_core_plan(st, capital_usdt)
            lines.append(f"• Phân bổ dự kiến trên <code>{capital_usdt:,.0f} USDT</code>:")
            for sym, amt in plan:
                lines.append(f"   – {html.escape(sym)}: <code>{amt:,.2f} USDT</code>")
    else:
        lines.append("• Hành động Trend Core: <b>GIỮ 100% USDT (0% Trend Core)</b> — né downtrend, tập trung Bot S&amp;D.")
    return "\n".join(lines)[:4000]


def radar_text(
    title: str,
    items: List[tuple],
    *,
    run_mode: str = "SCANNER_ONLY",
    min_rr: Optional[float] = None,
    near_misses: Optional[List[tuple]] = None,
    tier2_enabled: bool = False,
    regime_line: Optional[str] = None,
) -> str:
    """items: (symbol, timeframe, Signal); near_misses: (symbol, timeframe, Zone, dist_pct, reason)."""
    lines = [f"<b>{html.escape(title)}</b>"]
    if regime_line:
        lines.append(regime_line)
    if not items:
        rr_val = 1.8 if min_rr is None else float(min_rr)
        scope_txt = "Tier 1 S/A · Tier 2 B+ tươi+BOS" if tier2_enabled else "hạng S/A"
        lines.append(f"Không có kèo đạt bộ lọc ({scope_txt}, Net R:R ≥ {rr_val:.1f}).")
    for sym, tf, s in items:
        lines.append(f"• <b>{html.escape(sym)}</b> {tf} — {signal_line(s)}")
    if near_misses:
        lines.append("")
        lines.append("<b>👀 Vùng tiềm năng sát nút (quan sát):</b>")
        for sym, tf, z, dist_pct, reason in near_misses[:5]:
            icon = "🟩" if z.kind == "demand" else "🟥"
            kind = "Demand" if z.kind == "demand" else "Supply"
            lines.append(
                f"• <b>{html.escape(sym)}</b> {tf} — {icon} {kind} [{z.grade}·{z.score}] "
                f"{fmt_price(z.low)}–{fmt_price(z.high)} ({dist_pct:+.1f}%) · <i>{html.escape(reason)}</i>"
            )
    lines.append(f"<i>{html.escape(run_mode)}</i>")
    return "\n".join(lines)[:4000]


def watchlist_text(pairs_cfg: dict) -> str:
    lines = ["<b>Watchlist</b>"]
    for sym, c in pairs_cfg.get("watchlist", {}).items():
        extra = " (cặp chéo)" if c.get("synthetic") else ""
        lines.append(f"• {html.escape(sym)}{extra}")
    lines.append("Khung: " + ", ".join(pairs_cfg.get("timeframes", [])))
    return "\n".join(lines)


def help_text(run_mode: str = "SCANNER_ONLY") -> str:
    if run_mode.strip().upper() == "PAPER":
        return (
            "<b>📖 BẢNG LỆNH (PAPER TRADING)</b>\n\n"
            "<b>1️⃣ Topic 1 — Tra cứu &amp; Radar</b>\n"
            "• <code>?btc,d1</code> · <code>?ada,4h</code> — Biểu đồ S&amp;D + Range Box\n"
            "• <code>?night,ada,d1</code> — Cặp chéo + tỷ giá (Z-score, RSI, SMA20)\n"
            "• <code>?kas,usdt,d1,mexc</code> — Ép sàn (binance/okx/bybit/mexc)\n"
            "• <code>?ada,mtf</code> · <code>?night,ada,mtf</code> — Ảnh ghép 1w+1d+4h\n"
            "• /plan — Quét tức thì Watchlist (đẩy thẻ kèo 4h SD sang Topic 2)\n"
            "• /regime — Xem Chu kỳ Vĩ mô 2 Mùa (BULL/BEAR) &amp; phân bổ Trend Core 60%\n"
            "• /watchlist — Danh sách cặp &amp; khung theo dõi\n"
            "• /help — Bảng lệnh này\n"
            "<i>Khung hỗ trợ: 15m, 1h, 4h/h4, 1d/d1, 1w/w1 · Radar tự động 07:30 &amp; 20:00 (VN)</i>\n\n"
            "<b>2️⃣ Topic 2 — Quản trị &amp; Paper Trading</b>\n"
            "• /projects — Danh sách dự án &amp; số dư từng ngăn\n"
            "• /new_project — Tạo dự án Paper mới\n"
            "• /report — Báo cáo hiệu suất + biểu đồ Equity Curve\n"
            "• /adjust_project — Nạp/rút vốn dự án\n"
            "• /pause_project · /resume_project · /close_project — Đổi trạng thái dự án\n"
            "• /armed — Danh sách kèo đang gài <code>ARMED</code>\n"
            "• /positions — Các vị thế đang mở\n"
            "• /pnl — Tổng hợp Net PnL đã chốt\n"
            "• /status — Sức khỏe bot, RAM, Watchdog, NewsGuard\n"
            "• /stop_all — Dừng khẩn cấp (xác nhận 2 bước)\n"
            "• /help — Bảng lệnh này"
        )
    return (
        "<b>📖 BẢNG LỆNH (Bước 1 · SCANNER_ONLY)</b>\n\n"
        "<b>1️⃣ Topic 1 — Tra cứu &amp; Radar</b>\n"
        "• <code>?btc,d1</code> · <code>?ada,4h</code> — Biểu đồ S&amp;D + Range Box\n"
        "• <code>?night,ada,d1</code> — Cặp chéo + tỷ giá (Z-score, RSI, SMA20)\n"
        "• <code>?kas,usdt,d1,mexc</code> — Ép sàn (binance/okx/bybit/mexc)\n"
        "• <code>?ada,mtf</code> · <code>?night,ada,mtf</code> — Ảnh ghép 1w+1d+4h\n"
        "• /plan — Quét tức thì Watchlist\n"
        "• /watchlist — Danh sách cặp &amp; khung theo dõi\n"
        "• /help — Bảng lệnh này\n"
        "<i>Khung hỗ trợ: 15m, 1h, 4h/h4, 1d/d1, 1w/w1 · Radar tự động 07:30 &amp; 20:00 (VN)</i>\n"
        "🔒 <i>Mở ở Bước 3:</i> Nút duyệt kèo &amp; đặt lệnh tự động\n\n"
        "<b>2️⃣ Topic 2 — Quản trị &amp; Hệ thống</b>\n"
        "• /status — Sức khỏe bot, RAM, cache, radar gần nhất\n"
        "• /help — Bảng lệnh này\n"
        "🔒 <i>Mở ở Bước 3:</i> /pause, /resume, /kill, /positions, /pnl"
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
