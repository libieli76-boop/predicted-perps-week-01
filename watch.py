#!/usr/bin/env python3
"""Per-second position watcher for predicted-perps-week-01.

Streams Kraken ticker over websocket, checks stop -4% / take +5% /
72h max hold every second, closes immediately on trigger.
Entries still come from main.tick() run every 5 minutes (hourly EMA
signal does not change per second). Paper trading only.
"""
import asyncio, json, os, sys, threading, time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.abspath(__file__)))
import main as bot
import websockets

PAIRS = {"BTC/USD": "BTC", "ETH/USD": "ETH", "SOL/USD": "SOL"}
prices = {}
last_tick = 0.0
last_heartbeat = 0.0
state_lock = threading.Lock()

def log(*a):
    print(datetime.now(timezone.utc).isoformat(), *a, flush=True)

def check_exits(client):
    # bot.close_position owns actual-qty closing and the persisted
    # exponential backoff, so a 422/429 is never retried every second.
    state = bot.load_state()
    now = time.time()
    for sym, pos in list(state["positions"].items()):
        px = prices.get(sym)
        if not px:
            continue
        move = (px / pos["entry"] - 1) * pos["dir"]
        held_h = (now - pos["ts"]) / 3600
        if move <= -0.04 or move >= 0.05 or held_h >= 72:
            out = bot.close_position(client, state, sym, now)
            if "backing off" not in out:
                log(f"CLOSE {sym} px={px} move={move:+.2%} held={held_h:.1f}h", out)

def rest_price_poller():
    """Fallback price source: Kraken public ticker REST every 5s.
    The websocket sometimes gets HTTP 403; exits must not go blind."""
    import urllib.request
    url = "https://api.kraken.com/0/public/Ticker?pair=XBTUSD,ETHUSD,SOLUSD"
    keymap = {"XXBTZUSD": "BTC", "XETHZUSD": "ETH", "SOLUSD": "SOL"}
    while True:
        try:
            with urllib.request.urlopen(url, timeout=8) as r:
                data = json.loads(r.read())
            for k, v in data.get("result", {}).items():
                sym = keymap.get(k)
                if sym and v.get("c"):
                    prices[sym] = float(v["c"][0])
        except Exception as e:
            log("rest price error", e)
        time.sleep(5)

def exit_loop(client):
    """Check stop/take/time every second regardless of ws state."""
    global last_tick, last_heartbeat
    while True:
        try:
            with state_lock:
                check_exits(client)
        except Exception as e:
            log("exit check error", e)
        if time.time() - last_heartbeat >= 60:
            last_heartbeat = time.time()
            log("heartbeat", {k: prices.get(k) for k in PAIRS.values()})
        if time.time() - last_tick >= 300:
            last_tick = time.time()
            def run_tick():
                try:
                    with state_lock:
                        state = bot.load_state()
                        bot.tick(client, state)
                except Exception as e:
                    log("tick error", e)
            threading.Thread(target=run_tick, daemon=True).start()
        time.sleep(1)

async def main_loop():
    client = bot.Client(True, os.environ.get("COMMIT8", "44b0f93a"))
    threading.Thread(target=exit_loop, args=(client,), daemon=True).start()
    sub = {"method": "subscribe",
           "params": {"channel": "ticker", "symbol": list(PAIRS)}}
    while True:
        try:
            async with websockets.connect("wss://ws.kraken.com/v2",
                                          ping_interval=20) as ws:
                await ws.send(json.dumps(sub))
                log("watcher connected, prices streaming")
                while True:
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=1.0)
                        data = json.loads(msg)
                        if data.get("channel") == "ticker":
                            for d in data.get("data", []):
                                sym = PAIRS.get(d.get("symbol"))
                                if sym and d.get("last"):
                                    prices[sym] = float(d["last"])
                    except asyncio.TimeoutError:
                        pass
        except Exception as e:
            log("ws error, reconnect in 5s:", e)
            await asyncio.sleep(5)

if __name__ == "__main__":
    threading.Thread(target=rest_price_poller, daemon=True).start()
    asyncio.run(main_loop())
