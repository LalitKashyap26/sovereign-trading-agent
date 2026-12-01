"use client";

import { useEffect, useState } from "react";
import Navbar from "@/components/Navbar";
import StrategyCard from "@/components/StrategyCard";
import { getOverview, StrategyCardData, trainSovereignModel } from "@/lib/api";

export default function HomePage() {
  const [cards, setCards] = useState<StrategyCardData[]>([]);
  const [loading, setLoading] = useState(true);
  const [training, setTraining] = useState(false);

  async function load() {
    setLoading(true);
    try {
      setCards(await getOverview());
    } catch {
      setCards([]);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function onTrain() {
    setTraining(true);
    try {
      await trainSovereignModel();
      await load();
    } finally {
      setTraining(false);
    }
  }

  return (
    <div className="min-h-screen">
      <Navbar pathLabel="Dashboard" />
      <main className="mx-auto max-w-6xl px-6 py-8 space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-3xl font-bold text-white">Trading & Investment Modes</h1>
            <p className="text-sm text-slate-400 mt-1">
              Kisi bhi mode par click karein — Nifty, BankNifty, Sensex aur dynamic Top Stocks cards khulenge.
            </p>
          </div>
          <button
            onClick={onTrain}
            disabled={training}
            className="rounded-xl bg-emerald-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
          >
            {training ? "Sovereign Model Learning..." : "Learn From Net & Update Model"}
          </button>
        </div>

        {loading ? (
          <div className="text-sm text-slate-400">Loading dynamic signals...</div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {cards.map((c) => (
              <StrategyCard key={c.strategy} data={c} />
            ))}
          </div>
        )}
      </main>
    </div>
  );
}