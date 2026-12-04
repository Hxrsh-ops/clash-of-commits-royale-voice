import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity,
  Bot,
  ChevronLeft,
  ChevronRight,
  Crown,
  Flame,
  Gamepad2,
  Mic,
  MicOff,
  Play,
  Radio,
  ShieldAlert,
  Smartphone,
  Sparkles,
  Swords,
  Tv,
  Volume2,
  VolumeX,
  Zap,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

const ARENA_THEMES = {
  royal: {
    name: 'Royal Arena (Gold & Stone)',
    bg: 'bg-[#0e131f]',
    panel: 'bg-[#151c2c]/95 border-[#2a354d]',
    accentText: 'text-[#f5b731]',
    accentBg: 'bg-[#f5b731] text-[#0e131f]',
    accentBorder: 'border-[#f5b731]/50',
    glow: 'shadow-[0_0_32px_rgba(245,183,49,0.14)]',
  },
  pekka: {
    name: "PEKKA's Playhouse (Obsidian)",
    bg: 'bg-[#100c10]',
    panel: 'bg-[#1a131b]/95 border-[#38273a]',
    accentText: 'text-orange-400',
    accentBg: 'bg-orange-500 text-stone-950',
    accentBorder: 'border-orange-500/50',
    glow: 'shadow-[0_0_32px_rgba(249,115,22,0.14)]',
  },
  legendary: {
    name: 'Legendary Arena (Sapphire)',
    bg: 'bg-[#091124]',
    panel: 'bg-[#101c38]/95 border-[#223968]',
    accentText: 'text-sky-300',
    accentBg: 'bg-sky-400 text-slate-950',
    accentBorder: 'border-sky-400/50',
    glow: 'shadow-[0_0_32px_rgba(56,189,248,0.14)]',
  },
}

const STATUS_BADGE = {
  executed: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300',
  queued: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  cancelled: 'border-rose-500/40 bg-rose-500/10 text-rose-300',
  ignored: 'border-slate-700 bg-slate-800/60 text-slate-400',
}

export default function App() {
  const [arenaKey, setArenaKey] = useState('royal')
  const theme = ARENA_THEMES[arenaKey]

  const [lexiOpen, setLexiOpen] = useState(true)
  const [sideTab, setSideTab] = useState('control') // control | account | telemetry
  const [stageView, setStageView] = useState('split') // split | broadcast | tactical

  const [gameState, setGameState] = useState(null)
  const [queue, setQueue] = useState([])
  const [events, setEvents] = useState([])
  const [transcript, setTranscript] = useState({
    raw_text: '',
    consumed_len: 0,
    is_final: true,
    audio_level: 0,
    speech_active: false,
  })
  const [voiceStatus, setVoiceStatus] = useState({
    armed: false,
    model_loaded: false,
    ambient_rms: 0.008,
    awake: true,
    require_wake_word: false,
    error: null,
  })
  const [manualText, setManualText] = useState(
    'lexi deploy valkyrie in the middle and then defend right',
  )
  const [chimesEnabled, setChimesEnabled] = useState(true)
  const [lexiProfile, setLexiProfile] = useState(null)
  const [scanningAccount, setScanningAccount] = useState(false)
  const [calPreview, setCalPreview] = useState(null)
  const [coachReport, setCoachReport] = useState(null)
  const [coachLoading, setCoachLoading] = useState(false)
  const [wsConnected, setWsConnected] = useState(false)
  const wsRef = useRef(null)
  const chimesRef = useRef(true)

  useEffect(() => {
    chimesRef.current = chimesEnabled
  }, [chimesEnabled])

  const playChime = (status) => {
    if (!chimesRef.current) return
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext
      if (!Ctx) return
      const ctx = new Ctx()
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.type = 'sine'
      osc.frequency.value =
        status === 'wake' ? 1046 : status === 'executed' ? 880 : status === 'queued' ? 520 : 280
      gain.gain.setValueAtTime(0.06, ctx.currentTime)
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.09)
      osc.connect(gain)
      gain.connect(ctx.destination)
      osc.start()
      osc.stop(ctx.currentTime + 0.09)
    } catch {
      // ignore audio context errors
    }
  }

  useEffect(() => {
    let cancelled = false
    const connect = () => {
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const ws = new WebSocket(`${proto}//${window.location.host}/ws/events`)
      wsRef.current = ws
      ws.onopen = () => {
        if (!cancelled) setWsConnected(true)
      }
      ws.onclose = () => {
        if (!cancelled) {
          setWsConnected(false)
          setTimeout(connect, 1500)
        }
      }
      ws.onmessage = (msg) => {
        try {
          const data = JSON.parse(msg.data)
          if (data.type === 'init') {
            setGameState(data.state)
            if (Array.isArray(data.history)) setEvents(data.history.slice().reverse())
          } else if (data.type === 'tick') {
            setGameState(data.state)
            setQueue(data.queue || [])
            if (data.transcript) setTranscript(data.transcript)
            if (data.voice) setVoiceStatus(data.voice)
            if (data.new_events?.length) {
              data.new_events.forEach((ev) => playChime(ev.status))
              setEvents((prev) => [...data.new_events.slice().reverse(), ...prev].slice(0, 30))
            }
          } else if (data.type === 'transcript') {
            if (data.transcript) setTranscript(data.transcript)
            if (data.events?.length) {
              data.events.forEach((ev) => {
                if (ev.card_name === 'LEXI' && ev.zone === 'wake') {
                  setLexiOpen(true)
                  playChime('wake')
                } else if (ev.card_name === 'LEXI' && ev.zone === 'sleep') {
                  setLexiOpen(false)
                  playChime('cancelled')
                } else {
                  playChime(ev.status)
                }
              })
              setEvents((prev) => [...data.events.slice().reverse(), ...prev].slice(0, 30))
            }
          }
        } catch {
          // ignore
        }
      }
    }
    connect()
    return () => {
      cancelled = true
      wsRef.current?.close()
    }
  }, [])

  useEffect(() => {
    fetch('/api/lexi/profile')
      .then((r) => r.json())
      .then((d) => {
        if (d.profile) setLexiProfile(d.profile)
      })
      .catch(() => {})
  }, [])

  const toggleMic = async () => {
    const res = await fetch('/api/voice/arm', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ armed: !voiceStatus.armed }),
    })
    const data = await res.json()
    setVoiceStatus((v) => ({ ...v, armed: data.armed, error: data.error }))
  }

  const toggleWakeMode = async () => {
    const next = !voiceStatus.require_wake_word
    const res = await fetch('/api/lexi/wake', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ require_wake_word: next, awake: !next }),
    })
    const data = await res.json()
    setVoiceStatus((v) => ({ ...v, ...data }))
    if (!next) setLexiOpen(true)
  }

  const runStreamDemo = async (textToRun) => {
    await fetch('/api/command/stream-demo', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: textToRun, step_delay_ms: 140 }),
    })
  }

  const runNav = async (phrase) => {
    await fetch('/api/command/text', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: phrase, is_final: true, asr_ms: 0 }),
    })
  }

  const switchMode = async (mode) => {
    await fetch('/api/mode', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode }),
    })
  }

  const switchGameMode = async (game_mode) => {
    await fetch('/api/game-mode', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ game_mode }),
    })
  }

  const scanAccount = async () => {
    setScanningAccount(true)
    try {
      const res = await fetch('/api/lexi/scan-account', { method: 'POST' })
      const data = await res.json()
      if (data.ok && data.profile) setLexiProfile(data.profile)
    } finally {
      setScanningAccount(false)
    }
  }

  const launchScrcpy = async () => {
    await fetch('/api/scrcpy/launch', { method: 'POST' })
  }

  const autoCalibrate = async () => {
    const res = await fetch('/api/calibration/auto-scrcpy', { method: 'POST' })
    const data = await res.json()
    if (!data.ok) {
      setCalPreview({ ok: false, error: data.error })
      return
    }
    const prev = await fetch('/api/calibration/preview')
    setCalPreview(await prev.json())
  }

  const injectThreat = async (lane) => {
    await fetch('/api/threat/inject', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lane, intensity: 0.95 }),
    })
  }

  const fetchCoach = async () => {
    setCoachLoading(true)
    try {
      const res = await fetch('/api/coach/report', { method: 'POST' })
      setCoachReport(await res.json())
    } finally {
      setCoachLoading(false)
    }
  }

  const latestExecuted = useMemo(
    () => events.find((e) => e.status === 'executed'),
    [events],
  )

  const latencyChartData = useMemo(() => {
    return events
      .filter((e) => e.status === 'executed' && e.latency?.total_ms > 0)
      .slice(0, 8)
      .reverse()
      .map((e, idx) => ({
        name: `${e.card_name.split(' ')[0]}#${idx + 1}`,
        asr: e.latency?.asr_ms || 0,
        parse: e.latency?.parse_ms || 0,
        vision: e.latency?.vision_ms || 0,
        exec: e.latency?.exec_ms || 0,
      }))
  }, [events])

  const consumedSlice = transcript.raw_text.slice(0, transcript.consumed_len)
  const pendingSlice = transcript.raw_text.slice(transcript.consumed_len)
  const elixir = gameState?.elixir ?? 0

  return (
    <div className={`min-h-screen ${theme.bg} text-stone-100 flex flex-col transition-colors duration-300`}>
      {/* Compact Arena Command Header */}
      <header className={`border-b ${theme.panel} px-4 py-2.5 flex flex-wrap items-center justify-between gap-3`}>
        <div className="flex items-center gap-3">
          <div className={`h-9 w-9 rounded-lg ${theme.accentBg} flex items-center justify-center font-black tracking-tight`}>
            <Crown className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-bold tracking-wide text-base">LEXI</span>
              <span className={`text-[11px] font-mono px-2 py-0.5 rounded border ${theme.accentBorder} ${theme.accentText}`}>
                HANDS-FREE ARENA AI
              </span>
              {gameState?.adb_connected && (
                <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                  USB LIVE · {gameState.adb_device}
                </span>
              )}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Arena Theme Switcher */}
          <select
            value={arenaKey}
            onChange={(e) => setArenaKey(e.target.value)}
            className="rounded-lg border border-white/10 bg-black/30 px-2.5 py-1.5 text-xs text-stone-200"
          >
            {Object.entries(ARENA_THEMES).map(([k, v]) => (
              <option key={k} value={k} className="bg-slate-900">
                {v.name}
              </option>
            ))}
          </select>

          {/* Stage View Switcher */}
          <div className="flex rounded-lg border border-white/10 bg-black/30 p-0.5 text-xs">
            {[
              { id: 'split', label: 'Broadcast + Map' },
              { id: 'broadcast', label: 'Phone Only' },
              { id: 'tactical', label: '18×32 Grid' },
            ].map((v) => (
              <button
                key={v.id}
                onClick={() => setStageView(v.id)}
                className={`px-2.5 py-1 rounded-md font-medium ${
                  stageView === v.id ? `${theme.accentBg}` : 'text-stone-400 hover:text-stone-200'
                }`}
              >
                {v.label}
              </button>
            ))}
          </div>

          {/* Wake Word Mode */}
          <button
            onClick={toggleWakeMode}
            className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium ${
              voiceStatus.require_wake_word
                ? 'border-amber-500/40 bg-amber-500/15 text-amber-200'
                : 'border-white/10 bg-black/30 text-stone-300'
            }`}
          >
            {voiceStatus.require_wake_word ? 'Wake Word: "Lexi"' : 'Always-On Battle Voice'}
          </button>

          {/* Arm Mic */}
          <button
            onClick={toggleMic}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold border ${
              voiceStatus.armed
                ? 'bg-rose-500/20 border-rose-500/60 text-rose-200'
                : 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200'
            }`}
          >
            {voiceStatus.armed ? (
              <>
                <Mic className="w-3.5 h-3.5 animate-pulse text-rose-400" />
                Mic Live
              </>
            ) : (
              <>
                <MicOff className="w-3.5 h-3.5 text-emerald-400" />
                Arm Mic
              </>
            )}
          </button>

          <button
            onClick={() => setChimesEnabled((c) => !c)}
            className="rounded-lg border border-white/10 bg-black/30 p-1.5 text-stone-300 hover:text-white"
            title="Toggle Audio Chimes"
          >
            {chimesEnabled ? <Volume2 className="w-4 h-4 text-emerald-400" /> : <VolumeX className="w-4 h-4 text-stone-500" />}
          </button>
        </div>
      </header>

      {/* Main Broadcast Stage + Right-Side Expandable LEXI Sidebar */}
      <div className="flex-1 flex relative overflow-hidden">
        {/* CENTER STAGE: Live Phone Broadcast & 18x32 Tactical Grid */}
        <main className="flex-1 p-4 md:p-6 flex flex-col gap-4 overflow-y-auto">
          <div className={`grid gap-4 items-start ${stageView === 'split' ? 'grid-cols-1 xl:grid-cols-2' : 'grid-cols-1 max-w-2xl mx-auto w-full'}`}>
            {/* Live Clash Royale Phone Broadcast */}
            {stageView !== 'tactical' && (
              <div className={`rounded-2xl border ${theme.panel} ${theme.glow} p-4 flex flex-col items-center gap-3`}>
                <div className="w-full flex items-center justify-between text-xs">
                  <span className={`font-semibold uppercase tracking-wider flex items-center gap-1.5 ${theme.accentText}`}>
                    <Tv className="w-4 h-4" />
                    Live Phone Broadcast
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => switchMode(gameState?.mode === 'scrcpy_adb' ? 'simulation' : 'scrcpy_adb')}
                      className="px-2 py-0.5 rounded border border-white/15 bg-black/30 text-[11px] text-stone-200"
                    >
                      Mode: {gameState?.mode === 'scrcpy_adb' ? 'Phone ADB/scrcpy' : 'Sim Arena'}
                    </button>
                    <button
                      onClick={launchScrcpy}
                      className="px-2 py-0.5 rounded border border-white/15 bg-black/30 text-[11px] text-stone-200"
                    >
                      Mirror 60fps
                    </button>
                  </div>
                </div>

                <div className="w-full flex justify-center bg-black/60 rounded-xl border border-white/10 p-2">
                  <img
                    src="/api/vision/stream.mjpg"
                    alt="Live Clash Royale Phone Broadcast"
                    className="max-h-[560px] w-auto object-contain rounded-lg"
                  />
                </div>
              </div>
            )}

            {/* 18x32 Tactical Arena Map */}
            {stageView !== 'broadcast' && (
              <div className={`rounded-2xl border ${theme.panel} p-4 flex flex-col items-center gap-3`}>
                <div className="w-full flex items-center justify-between text-xs">
                  <span className={`font-semibold uppercase tracking-wider flex items-center gap-1.5 ${theme.accentText}`}>
                    <Swords className="w-4 h-4" />
                    18×32 Tactical Arena & Threat Radar
                  </span>
                  <div className="flex gap-1.5">
                    <button
                      onClick={() => injectThreat('left')}
                      className="text-[11px] px-2 py-0.5 rounded bg-rose-500/15 border border-rose-500/40 text-rose-300"
                    >
                      + Left Threat
                    </button>
                    <button
                      onClick={() => injectThreat('right')}
                      className="text-[11px] px-2 py-0.5 rounded bg-rose-500/15 border border-rose-500/40 text-rose-300"
                    >
                      + Right Threat
                    </button>
                  </div>
                </div>

                <div className="relative w-full max-w-[310px] aspect-[18/26] rounded-2xl border-2 border-white/15 bg-gradient-to-b from-rose-950/35 via-emerald-950/30 to-sky-950/35 overflow-hidden">
                  <div className="absolute top-1/2 -translate-y-1/2 inset-x-0 h-5 bg-sky-500/25 border-y border-sky-400/30" />
                  <div className="absolute top-1/2 -translate-y-1/2 left-[14%] w-10 h-7 rounded bg-amber-700/75 border border-amber-400/50" />
                  <div className="absolute top-1/2 -translate-y-1/2 right-[14%] w-10 h-7 rounded bg-amber-700/75 border border-amber-400/50" />

                  <div className="absolute top-[18%] left-[16%] w-7 h-7 rounded-lg bg-rose-500/40 border border-rose-400" />
                  <div className="absolute top-[18%] right-[16%] w-7 h-7 rounded-lg bg-rose-500/40 border border-rose-400" />
                  <div className="absolute top-[7%] left-1/2 -translate-x-1/2 w-9 h-9 rounded-lg bg-rose-600/50 border border-rose-300" />

                  <div className="absolute bottom-[18%] left-[16%] w-7 h-7 rounded-lg bg-sky-500/40 border border-sky-400" />
                  <div className="absolute bottom-[18%] right-[16%] w-7 h-7 rounded-lg bg-sky-500/40 border border-sky-400" />
                  <div className="absolute bottom-[7%] left-1/2 -translate-x-1/2 w-9 h-9 rounded-lg bg-sky-600/50 border border-sky-300" />

                  {gameState?.threat?.lane !== 'none' && gameState?.threat?.intensity > 0 && (
                    <div
                      className="absolute -translate-x-1/2 -translate-y-1/2 flex flex-col items-center"
                      style={{
                        left: `${(gameState.threat.tile_x / 18) * 100}%`,
                        top: `${(gameState.threat.tile_y / 32) * 100}%`,
                      }}
                    >
                      <span className="h-8 w-8 rounded-full bg-rose-500/40 border-2 border-rose-400 animate-ping absolute" />
                      <ShieldAlert className="w-5 h-5 text-rose-300 relative z-10" />
                    </div>
                  )}

                  {latestExecuted && latestExecuted.zone !== 'menu' && (
                    <div
                      className="absolute -translate-x-1/2 -translate-y-1/2 flex flex-col items-center"
                      style={{
                        left: `${(latestExecuted.tile_x / 18) * 100}%`,
                        top: `${(latestExecuted.tile_y / 32) * 100}%`,
                      }}
                    >
                      <span className="h-9 w-9 rounded-full bg-emerald-400/25 border-2 border-emerald-400 animate-pulse" />
                      <span className="text-[10px] font-semibold bg-black/90 border border-emerald-500/50 text-emerald-300 px-1.5 py-0.5 rounded -mt-2 whitespace-nowrap">
                        {latestExecuted.card_name}
                      </span>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>

          {/* Hands-Free Voice Guide Strip */}
          <div className={`rounded-xl border ${theme.panel} px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-stone-300`}>
            <span>
              <strong className={theme.accentText}>Hands-Free Voice:</strong>{' '}
              &quot;Lexi&quot; (wake) · &quot;Open decks / Start battle / Tap OK / Good game&quot; · &quot;Deploy Valkyrie middle and then defend right&quot; · &quot;Cannon 4-3&quot; · &quot;Use ability&quot;
            </span>
            <span className="font-mono tabular-nums text-[11px] text-stone-400">
              {wsConnected ? 'WS LIVE' : 'OFFLINE'} · Last E2E:{' '}
              <strong className="text-emerald-400">
                {latestExecuted?.latency?.total_ms ? `${latestExecuted.latency.total_ms}ms` : '—'}
              </strong>
            </span>
          </div>
        </main>

        {/* RIGHT SIDE: Dormant Floating Pill OR Expanded Dashboard Lite Sidebar */}
        {!lexiOpen ? (
          <button
            onClick={() => setLexiOpen(true)}
            className={`fixed right-4 top-20 z-30 rounded-2xl border ${theme.panel} ${theme.accentBorder} ${theme.glow} px-3.5 py-3 flex flex-col items-center gap-2 hover:scale-105 transition`}
            title='Expand LEXI Dashboard Lite (or say "Lexi")'
          >
            <div className={`h-9 w-9 rounded-xl ${theme.accentBg} flex items-center justify-center`}>
              <Zap className={`w-5 h-5 ${voiceStatus.armed ? 'animate-pulse' : ''}`} />
            </div>
            <span className="text-[11px] font-bold tracking-wider">LEXI</span>
            <span className="text-[11px] font-mono tabular-nums text-fuchsia-300">
              {elixir.toFixed(1)}⚡
            </span>
            <ChevronLeft className="w-4 h-4 text-stone-400" />
          </button>
        ) : (
          <aside className={`w-full md:w-[430px] border-l ${theme.panel} flex flex-col shrink-0`}>
            {/* Sidebar Header + Tabs */}
            <div className="px-4 py-3 border-b border-white/10 flex items-center justify-between">
              <div className="flex items-center gap-1.5">
                {[
                  { id: 'control', label: 'Dashboard Lite' },
                  { id: 'account', label: 'Account & Deck' },
                  { id: 'telemetry', label: 'Speed & Coach' },
                ].map((t) => (
                  <button
                    key={t.id}
                    onClick={() => setSideTab(t.id)}
                    className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition ${
                      sideTab === t.id ? `${theme.accentBg}` : 'text-stone-400 hover:text-stone-200'
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>
              <button
                onClick={() => setLexiOpen(false)}
                className="p-1 rounded-lg border border-white/10 text-stone-400 hover:text-white"
                title='Minimize LEXI (or say "Sleep")'
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>

            {/* Sidebar Body */}
            <div className="flex-1 p-4 space-y-4 overflow-y-auto">
              {sideTab === 'control' && (
                <>
                  {/* Incremental Streaming Voice Bar */}
                  <div className="rounded-xl border border-white/10 bg-black/30 p-3 space-y-2.5">
                    <div className="flex items-center justify-between text-[11px] text-stone-400">
                      <span className="flex items-center gap-1.5 font-semibold uppercase tracking-wider">
                        <Radio className="w-3.5 h-3.5 text-amber-400" />
                        Live Voice Stream
                      </span>
                      <span className="font-mono tabular-nums">
                        Noise Floor {voiceStatus.ambient_rms}
                      </span>
                    </div>

                    <div className="h-1.5 w-full rounded-full bg-white/10 overflow-hidden">
                      <div
                        className={`h-full transition-all duration-75 ${
                          transcript.speech_active ? 'bg-emerald-400' : 'bg-sky-400/50'
                        }`}
                        style={{ width: `${Math.min(100, Math.round((transcript.audio_level || 0) * 100))}%` }}
                      />
                    </div>

                    <div className="min-h-[58px] rounded-lg border border-white/10 bg-black/50 p-2.5 font-mono text-xs leading-relaxed">
                      {transcript.raw_text ? (
                        <>
                          <span className="text-emerald-400 underline decoration-emerald-500/40 underline-offset-4">
                            {consumedSlice}
                          </span>
                          <span className="text-amber-300">{pendingSlice}</span>
                        </>
                      ) : (
                        <span className="text-stone-500">
                          Green = executed mid-sentence. Gold = active buffer.
                        </span>
                      )}
                    </div>

                    <form
                      onSubmit={(e) => {
                        e.preventDefault()
                        if (manualText.trim()) runStreamDemo(manualText.trim())
                      }}
                      className="flex gap-1.5"
                    >
                      <input
                        value={manualText}
                        onChange={(e) => setManualText(e.target.value)}
                        className="flex-1 rounded-lg border border-white/10 bg-black/50 px-2.5 py-1.5 text-xs text-stone-100 focus:outline-none focus:border-amber-400"
                      />
                      <button
                        type="submit"
                        className={`inline-flex items-center gap-1 rounded-lg px-3 py-1.5 text-xs font-bold ${theme.accentBg}`}
                      >
                        <Play className="w-3 h-3" /> Run
                      </button>
                    </form>
                  </div>

                  {/* Live Elixir & Active 4-Card Hand */}
                  <div className="rounded-xl border border-white/10 bg-black/30 p-3 space-y-2.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-fuchsia-300 flex items-center gap-1.5 tabular-nums">
                        <Flame className="w-4 h-4 text-fuchsia-400" />
                        Elixir {elixir.toFixed(1)} / 10
                      </span>
                      <select
                        value={gameState?.game_mode || 'standard_1v1'}
                        onChange={(e) => switchGameMode(e.target.value)}
                        className="rounded border border-white/10 bg-black/50 px-2 py-0.5 text-[11px] text-stone-200"
                      >
                        <option value="standard_1v1">1v1 Ladder</option>
                        <option value="double_elixir">2× Elixir</option>
                        <option value="triple_elixir">3× Triple</option>
                        <option value="sudden_death">Sudden Death</option>
                        <option value="ramp_up">Ramp Up</option>
                        <option value="rage">Rage</option>
                      </select>
                    </div>

                    <div className="h-2.5 w-full rounded-full bg-white/10 overflow-hidden">
                      <div
                        className="h-full bg-gradient-to-r from-fuchsia-600 to-pink-400 transition-all duration-100"
                        style={{ width: `${Math.min(100, elixir * 10)}%` }}
                      />
                    </div>

                    {queue.length > 0 && (
                      <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-1.5 text-[11px] text-amber-200">
                        Queued: {queue.map((q) => `${q.card} @ ${q.zone}`).join(' → ')}
                      </div>
                    )}

                    <div className="grid grid-cols-4 gap-1.5 pt-1">
                      {(gameState?.hand || []).map((slot) => (
                        <div
                          key={slot.slot}
                          className={`rounded-lg border p-2 text-center ${
                            slot.affordable
                              ? 'border-emerald-500/50 bg-black/50'
                              : 'border-white/5 bg-black/20 opacity-50'
                          }`}
                        >
                          <div className="text-[11px] font-bold text-fuchsia-300">{slot.elixir_cost}⚡</div>
                          <div className="text-[11px] font-semibold text-stone-100 truncate">{slot.card_name}</div>
                        </div>
                      ))}
                    </div>
                  </div>

                  {/* Hands-Free Full Clash Royale Menu Pad */}
                  <div className="rounded-xl border border-white/10 bg-black/30 p-3 space-y-2">
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-stone-400 flex items-center gap-1.5">
                      <Gamepad2 className="w-3.5 h-3.5 text-amber-400" />
                      Hands-Free Phone Control (Voice or Tap)
                    </div>
                    <div className="grid grid-cols-3 gap-1.5">
                      {[
                        { label: 'Start Battle', cmd: 'start battle' },
                        { label: 'Open Decks', cmd: 'open decks' },
                        { label: 'Home Tab', cmd: 'go home' },
                        { label: 'Open Shop', cmd: 'open shop' },
                        { label: 'Tap OK', cmd: 'tap ok' },
                        { label: 'Go Back', cmd: 'go back' },
                        { label: 'Good Game!', cmd: 'good game' },
                        { label: 'Counter Air', cmd: 'counter air' },
                        { label: 'Cancel Queue', cmd: 'cancel' },
                      ].map((btn) => (
                        <button
                          key={btn.label}
                          onClick={() => runNav(btn.cmd)}
                          className="rounded-lg border border-white/10 bg-white/5 hover:bg-white/10 px-2 py-1.5 text-[11px] font-medium text-stone-200"
                        >
                          {btn.label}
                        </button>
                      ))}
                    </div>
                  </div>
                </>
              )}

              {sideTab === 'account' && (
                <div className="space-y-3">
                  <div className="rounded-xl border border-white/10 bg-black/30 p-3 space-y-2.5">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold uppercase tracking-wider text-stone-400 flex items-center gap-1.5">
                        <Smartphone className="w-4 h-4 text-sky-400" />
                        Connected Account
                      </span>
                      <button
                        onClick={scanAccount}
                        disabled={scanningAccount}
                        className={`rounded-lg px-2.5 py-1 text-[11px] font-bold ${theme.accentBg} disabled:opacity-50`}
                      >
                        {scanningAccount ? 'Scanning...' : 'Scan Account/Deck'}
                      </button>
                    </div>

                    {lexiProfile ? (
                      <div className="space-y-2 text-xs">
                        <div className="flex items-center justify-between">
                          <span className={`font-bold text-sm ${theme.accentText}`}>{lexiProfile.player_name}</span>
                          <span className="font-mono text-stone-400">
                            Gold: {lexiProfile.gold ?? '—'} · Gems: {lexiProfile.gems ?? '—'}
                          </span>
                        </div>
                        <div className="text-[11px] text-stone-400">
                          Screen detected: <strong className="text-stone-200">{lexiProfile.screen_type}</strong>
                        </div>
                        {lexiProfile.detected_deck?.length > 0 && (
                          <div className="grid grid-cols-4 gap-1.5 pt-1">
                            {lexiProfile.detected_deck.map((c) => (
                              <div key={c.slot} className="rounded-lg border border-white/10 bg-black/40 p-1.5 text-center">
                                <div className="text-[11px] font-semibold truncate">{c.name}</div>
                                <div className="text-[10px] text-fuchsia-300">{c.elixir}⚡</div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    ) : (
                      <p className="text-xs text-stone-400">Open Clash Royale on your phone and click Scan Account/Deck.</p>
                    )}
                  </div>

                  <div className="rounded-xl border border-white/10 bg-black/30 p-3 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-stone-300">scrcpy Window Calibration</span>
                      <button
                        onClick={autoCalibrate}
                        className="rounded-lg border border-sky-400/40 bg-sky-500/15 px-2.5 py-1 text-[11px] font-medium text-sky-200"
                      >
                        Auto-Calibrate
                      </button>
                    </div>
                    {calPreview && (
                      calPreview.ok ? (
                        <img
                          src={`data:image/png;base64,${calPreview.image_b64}`}
                          alt="Calibration overlay"
                          className="w-full rounded-lg border border-white/10"
                        />
                      ) : (
                        <p className="text-xs text-amber-300">{calPreview.error}</p>
                      )
                    )}
                  </div>
                </div>
              )}

              {sideTab === 'telemetry' && (
                <div className="space-y-3">
                  <div className="rounded-xl border border-white/10 bg-black/30 p-3 space-y-2">
                    <div className="text-xs font-semibold uppercase tracking-wider text-stone-400 flex items-center gap-1.5">
                      <Activity className="w-3.5 h-3.5 text-sky-400" />
                      Latency Breakdown (ms)
                    </div>
                    <div className="h-36 w-full">
                      {latencyChartData.length > 0 ? (
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart data={latencyChartData}>
                            <XAxis dataKey="name" tick={{ fill: '#a8a29e', fontSize: 10 }} />
                            <YAxis tick={{ fill: '#a8a29e', fontSize: 10 }} width={28} />
                            <Tooltip contentStyle={{ backgroundColor: '#090d16', borderColor: '#2a354d', fontSize: '11px' }} />
                            <Bar dataKey="asr" stackId="a" fill="#38bdf8" name="ASR" />
                            <Bar dataKey="parse" stackId="a" fill="#34d399" name="Parse" />
                            <Bar dataKey="vision" stackId="a" fill="#fbbf24" name="Vision" />
                            <Bar dataKey="exec" stackId="a" fill="#f472b6" name="Tap" />
                          </BarChart>
                        </ResponsiveContainer>
                      ) : (
                        <div className="h-full flex items-center justify-center text-xs text-stone-500">
                          Run a command to view latency telemetry
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="rounded-xl border border-white/10 bg-black/30 p-3 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold uppercase tracking-wider text-stone-400 flex items-center gap-1.5">
                        <Bot className="w-3.5 h-3.5 text-emerald-400" />
                        Offline AI Coach (llama3.1:8b)
                      </span>
                      <button
                        onClick={fetchCoach}
                        disabled={coachLoading}
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-500/20 border border-emerald-500/40 px-2 py-1 text-[11px] font-medium text-emerald-200"
                      >
                        <Sparkles className="w-3 h-3" />
                        {coachLoading ? 'Thinking...' : 'Analyze'}
                      </button>
                    </div>
                    {coachReport && (
                      <div className="text-xs text-stone-300 whitespace-pre-line bg-black/40 p-2.5 rounded-lg border border-white/10">
                        {coachReport.summary}
                      </div>
                    )}
                  </div>

                  <div className="rounded-xl border border-white/10 bg-black/30 p-3 space-y-1.5 max-h-56 overflow-y-auto">
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-stone-400">
                      Recent Events ({events.length})
                    </div>
                    {events.map((ev) => (
                      <div
                        key={ev.event_id}
                        className={`rounded-lg border px-2.5 py-1.5 text-[11px] ${STATUS_BADGE[ev.status] || STATUS_BADGE.ignored}`}
                      >
                        <div className="flex justify-between font-semibold">
                          <span>[{ev.status.toUpperCase()}] {ev.card_name} → {ev.zone}</span>
                          <span className="font-mono tabular-nums">{ev.latency?.total_ms || 0}ms</span>
                        </div>
                        <div className="opacity-80">{ev.reason}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </aside>
        )}
      </div>
    </div>
  )
}
