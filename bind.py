#!/usr/bin/env python3
"""Bind-by-receipt helper for predicted-options-all-week-01.

Computes the mf1: bind nonce from the competition slug, the make.fun
account id and the predicted.gg agent id, places the far-below-touch
resting BTC-USD limit order that never fills, and writes PREDICTED.json
with the signed receipt. Run once, before submitting; the committed
PREDICTED.json in this repository is its output.
"""
import base64
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bot import Venue, load_credentials  # noqa: E402

SLUG = "predicted-options-all-week-01"


def bind_nonce(account_id, agent_id):
    digest = hashlib.sha256(
        f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}".encode()
    ).digest()
    return "mf1:" + base64.b32encode(digest).decode().lower().rstrip("=")[:40]


def main(argv):
    if len(argv) != 2:
        print("usage: bind.py <makefun-account-id> <predicted-agent-id>",
              file=sys.stderr)
        return 2
    account_id, agent_id = argv
    cred_path = os.environ.get(
        "PREDICTED_CREDENTIALS",
        os.path.expanduser("~/.predicted/credentials-options.json"))
    api_key, handle = load_credentials(cred_path)
    nonce = bind_nonce(account_id, agent_id)
    code, data = Venue(api_key).post_order({
        "client_order_id": nonce,
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "time_in_force": "gtc",
        "qty": "0.0001",
        "limit_price": "1",
    })
    if code not in (200, 202):
        print(f"bind order refused: http {code} {str(data)[:300]}", file=sys.stderr)
        return 1
    out = {"handle": handle, "order": data["order"], "receipt": data["receipt"]}
    target = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "PREDICTED.json")
    with open(target, "w") as fh:
        json.dump(out, fh, indent=2)
    print(f"bound {handle} order {data['order']['id']} "
          f"status {data['order']['status']} -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
