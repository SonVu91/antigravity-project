"""Parse lệnh tra cứu `?...` thành cấu trúc. Thuần chuỗi, không I/O."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from src.data.symbol_resolver import EXCHANGE_ORDER, normalize_timeframe

_COIN_RE = re.compile(r"^[a-z0-9]{2,15}$")


class ParseError(ValueError):
    pass


@dataclass(frozen=True)
class LookupQuery:
    base: str                       # "BTC"
    quote: str = "USDT"
    timeframe: Optional[str] = None  # "1d"...; None khi mtf
    exchange: Optional[str] = None   # ép sàn
    mtf: bool = False

    @property
    def pair(self) -> str:
        return f"{self.base}/{self.quote}"


def _check_coin(tok: str) -> str:
    if not _COIN_RE.match(tok):
        raise ParseError(f"Mã coin không hợp lệ: '{tok}'")
    return tok.upper()


def parse_lookup(text: str) -> LookupQuery:
    """Hỗ trợ: ?btc,d1 · ?night,ada,d1 · ?kas,usdt,d1,mexc · ?ada,mtf · ?night,ada,mtf"""
    t = (text or "").strip()
    if not t.startswith("?"):
        raise ParseError("Lệnh tra cứu phải bắt đầu bằng '?'")
    tokens = [x.strip().lower() for x in t[1:].split(",")]
    if any(not x for x in tokens):
        raise ParseError("Cú pháp sai: có phần tử rỗng. Ví dụ: ?btc,d1")
    if len(tokens) < 2:
        raise ParseError("Thiếu khung thời gian. Ví dụ: ?btc,d1 hoặc ?btc,mtf")
    base = _check_coin(tokens[0])
    rest = tokens[1:]

    quote = "USDT"
    first = rest[0]
    if first != "mtf" and normalize_timeframe(first) is None and first not in EXCHANGE_ORDER:
        quote = _check_coin(first)
        rest = rest[1:]
        if quote == base:
            raise ParseError("Base và Quote không được trùng nhau")
    if not rest:
        raise ParseError("Thiếu khung thời gian. Ví dụ: ?night,ada,d1")

    tf_tok, mtf, tf = rest[0], False, None
    if tf_tok == "mtf":
        mtf = True
    else:
        tf = normalize_timeframe(tf_tok)
        if tf is None:
            raise ParseError(f"Khung '{tf_tok}' không hỗ trợ (dùng: 15m, 1h, h4, d1, w1, mtf)")
    exchange = None
    extra = rest[1:]
    if extra:
        if len(extra) > 1:
            raise ParseError("Thừa tham số. Cú pháp: ?base[,quote],tf[,sàn]")
        if extra[0] not in EXCHANGE_ORDER:
            raise ParseError(f"Sàn '{extra[0]}' không hỗ trợ (dùng: {', '.join(EXCHANGE_ORDER)})")
        exchange = extra[0]
    return LookupQuery(base, quote, tf, exchange, mtf)
