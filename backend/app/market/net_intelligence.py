import re
from datetime import datetime
from typing import Dict, List, Optional
import feedparser
import httpx
import numpy as np
import yfinance as yf
from bs4 import BeautifulSoup
from app.core.database import knowledge_col

NET_FEEDS = [
    "https://www.moneycontrol.com/rss/marketreports.xml",
    "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
]

YF_SCREENER_URLS = [
    "https://query1.finance.yahoo.com/v1/finance/screener/predefined/saved?formatted=false&scrIds=day_gainers&count=15&region=IN&lang=en-IN",
    "https://query1.finance.yahoo.com/v1/finance/screener/predefined/saved?formatted=false&scrIds=day_losers&count=15&region=IN&lang=en-IN",
    "https://query1.finance.yahoo.com/v1/finance/screener/predefined/saved?formatted=false&scrIds=most_actives&count=15&region=IN&lang=en-IN",
]

BULL_WORDS = {
    "surge", "rally", "gain", "bull", "high", "jump", "breakout",
    "buy", "upgrade", "profit", "strong", "growth", "rise", "up", "support",
}
BEAR_WORDS = {
    "fall", "drop", "slump", "bear", "low", "crash", "sell",
    "downgrade", "loss", "weak", "pressure", "cut", "down", "resistance",
}

BENCHMARK_INDICES = [
    ("NIFTY", "Nifty 50", "^NSEI"),
    ("BANKNIFTY", "Bank Nifty", "^NSEBANK"),
    ("SENSEX", "BSE Sensex", "^BSESN"),
]

DEFAULT_CONCEPT_CUES = {
    "liquidity": ["sweep", "stop", "hunt", "wick", "rejection", "trap", "liquidity", "volume"],
    "demand_supply": ["demand", "supply", "zone", "base", "order", "breakout", "breakdown", "retest"],
    "trend": ["trend", "ema", "rsi", "macd", "vwap", "momentum", "rally", "slump"],
}

_NSE_OC_CACHE: Dict[str, Dict] = {}


def score_text_sentiment(text: str) -> float:
    tokens = re.findall(r"[a-zA-Z]+", text.lower())
    if not tokens:
        return 0.0
    pos = sum(1 for t in tokens if t in BULL_WORDS)
    neg = sum(1 for t in tokens if t in BEAR_WORDS)
    total = pos + neg
    if total == 0:
        return 0.0
    return max(-1.0, min(1.0, (pos - neg) / total))


async def fetch_nse_option_chain(index_symbol: str) -> Optional[Dict]:
    """Fetches real spot & strike option LTPs from NSE when reachable; caches briefly."""
    sym = index_symbol.upper()
    if sym not in ("NIFTY", "BANKNIFTY"):
        return None

    cached = _NSE_OC_CACHE.get(sym)
    if cached and (datetime.utcnow().timestamp() - cached.get("ts", 0)) < 25:
        return cached

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json,text/plain,*/*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.nseindia.com/option-chain",
    }

    try:
        async with httpx.AsyncClient(timeout=5.0, headers=headers, follow_redirects=True) as client:
            await client.get("https://www.nseindia.com/option-chain")
            resp = await client.get(
                f"https://www.nseindia.com/api/option-chain-indices?symbol={sym}"
            )
            if resp.status_code != 200:
                return None

            payload = resp.json()
            records = payload.get("records", {})
            underlying_val = records.get("underlyingValue")
            data_rows = records.get("data", [])

            strike_ltps: Dict[str, float] = {}
            for row in data_rows:
                strike = row.get("strikePrice")
                if strike is None:
                    continue
                s_int = int(round(float(strike)))
                ce = row.get("CE")
                pe = row.get("PE")
                if ce and ce.get("lastPrice"):
                    strike_ltps[f"{sym} {s_int} CE"] = round(float(ce["lastPrice"]), 2)
                if pe and pe.get("lastPrice"):
                    strike_ltps[f"{sym} {s_int} PE"] = round(float(pe["lastPrice"]), 2)

            result = {
                "ts": datetime.utcnow().timestamp(),
                "spot": round(float(underlying_val), 2) if underlying_val else None,
                "strikes": strike_ltps,
            }
            _NSE_OC_CACHE[sym] = result
            return result
    except Exception:
        return cached


async def search_and_learn_net_concepts(headlines: List[str]) -> Dict[str, List[str]]:
    """Learns unfamiliar market/trading terms from net search/articles & persists in MongoDB."""
    learned_cues = {k: list(v) for k, v in DEFAULT_CONCEPT_CUES.items()}
    known_words = {w for words in learned_cues.values() for w in words}

    candidate_terms: List[str] = []
    for h in headlines[:12]:
        for tok in re.findall(r"\b[a-zA-Z]{5,16}\b", h.lower()):
            if tok not in known_words and tok not in candidate_terms:
                candidate_terms.append(tok)

    headers = {"User-Agent": "Mozilla/5.0"}
    async with httpx.AsyncClient(timeout=5.0, headers=headers) as client:
        for term in candidate_terms[:3]:
            try:
                r = await client.get(
                    "https://html.duckduckgo.com/html/",
                    params={"q": f"{term} stock market trading technical"},
                )
                if r.status_code == 200:
                    soup = BeautifulSoup(r.text, "html.parser")
                    snippet = " ".join(
                        a.get_text(" ", strip=True).lower()
                        for a in soup.select(".result__snippet")[:3]
                    )
                    bucket = "trend"
                    if any(k in snippet for k in ("liquidity", "wick", "stop", "sweep")):
                        bucket = "liquidity"
                    elif any(k in snippet for k in ("demand", "supply", "zone", "breakout", "order")):
                        bucket = "demand_supply"

                    if term not in learned_cues[bucket]:
                        learned_cues[bucket].append(term)

                    try:
                        await knowledge_col.update_one(
                            {"term": term},
                            {
                                "$set": {
                                    "term": term,
                                    "bucket": bucket,
                                    "snippet": snippet[:280],
                                    "learned_at": datetime.utcnow().isoformat(),
                                }
                            },
                            upsert=True,
                        )
                    except Exception:
                        pass
            except Exception:
                continue

    try:
        saved = await knowledge_col.find({}, {"_id": 0}).to_list(length=100)
        for doc in saved:
            b = doc.get("bucket", "trend")
            t = doc.get("term")
            if b in learned_cues and t and t not in learned_cues[b]:
                learned_cues[b].append(t)
    except Exception:
        pass

    return learned_cues


def _get_live_1m_spot(yf_ticker: str) -> tuple[float | None, float | None]:
    """Pulls the freshest 1-minute candle / fast_info spot price and day % change."""
    try:
        tk = yf.Ticker(yf_ticker)
        live_price = None
        prev_close = None

        fast = getattr(tk, "fast_info", None)
        if fast is not None:
            live_price = getattr(fast, "last_price", None) or getattr(
                fast, "regularMarketPrice", None
            )
            prev_close = getattr(fast, "previous_close", None) or getattr(
                fast, "regularMarketPreviousClose", None
            )

        intraday = tk.history(period="1d", interval="1m")
        if intraday is not None and not intraday.empty:
            closes_1m = intraday["Close"].dropna().tolist()
            if closes_1m:
                live_price = float(closes_1m[-1])

        if live_price and float(live_price) > 0:
            ltp = round(float(live_price), 2)
            chg = (
                round(((ltp - float(prev_close)) / float(prev_close)) * 100, 2)
                if prev_close and float(prev_close) > 0
                else None
            )
            return ltp, chg
    except Exception:
        pass
    return None, None


def _get_candles_for_signs(yf_ticker: str):
    """Tries 1h candles first, then falls back to 5d/15m history so signs stay populated."""
    try:
        df = yf.download(yf_ticker, period="10d", interval="1h", progress=False)
        if df is not None and not df.empty and len(df) >= 20:
            if hasattr(df.columns, "nlevels") and df.columns.nlevels > 1:
                df.columns = df.columns.get_level_values(0)
            return df
    except Exception:
        pass

    try:
        tk = yf.Ticker(yf_ticker)
        hist = tk.history(period="5d", interval="15m")
        if hist is not None and not hist.empty and len(hist) >= 20:
            return hist
    except Exception:
        pass

    return None


def analyze_technical_signs(
    symbol: str,
    yf_ticker: str,
    fallback_ltp: float,
    fallback_chg: float,
    sentiment: float,
    nse_spot_override: Optional[float] = None,
) -> Dict:
    """Computes Liquidity, Demand/Supply, RSI/EMA/VWAP signs & syncs live spot price."""
    live_1m_ltp, live_1m_chg = _get_live_1m_spot(yf_ticker)
    best_live_ltp = nse_spot_override or live_1m_ltp
    df = _get_candles_for_signs(yf_ticker)

    if df is not None:
        try:
            closes = df["Close"].astype(float).dropna().values
            highs = df["High"].astype(float).dropna().values
            lows = df["Low"].astype(float).dropna().values
            vols = df["Volume"].astype(float).fillna(1.0).values

            n = min(len(closes), len(highs), len(lows), len(vols))
            closes, highs, lows, vols = closes[-n:], highs[-n:], lows[-n:], vols[-n:]

            if best_live_ltp:
                closes[-1] = best_live_ltp
                highs[-1] = max(highs[-1], best_live_ltp)
                lows[-1] = min(lows[-1], best_live_ltp)

            ltp = round(float(best_live_ltp or closes[-1]), 2)
            prev_c = float(closes[-2]) if n >= 2 else ltp
            chg_pct = (
                live_1m_chg
                if live_1m_chg is not None
                else (round(((ltp - prev_c) / prev_c) * 100, 2) if prev_c else fallback_chg)
            )

            ema9 = float(np.mean(closes[-9:]))
            ema21 = float(np.mean(closes[-21:]))
            ema_diff = round(((ema9 - ema21) / max(ema21, 1e-6)) * 100, 3)

            deltas = np.diff(closes[-15:])
            gains = np.mean(np.maximum(deltas, 0.0))
            losses = np.mean(np.maximum(-deltas, 0.0))
            rs = gains / max(losses, 1e-6)
            rsi = round(100.0 - (100.0 / (1.0 + rs)), 1)

            typical = (highs[-20:] + lows[-20:] + closes[-20:]) / 3.0
            v_slice = np.maximum(vols[-20:], 1.0)
            vwap = float(np.sum(typical * v_slice) / np.sum(v_slice))
            vwap_diff = round(((ltp - vwap) / max(vwap, 1e-6)) * 100, 3)

            recent_low = float(np.min(lows[-11:-1]))
            recent_high = float(np.max(highs[-11:-1]))
            vol_avg = float(np.mean(vols[-20:-1])) if n > 20 else float(np.mean(vols))
            vol_ratio = round(float(vols[-1]) / max(vol_avg, 1.0), 2)

            liquidity_bias = 0.0
            liquidity_note = "Balanced liquidity; no stop-hunt sweep"
            if float(lows[-1]) < recent_low and ltp > recent_low and vol_ratio >= 1.2:
                liquidity_bias = 0.75
                liquidity_note = f"Sell-side liquidity sweep below {round(recent_low, 2)} with reclaim ({vol_ratio}x vol)"
            elif float(highs[-1]) > recent_high and ltp < recent_high and vol_ratio >= 1.2:
                liquidity_bias = -0.75
                liquidity_note = f"Buy-side liquidity sweep above {round(recent_high, 2)} with rejection ({vol_ratio}x vol)"

            range_high = float(np.max(highs[-21:-1]))
            range_low = float(np.min(lows[-21:-1]))
            ds_bias = 0.0
            ds_note = f"Consolidating inside {round(range_low, 2)} - {round(range_high, 2)} zone"
            if ltp > range_high:
                ds_bias = 0.8
                ds_note = f"Demand breakout above supply zone {round(range_high, 2)}"
            elif ltp < range_low:
                ds_bias = -0.8
                ds_note = f"Supply breakdown below demand zone {round(range_low, 2)}"

            atr_pct = round(
                float(np.mean((highs[-14:] - lows[-14:]) / np.maximum(closes[-14:], 1e-6)) * 100),
                3,
            )
            if atr_pct >= 1.2:
                regime = "VOLATILE_EXPANSION"
            elif abs(ema_diff) >= 0.45:
                regime = "TRENDING"
            else:
                regime = "LIQUIDITY_RANGE"

            confluence = (
                (1.0 if ema9 > ema21 else -1.0)
                + (0.8 if ltp > vwap else -0.8)
                + (0.7 if rsi >= 55 else (-0.7 if rsi <= 45 else 0.0))
                + liquidity_bias
                + ds_bias
                + (sentiment * 0.8)
            )

            signs = [
                f"Regime: {regime} (ATR {atr_pct:.2f}%)",
                liquidity_note,
                ds_note,
                f"EMA9 vs EMA21: {'Bullish' if ema9 > ema21 else 'Bearish'} ({ema_diff:+.2f}%), RSI(14): {rsi}, VWAP diff: {vwap_diff:+.2f}%",
            ]

            return {
                "ltp": ltp,
                "change_pct": chg_pct,
                "atr_pct": atr_pct,
                "regime": regime,
                "confluence": round(confluence, 3),
                "features": [
                    max(-2.0, min(2.0, chg_pct)),
                    max(-1.0, min(1.0, sentiment)),
                    max(-1.5, min(1.5, ema_diff)),
                    max(-1.0, min(1.0, (rsi - 50.0) / 50.0)),
                    max(-1.0, min(1.0, liquidity_bias + ds_bias)),
                    max(-1.5, min(1.5, vwap_diff)),
                ],
                "signs": signs,
            }
        except Exception:
            pass

    ltp = best_live_ltp or fallback_ltp
    chg_pct = live_1m_chg if live_1m_chg is not None else fallback_chg
    fallback_conf = round(chg_pct * 0.7 + sentiment * 1.2, 3)
    return {
        "ltp": ltp,
        "change_pct": chg_pct,
        "atr_pct": 0.35,
        "regime": "LIQUIDITY_RANGE",
        "confluence": fallback_conf,
        "features": [
            max(-2.0, min(2.0, chg_pct)),
            max(-1.0, min(1.0, sentiment)),
            0.0,
            0.0,
            0.0,
            0.0,
        ],
        "signs": [
            "Regime: LIQUIDITY_RANGE (live quote feed)",
            f"Net sentiment score: {sentiment:+.2f}",
            f"Price change momentum: {chg_pct:+.2f}%",
        ],
    }


async def _fetch_real_market_movers() -> List[Dict]:
    movers: Dict[str, Dict] = {}
    headers = {"User-Agent": "Mozilla/5.0"}

    async with httpx.AsyncClient(timeout=6.0, headers=headers) as client:
        for url in YF_SCREENER_URLS:
            try:
                r = await client.get(url)
                if r.status_code != 200:
                    continue
                data = r.json()
                results = data.get("finance", {}).get("result", [])
                if not results:
                    continue
                for q in results[0].get("quotes", []):
                    raw_sym = q.get("symbol", "")
                    if not (raw_sym.endswith(".NS") or raw_sym.endswith(".BO")):
                        continue
                    clean_sym = raw_sym.split(".")[0].upper()
                    price = q.get("regularMarketPrice")
                    chg = q.get("regularMarketChangePercent")
                    name = q.get("shortName") or q.get("longName") or clean_sym
                    if price and float(price) > 0:
                        movers[clean_sym] = {
                            "symbol": clean_sym,
                            "name": name,
                            "yf_ticker": raw_sym,
                            "asset_type": "stock",
                            "live_ltp": round(float(price), 2),
                            "live_chg": round(float(chg or 0.0), 2),
                        }
            except Exception:
                continue

    ranked = sorted(movers.values(), key=lambda x: abs(x["live_chg"]), reverse=True)
    return ranked[:9]


async def discover_dynamic_market_items() -> List[Dict]:
    discovered_news: List[str] = []
    for url in NET_FEEDS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:25]:
                title = getattr(entry, "title", "").strip()
                if title:
                    discovered_news.append(title)
        except Exception:
            continue

    learned_cues = await search_and_learn_net_concepts(discovered_news)
    all_cues = {w for words in learned_cues.values() for w in words}

    items: List[Dict] = []
    for sym, name, yf_tk in BENCHMARK_INDICES:
        matched = [h for h in discovered_news if sym.lower() in h.lower()]
        sent = (
            sum(score_text_sentiment(h) for h in matched) / len(matched)
            if matched
            else 0.0
        )
        items.append({
            "symbol": sym,
            "name": name,
            "yf_ticker": yf_tk,
            "asset_type": "index",
            "news_sentiment": round(sent, 3),
            "headlines": (matched or discovered_news[:2] or [f"Live index tracking for {sym}"])[:2],
            "learned_cues_count": len(all_cues),
        })

    real_stocks = await _fetch_real_market_movers()
    for st in real_stocks:
        sym = st["symbol"]
        name_first = st["name"].split()[0].lower()
        matched = [
            h for h in discovered_news
            if sym.lower() in h.lower() or (len(name_first) > 3 and name_first in h.lower())
        ]
        sent = (
            sum(score_text_sentiment(h) for h in matched) / len(matched)
            if matched
            else (0.25 if st["live_chg"] > 0 else (-0.25 if st["live_chg"] < 0 else 0.0))
        )
        items.append({
            "symbol": sym,
            "name": st["name"],
            "yf_ticker": st["yf_ticker"],
            "asset_type": "stock",
            "live_ltp": st["live_ltp"],
            "live_chg": st["live_chg"],
            "news_sentiment": round(sent, 3),
            "headlines": (
                matched
                or discovered_news[:2]
                or [f"{st['name']} moved {st['live_chg']:+.2f}% in live market"]
            )[:2],
            "learned_cues_count": len(all_cues),
        })

    return items
