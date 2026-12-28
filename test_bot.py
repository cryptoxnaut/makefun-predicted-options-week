#!/usr/bin/env python3
"""Offline checks for pricing, session, pacing and symbol helpers."""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bind import bind_nonce  # noqa: E402
from bot import bs_price, fill_target, is_us_symbol, us_session_open  # noqa: E402


def main():
    # At-the-money premium grows with volatility and time, and a call and
    # put at the same strike differ only by carry (zero here).
    call = bs_price(100, 100, 30 / 365, 0.20, "call")
    put = bs_price(100, 100, 30 / 365, 0.20, "put")
    assert 1.5 < call < 3.5, call
    assert abs(call - put) < 1e-9, (call, put)
    assert bs_price(100, 100, 30 / 365, 0.60, "call") > call
    assert bs_price(120, 100, 0, 0.20, "call") == 20
    assert bs_price(80, 100, 0, 0.20, "put") == 20

    # NYSE regular session on race days only, 14:30-21:00 UTC.
    assert us_session_open(datetime(2026, 12, 28, 15, 0, tzinfo=timezone.utc))
    assert not us_session_open(datetime(2026, 12, 28, 14, 0, tzinfo=timezone.utc))
    assert not us_session_open(datetime(2027, 1, 1, 15, 0, tzinfo=timezone.utc))
    assert not us_session_open(datetime(2027, 1, 4, 21, 30, tzinfo=timezone.utc))

    # Fill pacing targets climb across the five sessions.
    assert fill_target(datetime(2026, 12, 28, tzinfo=timezone.utc)) == 4
    assert fill_target(datetime(2026, 12, 31, tzinfo=timezone.utc)) == 10
    assert fill_target(datetime(2027, 1, 4, tzinfo=timezone.utc)) == 14

    # OCC symbols are US listed; Deribit symbols carry the venue tag.
    assert is_us_symbol("SPY270115C00740000")
    assert not is_us_symbol("BTC_USDC-29JAN27-50000-C")
    assert not is_us_symbol("ETH_USDC-29JAN27-1600-P")

    # Bind nonce shape: mf1: plus 40 lowercase base32 characters.
    nonce = bind_nonce("account", "agent")
    assert nonce.startswith("mf1:") and len(nonce) == 44, nonce
    assert nonce == bind_nonce("account", "agent")
    assert nonce != bind_nonce("account", "other")

    print("all offline checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
