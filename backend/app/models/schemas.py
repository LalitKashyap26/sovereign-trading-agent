from typing import List, Literal, Optional
from pydantic import BaseModel, Field

StrategyType = Literal["scalping", "intraday", "swing", "longterm"]
AssetClass = Literal["index", "stock"]


class SignalDoc(BaseModel):
    strategy: StrategyType
    symbol: str
    name: str
    asset_type: AssetClass
    ltp: float
    change_pct: float
    action: str
    strike_price: Optional[str] = None
    entry_price: float
    exit_zone: float
    stop_loss: float
    target_1: float
    target_2: float
    risk_reward: str
    ai_confidence: int = Field(ge=1, le=99)
    ai_reason: str
    key_factors: List[str] = []
    headlines: List[str] = []
    model_version: str = "sovereign-v1"
    updated_at: str