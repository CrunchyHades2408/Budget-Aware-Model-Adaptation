# Trading-calendar inputs (rules R1–R5, B-03)

* `nse_special_sessions.csv`: sessions that are **not** regular sessions (Diwali *Muhurat* sessions on exchange
  holidays, special Saturday sessions). Rows listed here are removed from the regular calendar (rule R2b). The seed
  rows come from the Phase 0 Yahoo probe; their attribution is **unverified** until checked against NSE's official
  holiday list (V-04). The pipeline also *detects* low-volume weekday sessions and lists them in the data-quality
  report as `SUSPECTED_SPECIAL_SESSION`. Add a detected date here only after confirming it (NSE holiday list or
  circular), and set `verification` accordingly.
* `nse_trading_holidays.csv`: the official NSE trading-holiday list for 2015 onward (empty until V-04 is resolved).
  A listed holiday that still has a Yahoo row is removed from the regular calendar; if that row has trading data
  it is treated as a special session.

Never add dates from memory without marking them `unverified` and citing the source.
