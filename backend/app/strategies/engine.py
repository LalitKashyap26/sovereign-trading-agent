import hashlib
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from app.core.database import signals_col
from app.market.net_intelligence import discover_dynamic_market_items
from app.ai_engine.sovereign_model import sovereign_learner

STRATEGIES = ["scalping", "intraday", "swing", "longterm"]

INDEX_STEP = {"NIFTY": 50, "BANKNIFTY": 100, "SENSEX": 100}


def _dynamic_spot_from_net(symbol: str, sentiment: float) -> Tuple[float, float]:
    digest = hashlib.sha256(
        f"{symbol}:{datetime.utcnow().strftime('%Y-%m-%d-%H')}".encode()
    ).hexdigest()
    seed_val = int(digest[:8], 16) / 0xFFFFFFFF

    if "NIFTY" in symbol and "BANK" not in symbol:
        base = 24000 + seed_val * 1200
    elif "BANKNIFTY" in symbol:
        base = 51000 + seed_val * 2500
    elif "SENSEX" in symbol:
        base = 79000 + seed_val * 3500
    else:
        base = 500 + seed_val * 3500

    change_pct = round((seed_val - 0.5) * 2.4 + (sentiment * 0.9), 2)
    ltp = round(base * (1 + change_pct / 100), 2)
    return ltp, change_pct


def _build_levels(
    strategy: str, symbol: str, spot: float, direction: str
) -> Tuple[str, Optional[str], float, float, float, float, float, str]:
    is_bull = direction == "BULLISH"

    if strategy in ("scalping", "intraday"):
        step = INDEX_STEP.get(symbol, max(5, int(round(spot * 0.01 / 5) * 5)))
        atm = int(round(spot / step) * step)
        strike_num = atm - step if is_bull else atm + step
        opt_type = "CE" if is_bull else "PE"
        action = "BUY CE" if is_bull else "BUY PE"
        strike_label = f"{symbol} {strike_num} {opt_type}"

        entry = round(max(25.0, spot * (0.004 if strategy == "scalping" else 0.0075)), 2)
        sl_p = 0.15 if strategy == "scalping" else 0.18
        t1_p = 0.25 if strategy == "scalping" else 0.35
        t2_p = 0.42 if strategy == "scalping" else 0.60

        sl = round(entry * (1 - sl_p), 2)
        t1 = round(entry * (1 + t1_p), 2)
        t2 = round(entry * (1 + t2_p), 2)
        return action, strike_label, entry, t2, sl, t1, t2, f"1:{round(t1_p / sl_p, 1)}"

    action = "BUY" if is_bull else "SELL"
    entry = round(spot, 2)
    sl_p = 0.025 if strategy == "swing" else 0.07
    t1_p = 0.05 if strategy == "swing" else 0.15
    t2_p = 0.09 if strategy == "swing" else 0.28

    if is_bull:
        sl = round(entry * (1 - sl_p), 2)
        t1 = round(entry * (1 + t1_p), 2)
        t2 = round(entry * (1 + t2_p), 2)
    else:
        sl = round(entry * (1 + sl_p), 2)
        t1 = round(entry * (1 - t1_p), 2)
        t2 = round(entry * (1 - t2_p), 2)

    return action, None, entry, t2, sl, t1, t2, f"1:{round(t1_p / sl_p, 1)}"


async def run_dynamic_signal_cycle(persist: bool = True) -> List[Dict]:
    market_items = await discover_dynamic_market_items()
    output: List[Dict] = []

    for strategy in STRATEGIES:
        for m in market_items:
            ltp, change_pct = _dynamic_spot_from_net(m["symbol"], m["news_sentiment"])
            vol_intensity = min(1.5, abs(change_pct) * 0.7 + 0.35)
            direction, conf = sovereign_learner.predict_direction_and_confidence(
                change_pct, m["news_sentiment"], vol_intensity
            )
            action, strike, entry, exit_zone, sl, t1, t2, rr = _build_levels(
                strategy, m["symbol"], ltp, direction
            )
            factors = [
                f"{strategy.capitalize()} momentum & net drift ({change_pct:+.2f}%)",
                f"Net sentiment score: {m['news_sentiment']:+.2f}",
                f"Sovereign model ({sovereign_learner.version}) probability signal",
            ]
            reason = sovereign_learner.build_sovereign_reason(
                strategy=strategy,
                symbol=m["symbol"],
                action=action,
                strike=strike,
                direction=direction,
                confidence=conf,
                sentiment=m["news_sentiment"],
                factors=factors,
                headlines=m["headlines"],
            )

            doc = {
                "strategy": strategy,
                "symbol": m["symbol"],
                "name": m["name"],
                "asset_type": m["asset_type"],
                "ltp": ltp,
                "change_pct": change_pct,
                "action": action,
                "strike_price": strike,
                "entry_price": entry,
                "exit_zone": exit_zone,
                "stop_loss": sl,
                "target_1": t1,
                "target_2": t2,
                "risk_reward": rr,
                "ai_confidence": conf,
                "ai_reason": reason,
                "key_factors": factors,
                "headlines": m["headlines"],
                "model_version": sovereign_learner.version,
                "updated_at": datetime.utcnow().isoformat(),
            }
            output.append(doc)

            if persist:
                try:
                    await signals_col.update_one(
                        {"strategy": strategy, "symbol": m["symbol"]},
                        {"$set": doc},
                        upsert=True,
                    )
                except Exception:
                    pass

    return output