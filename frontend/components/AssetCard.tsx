import Link from "next/link";
import { TradeSignal } from "@/lib/api";

export default function AssetCard({ signal }: { signal: TradeSignal }) {
  const bull = signal.action.includes("CE") || signal.action === "BUY";
  return (
    <Link
      href={`/${signal.strategy}/${signal.symbol}`}
      className="block rounded-xl border border-slate-800 bg-slate-900/80 p-4 hover:border-sky-400/60 transition"
    >
      <div className="flex items-center justify-between mb-2">
        <div>
          <div className="font-bold text-white">{signal.symbol}</div>
          <div className="text-xs text-slate-400">{signal.name}</div>
        </div>
        <span
          className={`rounded-md border px-2.5 py-1 text-xs font-bold ${
            bull
              ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
              : "bg-rose-500/15 text-rose-300 border-rose-500/30"
          }`}
        >
          {signal.action}
        </span>
      </div>

      <div className="flex items-baseline justify-between mt-3 pt-3 border-t border-slate-800/80 text-sm">
        <span className="font-semibold text-white">₹{signal.ltp.toLocaleString("en-IN")}</span>
        <span className={signal.change_pct >= 0 ? "text-emerald-400 text-xs" : "text-rose-400 text-xs"}>
          {signal.change_pct >= 0 ? "+" : ""}
          {signal.change_pct}%
        </span>
      </div>

      {signal.strike_price && (
        <div className="mt-2 text-xs font-medium text-amber-300">{signal.strike_price}</div>
      )}
    </Link>
  );
}