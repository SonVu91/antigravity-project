import pytest

from src.telegram_ui.command_parser import LookupQuery, ParseError, parse_lookup


def test_normal_pair():
    q = parse_lookup("?btc,d1")
    assert q == LookupQuery("BTC", "USDT", "1d", None, False)
    assert parse_lookup("?ADA,4h").timeframe == "4h"
    assert parse_lookup("  ?eth , h4 ").timeframe == "4h"
    assert parse_lookup("?btc,w1").timeframe == "1w"


def test_cross_pair():
    q = parse_lookup("?night,ada,d1")
    assert (q.base, q.quote, q.timeframe, q.exchange) == ("NIGHT", "ADA", "1d", None)
    assert q.pair == "NIGHT/ADA"


def test_force_exchange():
    q = parse_lookup("?kas,usdt,d1,mexc")
    assert (q.base, q.quote, q.timeframe, q.exchange) == ("KAS", "USDT", "1d", "mexc")
    assert parse_lookup("?btc,d1,okx").exchange == "okx"


def test_mtf():
    q = parse_lookup("?ada,mtf")
    assert q.mtf and q.timeframe is None and q.quote == "USDT"
    q = parse_lookup("?night,ada,mtf")
    assert q.mtf and (q.base, q.quote) == ("NIGHT", "ADA")


@pytest.mark.parametrize("bad", [
    "btc,d1",            # thiếu '?'
    "?",                 # rỗng
    "?btc",              # thiếu khung
    "?btc,",             # phần tử rỗng
    "?btc,xyz",          # khung/quote không có tf
    "?night,ada",        # thiếu khung
    "?btc,d1,foo",       # sàn lạ
    "?btc,d1,mexc,okx",  # thừa tham số
    "?btc,btc,d1",       # trùng base/quote
    "?b!tc,d1",          # ký tự lạ
])
def test_errors(bad):
    with pytest.raises(ParseError):
        parse_lookup(bad)
