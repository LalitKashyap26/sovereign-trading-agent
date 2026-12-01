import { TradeSignal } from "@/lib/api";

export default function TradeSetupCard({ signal }: { signal: TradeSignal }) {
  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/90 p-6 space-y-5">
      <div className="flex items-center justify-between border-b border-slate-800 pb-4">
        <div>
          <span className="text-xs uppercase text-slate-400">
            {signal.strategy} • {signal.asset_type}
          </span>
          <h2 className="text-2xl font-bold text-white mt-1">
            {signal.symbol} ({signal.name})
          </h2>
        </div>
        <span className="rounded-lg bg-emerald-500/20 border border-emerald-500/40 px-3 py-1.5 text-sm font-bold text-emerald-300">
          {signal.action}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-4 text-sm">
        <div className="rounded-xl bg-slate-950/70 p-3.5 border border-slate-800">
          <div className="text-xs text-slate-400">Call / Put Strike Price</div>
          <div className="text-amber-300 font-bold text-base mt-1">
            {signal.strike_price || "Equity / Cash Setup"}
          </div>
        </div>
        <div className="rounded-xl bg-slate-950/70 p-3.5 border border-slate-800">
          <div className="text-xs text-slate-400">Live Price</div>
          <div className="text-white font-bold text-base mt-1">
            ₹{signal.ltp.toLocaleString("en-IN")}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
        <div className="rounded-xl bg-slate-950 p-3 border border-slate-800">
          <span className="text-xs text-slate-400 block">Entry</span>
          <span className="font-bold text-sky-300 text-base">₹{signal.entry_price}</span>
        </div>
        <div className="rounded-xl bg-slate-950 p-3 border border-slate-800">
          <span className="text-xs text-slate-400 block">Exit Zone</span>
          <span className="font-bold text-purple-300 text-base">₹{signal.exit_zone}</span>
        </div>
        <div className="rounded-xl bg-slate-950 p-3 border border-slate-800">
          <span className="text-xs text-slate-400 block">Stop Loss (SL)</span>
          <span className="font-bold text-rose-400 text-base">₹{signal.stop_loss}</span>
        </div>
        <div className="rounded-xl bg-slate-950 p-3 border border-slate-800">
          <span className="text-xs text-slate-400 block">Target 1 / 2</span>
          <span className="font-bold text-emerald-400 text-sm block">
            ₹{signal.target_1} / ₹{signal.target_2}
          </span>
        </div>
      </div>

      <div className="flex items-center justify-between text-xs text-slate-400 pt-2 border-t border-slate-800">
        <span>RR: <strong className="text-slate-200">{signal.risk_reward}</strong></span>
        <span>Model: <strong className="text-sky-300">{signal.model_version}</strong></span>
        <span>Confidence: <strong className="text-emerald-300">{signal.ai_confidence}%</strong></span>
      </div>
    </div>
  );
}