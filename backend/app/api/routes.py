from fastapi import APIRouter, HTTPException
from app.core.database import signals_col
from app.strategies.engine import run_dynamic_signal_cycle, STRATEGIES
from app.ai_engine.sovereign_model import sovereign_learner

router = APIRouter()


@router.get("/health")
async def health():
    return {"status": "ok", "model": sovereign_learner.version}


@router.get("/overview")
async def overview():
    docs = await run_dynamic_signal_cycle(persist=True)
    cards = []
    for s in STRATEGIES:
        items = [d for d in docs if d["strategy"] == s]
        nifty = next((d for d in items if d["symbol"] == "NIFTY"), items[0])
        stocks = [d for d in items if d["asset_type"] == "stock"]
        top_stock = max(stocks, key=lambda x: x["ai_confidence"]) if stocks else items[0]
        cards.append({
            "strategy": s,
            "active_count": len(items),
            "nifty_action": nifty["action"],
            "top_pick": top_stock["symbol"],
            "top_confidence": max((d["ai_confidence"] for d in items), default=70),
            "model_version": sovereign_learner.version,
        })
    return {"strategies": cards}


@router.get("/signals/{strategy}")
async def by_strategy(strategy: str):
    if strategy not in STRATEGIES:
        raise HTTPException(status_code=404, detail="Unknown strategy")
    try:
        docs = await signals_col.find({"strategy": strategy}, {"_id": 0}).to_list(length=100)
        if not docs:
            all_docs = await run_dynamic_signal_cycle(persist=True)
            docs = [d for d in all_docs if d["strategy"] == strategy]
    except Exception:
        all_docs = await run_dynamic_signal_cycle(persist=False)
        docs = [d for d in all_docs if d["strategy"] == strategy]

    return {
        "strategy": strategy,
        "indices": [d for d in docs if d["asset_type"] == "index"],
        "stocks": [d for d in docs if d["asset_type"] == "stock"],
    }


@router.get("/signals/{strategy}/{symbol}")
async def by_symbol(strategy: str, symbol: str):
    sym = symbol.upper()
    try:
        doc = await signals_col.find_one({"strategy": strategy, "symbol": sym}, {"_id": 0})
    except Exception:
        doc = None
    if not doc:
        all_docs = await run_dynamic_signal_cycle(persist=False)
        doc = next((d for d in all_docs if d["strategy"] == strategy and d["symbol"] == sym), None)
    if not doc:
        raise HTTPException(status_code=404, detail="Symbol signal not found")
    return doc


@router.post("/model/train-from-net")
async def train_from_net():
    await run_dynamic_signal_cycle(persist=True)
    report = await sovereign_learner.learn_from_stored_signals()
    return {"status": "trained_locally", "report": report}