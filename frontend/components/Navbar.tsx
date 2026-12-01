import Link from "next/link";

export default function Navbar({ pathLabel }: { pathLabel?: string }) {
  return (
    <header className="border-b border-slate-800 bg-slate-950/90 px-6 py-4 flex items-center justify-between">
      <div className="flex items-center gap-3">
        <Link href="/" className="text-lg font-bold text-emerald-400">
          Sovereign Trade AI
        </Link>
        {pathLabel && <span className="text-sm text-slate-400">/ {pathLabel}</span>}
      </div>
      <span className="text-xs text-slate-400">
        100% Self-Learning Local Model • Data-Only • No Charts
      </span>
    </header>
  );
}