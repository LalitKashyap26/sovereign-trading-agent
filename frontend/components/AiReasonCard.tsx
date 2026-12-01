import { TradeSignal } from "@/lib/api";

export default function AiReasonCard({ signal }: { signal: TradeSignal }) {
  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/90 p-6 flex flex-col justify-between space-y-5">
      <div className="space-y-4">
        <div className="flex items-center justify-between border-b border-slate-800 pb-4">
          <h2 className="text-xl font-bold text-white">
            Isme Trade / Invest Kyu Karein?
          </h2>
          <span className="rounded-full bg-emerald-500/15 px-3 py-1 text-xs font-semibold text-emerald-300">
            Sovereign Model
          </span>
        </div>

        <p className="text-sm leading-relaxed text-slate-200 bg-slate-950/70 p-4 rounded-xl border border-slate-800">
          {signal.ai_reason}
        </p>

        <div>
          <h3 className="text-xs uppercase tracking-wider text-slate-400 mb-2">
            Learned Signals & Net Cues
          </h3>
          <ul className="space-y-2 text-sm text-slate-300">
            {signal.key_factors.map((f, i) => (
              <li key={i} className="flex items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-emerald-400" />
                <span>{f}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>

      <div className="text-xs text-slate-500 border-t border-slate-800 pt-3">
        Trained locally on net market feeds & MongoDB outcomes without any third-party AI API.
      </div>
    </div>
  );
}