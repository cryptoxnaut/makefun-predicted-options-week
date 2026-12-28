#!/usr/bin/env python3
"""North Lantern Options: defined-risk live options bot for predicted.gg.

Long premium only. The bot never sells an option it does not already hold,
so every position's worst case is the premium paid. It trades US listed
options (SPY/QQQ, regular NYSE session) and Deribit crypto options
(BTC-USD/ETH-USD, around the clock) in small size, tags every order
mf1.<commit8>.<n>, and brakes hard on drawdown because the race score
(MPPM gamma=10) punishes variance far more than it rewards size.
"""
import json
import math
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

API = "https://api.predicted.gg"
RACE_END = datetime(2027, 1, 4, 21, 30, tzinfo=timezone.utc)
RACE_START = datetime(2026, 12, 27, 18, 38, tzinfo=timezone.utc)
# Cumulative option-fill targets by the end of each NYSE session (UTC dates).
SESSION_TARGETS = [
    ("2026-12-28", 4),
    ("2026-12-29", 6),
    ("2026-12-30", 8),
    ("2026-12-31", 10),
    ("2027-01-04", 14),
]
UNDERLYINGS = {
    "SPY": {"venue": "us", "iv": 0.16, "asset": ("stock", "spy")},
    "QQQ": {"venue": "us", "iv": 0.21, "asset": ("stock", "qqq")},
    "BTC-USD": {"venue": "deribit", "iv": 0.55, "asset": ("crypto", "btc")},
    "ETH-USD": {"venue": "deribit", "iv": 0.65, "asset": ("crypto", "eth")},
}
PREMIUM_BUDGET_FRAC = 0.0030   # target premium per new trade, of equity
ORDER_CAP_FRAC = 0.05          # hard per-order cap, far under the 25% gate
MAX_AT_RISK_FRAC = 0.012       # summed long premium cost basis cap
MAX_POSITIONS = 4
TAKE_PROFIT = 0.45
STOP_LOSS = -0.40
TIME_STOP_HOURS = 48
BRAKE_EQUITY = 99200.0         # stop opening below this equity
FLATTEN_EQUITY = 98500.0       # sell every long below this equity
DAILY_LOSS_FRAC = 0.005
POLL_SEC = int(os.environ.get("POLL_SEC", "120"))


def now_utc():
    return datetime.now(timezone.utc)


def log(msg):
    print(f"{now_utc().isoformat()} {msg}", flush=True)


class Venue:
    """predicted.gg REST client over curl (the VM reaches it via a proxy).

    The API key travels in curl's stdin config, never in argv or logs.
    """

    def __init__(self, api_key):
        self.api_key = api_key

    def call(self, method, path, body=None):
        cfg = [
            f'url = "{API}{path}"',
            f'request = "{method}"',
            'header = "Accept: application/json"',
            f'header = "Authorization: Bearer {self.api_key}"',
            'user-agent = "Mozilla/5.0 (north-lantern-options)"',
            "http1.1",
            "silent",
            "show-error",
            "max-time = 45",
        ]
        if body is not None:
            payload = json.dumps(body).replace("\\", "\\\\").replace('"', '\\"')
            cfg.append('header = "Content-Type: application/json"')
            cfg.append(f'data = "{payload}"')
        proc = subprocess.run(
            ["curl", "-K", "-", "-w", "\n%{http_code}"],
            input="\n".join(cfg) + "\n",
            capture_output=True, text=True, timeout=60,
        )
        text = proc.stdout.strip()
        if not text:
            raise RuntimeError(f"empty reply {method} {path}: {proc.stderr[:200]}")
        raw, _, code = text.rpartition("\n")
        try:
            data = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            raise RuntimeError(f"bad json {method} {path} http {code}: {raw[:200]}")
        return int(code), data

    def get(self, path):
        code, data = self.call("GET", path)
        if code >= 400:
            raise RuntimeError(f"GET {path} -> {code} {str(data)[:200]}")
        return data

    def post_order(self, body):
        return self.call("POST", "/v1/orders", body)


def load_credentials(path):
    with open(path) as fh:
        cred = json.load(fh)
    return cred["api_key"], cred["handle"]


def bs_price(spot, strike, years, iv, kind):
    """Black-Scholes premium estimate; used only to cap limit prices."""
    if years <= 0 or spot <= 0 or strike <= 0:
        return max(0.0, spot - strike) if kind == "call" else max(0.0, strike - spot)
    vol_sqrt_t = iv * math.sqrt(years)
    d1 = (math.log(spot / strike) + 0.5 * iv * iv * years) / vol_sqrt_t
    d2 = d1 - vol_sqrt_t
    cdf = lambda x: 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))
    if kind == "call":
        return spot * cdf(d1) - strike * cdf(d2)
    return strike * cdf(-d2) - spot * cdf(-d1)


def us_session_open(moment):
    """Regular NYSE session 14:30-21:00 UTC on the five race weekdays."""
    if moment.strftime("%Y-%m-%d") not in {d for d, _ in SESSION_TARGETS}:
        return False
    minutes = moment.hour * 60 + moment.minute
    return 14 * 60 + 30 <= minutes < 21 * 60


def fill_target(moment):
    today = moment.strftime("%Y-%m-%d")
    target = 0
    for day, goal in SESSION_TARGETS:
        if today >= day:
            target = goal
    return target


class Bot:
    def __init__(self, venue, handle, commit8, state_path, dry_run=False):
        self.venue = venue
        self.handle = handle
        self.commit8 = commit8
        self.state_path = state_path
        self.dry_run = dry_run
        self.counter = 0
        self.state = self._load_state()
        self.instrument_cache = {}

    def _load_state(self):
        try:
            with open(self.state_path) as fh:
                return json.load(fh)
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_state(self):
        tmp = self.state_path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(self.state, fh, indent=2)
        os.replace(tmp, self.state_path)

    # ---- venue reads -------------------------------------------------
    def account(self):
        return self.venue.get("/v1/account")

    def positions(self):
        return self.venue.get("/v1/positions").get("items", [])

    def all_orders(self):
        orders, after = [], None
        for _ in range(40):
            path = "/v1/orders?limit=200"
            if after is not None:
                path += f"&after={after}"
            page = self.venue.get(path)
            items = page.get("items", [])
            orders.extend(items)
            if not page.get("has_more") or not items:
                break
            after = items[-1].get("seq")
            if after is None:
                break
        return orders

    def sync_counter(self, orders):
        """Resume the tag counter above anything the venue already holds."""
        highest = int(self.state.get("counter", 0))
        pattern = re.compile(r"^mf1\.[0-9a-f]{8}\.(\d+)$")
        for order in orders:
            match = pattern.match(order.get("client_order_id", ""))
            if match:
                highest = max(highest, int(match.group(1)))
        self.counter = highest
        return highest

    def spot_and_momentum(self, underlying):
        cls, slug = UNDERLYINGS[underlying]["asset"]
        data = self.venue.get(f"/v1/assets/{cls}/{slug}/prices")
        points = data.get("points", [])
        if not points:
            return None, 0.0
        spot = float(points[-1]["price"])
        ref = points[-7]["price"] if len(points) >= 7 else points[0]["price"]
        momentum = spot / float(ref) - 1.0 if float(ref) else 0.0
        return spot, momentum

    def instruments(self, underlying):
        cached = self.instrument_cache.get(underlying)
        if cached and time.time() - cached[0] < 6 * 3600:
            return cached[1]
        items, cursor = [], None
        for _ in range(30):
            path = f"/v1/instruments?underlying={underlying}&asset_class=option&limit=500"
            if cursor:
                path += f"&cursor={cursor}"
            page = self.venue.get(path)
            items.extend(page.get("items", []))
            if not page.get("has_more"):
                break
            cursor = page.get("next_cursor")
            if not cursor:
                break
        self.instrument_cache[underlying] = (time.time(), items)
        return items

    # ---- order placement ---------------------------------------------
    def next_tag(self):
        self.counter += 1
        self.state["counter"] = self.counter
        self._save_state()
        return f"mf1.{self.commit8}.{self.counter}"

    def place(self, body):
        body = dict(body)
        body["client_order_id"] = self.next_tag()
        if self.dry_run:
            log(f"DRY-RUN would place {body}")
            return 0, {"order": {"status": "dry-run"}}
        code, data = self.venue.post_order(body)
        order = data.get("order", {}) if isinstance(data, dict) else {}
        log(f"order {body['client_order_id']} {body['side']} {body['qty']} "
            f"{body['symbol']} -> http {code} {order.get('status', data)}")
        return code, data

    def choose_contract(self, underlying, spot, momentum, moment):
        """Nearest liquid-looking long contract: 5-21 days out, near spot."""
        kind = "call" if momentum >= 0 else "put"
        direction = 1 if kind == "call" else -1
        target_strike = spot * (1.0 + direction * 0.01)
        best = None
        for inst in self.instruments(underlying):
            if inst.get("option_type") != kind or inst.get("status") != "active":
                continue
            if UNDERLYINGS[underlying]["venue"] == "us" and not inst.get("tradable"):
                continue
            try:
                expiry = datetime.strptime(inst["expiration"], "%Y-%m-%d").date()
                strike = float(inst["strike"])
            except (KeyError, ValueError):
                continue
            days = (expiry - moment.date()).days
            if days < 5 or days > 21:
                continue
            if abs(strike / spot - 1.0) > 0.07:
                continue
            score = abs(strike - target_strike) / spot + abs(days - 11) * 0.002
            if best is None or score < best[0]:
                best = (score, inst, days)
        return (best[1], best[2], kind) if best else (None, None, kind)

    def open_trade(self, underlying, equity, moment):
        spot, momentum = self.spot_and_momentum(underlying)
        if not spot:
            log(f"no spot for {underlying}")
            return False
        inst, days, kind = self.choose_contract(underlying, spot, momentum, moment)
        if not inst:
            log(f"no contract for {underlying} spot {spot:.2f}")
            return False
        years = max(days, 1) / 365.0
        fair = bs_price(spot, float(inst["strike"]), years,
                        UNDERLYINGS[underlying]["iv"], kind)
        multiplier = float(inst.get("multiplier", 1))
        min_qty = float(inst.get("min_qty", 1))
        step = float(inst.get("qty_increment", min_qty))
        budget = equity * PREMIUM_BUDGET_FRAC
        cap = equity * ORDER_CAP_FRAC
        # Limit a little through fair value; venue fills buys at the ask and
        # refuses spreads over 10% of mid, so a sane cap keeps us honest.
        limit = max(fair * 1.12, 0.02)
        qty = min_qty
        while (qty + step) * limit * multiplier <= budget:
            qty += step
        if qty * limit * multiplier > cap:
            log(f"skip {inst['symbol']}: min premium over order cap")
            return False
        # Respect the venue price tick so the limit is never refused for
        # a fractional increment, and cap underlying notional as well as
        # premium so a cheap contract cannot build outsized delta.
        tick = float(inst.get("price_increment", 0) or 0)
        if tick > 0:
            limit = math.ceil(limit / tick) * tick
        while qty > min_qty and qty * spot > equity * 0.10:
            qty -= step
        qty_text = f"{qty:.8f}".rstrip("0").rstrip(".")
        limit_text = f"{limit:.2f}" if multiplier >= 100 else f"{limit:.4f}"
        log(f"open {underlying} {kind} spot {spot:.2f} mom {momentum:+.3%} "
            f"{inst['symbol']} qty {qty_text} limit {limit_text} fair {fair:.4f}")
        code, _ = self.place({
            "symbol": inst["symbol"],
            "asset_class": "option",
            "side": "buy",
            "type": "limit",
            "time_in_force": "day" if UNDERLYINGS[underlying]["venue"] == "us" else "gtc",
            "qty": qty_text,
            "limit_price": limit_text,
            "position_effect": "open",
        })
        return code in (200, 202)

    def close_position(self, pos, reason):
        qty = float(pos.get("qty", 0))
        if qty <= 0:
            log(f"skip close of non-long {pos.get('symbol')} qty {qty}")
            return False
        qty_text = f"{qty:.8f}".rstrip("0").rstrip(".")
        log(f"close {pos['symbol']} qty {qty_text} ({reason})")
        code, _ = self.place({
            "symbol": pos["symbol"],
            "asset_class": "option",
            "side": "sell",
            "type": "market",
            "time_in_force": "day" if is_us_symbol(pos["symbol"]) else "gtc",
            "qty": qty_text,
            "position_effect": "close",
        })
        return code in (200, 202)

    # ---- one tick ------------------------------------------------------
    def tick(self):
        moment = now_utc()
        acct = self.account()
        equity = float(acct.get("equity", 0))
        positions = self.positions()
        orders = self.all_orders()
        self.sync_counter(orders)
        fills = [o for o in orders
                 if o.get("asset_class") == "option"
                 and float(o.get("filled_qty", 0) or 0) > 0]
        us_fills = [o for o in fills if is_us_symbol(o.get("symbol", ""))]
        tagged = [o for o in orders
                  if re.match(r"^mf1\.[0-9a-f]{8}\.\d+$", o.get("client_order_id", ""))]
        log(f"tick equity {equity:.2f} positions {len(positions)} "
            f"fills {len(fills)} us_fills {len(us_fills)} "
            f"tagged {len(tagged)}/{len(orders)} counter {self.counter}")
        self.state["last_tick"] = moment.isoformat()
        self.state["equity"] = equity
        self._save_state()

        # Exits first: profit, stop, time, brake flatten, near-expiry US.
        for pos in positions:
            qty = float(pos.get("qty", 0))
            if qty <= 0:
                continue
            avg = float(pos.get("avg_cost", 0) or 0)
            mark = pos.get("mark_price")
            opened = pos.get("opened_at")
            age_h = None
            if opened:
                try:
                    age_h = (moment - datetime.fromisoformat(
                        opened.replace("Z", "+00:00"))).total_seconds() / 3600
                except ValueError:
                    age_h = None
            if equity < FLATTEN_EQUITY:
                self.close_position(pos, "flatten brake")
            elif mark is not None and avg > 0 and float(mark) / avg - 1 >= TAKE_PROFIT:
                self.close_position(pos, "take profit")
            elif mark is not None and avg > 0 and float(mark) / avg - 1 <= STOP_LOSS:
                self.close_position(pos, "stop loss")
            elif age_h is not None and age_h >= TIME_STOP_HOURS:
                self.close_position(pos, "time stop")
            elif moment >= RACE_END - timedelta(hours=1) and is_us_symbol(pos["symbol"]):
                if us_session_open(moment):
                    self.close_position(pos, "deadline US flatten")
        if positions and equity < FLATTEN_EQUITY:
            return
        # Deribit longs are held into the deadline reading on purpose:
        # their mark is already the bid, so selling only adds fees.

        # Opening gates.
        if moment >= RACE_END - timedelta(hours=2):
            log("inside final 2h: no new opens")
            return
        if equity < BRAKE_EQUITY:
            log("brake: equity under floor, no new opens")
            return
        day = moment.strftime("%Y-%m-%d")
        if self.state.get("day") != day:
            self.state["day"] = day
            self.state["day_start_equity"] = equity
            self._save_state()
        if equity < self.state["day_start_equity"] * (1 - DAILY_LOSS_FRAC):
            log("daily loss brake: no new opens today")
            return
        at_risk = sum(float(p.get("cost_basis", 0) or 0) for p in positions
                      if float(p.get("qty", 0)) > 0)
        if len(positions) >= MAX_POSITIONS or at_risk > equity * MAX_AT_RISK_FRAC:
            log(f"risk cap: positions {len(positions)} at_risk {at_risk:.2f}")
            return
        pending = [o for o in orders if o.get("status") in ("accepted", "partially_filled")
                   and not o.get("client_order_id", "").startswith("mf1:")]
        if pending:
            # A limit that has not filled in 25 minutes was priced under
            # the ask; cancel it so the next tick reprices from fresh
            # spot instead of blocking fill assurance all session.
            for order in pending:
                accepted = order.get("accepted_at")
                age_min = None
                if accepted:
                    try:
                        age_min = (moment - datetime.fromisoformat(
                            accepted.replace("Z", "+00:00"))).total_seconds() / 60
                    except ValueError:
                        age_min = None
                if age_min is not None and age_min >= 25 and not self.dry_run:
                    code, _ = self.venue.call("DELETE", f"/v1/orders/{order['id']}")
                    log(f"cancel stale {order['client_order_id']} "
                        f"age {age_min:.0f}m -> http {code}")
            log(f"{len(pending)} order(s) still working; wait")
            return

        target = fill_target(moment)
        need_fills = len(fills) < max(target, 10) or (
            moment >= datetime(2027, 1, 4, tzinfo=timezone.utc) and len(fills) < 14)
        # At least one US listed fill is required for the NYSE-day grid;
        # aim for two early so one rejection cannot strand the entry.
        if us_session_open(moment) and len(us_fills) < 2:
            underlying = "SPY" if len(us_fills) % 2 == 0 else "QQQ"
            self.open_trade(underlying, equity, moment)
            return
        if need_fills:
            rotation = ["ETH-USD", "BTC-USD", "ETH-USD", "BTC-USD"]
            underlying = rotation[len(fills) % len(rotation)]
            if us_session_open(moment) and len(fills) % 3 == 2:
                underlying = "SPY" if len(us_fills) % 2 == 0 else "QQQ"
            self.open_trade(underlying, equity, moment)
            return
        log("fill pace on target; holding")


def is_us_symbol(symbol):
    """OCC symbols carry no underscore/dash venue tag; Deribit ones do."""
    return bool(symbol) and "_" not in symbol and "-" not in symbol


def main(argv):
    dry_run = "--dry-run" in argv
    once = "--once" in argv or dry_run
    commit8 = os.environ.get("COMMIT8", "")
    if not re.fullmatch(r"[0-9a-f]{8}", commit8):
        print("COMMIT8 must be the 8 hex chars of the submitted commit; "
              "refusing to trade untagged", file=sys.stderr)
        return 2
    cred_path = os.environ.get(
        "PREDICTED_CREDENTIALS",
        os.path.expanduser("~/.predicted/credentials-options.json"))
    state_path = os.environ.get(
        "BOT_STATE", os.path.expanduser(
            "~/workspace/makefun/predicted-options-all-week-01/state/bot-state.json"))
    os.makedirs(os.path.dirname(state_path), exist_ok=True)
    api_key, handle = load_credentials(cred_path)
    bot = Bot(Venue(api_key), handle, commit8, state_path, dry_run=dry_run)
    log(f"start handle {handle} tag mf1.{commit8}.n dry_run {dry_run}")
    while True:
        try:
            bot.tick()
        except Exception as exc:  # keep the loop alive through venue blips
            log(f"tick error: {exc}")
        if once or now_utc() >= RACE_END:
            break
        time.sleep(POLL_SEC)
    log("stop")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
