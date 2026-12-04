import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity,
  Bot,
  Cpu,
  Flame,
  Mic,
  MicOff,
  Play,
  Radio,
  ShieldAlert,
  Smartphone,
  Sparkles,
  WifiOff,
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

const STATUS_STYLES = {
  executed: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300',
  queued: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  cancelled: 'border-rose-500/40 bg-rose-500/10 text-rose-300',
  ignored: 'border-slate-700 bg-slate-800/60 text-slate-400',
  error: 'border-red-500/40 bg-red-500/10 text-red-300',
}

export default function App() {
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
    error: null,
  })
  const [manualText, setManualText] = useState(
    'deploy valkyrie in the middle and then defend right',
  )
  const [coachReport, setCoachReport] = useState(null)
  const [coachLoading, setCoachLoading] = useState(false)
  const [wsConnected, setWsConnected] = useState(false)
  const [chimesEnabled, setChimesEnabled] = useState(true)
  const [calPreview, setCalPreview] = useState(null)
  const [lexiProfile, setLexiProfile] = useState(null)
  const [scanningAccount, setScanningAccount] = useState(false)
  const [liveFeedOn, setLiveFeedOn] = useState(false)
  const [liveFrame, setLiveFrame] = useState(null)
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
      osc.frequency.value = status === 'executed' ? 880 : status === 'queued' ? 520 : 280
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
            if (Array.isArray(data.history)) {
              setEvents(data.history.slice().reverse())
            }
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
              data.events.forEach((ev) => playChime(ev.status))
              setEvents((prev) => [...data.events.slice().reverse(), ...prev].slice(0, 30))
            }
          }
        } catch {
          // ignore malformed frames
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

  useEffect(() => {
    if (!liveFeedOn) return
    let active = true
    const poll = async () => {
      try {
        const res = await fetch('/api/vision/live-frame')
        const data = await res.json()
        if (active && data.ok) setLiveFrame(data)
      } catch {
        // ignore transient frame poll errors
      }
    }
    poll()
    const id = setInterval(poll, 700)
    return () => {
      active = false
      clearInterval(id)
    }
  }, [liveFeedOn])

  const toggleMic = async () => {
    const res = await fetch('/api/voice/arm', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ armed: !voiceStatus.armed }),
    })
    const data = await res.json()
    setVoiceStatus((v) => ({ ...v, armed: data.armed, error: data.error }))
  }

  const switchMode = async (mode) => {
    await fetch('/api/mode', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode }),
    })
  }

  const runStreamDemo = async (textToRun) => {
    await fetch('/api/command/stream-demo', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: textToRun, step_delay_ms: 170 }),
    })
  }

  const sendInstantText = async (e) => {
    e.preventDefault()
    if (!manualText.trim()) return
    await runStreamDemo(manualText.trim())
  }

  const injectThreat = async (lane) => {
    await fetch('/api/threat/inject', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lane, intensity: 0.95 }),
    })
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
      .filter((e) => e.status === 'executed')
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
    <div className="min-h-screen bg-slate-950 text-slate-100 p-4 md:p-6 space-y-4">
      {/* Top Bar */}
      <header className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-800 bg-slate-900/80 px-5 py-3.5 shadow-xl">
        <div className="flex items-center gap-3">
          <div className="h-10 w-10 rounded-xl bg-amber-500/15 border border-amber-500/40 flex items-center justify-center text-amber-400">
            <Zap className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="font-bold tracking-tight text-lg text-white">
                LEXI
              </h1>
              <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30">
                PS-AI-01
              </span>
              <span className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                <WifiOff className="w-3 h-3" /> 100% Local
              </span>
            </div>
            <p className="text-xs text-slate-400">
              Live Phone Vision (Member 2) + Always-On Voice Clash Royale AI
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {/* E2E Speed Pill */}
          <div className="flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-950 px-3 py-1.5 text-xs">
            <Activity className="w-4 h-4 text-sky-400" />
            <span className="text-slate-400">Last E2E:</span>
            <span className="font-mono font-semibold text-emerald-400">
              {latestExecuted ? `${latestExecuted.latency.total_ms} ms` : '—'}
            </span>
          </div>

          {/* Mode Toggle */}
          <div className="flex rounded-xl border border-slate-800 bg-slate-950 p-0.5 text-xs">
            {['simulation', 'scrcpy_adb'].map((m) => (
              <button
                key={m}
                onClick={() => switchMode(m)}
                className={`px-3 py-1.5 rounded-lg font-medium transition ${
                  gameState?.mode === m
                    ? 'bg-sky-500/20 text-sky-300 border border-sky-500/40'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {m === 'simulation' ? 'Sim Arena' : 'Phone (scrcpy/ADB)'}
              </button>
            ))}
          </div>

          {/* scrcpy launcher + auto-calibrate */}
          <button
            onClick={launchScrcpy}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-800/80 hover:bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200"
          >
            <Smartphone className="w-3.5 h-3.5 text-amber-400" />
            {gameState?.adb_connected ? `ADB: ${gameState.adb_device}` : 'Launch scrcpy'}
          </button>

          <button
            onClick={autoCalibrate}
            className="inline-flex items-center gap-1.5 rounded-xl border border-sky-500/40 bg-sky-500/15 hover:bg-sky-500/25 px-3 py-1.5 text-xs font-medium text-sky-200"
          >
            Auto-Calibrate
          </button>

          <select
            value={gameState?.game_mode || 'standard_1v1'}
            onChange={(e) => switchGameMode(e.target.value)}
            className="rounded-xl border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="standard_1v1">1v1 Ladder</option>
            <option value="double_elixir">2× Elixir</option>
            <option value="triple_elixir">3× Triple Elixir</option>
            <option value="sudden_death">Sudden Death</option>
            <option value="ramp_up">Ramp Up</option>
            <option value="rage">Rage Battle</option>
          </select>

          <button
            onClick={() => setChimesEnabled((c) => !c)}
            className={`rounded-xl border px-2.5 py-1.5 text-xs font-medium ${
              chimesEnabled
                ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                : 'border-slate-700 bg-slate-950 text-slate-500'
            }`}
          >
            {chimesEnabled ? 'Chimes ON' : 'Chimes OFF'}
          </button>

          {/* Always-on Mic Button */}
          <button
            onClick={toggleMic}
            className={`inline-flex items-center gap-2 rounded-xl px-4 py-1.5 text-xs font-semibold border transition ${
              voiceStatus.armed
                ? 'bg-rose-500/20 border-rose-500/60 text-rose-200 shadow-[0_0_20px_rgba(244,63,94,0.25)]'
                : 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200 hover:bg-emerald-500/25'
            }`}
          >
            {voiceStatus.armed ? (
              <>
                <Mic className="w-4 h-4 animate-pulse text-rose-400" />
                Live Mic ARMED (No Wake Word)
              </>
            ) : (
              <>
                <MicOff className="w-4 h-4 text-emerald-400" />
                Arm Always-On Mic
              </>
            )}
          </button>
        </div>
      </header>

      {/* Main 3-Column eSports Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* LEFT: Streaming Voice + Quick Tests + Latency Telemetry */}
        <section className="lg:col-span-4 space-y-4">
          {/* Incremental Streaming Transcript */}
          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                <Radio className="w-3.5 h-3.5 text-amber-400" />
                Incremental Voice Buffer
              </span>
              <span className="text-[11px] font-mono text-slate-500">
                {wsConnected ? 'WS LIVE' : 'RECONNECTING'} · Noise Floor {voiceStatus.ambient_rms}
              </span>
            </div>

            {/* Audio energy bar */}
            <div className="h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
              <div
                className={`h-full transition-all duration-75 ${
                  transcript.speech_active ? 'bg-emerald-400' : 'bg-sky-500/50'
                }`}
                style={{ width: `${Math.min(100, Math.round((transcript.audio_level || 0) * 100))}%` }}
              />
            </div>

            <div className="min-h-[76px] rounded-xl border border-slate-800 bg-slate-950/90 p-3 font-mono text-sm leading-relaxed">
              {transcript.raw_text ? (
                <>
                  <span className="text-emerald-400 underline decoration-emerald-500/40 underline-offset-4">
                    {consumedSlice}
                  </span>
                  <span className="text-amber-300">{pendingSlice}</span>
                </>
              ) : (
                <span className="text-slate-500 text-xs">
                  Speak naturally without wake words (e.g. &quot;deploy valkyrie in the middle and then defend right&quot;). Green = executed mid-sentence.
                </span>
              )}
            </div>

            {voiceStatus.error && (
              <p className="text-xs text-rose-400">Mic note: {voiceStatus.error}</p>
            )}

            {/* Live Streaming Simulator Input */}
            <form onSubmit={sendInstantText} className="flex gap-2">
              <input
                value={manualText}
                onChange={(e) => setManualText(e.target.value)}
                placeholder="Type or test streaming command..."
                className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 focus:outline-none focus:border-amber-400"
              />
              <button
                type="submit"
                className="inline-flex items-center gap-1.5 rounded-xl bg-amber-500 hover:bg-amber-400 text-slate-950 font-semibold px-3 py-2 text-xs"
              >
                <Play className="w-3.5 h-3.5" /> Stream
              </button>
            </form>

            {/* 1-Click Judge Demo Presets */}
            <div className="flex flex-wrap gap-1.5 pt-1">
              {[
                { label: 'Mid-Sentence Combo', text: 'deploy valkyrie in the middle and then defend right' },
                { label: 'Pro 4-3 Cannon', text: 'cannon 4-3' },
                { label: 'Anti-Barrel Log', text: 'log anti barrel' },
                { label: 'Champion Ability', text: 'use ability' },
                { label: 'Counter Air!', text: 'counter air' },
                { label: 'Chatter Test (Ignored)', text: 'bro pass the charger please' },
                { label: 'Cancel Queue', text: 'cancel' },
              ].map((preset) => (
                <button
                  key={preset.label}
                  onClick={() => runStreamDemo(preset.text)}
                  className="text-[11px] rounded-lg border border-slate-700/80 bg-slate-800/60 hover:bg-slate-800 px-2.5 py-1 text-slate-300"
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>

          {/* Latency Breakdown Chart */}
          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                <Cpu className="w-3.5 h-3.5 text-sky-400" />
                Reaction Speed Telemetry (ms)
              </span>
              <span className="text-[11px] text-slate-500">ASR + Parse + Vision + Tap</span>
            </div>
            <div className="h-44 w-full">
              {latencyChartData.length > 0 ? (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={latencyChartData}>
                    <XAxis dataKey="name" tick={{ fill: '#94a3b8', fontSize: 10 }} />
                    <YAxis tick={{ fill: '#94a3b8', fontSize: 10 }} width={30} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#020617',
                        borderColor: '#1e293b',
                        fontSize: '11px',
                      }}
                    />
                    <Bar dataKey="asr" stackId="a" fill="#38bdf8" name="ASR (ms)" />
                    <Bar dataKey="parse" stackId="a" fill="#34d399" name="Parse (ms)" />
                    <Bar dataKey="vision" stackId="a" fill="#fbbf24" name="Vision (ms)" />
                    <Bar dataKey="exec" stackId="a" fill="#f472b6" name="Tap (ms)" />
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <div className="h-full flex items-center justify-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-xl">
                  Trigger a command to graph live millisecond telemetry
                </div>
              )}
            </div>
          </div>
        </section>

        {/* CENTER: 18x32 Arena Mini-Map + Elixir + 4-Card Hand */}
        <section className="lg:col-span-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-4">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              18×32 Tactical Arena & Threat Radar
            </span>
            <div className="flex gap-1.5">
              <button
                onClick={() => injectThreat('left')}
                className="text-[11px] px-2 py-0.5 rounded bg-rose-500/15 border border-rose-500/40 text-rose-300 hover:bg-rose-500/25"
              >
                + Left Threat
              </button>
              <button
                onClick={() => injectThreat('right')}
                className="text-[11px] px-2 py-0.5 rounded bg-rose-500/15 border border-rose-500/40 text-rose-300 hover:bg-rose-500/25"
              >
                + Right Threat
              </button>
            </div>
          </div>

          {/* Arena Grid Visual */}
          <div className="relative mx-auto w-full max-w-[290px] aspect-[18/26] rounded-2xl border-2 border-slate-700 bg-gradient-to-b from-rose-950/30 via-emerald-950/30 to-sky-950/30 overflow-hidden">
            {/* River */}
            <div className="absolute top-1/2 -translate-y-1/2 inset-x-0 h-5 bg-sky-500/25 border-y border-sky-400/30" />
            {/* Bridges */}
            <div className="absolute top-1/2 -translate-y-1/2 left-[14%] w-10 h-7 rounded bg-amber-700/70 border border-amber-400/50" />
            <div className="absolute top-1/2 -translate-y-1/2 right-[14%] w-10 h-7 rounded bg-amber-700/70 border border-amber-400/50" />

            {/* Opponent Towers */}
            <div className="absolute top-[18%] left-[16%] w-7 h-7 rounded-lg bg-rose-500/40 border border-rose-400" />
            <div className="absolute top-[18%] right-[16%] w-7 h-7 rounded-lg bg-rose-500/40 border border-rose-400" />
            <div className="absolute top-[7%] left-1/2 -translate-x-1/2 w-9 h-9 rounded-lg bg-rose-600/50 border border-rose-300" />

            {/* Player Towers */}
            <div className="absolute bottom-[18%] left-[16%] w-7 h-7 rounded-lg bg-sky-500/40 border border-sky-400" />
            <div className="absolute bottom-[18%] right-[16%] w-7 h-7 rounded-lg bg-sky-500/40 border border-sky-400" />
            <div className="absolute bottom-[7%] left-1/2 -translate-x-1/2 w-9 h-9 rounded-lg bg-sky-600/50 border border-sky-300" />

            {/* Live Threat Signal Pulse */}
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
                <span className="text-[10px] font-bold bg-rose-950/90 text-rose-200 px-1.5 rounded mt-0.5">
                  THREAT {gameState.threat.lane.toUpperCase()}
                </span>
              </div>
            )}

            {/* Latest Friendly Drop Marker */}
            {latestExecuted && (
              <div
                className="absolute -translate-x-1/2 -translate-y-1/2 flex flex-col items-center"
                style={{
                  left: `${(latestExecuted.tile_x / 18) * 100}%`,
                  top: `${(latestExecuted.tile_y / 32) * 100}%`,
                }}
              >
                <span className="h-9 w-9 rounded-full bg-emerald-400/25 border-2 border-emerald-400 animate-pulse" />
                <span className="text-[10px] font-semibold bg-slate-950/90 border border-emerald-500/50 text-emerald-300 px-1.5 py-0.5 rounded -mt-2 whitespace-nowrap">
                  {latestExecuted.card_name}
                </span>
              </div>
            )}
          </div>

          {/* Live Elixir Bar */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-fuchsia-300 flex items-center gap-1.5">
                <Flame className="w-4 h-4 text-fuchsia-400" />
                Elixir: {elixir.toFixed(1)} / 10.0
              </span>
              <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-fuchsia-500/20 text-fuchsia-300">
                {gameState?.elixir_rate || 1}× Speed
              </span>
            </div>
            <div className="h-3 w-full rounded-full bg-slate-800 overflow-hidden border border-slate-700">
              <div
                className="h-full bg-gradient-to-r from-fuchsia-600 to-pink-400 transition-all duration-100"
                style={{ width: `${Math.min(100, elixir * 10)}%` }}
              />
            </div>
          </div>

          {/* Smart Elixir Wait Queue */}
          {queue.length > 0 && (
            <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-200 flex items-center justify-between">
              <span>
                <strong>Elixir Queue ({queue.length}):</strong>{' '}
                {queue.map((q) => `${q.card} @ ${q.zone}`).join(' → ')}
              </span>
              <span className="text-[10px] font-mono text-amber-300">AUTO-FIRING</span>
            </div>
          )}

          {/* 4-Card Hand + Next Card */}
          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span>Active 4-Card Hand</span>
              <span>
                Next: <strong className="text-slate-200">{gameState?.next_card || '—'}</strong>
              </span>
            </div>
            <div className="grid grid-cols-4 gap-2">
              {(gameState?.hand || []).map((slot) => (
                <div
                  key={slot.slot}
                  className={`rounded-xl border p-2.5 text-center transition ${
                    slot.affordable
                      ? 'border-emerald-500/50 bg-slate-950 shadow-[0_0_15px_rgba(16,185,129,0.12)]'
                      : 'border-slate-800 bg-slate-950/40 opacity-55'
                  }`}
                >
                  <div className="inline-flex items-center justify-center w-6 h-6 rounded-full bg-fuchsia-500/25 text-fuchsia-300 font-bold text-xs mb-1">
                    {slot.elixir_cost}
                  </div>
                  <div className="text-xs font-semibold text-slate-100 leading-tight truncate">
                    {slot.card_name}
                  </div>
                  <div className="text-[10px] text-slate-500 mt-0.5">
                    Slot {slot.slot + 1}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* RIGHT: Execution Log + Local AI Coach */}
        <section className="lg:col-span-4 space-y-4">
          {/* Action Feed */}
          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Action Dispatch Log
              </span>
              <span className="text-[11px] font-mono text-slate-500">
                {events.length} events
              </span>
            </div>

            <div className="space-y-2 max-h-[340px] overflow-y-auto pr-1">
              {events.length === 0 ? (
                <p className="text-xs text-slate-500 py-8 text-center">
                  No commands dispatched yet. Click &quot;Mid-Sentence Combo&quot; or speak into mic!
                </p>
              ) : (
                events.map((ev) => (
                  <div
                    key={ev.event_id}
                    className={`rounded-xl border px-3 py-2 text-xs space-y-1 ${
                      STATUS_STYLES[ev.status] || STATUS_STYLES.ignored
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold">
                        [{ev.status.toUpperCase()}] {ev.card_name} → {ev.zone}
                      </span>
                      <span className="font-mono text-[10px] opacity-80">
                        {ev.latency?.total_ms ? `${ev.latency.total_ms}ms` : ''}
                      </span>
                    </div>
                    <div className="text-[11px] opacity-80">
                      &quot;{ev.raw_clause}&quot; · {ev.reason}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Offline Post-Match Local AI Coach */}
          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                <Bot className="w-4 h-4 text-emerald-400" />
                Offline AI Coach (llama3.1:8b)
              </span>
              <button
                onClick={fetchCoach}
                disabled={coachLoading}
                className="inline-flex items-center gap-1 rounded-lg bg-emerald-500/20 border border-emerald-500/40 hover:bg-emerald-500/30 px-2.5 py-1 text-[11px] font-medium text-emerald-200 disabled:opacity-50"
              >
                <Sparkles className="w-3 h-3" />
                {coachLoading ? 'Analyzing...' : 'Coach Report'}
              </button>
            </div>

            {coachReport ? (
              <div className="rounded-xl border border-slate-800 bg-slate-950 p-3 text-xs text-slate-300 whitespace-pre-line space-y-1">
                <div className="text-[10px] font-mono text-slate-500">
                  Source: {coachReport.source} · Avg Speed: {coachReport.avg_latency_ms} ms
                </div>
                <div>{coachReport.summary}</div>
              </div>
            ) : (
              <p className="text-xs text-slate-500">
                Uses local Ollama `llama3.1:8b` out-of-band after matches to critique elixir efficiency and reaction speed without adding live lag.
              </p>
            )}
          </div>

          {/* LEXI Live Phone Account & CV Stream */}
          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                <Smartphone className="w-4 h-4 text-sky-400" />
                LEXI Phone Vision & Account
              </span>
              <div className="flex gap-1.5">
                <button
                  onClick={scanAccount}
                  disabled={scanningAccount}
                  className="rounded-lg bg-sky-500/20 border border-sky-500/40 hover:bg-sky-500/30 px-2.5 py-1 text-[11px] font-medium text-sky-200 disabled:opacity-50"
                >
                  {scanningAccount ? 'Scanning...' : 'Scan Account/Deck'}
                </button>
                <button
                  onClick={() => setLiveFeedOn((v) => !v)}
                  className={`rounded-lg border px-2.5 py-1 text-[11px] font-medium ${
                    liveFeedOn
                      ? 'bg-emerald-500/20 border-emerald-500/50 text-emerald-200'
                      : 'bg-slate-800 border-slate-700 text-slate-300'
                  }`}
                >
                  {liveFeedOn ? 'Live CV ON' : 'Live CV Feed'}
                </button>
              </div>
            </div>

            {lexiProfile && (
              <div className="rounded-xl border border-slate-800 bg-slate-950 p-2.5 text-xs space-y-1">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-amber-300">
                    {lexiProfile.player_name}
                  </span>
                  <span className="text-[11px] font-mono text-slate-400">
                    Gold: {lexiProfile.gold ?? '—'} · Gems: {lexiProfile.gems ?? '—'}
                  </span>
                </div>
                {lexiProfile.detected_deck?.length > 0 && (
                  <div className="flex flex-wrap gap-1 pt-1">
                    {lexiProfile.detected_deck.map((c) => (
                      <span
                        key={c.slot}
                        className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-200 border border-slate-700"
                      >
                        {c.name} ({c.elixir}⚡)
                      </span>
                    ))}
                  </div>
                )}
              </div>
            )}

            {liveFeedOn && liveFrame?.image_b64 && (
              <img
                src={`data:image/jpeg;base64,${liveFrame.image_b64}`}
                alt="LEXI Live Phone CV"
                className="w-full max-h-80 object-contain rounded-xl border border-emerald-500/30 bg-black"
              />
            )}
          </div>
        </section>
      </div>

      {calPreview && (
        <div className="rounded-2xl border border-sky-500/40 bg-slate-900/95 p-4 flex flex-col gap-3">
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold text-sky-300">
              scrcpy Auto-Calibration Preview
            </span>
            <button
              onClick={() => setCalPreview(null)}
              className="text-slate-400 hover:text-white px-2 py-0.5 rounded border border-slate-700"
            >
              Close
            </button>
          </div>
          {calPreview.ok ? (
            <img
              src={`data:image/png;base64,${calPreview.image_b64}`}
              alt="scrcpy calibration overlay"
              className="max-h-96 object-contain rounded-xl border border-slate-800"
            />
          ) : (
            <p className="text-xs text-amber-300">{calPreview.error}</p>
          )}
        </div>
      )}
    </div>
  )
}
