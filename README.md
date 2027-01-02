# Predicted Perps Week 01 — aggressive trend bot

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
Trend-following on BTC/ETH/SOL perps (see main.py docstring):
EMA12/48 + 24h return ±1% entries, -4% stop / +5% take /
72h max hold, 23% equity per symbol (platform caps one order at 25%), ≤90% total, ≤1x, daily -3% halt,
-5% peak-drawdown stop, +0.75% halve / +1.5% profit lock, threshold
probe trades to reach ≥10 fills, flatten 2027-01-02 22:45 UTC.
Every race order: `client_order_id = mf1.<commit8>.<n>` (≥80% tagged).
Race orders were tagged `mf1.44b0f93a.<n>`: 44b0f93a is an ancestor
commit in this repository (the GitHub main HEAD when the watcher was
deployed; verified 2027-01-02 by fetch: remote main was exactly
44b0f93a88cb6e73fbcbe16efccbdcad4cc51def, and local history descends
from it through 4b93d9c).
Close fix (2027-01-02, after a live 422/429 retry loop): closes use
the venue's actual signed qty from `GET /v1/positions` (`items`),
persist the order number before sending, record accepted closes in
`close_orders`, and back off 60s doubling to 3600s on failure
(persisted in state, shared by watcher and tick).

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
