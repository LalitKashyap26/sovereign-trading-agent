import hashlib
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from app.core.database import signals_col
from app.market.net_intelligence import (
    analyze_technical_signs,
    discover_dynamic_market_items,
    fetch_nse_option_chain,
)
from app.ai_engine.sovereign_model import sovereign_learner

STRATEGIES = ["scalping", "intraday", "swing", "longterm"]

INDEX_STEP = {"NIFTY": 50, "BANKNIFTY": 100, "SENSEX": 100}


def _hash_fallback_spot(symbol: str, sentiment: float) -> Tuple[float, float]:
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


def _estimate_realistic_option_premium(
    spot: float, strike_num: int, opt_type: str, strategy: str, atr_pct: float
) -> float:
    """Computes realistic option premium from intrinsic value + ATR-scaled time value."""
    intrinsic = max(0.0, spot - strike_num) if opt_type == "CE" else max(0.0, strike_num - spot)
    vol_factor = max(0.2, min(1.0, atr_pct)) / 0.35
    base_time_pct = 0.0012 if strategy == "scalping" else 0.0022
    time_value = spot * base_time_pct * vol_factor
    return round(max(10.0, intrinsic + time_value), 2)


def _build_levels(
    strategy: str,
    symbol: str,
    spot: float,
    direction: str,
    atr_pct: float = 0.35,
    nse_strikes: Optional[Dict[str, float]] = None,
) -> Tuple[str, Optional[str], float, float, float, float, float, str]:
    if strategy in ("scalping", "intraday"):
        step = INDEX_STEP.get(symbol, max(5, int(round(spot * 0.01 / 5) * 5)))
        atm = int(round(spot / step) * step)
    else:
        atm = None

    if direction == "NEUTRAL":
        watch_strike = f"{symbol} {atm} CE/PE" if atm is not None else None
        return "WAIT", watch_strike, 0.0, 0.0, 0.0, 0.0, 0.0, "0:0"

    is_bull = direction == "BULLISH"

    if strategy in ("scalping", "intraday") and atm is not None:
        step = INDEX_STEP.get(symbol, max(5, int(round(spot * 0.01 / 5) * 5)))
        strike_num = atm - step if is_bull else atm + step
        opt_type = "CE" if is_bull else "PE"
        action = "BUY CE" if is_bull else "BUY PE"
        strike_label = f"{symbol} {strike_num} {opt_type}"

        live_opt_ltp = (nse_strikes or {}).get(strike_label)
        if live_opt_ltp and live_opt_ltp > 0:
            entry = round(float(live_opt_ltp), 2)
        else:
            entry = _estimate_realistic_option_premium(spot, strike_num, opt_type, strategy, atr_pct)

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
    await sovereign_learner.sync_from_mongo_if_needed()
    market_items = await discover_dynamic_market_items()
    output: List[Dict] = []

    nse_oc_map: Dict[str, Dict] = {}
    for idx_sym in ("NIFTY", "BANKNIFTY"):
        oc = await fetch_nse_option_chain(idx_sym)
        if oc:
            nse_oc_map[idx_sym] = oc

    tech_cache: Dict[str, Dict] = {}
    for m in market_items:
        sym = m["symbol"]
        if sym not in tech_cache:
            fb_ltp = (
                float(m["live_ltp"])
                if "live_ltp" in m
                else _hash_fallback_spot(sym, m["news_sentiment"])[0]
            )
            fb_chg = (
                float(m["live_chg"])
                if "live_chg" in m
                else _hash_fallback_spot(sym, m["news_sentiment"])[1]
            )
            yf_tk = m.get("yf_ticker") or (
                f"^{sym}" if m["asset_type"] == "index" else f"{sym}.NS"
            )
            nse_spot = nse_oc_map.get(sym, {}).get("spot")
            tech_cache[sym] = analyze_technical_signs(
                sym, yf_tk, fb_ltp, fb_chg, m["news_sentiment"], nse_spot_override=nse_spot
            )

    for strategy in STRATEGIES:
        for m in market_items:
            sym = m["symbol"]
            tech = tech_cache[sym]
            ltp = tech["ltp"]
            change_pct = tech["change_pct"]
            atr_pct = float(tech.get("atr_pct", 0.35))
            regime = tech["regime"]
            confluence = tech["confluence"]
            features = tech["features"]
            signs = tech["signs"]

            immediate_sign = signs[1] if len(signs) > 1 else f"Move {change_pct:+.2f}%"
            forward_sign = signs[2] if len(signs) > 2 else f"Regime {regime}"

            has_full_candles = not any("(live quote feed)" in s for s in signs)
            direction, conf = sovereign_learner.predict_signal_decision(
                features, confluence, has_full_candles=has_full_candles
            )

            strike_ltps = nse_oc_map.get(sym, {}).get("strikes")
            action, strike, entry, exit_zone, sl, t1, t2, rr = _build_levels(
                strategy, sym, ltp, direction, atr_pct, nse_strikes=strike_ltps
            )

            factors = [
                f"Immediate (Turant): {immediate_sign}",
                f"Forward (Aage ka setup): {forward_sign}",
            ] + signs + [
                f"Net sentiment: {m['news_sentiment']:+.2f} | Learned terms: {m.get('learned_cues_count', 0)}",
                f"Model {sovereign_learner.version} decision ({direction}, {conf}%)",
            ]

            reason = sovereign_learner.build_sovereign_reason(
                strategy=strategy,
                symbol=sym,
                action=action,
                strike=strike,
                direction=direction,
                confidence=conf,
                regime=regime,
                confluence=confluence,
                immediate_sign=immediate_sign,
                forward_sign=forward_sign,
                signs=signs,
                headlines=m["headlines"],
            )

            doc = {
                "strategy": strategy,
                "symbol": sym,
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
                "features": features,
                "regime": regime,
                "model_version": sovereign_learner.version,
                "updated_at": datetime.utcnow().isoformat(),
            }
            output.append(doc)

            if persist:
                try:
                    await signals_col.update_one(
                        {"strategy": strategy, "symbol": sym},
                        {"$set": doc},
                        upsert=True,
                    )
                except Exception:
                    pass

    return output
