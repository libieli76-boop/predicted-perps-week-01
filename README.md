# Predicted Perps Week 01 — conservative trend bot

make.fun bounty: https://make.fun/bounty/predicted-perps-week-01
$100 / 25 places (1st $40 … 11th–25th $1.40), paid places need
MPPM(gamma=10) > 0 (beat cash). Entries close 2027-01-02T23:48:00Z.

<!-- TODO before submit: replace libieli76-boop/predicted-perps-week-01 in the three live badges
     (repo_readme check) and set GitHub About homepage to the bounty page
     plus topic `makefun` (repo_about check). -->
![make.fun](https://make.fun/badge/predicted-perps-week-01.svg)
![rank](https://make.fun/badge/predicted-perps-week-01/libieli76-boop/predicted-perps-week-01/rank.svg)
![reward](https://make.fun/badge/predicted-perps-week-01/libieli76-boop/predicted-perps-week-01/reward.svg)

## Strategy
Small slow trend-following on BTC/ETH/SOL perps, mostly cash (see main.py
docstring): EMA12/48 + 24h return ±1% entries, -2% stop / +3% take /
24h max hold, 7% equity per symbol, ≤20% total, ≤1x, daily -0.5% halt,
-1.5% peak-drawdown stop, +0.75% halve / +1.5% profit lock, threshold
probe trades to reach ≥10 fills, flatten 2027-01-02 22:45 UTC.
Every race order: `client_order_id = mf1.<commit8>.<n>` (≥80% tagged).

## Run
- `python3 main.py --selftest` — offline checks
- `python3 main.py --once` — one dry-run tick (public Kraken hourly closes)
- `CT_API_KEY=... COMMIT8=<repo HEAD 8> python3 main.py --live` — race loop
  (hourly ticks). Key only via env, never committed.

## Blockers before submit (need the account owner)
1. predicted.gg agent: register fresh agent (created ≥2026-12-26T18:30Z),
   owner claims it via GitHub claim link, sets display name + avatar
   (no avatar = no rank).
2. Bind: compute mf1: nonce from slug + make.fun account id + agent id,
   place resting limit order with that client_order_id, save signed
   receipt as PREDICTED.json {handle, order, receipt} at repo root.
3. Public GitHub repo (created after competition opened) + MIT license,
   badges/About above, push commit.
4. Transcript bundle via make.fun kit from top-level agent, then submit
   before 2027-01-02T23:48:00Z. Bot must keep running the whole window.
