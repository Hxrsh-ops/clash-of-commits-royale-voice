import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Bot,
  ChevronLeft,
  ChevronRight,
  Crown,
  Flame,
  Gamepad2,
  Mic,
  MicOff,
  Play,
  Shield,
  Smartphone,
  Sparkles,
  Swords,
  Tv,
  Volume2,
  VolumeX,
  Zap,
} from 'lucide-react'

const STATUS_STYLE = {
  executed: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300',
  queued: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  cancelled: 'border-rose-500/40 bg-rose-500/10 text-rose-300',
  ignored: 'border-slate-700/70 bg-slate-900/60 text-slate-400',
}

function TrainerSwitch({ label, sub, active, onToggle, accent = 'gold' }) {
  const activeStyle =
    accent === 'emerald'
      ? 'bg-emerald-500/15 border-emerald-400/60 text-emerald-200'
      : 'bg-[#f5b731]/15 border-[#f5b731]/60 text-[#f5b731]'

  return (
    <button
      onClick={onToggle}
      className={`w-full flex items-center justify-between rounded-xl border px-3 py-2 text-left transition ${
        active ? activeStyle : 'border-[#232b42] bg-[#0b101b] text-slate-400 hover:border-slate-600'
      }`}
    >
      <div>
        <div className="text-xs font-bold tracking-wide">{label}</div>
        {sub && <div className="text-[10px] opacity-75">{sub}</div>}
      </div>
      <span
        className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded ${
          active ? 'bg-black/40' : 'bg-slate-800 text-slate-500'
        }`}
      >
        {active ? 'ON' : 'OFF'}
      </span>
    </button>
  )
}

export default function App() {
  const [sidebarOpen, setSidebarOpen] = useState(true)
  const [tab, setTab] = useState('trainer')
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
    engine: 'vosk_en_in',
    device_index: null,
    awake: true,
    require_wake_word: false,
    ambient_rms: 0.008,
    error: null,
  })
  const [micDevices, setMicDevices] = useState([])
  const [selectedMic, setSelectedMic] = useState('')
  const [chimesEnabled, setChimesEnabled] = useState(true)
  const [manualText, setManualText] = useState('Valk middle, then Fireball right bridge')
  const [lexiProfile, setLexiProfile] = useState(null)
  const [scanning, setScanning] = useState(false)
  const [calPreview, setCalPreview] = useState(null)
  const [coachReport, setCoachReport] = useState(null)
  const [coachLoading, setCoachLoading] = useState(false)
  const [wsConnected, setWsConnected] = useState(false)
  const [commandError, setCommandError] = useState('')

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
        status === 'wake' ? 1046 : status === 'executed' ? 920 : status === 'queued' ? 540 : 280
      gain.gain.setValueAtTime(0.05, ctx.currentTime)
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.08)
      osc.connect(gain)
      gain.connect(ctx.destination)
      osc.start()
      osc.stop(ctx.currentTime + 0.08)
    } catch {
      // ignore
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
          setTimeout(connect, 1200)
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
              setEvents((prev) => [...data.new_events.slice().reverse(), ...prev].slice(0, 35))
            }
          } else if (data.type === 'transcript') {
            if (data.transcript) setTranscript(data.transcript)
            if (data.events?.length) {
              data.events.forEach((ev) => {
                if (ev.card_name === 'LEXI' && ev.zone === 'wake') {
                  setSidebarOpen(true)
                  playChime('wake')
                } else if (ev.card_name === 'LEXI' && ev.zone === 'sleep') {
                  setSidebarOpen(false)
                  playChime('cancelled')
                } else {
                  playChime(ev.status)
                }
              })
              setEvents((prev) => [...data.events.slice().reverse(), ...prev].slice(0, 35))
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

    fetch('/api/voice/devices')
      .then((r) => r.json())
      .then((d) => {
        if (Array.isArray(d.devices)) {
          setMicDevices(d.devices)
          const def = d.devices.find((x) => x.is_default)
          if (def) setSelectedMic(String(def.index))
        }
      })
      .catch(() => {})
  }, [])

  const toggleLiveVoice = async () => {
    await fetch('/api/voice/arm', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ armed: !voiceStatus.armed }),
    })
  }

  const changeMic = async (val) => {
    setSelectedMic(val)
    await fetch('/api/voice/device', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ device_index: val === '' ? null : Number(val) }),
    })
  }

  const toggleWakeMode = async () => {
    const next = !voiceStatus.require_wake_word
    await fetch('/api/lexi/wake', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ require_wake_word: next, awake: !next }),
    })
  }

  const launchScrcpyAndCalibrate = async () => {
    await fetch('/api/scrcpy/launch', { method: 'POST' })
    setTimeout(async () => {
      const res = await fetch('/api/calibration/auto-scrcpy', { method: 'POST' })
      const data = await res.json()
      if (data.ok) {
        const prev = await fetch('/api/calibration/preview')
        setCalPreview(await prev.json())
      }
    }, 1800)
  }

  const runTextCommand = async (text) => {
    setCommandError('')
    try {
      const response = await fetch('/api/command/stream-demo', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, step_delay_ms: 110 }),
      })
      if (!response.ok) setCommandError((await response.json()).detail || 'Command rejected')
    } catch {
      setCommandError('Controller unreachable')
    }
  }

  const runNav = async (cmd) => {
    await fetch('/api/command/text', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: cmd, is_final: true, asr_ms: 0 }),
    })
  }

  const scanAccount = async () => {
    setScanning(true)
    try {
      const res = await fetch('/api/lexi/scan-account', { method: 'POST' })
      const data = await res.json()
      if (data.ok && data.profile) setLexiProfile(data.profile)
    } finally {
      setScanning(false)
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

  const latestExecuted = useMemo(() => events.find((e) => e.status === 'executed'), [events])
  const elixir = gameState?.elixir ?? 0
  const ctx = gameState?.screen_context || 'home'
  const consumedSlice = transcript.raw_text.slice(0, transcript.consumed_len)
  const pendingSlice = transcript.raw_text.slice(transcript.consumed_len)

  const mockView = useRef(null)
  useEffect(() => {
    if (mockView.current && gameState?.mode === 'controller_mock') {
      customElements.whenDefined('controller-demo').then(() =>
        mockView.current?.render({state: gameState, history: [...events].reverse()}))
    }
  }, [gameState, events])
  if (gameState?.mode === 'controller_mock') return (
    <section className="min-h-screen bg-slate-950 text-white p-8"><controller-demo embedded="" ref={mockView} /></section>
  )
  return (
    <div className="h-screen w-screen overflow-hidden bg-[#070a11] text-stone-100 flex">
      {/* LEFT MAIN STAGE: Full-Screen Live Clash Royale Broadcast */}
      <main className="flex-1 h-full flex flex-col bg-[radial-gradient(ellipse_at_top,_#16213e_0%,_#070a11_70%)] relative">
        <div className="px-5 py-3 border-b border-white/10 bg-[#0c111d]/90 backdrop-blur flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="h-8 w-8 rounded-lg bg-gradient-to-br from-[#f5b731] to-[#d97706] text-[#090c14] flex items-center justify-center shadow-[0_0_16px_rgba(245,183,49,0.4)]">
              <Tv className="w-4 h-4" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-black tracking-wide text-sm text-white">CLASH ROYALE LIVE STAGE</span>
                <span className="inline-flex items-center gap-1 text-[10px] font-mono px-2 py-0.5 rounded-full bg-rose-500/20 text-rose-300 border border-rose-500/40">
                  ● {gameState?.stream_source === 'scrcpy_60fps' ? `${gameState.stream_fps} FPS` : 'ADB FALLBACK'}
                </span>
                <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-[#f5b731]/15 text-[#f5b731] border border-[#f5b731]/40 uppercase">
                  SCREEN: {ctx}
                </span>
              </div>
              <p className="text-[11px] text-slate-400">
                {gameState?.stream_source === 'scrcpy_60fps'
                  ? '30+ FPS low-latency scrcpy capture active'
                  : 'Click Mirror 60fps + Calibrate to unlock smooth 30+ FPS stream'}
              </p>
            </div>
          </div>

          <button
            onClick={launchScrcpyAndCalibrate}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#f5b731] hover:bg-[#fbbf24] text-[#090c14] font-bold px-3.5 py-2 text-xs shadow-lg"
          >
            <Smartphone className="w-4 h-4" />
            Mirror 60fps + Calibrate
          </button>
        </div>

        <div className="flex-1 flex items-center justify-center p-4 overflow-hidden">
          <div className="relative h-full max-h-[840px] aspect-[9/20] rounded-[28px] border-[3px] border-[#f5b731]/50 bg-black shadow-[0_0_60px_rgba(245,183,49,0.12)] overflow-hidden flex items-center justify-center">
            <img
              src="/api/vision/stream.mjpg"
              alt="Live Clash Royale Phone Broadcast"
              className="w-full h-full object-contain"
            />
            {latestExecuted && (
              <div className="absolute bottom-3 left-1/2 -translate-x-1/2 px-3 py-1 rounded-full bg-black/85 border border-emerald-400/50 text-[11px] font-mono text-emerald-300 whitespace-nowrap shadow-lg">
                ⚡ {latestExecuted.card_name} → {latestExecuted.zone} ({latestExecuted.latency?.total_ms || 0}ms)
              </div>
            )}
          </div>
        </div>
      </main>

      {/* RIGHT SIDE: Collapsible Pill OR Context-Aware JARVIS LEXI Sidebar */}
      {!sidebarOpen ? (
        <button
          onClick={() => setSidebarOpen(true)}
          className="fixed right-4 top-1/2 -translate-y-1/2 z-40 rounded-2xl border border-[#f5b731]/60 bg-[#111726]/95 px-3 py-4 flex flex-col items-center gap-2 shadow-[0_0_30px_rgba(245,183,49,0.25)] hover:scale-105 transition"
          title='Expand LEXI Sidebar (or say "Lexi")'
        >
          <div className="h-9 w-9 rounded-xl bg-gradient-to-br from-[#f5b731] to-[#d97706] text-[#090c14] flex items-center justify-center">
            <Zap className={`w-5 h-5 ${voiceStatus.armed ? 'animate-pulse' : ''}`} />
          </div>
          <span className="text-[11px] font-black tracking-widest text-[#f5b731]">LEXI</span>
          <span className="text-[10px] font-mono uppercase text-slate-300">{ctx}</span>
          <ChevronLeft className="w-4 h-4 text-slate-400" />
        </button>
      ) : (
        <aside className="w-[420px] h-full border-l border-[#242d46] bg-gradient-to-b from-[#131a2c] via-[#0d121f] to-[#090c15] flex flex-col shrink-0 shadow-2xl">
          <header className="px-4 py-3 border-b border-[#252f49] bg-[#161e33] flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="h-8 w-8 rounded-lg bg-gradient-to-br from-[#f5b731] to-[#d97706] text-[#090c14] flex items-center justify-center">
                <Crown className="w-4 h-4" />
              </div>
              <div>
                <div className="flex items-center gap-1.5">
                  <span className="font-black tracking-wider text-sm text-white">LEXI JARVIS</span>
                  <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[#f5b731]/20 text-[#f5b731] border border-[#f5b731]/40 uppercase">
                    {ctx}
                  </span>
                </div>
                <div className="text-[10px] font-mono text-slate-400">
                  {wsConnected ? '● WS LIVE' : '○ OFFLINE'} · {voiceStatus.engine || 'vosk_en_in'}
                </div>
              </div>
            </div>

            <div className="flex items-center gap-1.5">
              <button
                onClick={() => setChimesEnabled((c) => !c)}
                className="rounded-lg border border-[#2a344e] bg-[#0d121f] p-1.5 text-slate-300"
              >
                {chimesEnabled ? <Volume2 className="w-4 h-4 text-emerald-400" /> : <VolumeX className="w-4 h-4 text-slate-500" />}
              </button>
              <button
                onClick={() => setSidebarOpen(false)}
                className="rounded-lg border border-[#2a344e] bg-[#0d121f] p-1.5 text-slate-300 hover:text-white"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          </header>

          <nav className="grid grid-cols-3 border-b border-[#222a40] bg-[#0e1423] text-[11px] font-bold">
            {[
              { id: 'trainer', label: 'JARVIS HUD' },
              { id: 'deck', label: 'ACCOUNT & CV' },
              { id: 'coach', label: 'AI COACH' },
            ].map((t) => (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={`py-2.5 tracking-wider border-b-2 transition ${
                  tab === t.id
                    ? 'border-[#f5b731] text-[#f5b731] bg-[#f5b731]/5'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                {t.label}
              </button>
            ))}
          </nav>

          <div className="flex-1 p-3.5 space-y-3 overflow-y-auto">
            {tab === 'trainer' && (
              <>
                {/* Vosk Streaming Voice Console + Mic Selector */}
                <div className="rounded-xl border border-[#252f48] bg-[#111728] p-3 space-y-2.5">
                  <div className="flex items-center gap-2">
                    <button
                      onClick={toggleLiveVoice}
                      className={`flex-1 inline-flex items-center justify-center gap-2 rounded-lg py-2 px-3 text-xs font-extrabold tracking-wide border transition ${
                        voiceStatus.armed
                          ? 'bg-emerald-500/20 border-emerald-400 text-emerald-200 shadow-[0_0_16px_rgba(16,185,129,0.25)]'
                          : 'bg-rose-500/15 border-rose-500/40 text-rose-200 hover:bg-rose-500/25'
                      }`}
                    >
                      {voiceStatus.armed ? <Mic className="w-4 h-4 animate-pulse" /> : <MicOff className="w-4 h-4" />}
                      {voiceStatus.armed ? 'VOSK VOICE ARMED' : 'ARM VOICE'}
                    </button>
                  </div>

                  {/* Mic Hardware Picker */}
                  <select
                    value={selectedMic}
                    onChange={(e) => changeMic(e.target.value)}
                    className="w-full rounded-lg border border-[#252f48] bg-[#080b13] px-2.5 py-1.5 text-[11px] text-slate-300"
                  >
                    {micDevices.map((d) => (
                      <option key={d.index} value={d.index}>
                        Mic [{d.index}]: {d.name}
                      </option>
                    ))}
                  </select>

                  {/* Audio level meter */}
                  <div className="h-1.5 w-full rounded-full bg-[#080b13] overflow-hidden">
                    <div
                      className={`h-full transition-all duration-75 ${
                        transcript.speech_active ? 'bg-emerald-400' : 'bg-sky-500/60'
                      }`}
                      style={{ width: `${Math.min(100, Math.round((transcript.audio_level || 0) * 100))}%` }}
                    />
                  </div>

                  <div className="min-h-[48px] rounded-lg border border-[#202940] bg-[#080b13] p-2.5 font-mono text-xs leading-relaxed">
                    {transcript.raw_text ? (
                      <>
                        <span className="text-emerald-400 underline decoration-emerald-500/40 underline-offset-4">
                          {consumedSlice}
                        </span>
                        <span className="text-[#f5b731]">{pendingSlice}</span>
                      </>
                    ) : (
                      <span className="text-slate-500 text-[11px]">
                        {ctx === 'battle'
                          ? 'Battle active! Say "deploy valkyrie middle and then defend right"'
                          : 'On Home/Decks: Say "open decks", "start battle", or "scan phone"'}
                      </span>
                    )}
                  </div>

                  {voiceStatus.error && (
                    <div className="text-[11px] text-rose-400">{voiceStatus.error}</div>
                  )}

                  <form
                    onSubmit={(e) => {
                      e.preventDefault()
                      if (manualText.trim()) runTextCommand(manualText.trim())
                    }}
                    className="flex gap-1.5"
                  >
                    <input
                      value={manualText}
                      onChange={(e) => setManualText(e.target.value)}
                      className="flex-1 rounded-lg border border-[#252f48] bg-[#080b13] px-2.5 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-[#f5b731]"
                    />
                    <button
                      type="submit"
                      className="inline-flex items-center gap-1 rounded-lg bg-[#f5b731] hover:bg-[#fbbf24] text-[#090c14] font-bold px-3 py-1.5 text-xs"
                    >
                      <Play className="w-3 h-3" /> Fire
                    </button>
                  </form>
                </div>

                {/* Trainer Mod Switches */}
                <div className="grid grid-cols-2 gap-2">
                  <TrainerSwitch
                    label="Wake Word"
                    sub={voiceStatus.require_wake_word ? 'Say "Lexi"' : 'Always-On'}
                    active={voiceStatus.require_wake_word}
                    onToggle={toggleWakeMode}
                  />
                  <TrainerSwitch
                    label="Phone Control"
                    sub={gameState?.mode === 'scrcpy_adb' ? 'Live ADB/scrcpy' : 'Sim Mode'}
                    active={gameState?.mode === 'scrcpy_adb'}
                    accent="emerald"
                    onToggle={() =>
                      fetch('/api/mode', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                          mode: gameState?.mode === 'scrcpy_adb' ? 'simulation' : 'scrcpy_adb',
                        }),
                      })
                    }
                  />
                </div>

                {/* CONTEXT-AWARE SECTION: Battle HUD ONLY when in 'battle' or 'simulation'! */}
                {ctx === 'battle' ? (
                  <div className="rounded-xl border border-emerald-500/30 bg-[#111728] p-3 space-y-2.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-bold text-fuchsia-300 flex items-center gap-1.5 tabular-nums">
                        <Flame className="w-4 h-4 text-fuchsia-400" />
                        ELIXIR {elixir.toFixed(1)} / 10.0
                      </span>
                      <span className="text-[11px] font-mono text-emerald-300 flex items-center gap-1">
                        <Swords className="w-3.5 h-3.5" /> BATTLE LIVE
                      </span>
                    </div>

                    <div className="h-2.5 w-full rounded-full bg-[#080b13] border border-[#252f48] overflow-hidden">
                      <div
                        className="h-full bg-gradient-to-r from-fuchsia-600 via-pink-500 to-fuchsia-400 transition-all duration-75"
                        style={{ width: `${Math.min(100, elixir * 10)}%` }}
                      />
                    </div>

                    {queue.length > 0 && (
                      <div className="rounded-lg border border-[#f5b731]/50 bg-[#f5b731]/10 px-2.5 py-1.5 text-[11px] text-[#f5b731] font-semibold">
                        PRE-QUEUED: {queue.map((q) => `${q.card} @ ${q.zone}`).join(' → ')}
                      </div>
                    )}

                    <div className="grid grid-cols-4 gap-2 pt-1">
                      {(gameState?.hand || []).map((slot) => (
                        <div
                          key={slot.slot}
                          className={`rounded-lg border p-1.5 text-center transition ${
                            slot.affordable
                              ? 'border-emerald-400/60 bg-[#0b101b] shadow-[0_0_10px_rgba(16,185,129,0.15)]'
                              : 'border-[#20283d] bg-[#090c14] opacity-45 grayscale'
                          }`}
                        >
                          <div className="relative mx-auto w-12 h-14 overflow-hidden rounded">
                            <img
                              src={`/static/cards/${encodeURIComponent(slot.card_name)}.png`}
                              alt={slot.card_name}
                              onError={(e) => {
                                e.currentTarget.style.display = 'none'
                              }}
                              className="w-full h-full object-contain"
                            />
                            <span className="absolute top-0 left-0 bg-fuchsia-600 text-white text-[10px] font-black px-1 rounded">
                              {slot.elixir_cost}
                            </span>
                          </div>
                          <div className="text-[10px] font-bold text-slate-200 truncate mt-1">{slot.card_name}</div>
                        </div>
                      ))}
                    </div>
                  </div>
                ) : (
                  <div className="rounded-xl border border-[#f5b731]/30 bg-[#111728] p-3 space-y-2">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-bold text-[#f5b731] flex items-center gap-1.5">
                        <Shield className="w-4 h-4" />
                        {ctx === 'decks' ? 'DECKS SCREEN DETECTED' : 'HOME LOBBY DETECTED'}
                      </span>
                      <span className="text-[10px] font-mono text-slate-400">STANDBY</span>
                    </div>
                    <p className="text-[11px] text-slate-400">
                      Elixir &amp; 4-Card Hand automatically unlock the moment a live match begins. Use voice to navigate menus or launch a match!
                    </p>
                  </div>
                )}

                {/* Hands-Free Menu Pad */}
                <div className="rounded-xl border border-[#252f48] bg-[#111728] p-3 space-y-2">
                  <div className="text-[10px] font-bold uppercase tracking-widest text-[#f5b731] flex items-center gap-1.5">
                    <Gamepad2 className="w-3.5 h-3.5" />
                    Hands-Free Phone Overrides
                  </div>
                  <div className="grid grid-cols-3 gap-1.5">
                    {[
                      { label: 'Start Battle', cmd: 'start battle' },
                      { label: 'Open Decks', cmd: 'open decks' },
                      { label: 'Home Tab', cmd: 'go home' },
                      { label: 'Tap OK', cmd: 'tap ok' },
                      { label: 'Go Back', cmd: 'go back' },
                      { label: 'Good Game', cmd: 'good game' },
                      { label: 'Counter Air', cmd: 'counter air' },
                      { label: 'Use Ability', cmd: 'use ability' },
                      { label: 'Cancel Queue', cmd: 'cancel' },
                    ].map((b) => (
                      <button
                        key={b.label}
                        onClick={() => runNav(b.cmd)}
                        className="rounded-lg border border-[#26314c] bg-[#0b0f19] hover:border-[#f5b731]/60 hover:text-[#f5b731] py-1.5 px-2 text-[11px] font-semibold text-slate-200 transition"
                      >
                        {b.label}
                      </button>
                    ))}
                  </div>
                </div>
              </>
            )}

            {tab === 'deck' && (
              <div className="space-y-3">
                <div className="rounded-xl border border-[#252f48] bg-[#111728] p-3 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-[#f5b731]">ACCOUNT & DECK SCANNER</span>
                    <button
                      onClick={scanAccount}
                      disabled={scanning}
                      className="rounded-lg bg-[#f5b731] text-[#090c14] font-bold px-2.5 py-1 text-[11px]"
                    >
                      {scanning ? 'Scanning...' : 'Scan Phone'}
                    </button>
                  </div>
                  {lexiProfile ? (
                    <div className="space-y-2 text-xs">
                      <div className="flex justify-between">
                        <span className="font-bold text-white">{lexiProfile.player_name}</span>
                        <span className="font-mono text-slate-400">
                          Gold {lexiProfile.gold ?? '—'} · Gems {lexiProfile.gems ?? '—'}
                        </span>
                      </div>
                      {lexiProfile.detected_deck?.length > 0 && (
                        <div className="grid grid-cols-4 gap-1.5">
                          {lexiProfile.detected_deck.map((c) => (
                            <div key={c.slot} className="rounded-lg border border-[#252f48] bg-[#080b13] p-1 text-center">
                              <img
                                src={`/static/cards/${encodeURIComponent(c.name)}.png`}
                                alt={c.name}
                                className="w-11 h-12 mx-auto object-contain"
                              />
                              <div className="text-[10px] font-semibold truncate">{c.name}</div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  ) : (
                    <p className="text-xs text-slate-400">Open Clash Royale on your phone and click Scan Phone.</p>
                  )}
                </div>

                {calPreview?.ok && (
                  <div className="rounded-xl border border-emerald-500/30 bg-[#111728] p-3 space-y-2">
                    <div className="text-xs font-bold text-emerald-300">CALIBRATION OVERLAY</div>
                    <img
                      src={`data:image/png;base64,${calPreview.image_b64}`}
                      alt="Calibration overlay"
                      className="w-full rounded-lg border border-white/10"
                    />
                  </div>
                )}
              </div>
            )}

            {tab === 'coach' && (
              <div className="space-y-3">
                <div className="rounded-xl border border-[#252f48] bg-[#111728] p-3 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-emerald-300 flex items-center gap-1.5">
                      <Bot className="w-4 h-4" />
                      LEXI AI COACH (llama3.1:8b)
                    </span>
                    <button
                      onClick={fetchCoach}
                      disabled={coachLoading}
                      className="inline-flex items-center gap-1 rounded-lg bg-emerald-500/20 border border-emerald-500/40 px-2.5 py-1 text-[11px] font-bold text-emerald-200"
                    >
                      <Sparkles className="w-3 h-3" />
                      {coachLoading ? 'Thinking...' : 'Analyze Match'}
                    </button>
                  </div>
                  {coachReport ? (
                    <div className="text-xs text-slate-200 whitespace-pre-line bg-[#080b13] p-2.5 rounded-lg border border-[#222a40]">
                      {coachReport.summary}
                    </div>
                  ) : (
                    <p className="text-xs text-slate-400">
                      Click Analyze Match after playing to get tactical feedback from Ollama `llama3.1:8b`.
                    </p>
                  )}
                </div>

                <div className="rounded-xl border border-[#252f48] bg-[#111728] p-3 space-y-1.5 max-h-96 overflow-y-auto">
                  <div className="text-[10px] font-bold uppercase tracking-widest text-slate-400">
                    Live Execution Feed ({events.length})
                  </div>
                  {events.map((ev) => (
                    <div
                      key={ev.event_id}
                      className={`rounded-lg border px-2.5 py-1.5 text-[11px] ${STATUS_STYLE[ev.status] || STATUS_STYLE.ignored}`}
                    >
                      <div className="flex justify-between font-bold">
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
  )
}
