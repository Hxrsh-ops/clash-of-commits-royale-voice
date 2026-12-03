import { useEffect, useState } from 'react'
import { WifiOff, Terminal, Activity } from 'lucide-react'

export default function App() {
  const [health, setHealth] = useState('checking...')

  useEffect(() => {
    fetch('/api/health')
      .then((r) => r.json())
      .then((d) => setHealth(d.status || 'ok'))
      .catch(() => setHealth('backend offline'))
  }, [])

  return (
    <main className="min-h-screen flex items-center justify-center p-6">
      <div className="max-w-xl w-full rounded-2xl border border-slate-800 bg-slate-900/70 p-6 shadow-2xl space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-emerald-400 font-semibold">
            <Terminal className="w-5 h-5" />
            <span>Clash of Commits — Starter HUD</span>
          </div>
          <span className="inline-flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full bg-slate-800 text-slate-300">
            <WifiOff className="w-3.5 h-3.5 text-amber-400" />
            Offline Ready
          </span>
        </div>

        <p className="text-sm text-slate-400">
          Pre-cached React + Vite + Tailwind starter ready for Hour 0 at VIT Chennai.
        </p>

        <div className="flex items-center gap-2 text-sm rounded-lg bg-slate-950/80 border border-slate-800 px-3 py-2">
          <Activity className="w-4 h-4 text-sky-400" />
          <span className="text-slate-400">FastAPI Status:</span>
          <span className="font-mono text-slate-100">{health}</span>
        </div>
      </div>
    </main>
  )
}
