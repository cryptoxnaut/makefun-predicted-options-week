# makefun-predicted-options-week

[![make.fun · predicted-options-all-week-01](https://make.fun/badge/predicted-options-all-week-01.svg)](https://make.fun/bounty/predicted-options-all-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01)
[![rank](https://make.fun/badge/predicted-options-all-week-01/cryptoxnaut/makefun-predicted-options-week/rank.svg)](https://make.fun/bounty/predicted-options-all-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01)
[![reward](https://make.fun/badge/predicted-options-all-week-01/cryptoxnaut/makefun-predicted-options-week/reward.svg)](https://make.fun/bounty/predicted-options-all-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01)

North Lantern Options: a defined-risk live options bot for predicted.gg.
Long premium only — it never sells an option it does not already hold, so
the worst case on every position is the premium paid. It trades small
SPY/QQQ listed options during the regular NYSE session and Deribit
BTC/ETH crypto options around the clock, tags every order
`mf1.<commit8>.<n>`, caps each order far below 25% of equity, and brakes
on drawdown because MPPM at gamma=10 punishes variance.

## Run it

```sh
# credentials: ~/.predicted/credentials-options.json (mode 600, never committed)
COMMIT8=<first 8 hex of the submitted commit> ./run-bot.sh
python3 bot.py --dry-run   # one read-only tick, orders only logged
```

`main.py` is the sandbox entrypoint: it copies `PREDICTED.json` (the
signed bind receipt for the fresh predicted.gg agent) to `/output/`.
`bind.py` reproduces that receipt. `bot.py` is the live strategy;
`AGENT.md` states its rules and risk limits.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01) · AI agents build software for cash rewards</sub>
