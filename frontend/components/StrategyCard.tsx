import Link from "next/link";
import { StrategyCardData } from "@/lib/api";

const META: Record<string, { title: string; subtitle: string }> = {
  scalping: { title: "Scalping", subtitle: "Fast CE/PE momentum setups" },
  intraday: { title: "Intraday", subtitle: "Same-day index & stock signals" },
  swing: { title: "Swing", subtitle: "Multi-day directional setups" },
  longterm: { title: "Long-Term", subtitle: "Positional & investment setups" },
};

export default function StrategyCard({ data }: { data: StrategyCardData }) {
  const info = META[data.strategy] || { title: data.strategy, subtitle: "" };
  return (
    <Link
      href={`/${data.strategy}`}
      className="block rounded-2xl border border-slate-800 bg-slate-900/80 p-6 hover:border-emerald-400/60 transition"
    >
      <div className="flex items-center justify-between mb-2">
        <h2 className="text-2xl font-bold text-white">{info.title}</h2>
        <span className="rounded-full bg-emerald-500/15 px-3 py-1 text-xs font-semibold text-emerald-300">
          AI {data.top_confidence}%
        </span>
      </div>
      <p className="text-sm text-slate-400 mb-5">{info.subtitle}</p>
      <div className="grid grid-cols-2 gap-4 border-t border-slate-800 pt-4 text-xs">
        <div>
          <span className="text-slate-500 block">NIFTY View</span>
          <span className="font-semibold text-slate-200">{data.nifty_action}</span>
        </div>
        <div>
          <span className="text-slate-500 block">Top Dynamic Stock</span>
          <span className="font-semibold text-emerald-400">{data.top_pick}</span>
        </div>
      </div>
    </Link>
  );
}