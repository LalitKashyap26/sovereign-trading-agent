import re
from typing import Dict, List
import feedparser
import httpx
from bs4 import BeautifulSoup

NET_FEEDS = [
    "https://www.moneycontrol.com/rss/marketreports.xml",
    "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
]

BULL_WORDS = {
    "surge", "rally", "gain", "bull", "high", "jump",
    "breakout", "buy", "upgrade", "profit", "strong", "growth", "rise", "up",
}
BEAR_WORDS = {
    "fall", "drop", "slump", "bear", "low", "crash",
    "sell", "downgrade", "loss", "weak", "pressure", "cut", "down",
}

# Sirf non-ticker common abbreviations filter karne ke liye (fixed stock/index list nahi)
STOP_TOKENS = {
    "THE", "AND", "FOR", "WITH", "FROM", "INTO", "OVER", "AFTER", "amid",
    "NSE", "BSE", "IPO", "FII", "DII", "RBI", "US", "UK", "EU", "Q1", "Q2",
    "Q3", "Q4", "FY25", "FY26", "FY27", "CEO", "CFO", "ETF", "API", "AI",
    "TOP", "BIG", "NEW", "ALL", "LIVE", "NEWS", "STOCK", "STOCKS", "MARKET",
    "MARKETS", "SHARE", "SHARES", "INDEX", "INDICES", "CALL", "PUT",
}

BENCHMARK_INDEX_ALIASES = {
    "NIFTY": "Nifty Index",
    "BANKNIFTY": "Bank Nifty Index",
    "SENSEX": "Sensex Index",
}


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


def extract_dynamic_symbols(headline: str) -> List[str]:
    """Dynamically extracts uppercase ticker-like tokens from net headlines."""
    candidates = re.findall(r"\b[A-Z]{2,12}\b", headline)
    found: List[str] = []
    for tok in candidates:
        if tok not in STOP_TOKENS and tok not in found:
            found.append(tok)
    return found


async def discover_dynamic_market_items() -> List[Dict]:
    """Dynamically discovers symbols & sentiment directly from live net feeds."""
    discovered_news: List[str] = []
    symbol_scores: Dict[str, List[float]] = {}

    for url in NET_FEEDS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:30]:
                title = getattr(entry, "title", "").strip()
                if not title:
                    continue
                discovered_news.append(title)
                s = score_text_sentiment(title)
                for sym in extract_dynamic_symbols(title):
                    symbol_scores.setdefault(sym, []).append(s)
        except Exception:
            continue

    if len(discovered_news) < 5:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get("https://www.moneycontrol.com/news/business/markets/")
                if r.status_code == 200:
                    soup = BeautifulSoup(r.text, "html.parser")
                    for h in soup.select("h2, h3")[:20]:
                        txt = h.get_text(" ", strip=True)
                        if len(txt) > 15:
                            discovered_news.append(txt)
                            s = score_text_sentiment(txt)
                            for sym in extract_dynamic_symbols(txt):
                                symbol_scores.setdefault(sym, []).append(s)
        except Exception:
            pass

    # Agar net feed temporarily down ho toh kam se kam benchmark indices ko net-mode placeholder dein
    for idx_sym in BENCHMARK_INDEX_ALIASES:
        symbol_scores.setdefault(idx_sym, [0.0])

    # Sort symbols by how frequently they appeared on the net, keeping top dynamic ones
    ranked_symbols = sorted(
        symbol_scores.items(),
        key=lambda kv: (len(kv[1]), abs(sum(kv[1]))),
        reverse=True,
    )

    items: List[Dict] = []
    for sym, scores in ranked_symbols[:10]:
        is_index = sym in BENCHMARK_INDEX_ALIASES or "NIFTY" in sym or "SENSEX" in sym
        asset_type = "index" if is_index else "stock"
        name = BENCHMARK_INDEX_ALIASES.get(sym, f"{sym} (Net Discovered)")
        avg_sent = sum(scores) / max(1, len(scores))
        matched_headlines = [h for h in discovered_news if sym.lower() in h.lower()]
        if not matched_headlines:
            matched_headlines = (
                discovered_news[:2]
                if discovered_news
                else [f"Awaiting live net headlines for {sym}"]
            )
        items.append({
            "symbol": sym,
            "name": name,
            "asset_type": asset_type,
            "news_sentiment": round(avg_sent, 3),
            "headlines": matched_headlines[:2],
        })

    return items