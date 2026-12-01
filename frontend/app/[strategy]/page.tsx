"use client";

import { Suspense, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Navbar from "@/components/Navbar";
import AssetCard from "@/components/AssetCard";
import { getStrategyAssets, TradeSignal } from "@/lib/api";

function StrategyContent() {
  const params = useParams<{ strategy: string }>();
  const strategy = params?.strategy || "intraday";
  const [indices, setIndices] = useState<TradeSignal[]>([]);
  const [stocks, setStocks] = useState<TradeSignal[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function run() {
      setLoading(true);
      try {
        const res = await getStrategyAssets(strategy);
        setIndices(res.indices);
        setStocks(res.stocks);
      } finally {
        setLoading(false);
      }
    }
    run();
  }, [strategy]);

  return (
    <div className="min-h-screen">
      <Navbar pathLabel={strategy.toUpperCase()} />
      <main className="mx-auto max-w-6xl px-6 py-8 space-y-8">
        <h1 className="text-3xl font-bold text-white capitalize">{strategy} — Indices & Stocks</h1>

        {loading ? (
          <div className="text-sm text-slate-400">Loading...</div>
        ) : (
          <>
            <section className="space-y-3">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-amber-300">
                Indices (Nifty • BankNifty • Sensex)
              </h2>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                {indices.map((s) => (
                  <AssetCard key={s.symbol} signal={s} />
                ))}
              </div>
            </section>

            <section className="space-y-3">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-emerald-300">
                Dynamic Top Stocks
              </h2>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {stocks.map((s) => (
                  <AssetCard key={s.symbol} signal={s} />
                ))}
              </div>
            </section>
          </>
        )}
      </main>
    </div>
  );
}

export default function StrategyPage() {
  return (
    <Suspense fallback={<div className="p-8 text-sm text-slate-400">Loading strategy...</div>}>
      <StrategyContent />
    </Suspense>
  );
}