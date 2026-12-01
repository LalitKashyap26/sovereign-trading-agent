export interface TradeSignal {
  strategy: "scalping" | "intraday" | "swing" | "longterm";
  symbol: string;
  name: string;
  asset_type: "index" | "stock";
  ltp: number;
  change_pct: number;
  action: string;
  strike_price: string | null;
  entry_price: number;
  exit_zone: number;
  stop_loss: number;
  target_1: number;
  target_2: number;
  risk_reward: string;
  ai_confidence: number;
  ai_reason: string;
  key_factors: string[];
  headlines: string[];
  model_version: string;
  updated_at: string;
}

export interface StrategyCardData {
  strategy: "scalping" | "intraday" | "swing" | "longterm";
  active_count: number;
  nifty_action: string;
  top_pick: string;
  top_confidence: number;
  model_version: string;
}

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export async function getOverview(): Promise<StrategyCardData[]> {
  const res = await fetch(`${API}/api/overview`, { cache: "no-store" });
  if (!res.ok) throw new Error("Overview fetch failed");
  const json = await res.json();
  return json.strategies || [];
}

export async function getStrategyAssets(strategy: string): Promise<{
  indices: TradeSignal[];
  stocks: TradeSignal[];
}> {
  const res = await fetch(`${API}/api/signals/${strategy}`, { cache: "no-store" });
  if (!res.ok) throw new Error("Strategy fetch failed");
  return res.json();
}

export async function getSymbolDetail(strategy: string, symbol: string): Promise<TradeSignal> {
  const res = await fetch(`${API}/api/signals/${strategy}/${symbol}`, { cache: "no-store" });
  if (!res.ok) throw new Error("Symbol fetch failed");
  return res.json();
}

export async function trainSovereignModel(): Promise<void> {
  await fetch(`${API}/api/model/train-from-net`, { method: "POST" });
}