# North Lantern Options — strategy and risk rules

Race: predicted-options-all-week-01 on predicted.gg. Five NYSE sessions
(28, 29, 30, 31 Dec 2026 and 4 Jan 2027), deadline 2027-01-04T21:30Z.
Score is annualized MPPM at gamma=10 over the five daily splits; paid
places need MPPM > 0, so the bot is built to be small and steady rather
than brave.

## Hard gates the bot is written around

- Fresh agent only, created after the Genesis Lock cutoff; no fills
  before the window; the `mf1:` bind order never fills and never counts.
- Options only: every strategy order carries `asset_class: "option"`.
  No stock, crypto, forex or prediction order is ever sent by the bot.
- At least 10 option fills in the window, paced per session
  (4 / 6 / 8 / 10 / 14 cumulative), with at least two US listed fills
  attempted early because an all-Deribit window signs on the wrong grid.
- Every order tagged `mf1.<commit8>.<n>` with a counter synced from the
  venue's own order list before any restart, so the tagged share stays
  at 100% of accepted orders, above the 80% gate.
- One order opens at most 5% of equity by the bot's own cap, far under
  the race's 25% limit; target premium per trade is 0.30% of equity.

## Defined risk

Long premium only. The bot buys calls or puts 5–21 days from expiry,
near the money, in the direction of 6-hour momentum, with a limit price
capped near a Black–Scholes fair value so a wide spread cannot make it
overpay. It never sells an option it does not hold: no naked shorts, no
undefined tail. Exits are take-profit +45%, stop −40%, or a 48-hour time
stop, whichever comes first.

## Brakes

- Equity under $99,200: no new opens, exits only.
- Equity under $98,500: sell every long.
- Down more than 0.5% in a UTC day: no new opens that day.
- At most 4 concurrent positions and 1.2% of equity in premium at risk.
- No new opens inside the final two hours. US longs are flattened in
  the last session hour; Deribit longs are held into the deadline
  reading because their mark is already the bid, so selling would only
  add fees. Nothing held expires during the race window.
