import re
from typing import Dict, List
import feedparser
import httpx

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
    "surge", "rally", "gain", "bull", "high", "jump",
    "breakout", "buy", "upgrade", "profit", "strong", "growth", "rise", "up",
}
BEAR_WORDS = {
    "fall", "drop", "slump", "bear", "low", "crash",
    "sell", "downgrade", "loss", "weak", "pressure", "cut", "down",
}

BENCHMARK_INDICES = [
    ("NIFTY", "Nifty 50"),
    ("BANKNIFTY", "Bank Nifty"),
    ("SENSEX", "BSE Sensex"),
]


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


async def _fetch_real_market_movers() -> List[Dict]:
    """Fetches real Indian top gainers/losers/actives dynamically without hardcoding."""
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
                            "asset_type": "stock",
                            "live_ltp": round(float(price), 2),
                            "live_chg": round(float(chg or 0.0), 2),
                        }
            except Exception:
                continue

    # Sort by biggest absolute % move today (top movers like Groww)
    ranked = sorted(movers.values(), key=lambda x: abs(x["live_chg"]), reverse=True)
    return ranked[:9]


async def discover_dynamic_market_items() -> List[Dict]:
    """Combines real market movers + benchmark indices + live net news sentiment."""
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

    items: List[Dict] = []

    # 1. Benchmark Indices
    for sym, name in BENCHMARK_INDICES:
        matched = [h for h in discovered_news if sym.lower() in h.lower()]
        sent = (
            sum(score_text_sentiment(h) for h in matched) / len(matched)
            if matched
            else 0.0
        )
        items.append({
            "symbol": sym,
            "name": name,
            "asset_type": "index",
            "news_sentiment": round(sent, 3),
            "headlines": (matched or discovered_news[:2] or [f"Live index tracking for {sym}"])[:2],
        })

    # 2. Real Dynamic Top Movers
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
            "asset_type": "stock",
            "live_ltp": st["live_ltp"],
            "live_chg": st["live_chg"],
            "news_sentiment": round(sent, 3),
            "headlines": (
                matched
                or discovered_news[:2]
                or [f"{st['name']} moved {st['live_chg']:+.2f}% in live market"]
            )[:2],
        })

    return items
