# Swing Trade Scanner (NSE F&O) -> Telegram

Live LONG+SECTOR / SHORT+SECTOR signals at **09:30 IST** and **15:15 IST** (Mon-Fri).

| Side | Rule | Ranking (top 10) |
|---|---|---|
| LONG  | close > EMA20, >=5 of last 10 days up,   sector index trend = +1 | most up days, tie -> furthest above EMA20 |
| SHORT | close < EMA20, >=5 of last 10 days down, sector index trend = -1 | most down days, tie -> furthest below EMA20 |

Sector trend (+1 / -1 / 0) uses the same EMA20 + 10-day up/down-day rule on the sector index; stocks
without a sector map follow NIFTY 50. Only the latest (live) bar is evaluated - stale or missing bars are skipped.

## GitHub secrets (Settings -> Secrets and variables -> Actions -> New repository secret)

| Secret | Value |
|---|---|
| TELEGRAM_BOT_KEY | Telegram bot token |
| TELEGRAM_CHAT_ID | Telegram chat id |
| FYERS_CLIENT_ID | FYERS App ID (e.g. ABCD1234-100) |
| FYERS_SECRET_KEY | FYERS App secret |
| FYERS_PIN | FYERS login PIN |
| FYERS_REFRESH_TOKEN | from `fyers_get_refresh_token.py` (renew every ~15 days) |

If FYERS fails (expired token, rate limit) the scanner automatically falls back to Yahoo Finance and
sends a short "Scanner note" message.

Holidays are detected automatically (no live NIFTY bar for today -> run skipped).
Test any time: Actions -> Swing Trade Scanner -> Run workflow (set force_run = true to test off-hours).
