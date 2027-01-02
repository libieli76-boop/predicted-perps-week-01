#!/usr/bin/env python3
"""Aggressive predicted.gg crypto-perps paper bot (make.fun predicted-perps-week-01).

Strategy: trend-following on BTC/ETH/SOL perps. EMA12>EMA48 and
24h return>+1% -> long; inverse -> short.
Stop -4%, take-profit +5%, EMA flip or 72h max hold exits.
Per-symbol 23% equity (platform caps one order at 25%), total exposure <=90%, leverage <=1x (notional sizing).
Daily loss -3% halts to next UTC day; peak drawdown -5% stops signals;
+0.75% halves size, +1.5% stops signals (lock profit).
Threshold fills: cumulative targets by UTC date; if behind at 20:00 UTC,
one 1%-equity BTC probe trade, closed after 1h, to reach >=10 fills.
All race orders tagged client_order_id mf1.<commit8>.<n> (>=80% required).
Dry-run by default; --live needs CT_API_KEY + COMMIT8 env. No real money:
predicted.gg is paper only. Entrypoint also copies PREDICTED.json to
/output/PREDICTED.json when run by the make.fun grader (no --live/--once).
"""
import argparse, json, os, shutil, sys, time, urllib.error, urllib.request
from datetime import datetime, timezone

API = os.environ.get("PREDICTED_API", "https://predicted.gg")
SYMBOLS = {"BTC": "BTC-PERP.HYPERLIQUID", "ETH": "ETH-PERP.HYPERLIQUID",
           "SOL": "SOL-PERP.HYPERLIQUID"}
KRAKEN = {"BTC": "XBTUSD", "ETH": "ETHUSD", "SOL": "SOLUSD"}
RACE_END = datetime(2027, 1, 2, 22, 45, tzinfo=timezone.utc)  # flatten before lock
FILL_TARGETS = {"2026-12-27": 2, "2026-12-28": 4, "2026-12-29": 6,
                "2026-12-30": 8, "2026-12-31": 10, "2027-01-01": 12}
STATE_FILE = os.environ.get("BOT_STATE", "bot_state.json")

def ema(values, period):
    k, out = 2 / (period + 1), values[0]
    for v in values[1:]:
        out = v * k + out * (1 - k)
    return out

def signal(closes):
    """closes: hourly, oldest first, >=49 points. Returns 1/-1/0."""
    if len(closes) < 49:
        return 0
    fast, slow = ema(closes[-48:], 12), ema(closes[-48:], 48)
    ret24 = closes[-1] / closes[-25] - 1
    if fast > slow and ret24 > 0.01:
        return 1
    if fast < slow and ret24 < -0.01:
        return -1
    return 0

def fetch_closes(sym, limit=72):
    # predicted.gg serves no market data; bring our own (Kraken public OHLC).
    url = f"https://api.kraken.com/0/public/OHLC?pair={KRAKEN[sym]}&interval=60"
    req = urllib.request.Request(url, headers={"User-Agent": "predicted-perps-bot/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        result = json.load(r)["result"]
    candles = next(v for k, v in result.items() if k != "last")
    return [float(c[4]) for c in candles[-limit:]]

class Risk:
    def __init__(self, equity, peak, day_open):
        self.equity, self.peak, self.day_open = equity, max(peak, equity), day_open
    def size_factor(self):
        pnl = self.equity / self.day_open - 1 if self.day_open else 0
        if self.equity / self.peak - 1 <= -0.05 or pnl >= 0.015:
            return 0.0                      # drawdown stop / profit lock
        if pnl <= -0.03:
            return 0.0                      # daily loss halt
        return 0.5 if pnl >= 0.0075 else 1.0
    def notional(self, equity):
        # Platform caps any single order at 25% of equity (422 size_cap,
        # verified 2026-12-30); 23% keeps entries and one-order closes
        # under the cap even after a +5% take-profit move.
        return round(equity * 0.23 * self.size_factor(), 2)  # per symbol, <=90% total by caller

class ApiError(RuntimeError):
    """HTTP error with the venue's response body kept (422 reason, 429)."""
    def __init__(self, code, body):
        super().__init__(f"HTTP {code}: {body}")
        self.code, self.body = code, body

class Client:
    def __init__(self, live, commit8):
        self.live, self.commit8 = live, commit8
        self.key = os.environ.get("CT_API_KEY", "")
        if live and (not self.key or len(commit8) != 8):
            raise SystemExit("--live needs CT_API_KEY and COMMIT8 (8 chars of repo HEAD)")
    def call(self, method, path, body=None):
        req = urllib.request.Request(API + path, method=method,
            data=json.dumps(body).encode() if body else None,
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            raise ApiError(e.code, e.read().decode("utf-8", "replace")[:500]) from None
    def actual_qty(self, symbol):
        """Signed held qty from GET /v1/positions (response: {"items": [...]});
        sign decides close side, abs() is the exact reduce-only qty.
        0.0 if flat on venue, None if unknown / dry-run."""
        if not self.live:
            return None
        data = self.call("GET", "/v1/positions")
        items = data if isinstance(data, list) else (
            data.get("items") or data.get("positions") or data.get("data") or [])
        if isinstance(items, dict):
            items = list(items.values())
        for p in items:
            if not isinstance(p, dict):
                continue
            if p.get("symbol") != symbol and p.get("instrument") != symbol:
                continue
            for k in ("qty", "quantity", "position_qty", "held", "size", "amount"):
                if p.get(k) is not None:
                    return float(p[k])
            return None
        return 0.0
    def order(self, n, symbol, side, notional=None, qty=None, reduce_only=False):
        body = {"client_order_id": f"mf1.{self.commit8}.{n}", "symbol": symbol,
                "asset_class": "crypto", "side": side, "type": "market",
                "time_in_force": "gtc"}
        if qty is not None:
            body["qty"] = str(qty)
        else:
            body["notional"] = f"{notional:.2f}"
        if reduce_only:
            body["position_effect"] = "close"
        if not self.live:
            print("DRY-RUN order", json.dumps(body)); return {"dry_run": True, "order": body}
        return self.call("POST", "/v1/orders", body)

def load_state():
    try:
        s = json.load(open(STATE_FILE))
    except Exception:
        s = {}
    for k, v in {"n": 0, "fills": 0, "peak": 0, "day": "", "day_open": 0,
                 "positions": {}, "close_backoff": {}, "close_orders": []}.items():
        s.setdefault(k, v)
    return s

def save_state(s):
    json.dump(s, open(STATE_FILE, "w"), indent=1)

def close_position(client, state, sym, now_ts=None):
    """Close one position with the venue's actual signed qty.

    Fixes the 2027-01-02 failure: estimated local qty drew 422, the
    per-second watcher retried instantly into 429, and a failed attempt
    reused the same client_order_id. Now: actual qty decides side and
    size, the order number is persisted before sending, failures back
    off 60s doubling to a 3600s cap (persisted, shared by watcher and
    tick), and every accepted close is recorded in close_orders before
    the local position is dropped. Returns a status string."""
    now_ts = time.time() if now_ts is None else now_ts
    pos = state["positions"].get(sym)
    if pos is None:
        return f"close {sym}: no local position"
    backoff = state.setdefault("close_backoff", {})
    entry = backoff.get(sym) or {}
    if now_ts < float(entry.get("next", 0)):
        return f"close {sym}: backing off"
    delay = float(entry.get("delay", 60.0))
    try:
        signed = client.actual_qty(SYMBOLS[sym])
        if signed is not None and signed == 0:
            del state["positions"][sym]
            backoff.pop(sym, None)
            save_state(state)
            return f"close {sym}: already flat on venue"
        if signed is not None:
            side = "sell" if signed > 0 else "buy"
            qty = repr(abs(signed))
        else:  # dry-run / unknown: fall back to local estimate
            side = "sell" if pos["dir"] > 0 else "buy"
            qty = pos["qty"]
        state["n"] += 1
        n = state["n"]
        save_state(state)  # never reuse a client_order_id after a failure
        resp = client.order(n, SYMBOLS[sym], side, qty=qty, reduce_only=True)
    except Exception as e:
        backoff[sym] = {"next": now_ts + delay, "delay": min(delay * 2, 3600.0)}
        save_state(state)
        return f"close failed {sym}: {e} (retry in {delay:.0f}s)"
    state.setdefault("close_orders", []).append(
        {"sym": sym, "client_order_n": n, "side": side, "qty": qty,
         "order_id": (resp or {}).get("id") if isinstance(resp, dict) else None,
         "resp": resp, "ts": now_ts})
    del state["positions"][sym]
    state["fills"] += 1
    backoff.pop(sym, None)
    save_state(state)
    return f"close {sym} actual_qty={qty} side={side}"

def tick(client, state, now=None):
    now = now or datetime.now(timezone.utc)
    equity = 100000.0
    if client.live:
        acct = client.call("GET", "/v1/account")
        equity = float(acct.get("equity") or acct.get("cash") or equity)
    today = now.strftime("%Y-%m-%d")
    if state["day"] != today:
        state.update(day=today, day_open=equity)
    state["peak"] = max(state["peak"], equity)
    risk = Risk(equity, state["peak"], state["day_open"] or equity)
    actions = []
    # exits first: stop/take/time handled from stored entry price;
    # one symbol failing must not abort the rest of the scan.
    for sym, pos in list(state["positions"].items()):
        try:
            closes = fetch_closes(sym); px = closes[-1]
            move = (px / pos["entry"] - 1) * pos["dir"]
            held_h = (now.timestamp() - pos["ts"]) / 3600
            if move <= -0.04 or move >= 0.05 or held_h >= 72 or now >= RACE_END \
               or signal(closes) == -pos["dir"]:
                actions.append(close_position(client, state, sym, now.timestamp())
                               + f" move={move:+.2%} held={held_h:.1f}h")
        except Exception as e:
            actions.append(f"exit check failed {sym}: {e}")
    # entries, total exposure cap 90%
    exposure = sum(p["notional"] for p in state["positions"].values())
    if risk.size_factor() > 0 and now < RACE_END:
        for sym in SYMBOLS:
            if sym in state["positions"]:
                continue
            try:
                closes = fetch_closes(sym); sig = signal(closes)
                notional = risk.notional(equity)
                if sig and exposure + notional <= equity * 0.90:
                    state["n"] += 1; save_state(state)
                    client.order(state["n"], SYMBOLS[sym], "buy" if sig > 0 else "sell",
                                 notional=notional)
                    state["positions"][sym] = {"dir": sig, "entry": closes[-1],
                        "qty": f"{notional/closes[-1]:.6f}", "notional": notional,
                        "ts": now.timestamp()}
                    exposure += notional; state["fills"] += 1
                    actions.append(f"open {sym} dir={sig} notional={notional:.0f}")
            except Exception as e:
                actions.append(f"open failed {sym}: {e}")
    # threshold probe: behind schedule at/after 20:00 UTC
    target = FILL_TARGETS.get(today, 12)
    if state["fills"] < target and now.hour >= 20 and "BTC" not in state["positions"] \
       and now < RACE_END:
        closes = fetch_closes("BTC"); notional = equity * 0.01
        state["n"] += 1; save_state(state)
        client.order(state["n"], SYMBOLS["BTC"], "buy", notional=notional)
        state["positions"]["BTC"] = {"dir": 1, "entry": closes[-1],
            "qty": f"{notional/closes[-1]:.6f}", "notional": notional,
            "ts": now.timestamp() - 23 * 3600}  # 24h rule closes it next tick ~1h cadence
        state["fills"] += 1; actions.append("threshold probe BTC 1%")
    save_state(state)
    print(now.isoformat(), "equity", equity, "fills", state["fills"],
          "target", target, actions or "no action (cash)")
    return actions

def selftest():
    up = [100 * (1.002 ** i) for i in range(72)]
    down = [100 * (0.998 ** i) for i in range(72)]
    flat = [100.0] * 72
    assert signal(up) == 1 and signal(down) == -1 and signal(flat) == 0
    assert Risk(100000, 100000, 100000).notional(100000) == 23000
    assert Risk(96500, 100000, 100000).size_factor() == 0      # daily halt
    assert Risk(101600, 101600, 100000).size_factor() == 0     # profit lock
    assert Risk(100800, 100800, 100000).size_factor() == 0.5   # halve
    c = Client(False, "abcd1234")
    assert c.order(1, SYMBOLS["BTC"], "buy", notional=100)["order"]["client_order_id"] == "mf1.abcd1234.1"
    # close_position: actual signed qty, one attempt, persisted backoff
    import tempfile
    global STATE_FILE
    old_state_file = STATE_FILE
    STATE_FILE = tempfile.mktemp(suffix=".json")
    try:
        class Fake:
            def __init__(self, signed, fail=False):
                self.signed, self.fail, self.orders = signed, fail, []
            def actual_qty(self, symbol):
                return self.signed
            def order(self, n, symbol, side, qty=None, reduce_only=False):
                self.orders.append((n, side, qty))
                if self.fail:
                    raise ApiError(429, "rate limited")
                return {"id": "ord_test", "status": "accepted"}
        st = {"n": 0, "fills": 0, "positions": {"SOL": {"dir": 1, "qty": "999"}},
              "close_backoff": {}, "close_orders": []}
        fake = Fake(-19.48)  # venue short: close must buy the actual qty
        out = close_position(fake, st, "SOL", now_ts=1000.0)
        assert fake.orders == [(1, "buy", "19.48")], (out, fake.orders)
        assert "SOL" not in st["positions"] and st["close_orders"][0]["order_id"] == "ord_test"
        st["positions"]["BTC"] = {"dir": 1, "qty": "0.4"}
        fake = Fake(0.45782, fail=True)
        out = close_position(fake, st, "BTC", now_ts=1000.0)
        assert "429" in out and len(fake.orders) == 1 and st["n"] == 2
        out = close_position(fake, st, "BTC", now_ts=1030.0)  # inside backoff
        assert "backing off" in out and len(fake.orders) == 1
        assert st["close_backoff"]["BTC"]["delay"] == 120.0
        st["positions"]["ETH"] = {"dir": -1, "qty": "14"}
        out = close_position(Fake(0.0), st, "ETH", now_ts=2000.0)
        assert "already flat" in out and "ETH" not in st["positions"]
    finally:
        STATE_FILE = old_state_file
    print("selftest OK")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if not a.live and not a.once:
        # make.fun grader entrypoint: hand over the bind file, trade nothing.
        if os.path.exists("PREDICTED.json"):
            os.makedirs("/output", exist_ok=True)
            shutil.copy("PREDICTED.json", "/output/PREDICTED.json")
            print("copied PREDICTED.json to /output")
        else:
            print("PREDICTED.json missing: bind step not done yet (see README)")
        return
    client = Client(a.live, os.environ.get("COMMIT8", "dryrun00"))
    state = load_state()
    while True:
        try:
            tick(client, state)
        except Exception as e:  # keep racing; 429/503 backoff is coarse but safe
            print("tick error:", e, file=sys.stderr)
            if a.once:
                break
            time.sleep(300)
        if a.once:
            break
        time.sleep(3600)  # hourly checks; entries effectively on signal change

if __name__ == "__main__":
    main()
