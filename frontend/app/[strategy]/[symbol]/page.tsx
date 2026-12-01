"use client";

import { Suspense, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Navbar from "@/components/Navbar";
import TradeSetupCard from "@/components/TradeSetupCard";
import AiReasonCard from "@/components/AiReasonCard";
import { getSymbolDetail, TradeSignal } from "@/lib/api";

function SymbolContent() {
  const params = useParams<{ strategy: string; symbol: string }>();
  const strategy = params?.strategy || "intraday";
  const symbol = params?.symbol || "NIFTY";
  const [signal, setSignal] = useState<TradeSignal | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function load() {
      setLoading(true);
      try {
        setSignal(await getSymbolDetail(strategy, symbol));
      } finally {
        setLoading(false);
      }
    }
    load();
  }, [strategy, symbol]);

  return (
    <div className="min-h-screen">
      <Navbar pathLabel={`${strategy.toUpperCase()} / ${symbol.toUpperCase()}`} />
      <main className="mx-auto max-w-6xl px-6 py-8">
        {loading ? (
          <div className="text-sm text-slate-400">Loading setup & AI reason...</div>
        ) : !signal ? (
          <div className="text-sm text-rose-400">Data not found.</div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <TradeSetupCard signal={signal} />
            <AiReasonCard signal={signal} />
          </div>
        )}
      </main>
    </div>
  );
}

export default function SymbolDetailPage() {
  return (
    <Suspense fallback={<div className="p-8 text-sm text-slate-400">Loading symbol setup...</div>}>
      <SymbolContent />
    </Suspense>
  );
}