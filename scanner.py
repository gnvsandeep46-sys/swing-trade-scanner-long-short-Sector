"""
SWING TRADE SCANNER (LIVE) -> TELEGRAM
  LONG +SECTOR : close > EMA20, >=5 of last 10 days up,   sector index trend = +1
  SHORT+SECTOR : close < EMA20, >=5 of last 10 days down, sector index trend = -1
  Ranking      : LONG  -> most up days (tie: furthest above EMA20)
                 SHORT -> most down days (tie: furthest below EMA20)
  Output       : top 10 per side, live (latest bar) only, sent to Telegram.
  Data         : FYERS (primary, rate-limited) -> Yahoo Finance (automatic fallback).
"""
import hashlib, html, io, os, sys, time
import datetime as dt
from zoneinfo import ZoneInfo

import pandas as pd
import requests

IST = ZoneInfo("Asia/Kolkata")


def _env(*names):
    for n in names:
        v = os.environ.get(n, "").strip()
        if v:
            return v
    return ""


# ---------------- SECRETS (GitHub Actions -> env) ----------------
BOT_TOKEN = _env("TELEGRAM_BOT_KEY", "TELEGRAM_BOT_TOKEN", "BOT_TOKEN")
CHAT_ID = _env("TELEGRAM_CHAT_ID", "CHAT_ID")
FYERS_CLIENT_ID = _env("FYERS_CLIENT_ID", "FYERS_APP_ID")      # e.g. ABCD1234-100
FYERS_SECRET = _env("FYERS_SECRET_KEY")
FYERS_PIN = _env("FYERS_PIN")
FYERS_REFRESH = _env("FYERS_REFRESH_TOKEN")                    # valid ~15 days
FYERS_ACCESS = _env("FYERS_ACCESS_TOKEN")                      # optional, expires daily
FORCE_RUN = _env("FORCE_RUN").lower() == "true"

# ---------------- CONFIG ----------------
EMA_LEN = 20
WIN, MIN_DAYS = 10, 5
SECTOR_WIN, SECTOR_MIN = 10, 5
TOP_N = 10
MIN_BARS = 30
FYERS_MAX_PER_MIN = int(_env("FYERS_MAX_PER_MIN") or 45)       # Fyers Standard plan: 50/min
FO_URL = "https://public.fyers.in/sym_details/NSE_FO.csv"
FUT_PAT = r"^NSE:([A-Z0-9&\-]+?)\d{2}[A-Z]{3}FUT$"
NON_STOCK = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"}
DEFAULT_SECTOR = "MARKET"

# sector -> (FYERS symbol, Yahoo symbol)
SECTOR_INDEX = {
    "BANK":    ("NSE:NIFTYBANK-INDEX",   "^NSEBANK"),
    "IT":      ("NSE:NIFTYIT-INDEX",     "^CNXIT"),
    "AUTO":    ("NSE:NIFTYAUTO-INDEX",   "^CNXAUTO"),
    "PHARMA":  ("NSE:NIFTYPHARMA-INDEX", "^CNXPHARMA"),
    "FMCG":    ("NSE:NIFTYFMCG-INDEX",   "^CNXFMCG"),
    "METAL":   ("NSE:NIFTYMETAL-INDEX",  "^CNXMETAL"),
    "ENERGY":  ("NSE:NIFTYENERGY-INDEX", "^CNXENERGY"),
    "REALTY":  ("NSE:NIFTYREALTY-INDEX", "^CNXREALTY"),
    "FINSVC":  ("NSE:FINNIFTY-INDEX",    "NIFTY_FIN_SERVICE.NS"),
    "PSUBANK": ("NSE:NIFTYPSUBANK-INDEX", "^CNXPSUBANK"),
    "MARKET":  ("NSE:NIFTY50-INDEX",     "^NSEI"),
}

STOCK_SECTOR = {
    # BANK
    "HDFCBANK": "BANK", "ICICIBANK": "BANK", "KOTAKBANK": "BANK", "AXISBANK": "BANK", "INDUSINDBK": "BANK",
    "FEDERALBNK": "BANK", "IDFCFIRSTB": "BANK", "BANDHANBNK": "BANK", "AUBANK": "BANK", "RBLBANK": "BANK",
    # PSU BANK
    "SBIN": "PSUBANK", "BANKBARODA": "PSUBANK", "PNB": "PSUBANK", "CANBK": "PSUBANK", "UNIONBANK": "PSUBANK",
    # FINANCIAL SERVICES
    "BAJFINANCE": "FINSVC", "BAJAJFINSV": "FINSVC", "CHOLAFIN": "FINSVC", "MUTHOOTFIN": "FINSVC",
    "SHRIRAMFIN": "FINSVC", "HDFCLIFE": "FINSVC", "SBILIFE": "FINSVC", "ICICIPRULI": "FINSVC",
    "ICICIGI": "FINSVC", "LICHSGFIN": "FINSVC", "PFC": "FINSVC", "RECLTD": "FINSVC",
    "MANAPPURAM": "FINSVC", "SBICARD": "FINSVC", "HDFCAMC": "FINSVC",
    # IT
    "TCS": "IT", "INFY": "IT", "WIPRO": "IT", "HCLTECH": "IT", "TECHM": "IT", "LTIM": "IT",
    "PERSISTENT": "IT", "COFORGE": "IT", "MPHASIS": "IT", "OFSS": "IT",
    # AUTO
    "MARUTI": "AUTO", "TATAMOTORS": "AUTO", "TMPV": "AUTO", "TMCV": "AUTO", "M&M": "AUTO",
    "BAJAJ-AUTO": "AUTO", "EICHERMOT": "AUTO", "HEROMOTOCO": "AUTO", "TVSMOTOR": "AUTO",
    "ASHOKLEY": "AUTO", "BHARATFORG": "AUTO", "BOSCHLTD": "AUTO", "MOTHERSON": "AUTO",
    "BALKRISIND": "AUTO", "APOLLOTYRE": "AUTO", "MRF": "AUTO",
    # PHARMA
    "SUNPHARMA": "PHARMA", "DRREDDY": "PHARMA", "CIPLA": "PHARMA", "DIVISLAB": "PHARMA", "LUPIN": "PHARMA",
    "AUROPHARMA": "PHARMA", "TORNTPHARM": "PHARMA", "ZYDUSLIFE": "PHARMA", "ALKEM": "PHARMA",
    "BIOCON": "PHARMA", "GLENMARK": "PHARMA", "APOLLOHOSP": "PHARMA",
    # FMCG
    "HINDUNILVR": "FMCG", "ITC": "FMCG", "NESTLEIND": "FMCG", "BRITANNIA": "FMCG", "DABUR": "FMCG",
    "GODREJCP": "FMCG", "MARICO": "FMCG", "COLPAL": "FMCG", "TATACONSUM": "FMCG", "UNITDSPR": "FMCG",
    "VBL": "FMCG", "UBL": "FMCG",
    # METAL
    "TATASTEEL": "METAL", "JSWSTEEL": "METAL", "HINDALCO": "METAL", "VEDL": "METAL", "SAIL": "METAL",
    "JINDALSTEL": "METAL", "NMDC": "METAL", "NATIONALUM": "METAL", "HINDZINC": "METAL", "COALINDIA": "METAL",
    # ENERGY
    "RELIANCE": "ENERGY", "ONGC": "ENERGY", "NTPC": "ENERGY", "POWERGRID": "ENERGY", "BPCL": "ENERGY",
    "IOC": "ENERGY", "GAIL": "ENERGY", "TATAPOWER": "ENERGY", "ADANIGREEN": "ENERGY",
    "ADANIENSOL": "ENERGY", "PETRONET": "ENERGY", "OIL": "ENERGY", "HINDPETRO": "ENERGY", "IGL": "ENERGY",
    # REALTY
    "DLF": "REALTY", "GODREJPROP": "REALTY", "OBEROIRLTY": "REALTY", "PRESTIGE": "REALTY", "LODHA": "REALTY",
}


# =====================================================================
# TELEGRAM
# =====================================================================
def send_telegram(text):
    if not BOT_TOKEN or not CHAT_ID:
        print("[ERROR] Telegram secrets missing (TELEGRAM_BOT_KEY / TELEGRAM_CHAT_ID). Message was:\n" + text)
        return False
    url = "https://api.telegram.org/bot%s/sendMessage" % BOT_TOKEN
    chunks, cur = [], ""
    for line in text.split("\n"):
        if len(cur) + len(line) + 1 > 4000:
            chunks.append(cur)
            cur = ""
        cur += line + "\n"
    if cur.strip():
        chunks.append(cur)
    ok = True
    for c in chunks:
        try:
            r = requests.post(url, data={"chat_id": CHAT_ID, "text": c, "parse_mode": "HTML"}, timeout=20)
            if not r.ok:
                ok = False
                print("[ERROR] Telegram:", r.status_code, r.text[:200])
        except Exception as e:
            ok = False
            print("[ERROR] Telegram request failed:", str(e)[:120])
        time.sleep(0.4)
    return ok


def build_card(now, market_date, longs, shorts):
    lines = ["<b>SWING TRADE (LONG/SHORT +SECTOR)</b>", now.strftime("%H:%M IST | %d-%b-%Y")]
    if market_date != now.date():
        lines[-1] += " (last session %s)" % market_date.strftime("%d-%b")
    for title, picked, key, label in (("LONG", longs, "up", "up"), ("SHORT", shorts, "dn", "down")):
        lines += ["", "<b>%s</b>" % title]
        if not picked:
            lines.append("No stocks")
        for i, r in enumerate(picked, 1):
            lines.append("%d. %s - %d %s days" % (i, html.escape(r["symbol"]), r[key], label))
    return "\n".join(lines)


# =====================================================================
# UNIVERSE (live F&O stock list from the FYERS symbol master)
# =====================================================================
def load_universe():
    try:
        r = requests.get(FO_URL, timeout=40, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        raw = pd.read_csv(io.StringIO(r.text), header=None, dtype=str)
        for c in raw.columns:
            col = raw[c].astype(str)
            if col.str.match(FUT_PAT, na=False).sum() > 20:
                und = col[col.str.match(FUT_PAT, na=False)].str.extract(FUT_PAT)[0]
                uni = sorted(set(und) - NON_STOCK)
                if len(uni) >= 50:
                    return uni, ""
        raise RuntimeError("futures ticker column not found / universe too small")
    except Exception as e:
        return sorted(STOCK_SECTOR), "F&O list fetch failed (%s); used built-in stock list." % str(e)[:80]


# =====================================================================
# DATA FEED  (FYERS first, Yahoo fallback)
# =====================================================================
def refresh_access_token():
    app_hash = hashlib.sha256(("%s:%s" % (FYERS_CLIENT_ID, FYERS_SECRET)).encode()).hexdigest()
    try:
        r = requests.post("https://api-t1.fyers.in/api/v3/validate-refresh-token",
                          json={"grant_type": "refresh_token", "appIdHash": app_hash,
                                "refresh_token": FYERS_REFRESH, "pin": FYERS_PIN}, timeout=20)
        j = r.json()
    except Exception as e:
        return "", "refresh request failed: %s" % str(e)[:80]
    if j.get("s") == "ok" and j.get("access_token"):
        return j["access_token"], ""
    return "", "refresh rejected: %s" % str(j.get("message", j))[:100]


def candles_to_series(candles):
    df = pd.DataFrame(candles, columns=["ts", "open", "high", "low", "close", "vol"])
    idx = (pd.to_datetime(df["ts"], unit="s", utc=True)
           .dt.tz_convert("Asia/Kolkata").dt.tz_localize(None).dt.normalize())
    s = pd.Series(df["close"].astype(float).values, index=pd.DatetimeIndex(idx))
    return s[~s.index.duplicated(keep="last")].sort_index()


def yahoo_many(items):
    """items: {key: yahoo_ticker} -> {key: close Series}. One batched download."""
    import yfinance as yf
    out = {}
    tickers = sorted(set(items.values()))
    if not tickers:
        return out
    try:
        df = yf.download(tickers, period="9mo", interval="1d", group_by="ticker",
                         auto_adjust=False, progress=False, threads=True)
    except Exception as e:
        print("[WARN] Yahoo download failed:", str(e)[:100])
        return out
    for key, t in items.items():
        try:
            if isinstance(df.columns, pd.MultiIndex) and t in df.columns.get_level_values(0):
                sub = df[t]
            else:
                sub = df
            s = sub["Close"].dropna()
            idx = pd.DatetimeIndex(s.index)
            if idx.tz is not None:
                idx = idx.tz_convert("Asia/Kolkata").tz_localize(None)
            s = pd.Series(s.values.astype(float), index=idx.normalize())
            s = s[~s.index.duplicated(keep="last")].sort_index()
            if len(s):
                out[key] = s
        except Exception:
            pass
    return out


class Feed:
    def __init__(self):
        self.notes, self.fy, self.alive = [], None, False
        self.n_fyers = self.n_yahoo = 0
        self.gap = 60.0 / max(FYERS_MAX_PER_MIN, 1)
        self.last_call = 0.0
        self.end = dt.datetime.now(IST).date()
        self.start = self.end - dt.timedelta(days=150)
        self._init_fyers()

    def _init_fyers(self):
        if not FYERS_CLIENT_ID:
            self.notes.append("FYERS_CLIENT_ID not set - using Yahoo Finance.")
            return
        token = FYERS_ACCESS
        if not token:
            if FYERS_SECRET and FYERS_PIN and FYERS_REFRESH:
                token, err = refresh_access_token()
                if not token:
                    self.notes.append("FYERS login failed (%s) - renew FYERS_REFRESH_TOKEN. Using Yahoo Finance." % err)
                    return
            else:
                self.notes.append("FYERS secrets incomplete - using Yahoo Finance.")
                return
        try:
            from fyers_apiv3 import fyersModel
            self.fy = fyersModel.FyersModel(client_id=FYERS_CLIENT_ID, token=token, is_async=False, log_path="")
            self.alive = True
        except Exception as e:
            self.notes.append("FYERS SDK error (%s) - using Yahoo Finance." % str(e)[:80])

    def _fyers_one(self, symbol):
        wait = self.gap - (time.monotonic() - self.last_call)
        if wait > 0:
            time.sleep(wait)
        self.last_call = time.monotonic()
        try:
            r = self.fy.history(data={"symbol": symbol, "resolution": "D", "date_format": "1",
                                      "range_from": self.start.strftime("%Y-%m-%d"),
                                      "range_to": self.end.strftime("%Y-%m-%d"), "cont_flag": "1"})
        except Exception:
            return None
        if r.get("s") == "ok" and r.get("candles"):
            return candles_to_series(r["candles"])
        code, msg = r.get("code"), str(r.get("message", "")).lower()
        if (isinstance(code, int) and abs(code) == 429) or "limit" in msg:
            self.alive = False
            self.notes.append("FYERS rate limit hit - remaining symbols taken from Yahoo Finance.")
        elif (isinstance(code, int) and code in (-8, -15, -16, -17, 401, 403)) or "token" in msg or "authenticate" in msg:
            self.alive = False
            self.notes.append("FYERS token rejected - renew FYERS_REFRESH_TOKEN. Remaining symbols from Yahoo Finance.")
        return None

    def fetch_many(self, items):
        """items: [(key, fyers_symbol, yahoo_symbol)] -> {key: close Series}"""
        out, need_yf = {}, {}
        for key, fy_sym, yf_sym in items:
            s = self._fyers_one(fy_sym) if self.alive else None
            if s is not None and len(s):
                out[key] = s
                self.n_fyers += 1
            else:
                need_yf[key] = yf_sym
        if need_yf:
            got = yahoo_many(need_yf)
            self.n_yahoo += len(got)
            out.update(got)
        return out


# =====================================================================
# SIGNAL LOGIC
# =====================================================================
def metrics(close, win):
    ema = close.ewm(span=EMA_LEN, adjust=False).mean()
    chg = close.diff()
    up = int((chg > 0).rolling(win).sum().iloc[-1])
    dn = int((chg < 0).rolling(win).sum().iloc[-1])
    return float(close.iloc[-1]), float(ema.iloc[-1]), up, dn


def sector_state(close):
    c, e, up, dn = metrics(close, SECTOR_WIN)
    if c > e and up >= SECTOR_MIN:
        return 1
    if c < e and dn >= SECTOR_MIN:
        return -1
    return 0


def main():
    now = dt.datetime.now(IST)
    if not FORCE_RUN and now.weekday() >= 5:
        print("Weekend - nothing to do.")
        return 0

    universe, uni_note = load_universe()
    print("F&O stocks:", len(universe))
    sector_of = {s: STOCK_SECTOR.get(s, DEFAULT_SECTOR) for s in universe}
    unmapped = [s for s in universe if s not in STOCK_SECTOR]
    if unmapped:
        print("Unmapped (use MARKET trend):", ", ".join(unmapped))

    feed = Feed()
    if uni_note:
        feed.notes.append(uni_note)

    # ---- sector trend states (only sectors that are actually used) ----
    needed = sorted(set(sector_of.values()) | {"MARKET"})
    sec_px = feed.fetch_many([(n, SECTOR_INDEX[n][0], SECTOR_INDEX[n][1]) for n in needed])
    sec_px = {n: s for n, s in sec_px.items() if len(s) >= MIN_BARS}
    if "MARKET" not in sec_px:
        send_telegram("SWING TRADE scan error: NIFTY 50 data unavailable from FYERS and Yahoo.")
        return 1

    market_date = sec_px["MARKET"].index[-1].date()
    if not FORCE_RUN and market_date != now.date():
        msg = "SWING TRADE scan skipped: no live NIFTY bar for %s (market holiday or data delay)." % now.strftime("%d-%b-%Y")
        print(msg)
        send_telegram(msg)
        return 0

    state = {n: sector_state(s) for n, s in sec_px.items() if s.index[-1].date() == market_date}
    print("Sector states:", state)

    # ---- scan only stocks whose sector can produce a signal (state != 0) ----
    for s in universe:
        if sector_of[s] not in state:
            sector_of[s] = "MARKET"
    to_scan = [s for s in universe if state[sector_of[s]] != 0]
    print("Scanning %d of %d stocks (sector trend not neutral)" % (len(to_scan), len(universe)))
    px = feed.fetch_many([(s, "NSE:%s-EQ" % s, s + ".NS") for s in to_scan])

    longs, shorts, missing = [], [], 0
    for s in to_scan:
        close_s = px.get(s)
        if close_s is None or len(close_s) < MIN_BARS or close_s.index[-1].date() != market_date:
            missing += 1                      # no data / stale bar -> never a historical signal
            continue
        close, ema, up, dn = metrics(close_s, WIN)
        st = state[sector_of[s]]
        row = {"symbol": s, "up": up, "dn": dn, "pct": close / ema - 1}
        if st == 1 and close > ema and up >= MIN_DAYS:
            longs.append(row)
        elif st == -1 and close < ema and dn >= MIN_DAYS:
            shorts.append(row)

    longs = sorted(longs, key=lambda r: (-r["up"], -r["pct"], r["symbol"]))[:TOP_N]
    shorts = sorted(shorts, key=lambda r: (-r["dn"], r["pct"], r["symbol"]))[:TOP_N]
    print("Data source: FYERS %d | Yahoo %d | missing/stale %d" % (feed.n_fyers, feed.n_yahoo, missing))

    card = build_card(now, market_date, longs, shorts)
    print(card)
    ok = send_telegram(card)

    if to_scan and missing > 0.15 * len(to_scan):
        feed.notes.append("%d of %d symbols had no live data today." % (missing, len(to_scan)))
    if feed.notes:
        send_telegram("Scanner note:\n" + "\n".join("- " + html.escape(n) for n in dict.fromkeys(feed.notes)))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
