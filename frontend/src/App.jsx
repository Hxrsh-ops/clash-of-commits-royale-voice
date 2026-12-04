import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowUpRight, AudioLines, Bot, Check, ChevronDown, CircleHelp,
  Gamepad2, Headphones, Loader2, RefreshCw, ScanLine, Send,
  Shield, Smartphone, Sparkles, Volume2, VolumeX, Zap,
} from 'lucide-react'
import TelemetryHud from './TelemetryHud'

const HOME_COMMANDS = [
  ['Start Battle', 'start battle', true],
  ['Switch Mode', 'switch mode', false],
  ['Open Decks', 'open decks', false],
  ['Open Shop', 'open shop', false],
  ['Open Events', 'open events', false],
  ['Open Social', 'open social', false],
  ['Tap OK', 'tap ok', false],
  ['Click Cancel', 'click cancel', false],
  ['Go Back', 'go back', false],
]

const DECKS_COMMANDS = [
  ['Back to Home', 'go home', true],
  ['Deck 1', 'deck 1', false],
  ['Deck 2', 'deck 2', false],
  ['Deck 3', 'deck 3', false],
  ['Open Shop', 'open shop', false],
  ['Go Back', 'go back', false],
]

const BATTLE_COMMANDS = [
  ['Defend Left', 'defend left', false],
  ['Defend Right', 'defend right', false],
  ['Attack Left', 'attack left', false],
  ['Attack Right', 'attack right', false],
  ['Counter Air', 'counter air', false],
  ['Use Ability', 'use ability', false],
  ['Good Game', 'good game', false],
  ['Cancel Queue', 'cancel queue', false],
]

function encodeWav16k(chunks, inputRate) {
  let totalLen = 0
  for (const c of chunks) totalLen += c.length
  if (!totalLen) return null
  const merged = new Float32Array(totalLen)
  let offset = 0
  for (const c of chunks) { merged.set(c, offset); offset += c.length }
  const ratio = inputRate / 16000
  const outLen = Math.max(1, Math.round(totalLen / ratio))
  const pcm = new Int16Array(outLen)
  for (let i = 0; i < outLen; i += 1) {
    const idx = Math.min(totalLen - 1, Math.round(i * ratio))
    const s = Math.max(-1, Math.min(1, merged[idx]))
    pcm[i] = s < 0 ? s * 32768 : s * 32767
  }
  const buf = new ArrayBuffer(44 + pcm.byteLength)
  const view = new DataView(buf)
  const writeStr = (pos, str) => { for (let i = 0; i < str.length; i += 1) view.setUint8(pos + i, str.charCodeAt(i)) }
  writeStr(0, 'RIFF')
  view.setUint32(4, 36 + pcm.byteLength, true)
  writeStr(8, 'WAVE')
  writeStr(12, 'fmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, 16000, true)
  view.setUint32(28, 32000, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  writeStr(36, 'data')
  view.setUint32(40, pcm.byteLength, true)
  new Uint8Array(buf, 44).set(new Uint8Array(pcm.buffer))
  return new Blob([buf], { type: 'audio/wav' })
}

function StatusDot({ active }) { return <i className={`status-dot ${active ? 'is-live' : ''}`} /> }

export default function App() {
  const [gameState, setGameState] = useState(null)
  const [queue, setQueue] = useState([])
  const [events, setEvents] = useState([])
  const [transcript, setTranscript] = useState({ raw_text: '', consumed_len: 0, audio_level: 0, speech_active: false })
  const [voice, setVoice] = useState({ armed: false, engine: 'faster_whisper', awake: true, require_wake_word: false, error: null })
  const [voiceMode, setVoiceMode] = useState('gemini_voice')
  const [handsFreeOn, setHandsFreeOn] = useState(false)
  const [voiceErr, setVoiceErr] = useState('')
  const [aiReply, setAiReply] = useState('')
  const [micDevices, setMicDevices] = useState([])
  const [selectedMic, setSelectedMic] = useState('')
  const [metrics, setMetrics] = useState({})
  const [fpsHistory, setFpsHistory] = useState([])
  const [latencyHistory, setLatencyHistory] = useState([])
  const [tab, setTab] = useState('live')
  const [manualText, setManualText] = useState('')
  const [profile, setProfile] = useState(null)
  const [scanBusy, setScanBusy] = useState(false)
  const [coachBusy, setCoachBusy] = useState(false)
  const [connectBusy, setConnectBusy] = useState(false)
  const [coach, setCoach] = useState(null)
  const [calPreview, setCalPreview] = useState(null)
  const [wsConnected, setWsConnected] = useState(false)
  const [showAllActions, setShowAllActions] = useState(false)
  const [deployLane, setDeployLane] = useState('middle')
  const [actionFlash, setActionFlash] = useState({ key: '', status: '', msg: '' })
  const [chimes, setChimes] = useState(true)
  const [notice, setNotice] = useState('')

  const wsRef = useRef(null)
  const audioCtxRef = useRef(null)
  const audioStreamRef = useRef(null)
  const preRollRef = useRef([])
  const speechChunksRef = useRef([])
  const vadActiveRef = useRef(false)
  const vadSpeakingRef = useRef(false)
  const vadSilenceRef = useRef(0)
  const vadAmbientRef = useRef(0.006)
  const sendingVoiceRef = useRef(false)
  const flashTimerRef = useRef(null)
  const chimeRef = useRef(true)

  useEffect(() => { chimeRef.current = chimes }, [chimes])

  const flashButton = useCallback((key, status, msg) => {
    window.clearTimeout(flashTimerRef.current)
    setActionFlash({ key, status, msg })
    if (status !== 'sending') {
      flashTimerRef.current = window.setTimeout(() => setActionFlash({ key: '', status: '', msg: '' }), 1800)
    }
  }, [])

  const playChime = useCallback((status) => {
    if (!chimeRef.current) return
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext
      if (!Ctx) return
      const ctx = new Ctx()
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.type = 'sine'
      osc.frequency.value = status === 'executed' ? 880 : status === 'queued' ? 570 : 310
      gain.gain.setValueAtTime(0.035, ctx.currentTime)
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.07)
      osc.connect(gain); gain.connect(ctx.destination); osc.start(); osc.stop(ctx.currentTime + 0.07)
      window.setTimeout(() => ctx.close(), 150)
    } catch { /* Sound is optional. */ }
  }, [])

  useEffect(() => {
    let stopped = false
    let retry
    const connect = () => {
      const scheme = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const ws = new WebSocket(`${scheme}//${window.location.host}/ws/events`)
      wsRef.current = ws
      ws.onopen = () => { if (!stopped) setWsConnected(true) }
      ws.onclose = () => { if (!stopped) { setWsConnected(false); retry = window.setTimeout(connect, 1200) } }
      ws.onmessage = ({ data }) => {
        try {
          const msg = JSON.parse(data)
          if (msg.type === 'init') { setGameState(msg.state); setEvents((msg.history || []).slice().reverse()) }
          if (msg.type === 'tick') {
            setGameState(msg.state); setQueue(msg.queue || [])
            if (msg.transcript && !vadActiveRef.current) setTranscript(msg.transcript)
            if (msg.voice) setVoice(msg.voice)
            if (msg.new_events?.length) {
              msg.new_events.forEach((ev) => playChime(ev.status))
              setEvents((old) => [...msg.new_events.slice().reverse(), ...old].slice(0, 40))
            }
          }
          if (msg.type === 'transcript') {
            if (msg.transcript) setTranscript((prev) => ({ ...prev, ...msg.transcript }))
            if (msg.ai_reply) setAiReply(msg.ai_reply)
            if (msg.events?.length) {
              msg.events.forEach((ev) => playChime(ev.status))
              setEvents((old) => [...msg.events.slice().reverse(), ...old].slice(0, 40))
            }
          }
        } catch { /* Ignore malformed status events. */ }
      }
    }
    connect()
    return () => { stopped = true; window.clearTimeout(retry); wsRef.current?.close() }
  }, [playChime])

  useEffect(() => {
    fetch('/api/voice/devices').then((r) => r.json()).then((d) => {
      setMicDevices(d.devices || [])
      if (d.selected !== null && d.selected !== undefined) setSelectedMic(String(d.selected))
      else { const def = d.devices?.find((x) => x.is_default); if (def) setSelectedMic(String(def.index)) }
    }).catch(() => {})
    fetch('/api/lexi/profile').then((r) => r.json()).then((d) => setProfile(d.profile)).catch(() => {})
    const poll = () => fetch('/api/diagnostics/stream').then((r) => r.json()).then((d) => {
      setMetrics(d)
      setFpsHistory((prev) => [...prev.slice(-29), Number(d.capture_fps || 0)])
    }).catch(() => {})
    poll()
    const id = window.setInterval(poll, 800)
    return () => window.clearInterval(id)
  }, [])

  const request = useCallback(async (url, body, method = 'POST') => {
    try {
      const res = await fetch(url, { method, ...(body ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}) })
      const data = await res.json()
      if (!res.ok || data.error) setNotice(data.error || `Request failed (${res.status})`)
      else setNotice('')
      return data
    } catch { setNotice('LEXI backend is not reachable. Run .\\launch_lexi_app.ps1 and retry.'); return null }
  }, [])

  const sendWavClip = useCallback(async (chunks, sampleRate) => {
    if (!chunks.length || sendingVoiceRef.current) return
    const wav = encodeWav16k(chunks, sampleRate)
    if (!wav || wav.size < 2400) return
    sendingVoiceRef.current = true
    flashButton('voice', 'sending', 'Understanding voice…')
    try {
      const res = await fetch('/api/voice/transcribe', {
        method: 'POST',
        headers: { 'Content-Type': 'audio/wav' },
        body: wav,
      })
      const d = await res.json()
      if (d.error) {
        setVoiceErr(d.error)
        flashButton('voice', 'err', d.error)
      } else if (d.text) {
        setVoiceErr('')
        setTranscript((t) => ({ ...t, raw_text: d.text, consumed_len: d.events?.length ? d.text.length : 0 }))
        if (d.ai_reply) setAiReply(d.ai_reply)
        const ev = d.events?.[d.events.length - 1]
        if (ev) {
          flashButton('voice', ev.status === 'executed' ? 'ok' : 'err', `"${d.text}" → ${ev.reason || ev.zone}`)
        } else if (d.ai_reply) {
          flashButton('voice', 'ok', d.ai_reply)
        } else {
          flashButton('voice', 'err', `Heard "${d.text}"`)
        }
      } else {
        flashButton('voice', '', '')
      }
    } catch {
      setVoiceErr('Could not reach LEXI voice backend.')
      flashButton('voice', 'err', 'Backend unreachable')
    } finally {
      sendingVoiceRef.current = false
    }
  }, [flashButton])

  const stopHandsFreeMic = useCallback(() => {
    vadActiveRef.current = false
    vadSpeakingRef.current = false
    preRollRef.current = []
    speechChunksRef.current = []
    setHandsFreeOn(false)
    if (audioStreamRef.current) {
      audioStreamRef.current.getTracks().forEach((t) => t.stop())
      audioStreamRef.current = null
    }
    if (audioCtxRef.current) {
      try { audioCtxRef.current.close() } catch { /* ignore */ }
      audioCtxRef.current = null
    }
    setTranscript((t) => ({ ...t, speech_active: false, audio_level: 0 }))
  }, [])

  const startHandsFreeMic = useCallback(async () => {
    stopHandsFreeMic()
    setVoiceErr('')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
        },
      })
      audioStreamRef.current = stream
      const Ctx = window.AudioContext || window.webkitAudioContext
      const ctx = new Ctx()
      audioCtxRef.current = ctx
      const src = ctx.createMediaStreamSource(stream)
      // Voice bandpass filter: strips AC/fan hum (<180Hz) & keyboard/hall hiss (>3600Hz)
      const hp = ctx.createBiquadFilter()
      hp.type = 'highpass'
      hp.frequency.value = 180
      const lp = ctx.createBiquadFilter()
      lp.type = 'lowpass'
      lp.frequency.value = 3600
      const proc = ctx.createScriptProcessor(2048, 1, 1)

      vadActiveRef.current = true
      setHandsFreeOn(true)

      proc.onaudioprocess = (ev) => {
        if (!vadActiveRef.current) return
        const ch = new Float32Array(ev.inputBuffer.getChannelData(0))
        let sum = 0
        for (let i = 0; i < ch.length; i += 1) sum += ch[i] * ch[i]
        const rms = Math.sqrt(sum / ch.length)

        // Adaptive threshold with 400ms pre-roll ring buffer (never chops first word!)
        const threshold = Math.max(0.015, vadAmbientRef.current * 2.2)
        const isSpeech = rms > threshold
        setTranscript((t) => ({
          ...t,
          audio_level: Math.min(1, rms * 16),
          speech_active: isSpeech || vadSpeakingRef.current,
        }))

        if (!vadSpeakingRef.current) {
          preRollRef.current.push(ch)
          if (preRollRef.current.length > 9) preRollRef.current.shift()
          if (isSpeech) {
            vadSpeakingRef.current = true
            vadSilenceRef.current = 0
            speechChunksRef.current = [...preRollRef.current]
            preRollRef.current = []
          } else {
            vadAmbientRef.current = 0.94 * vadAmbientRef.current + 0.06 * Math.min(rms, 0.018)
          }
          return
        }

        speechChunksRef.current.push(ch)
        if (isSpeech) {
          vadSilenceRef.current = 0
          if (speechChunksRef.current.length >= 60) {
            const clip = speechChunksRef.current.slice()
            speechChunksRef.current = []
            vadSpeakingRef.current = false
            sendWavClip(clip, ctx.sampleRate)
          }
        } else {
          vadSilenceRef.current += 1
          if (vadSilenceRef.current >= 8) { // Fast ~360ms end-of-speech trigger
            const clip = speechChunksRef.current.slice()
            speechChunksRef.current = []
            vadSpeakingRef.current = false
            vadSilenceRef.current = 0
            if (clip.length >= 5) sendWavClip(clip, ctx.sampleRate)
          }
        }
      }
      src.connect(hp)
      hp.connect(lp)
      lp.connect(proc)
      proc.connect(ctx.destination)
    } catch (e) {
      setVoiceErr(`Mic permission blocked: ${e.message}`)
      stopHandsFreeMic()
    }
  }, [sendWavClip, stopHandsFreeMic])

  useEffect(() => () => stopHandsFreeMic(), [stopHandsFreeMic])

  const sendCommand = async (text, buttonKey = '') => {
    if (!text.trim()) return
    const key = buttonKey || text
    flashButton(key, 'sending', `Sending "${text.trim()}"…`)
    const d = await request('/api/command/text', { text: text.trim(), is_final: true, asr_ms: 0, bypass_wake: true })
    if (!d) { flashButton(key, 'err', 'Backend unreachable'); return }
    if (d.ai_reply) setAiReply(d.ai_reply)
    const ev = d.events?.[d.events.length - 1]
    if (ev) {
      const ok = ev.status === 'executed' || ev.status === 'queued'
      flashButton(key, ok ? 'ok' : 'err', `${ev.reason || `${ev.card_name} → ${ev.zone}`} (${ev.latency?.total_ms ?? 0} ms)`)
    } else if (d.ai_reply) {
      flashButton(key, 'ok', d.ai_reply)
    } else {
      flashButton(key, 'err', `No command matched "${text.trim()}"`)
    }
  }

  const connectPhone = async () => {
    setConnectBusy(true)
    flashButton('connect', 'sending', 'Launching scrcpy & calibrating…')
    const d = await request('/api/scrcpy/launch')
    setConnectBusy(false)
    if (!d) { flashButton('connect', 'err', 'Backend unreachable'); return }
    if (!d.device) {
      setNotice('No authorised Android device found. Check USB cable.')
      flashButton('connect', 'err', 'No Android device found')
      return
    }
    flashButton('connect', 'ok', `Linked ${d.device} · scrcpy ready`)
    window.setTimeout(async () => {
      const cal = await request('/api/calibration/auto-scrcpy')
      if (cal?.ok) setCalPreview(await request('/api/calibration/preview', null, 'GET'))
    }, 1000)
  }

  const isVoiceArmed = voiceMode === 'gemini_voice' ? handsFreeOn : voice.armed

  const toggleVoice = async () => {
    if (voiceMode === 'gemini_voice') {
      if (handsFreeOn) stopHandsFreeMic()
      else {
        if (voice.armed) await request('/api/voice/arm', { armed: false })
        startHandsFreeMic()
      }
      return
    }
    stopHandsFreeMic()
    await request('/api/voice/engine', { engine: voiceMode })
    const d = await request('/api/voice/arm', { armed: !voice.armed })
    if (d) setVoice((v) => ({ ...v, armed: d.armed, engine: d.engine, error: d.error }))
  }

  const changeVoiceMode = async (nextMode) => {
    const wasArmed = isVoiceArmed
    stopHandsFreeMic()
    if (voice.armed) await request('/api/voice/arm', { armed: false })
    setVoiceMode(nextMode)
    setVoiceErr('')
    if (nextMode === 'gemini_voice') {
      if (wasArmed) startHandsFreeMic()
    } else {
      const d = await request('/api/voice/engine', { engine: nextMode })
      if (d) setVoice((v) => ({ ...v, engine: d.engine, error: d.error }))
      if (wasArmed) {
        const armedRes = await request('/api/voice/arm', { armed: true })
        if (armedRes) setVoice((v) => ({ ...v, armed: armedRes.armed, engine: armedRes.engine, error: armedRes.error }))
      }
    }
  }

  const changeMic = async (value) => {
    setSelectedMic(value)
    await request('/api/voice/device', { device_index: value === '' ? null : Number(value) })
  }

  const toggleWake = async () => {
    const d = await request('/api/lexi/wake', { require_wake_word: !voice.require_wake_word, awake: voice.require_wake_word })
    if (d) setVoice((v) => ({ ...v, ...d }))
  }

  const toggleMode = async () => {
    const d = await request('/api/mode', { mode: gameState?.mode === 'scrcpy_adb' ? 'simulation' : 'scrcpy_adb' })
    if (d) setGameState((s) => ({ ...s, mode: d.mode }))
  }

  const scanAccount = async () => {
    setScanBusy(true)
    flashButton('scan', 'sending', 'Scanning phone screen…')
    const d = await request('/api/lexi/scan-account')
    setScanBusy(false)
    if (d?.ok) {
      setProfile(d.profile)
      flashButton('scan', 'ok', `Scanned ${d.profile?.player_name || 'profile'} (${d.profile?.detected_deck?.length || 0} cards)`)
    } else {
      flashButton('scan', 'err', 'Scan failed — open Home or Decks screen first')
    }
  }

  const getCoach = async () => { setCoachBusy(true); setCoach(await request('/api/coach/report')); setCoachBusy(false) }

  const latestExecuted = useMemo(() => events.find((e) => e.status === 'executed') || events[0] || null, [events])
  useEffect(() => {
    if (!events.length) return
    const pts = events.slice(0, 20).reverse().map((e) => Number(e.latency?.exec_ms ?? e.latency?.total_ms ?? 0))
    setLatencyHistory(pts)
  }, [events])

  const ctx = gameState?.screen_context || 'home'
  const isLive = gameState?.mode === 'scrcpy_adb'
  const showBattleHud = !isLive || ctx === 'battle'
  const activeCommands = useMemo(() => {
    if (showAllActions) return [...HOME_COMMANDS.slice(0, 6), ...BATTLE_COMMANDS.slice(0, 6)]
    if (!isLive || ctx === 'battle') return BATTLE_COMMANDS
    if (ctx === 'decks') return DECKS_COMMANDS
    return HOME_COMMANDS
  }, [ctx, isLive, showAllActions])

  const transcriptDone = transcript.raw_text.slice(0, transcript.consumed_len || 0)
  const transcriptPending = transcript.raw_text.slice(transcript.consumed_len || 0)
  const activeVoiceError = voiceMode === 'gemini_voice' ? voiceErr : voice.error

  return <div className="app-shell">
    <header className="topbar">
      <a className="brand" href="#top" aria-label="LEXI home">
        <span className="brand-mark"><Zap size={18} fill="currentColor" /></span>
        <span>LEXI<small>CLASH COPILOT</small></span>
      </a>
      <div className="top-status">
        <span><StatusDot active={wsConnected} /> {wsConnected ? 'ONLINE' : 'OFFLINE'}</span>
        <span><StatusDot active={metrics.source === 'scrcpy_window'} /> {metrics.source === 'scrcpy_window' ? `SCRCPY · ${metrics.capture_fps || 0} FPS` : 'ADB LINKED'}</span>
        <span className="mode-pill">{ctx.toUpperCase()}</span>
      </div>
      <div className="top-actions">
        <button className="icon-btn" title="Toggle sound" onClick={() => setChimes((v) => !v)}>{chimes ? <Volume2 size={16} /> : <VolumeX size={16} />}</button>
        <button className="top-connect" disabled={connectBusy} onClick={connectPhone}>
          {connectBusy ? <Loader2 size={14} className="spin" /> : <Smartphone size={14} />}
          {connectBusy ? 'Linking…' : 'scrcpy'}
        </button>
      </div>
    </header>

    <main className="companion-shell" id="top">
      <TelemetryHud
        audioLevel={transcript.audio_level}
        speechActive={transcript.speech_active}
        voiceArmed={isVoiceArmed}
        fpsHistory={fpsHistory}
        latencyHistory={latencyHistory}
        metrics={metrics}
        latestEvent={latestExecuted}
        screenContext={ctx}
        adbConnected={Boolean(gameState?.adb_connected)}
      />
      <aside className="control-column companion-panel">
        <div className="panel-title">
          <div><p className="eyebrow">HANDS-FREE VOICE &amp; ADB</p><h2>LEXI <span>operator</span></h2></div>
          <span className={`awake-pill ${isVoiceArmed ? 'armed' : ''}`}><StatusDot active={isVoiceArmed} /> {isVoiceArmed ? 'LISTENING' : 'STANDBY'}</span>
        </div>

        <div className="tabs" role="tablist">
          {[['live', 'Control'], ['account', 'Account'], ['review', 'Review']].map(([id, title]) => (
            <button key={id} className={tab === id ? 'selected' : ''} onClick={() => setTab(id)}>{title}</button>
          ))}
        </div>

        {tab === 'live' && <div className="control-content">
          <div className="voice-card">
            <div className="voice-heading">
              <span className={`voice-icon ${isVoiceArmed ? 'on' : ''}`}><AudioLines size={19} /></span>
              <div>
                <strong>Hands-Free Voice</strong>
                <small>{voiceMode === 'gemini_voice' ? 'Pre-Roll VAD + Noise Filter (180–3600 Hz)' : voiceMode === 'faster_whisper' ? 'Faster-Whisper Local' : 'Vosk Local'}</small>
              </div>
              <button className={`toggle ${isVoiceArmed ? 'on' : ''}`} onClick={toggleVoice} aria-label={isVoiceArmed ? 'Turn voice off' : 'Turn voice on'}><i /></button>
            </div>

            <div className="mic-row">
              <Sparkles size={13} />
              <select value={voiceMode} onChange={(e) => changeVoiceMode(e.target.value)} aria-label="Speech Engine">
                <option value="gemini_voice">Gemini Hands-Free Voice (Pre-Roll VAD · Best)</option>
                <option value="faster_whisper">Faster-Whisper (Offline Local Mic)</option>
                <option value="vosk_en_in">Vosk (Ultra-Light Offline)</option>
              </select>
              <ChevronDown size={13} />
            </div>

            {voiceMode !== 'gemini_voice' && (
              <div className="mic-row">
                <Headphones size={14} />
                <select value={selectedMic} onChange={(e) => changeMic(e.target.value)} aria-label="Microphone">
                  {micDevices.length ? micDevices.map((d) => <option key={d.index} value={d.index}>{d.name}</option>) : <option value="">No microphone listed</option>}
                </select>
                <ChevronDown size={13} />
              </div>
            )}

            <div className="audio-meter"><i className={transcript.speech_active ? 'speaking' : ''} style={{ width: `${Math.min(100, Math.round((transcript.audio_level || 0) * 100))}%` }} /></div>
            <div className="transcript">
              <span>{transcriptDone}</span>
              <em>{transcriptPending || (isVoiceArmed ? 'Speak naturally: "open decks", "go to shop", "start battle", "defend left"…' : 'Toggle Hands-Free Voice ON above to speak naturally.')}</em>
            </div>
            {aiReply && <div className="ai-reply"><b>LEXI:</b> {aiReply}</div>}
            <button className="text-button" onClick={toggleWake}>
              <span className={`mini-switch ${voice.require_wake_word ? 'on' : ''}`} />
              Wake word {voice.require_wake_word ? 'on (say "Lexi")' : 'off (instant commands)'}
            </button>
            {activeVoiceError && <p className="inline-error">{activeVoiceError}</p>}
          </div>

          {actionFlash.msg && (
            <div className={`action-toast toast-${actionFlash.status}`}>
              {actionFlash.status === 'sending' ? <Loader2 size={13} className="spin" /> : actionFlash.status === 'ok' ? <Check size={13} /> : <CircleHelp size={13} />}
              <span>{actionFlash.msg}</span>
            </div>
          )}

          {showBattleHud && (
            <div className="compact-battle">
              <div className="strip-label">
                <span><Sparkles size={13} /> ELIXIR <b>{Number(gameState?.elixir || 0).toFixed(1)}</b>/10</span>
                <div className="lane-pills">
                  {['left', 'middle', 'right'].map((lane) => (
                    <button key={lane} type="button" className={deployLane === lane ? 'active' : ''} onClick={() => setDeployLane(lane)}>{lane}</button>
                  ))}
                </div>
              </div>
              <div className="elixir-track"><i style={{ width: `${Math.min(100, (gameState?.elixir || 0) * 10)}%` }} /></div>
              <div className="hand-cards">
                {(gameState?.hand || []).slice(0, 4).map((slot) => (
                  <button
                    key={slot.slot}
                    type="button"
                    className={`hand-card ${slot.affordable ? 'affordable' : ''} ${actionFlash.key === `card:${slot.card_name}` ? `flash-${actionFlash.status}` : ''}`}
                    onClick={() => sendCommand(`deploy ${slot.card_name} ${deployLane}`, `card:${slot.card_name}`)}
                  >
                    <img src={`/static/cards/${encodeURIComponent(slot.card_name)}.png`} alt="" onError={(e) => { e.currentTarget.style.visibility = 'hidden' }} />
                    <span className="card-cost">{slot.elixir_cost}</span>
                    <span className="card-name">{slot.card_name}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          <form className="command-form" onSubmit={(e) => { e.preventDefault(); sendCommand(manualText, 'typed'); setManualText('') }}>
            <label htmlFor="command">INSTANT COMMAND (&lt;15 MS LOCAL)</label>
            <div>
              <input id="command" value={manualText} onChange={(e) => setManualText(e.target.value)} placeholder="e.g. go to shop, open decks, click cancel, defend left" />
              <button type="submit" aria-label="Send command"><Send size={16} /></button>
            </div>
          </form>

          <section className="quick-section">
            <div className="section-heading">
              <span>{showAllActions ? 'ALL CONTROLS' : (!isLive || ctx === 'battle') ? 'BATTLE TACTICS' : ctx === 'decks' ? 'DECKS CONTROLS' : 'HOME CONTROLS'}</span>
              <button type="button" className="link-toggle" onClick={() => setShowAllActions((v) => !v)}>{showAllActions ? 'Smart view' : 'Show all'}</button>
            </div>
            <div className="quick-grid">
              {activeCommands.map(([label, command, primary]) => {
                const state = actionFlash.key === command ? actionFlash.status : ''
                return (
                  <button
                    key={command}
                    type="button"
                    className={`${primary ? 'quick-primary' : ''} ${state ? `flash-${state}` : ''}`}
                    onClick={() => sendCommand(command, command)}
                  >
                    <span>{label}</span>
                    {state === 'sending' ? <Loader2 size={12} className="spin" /> : state === 'ok' ? <Check size={12} /> : <ArrowUpRight size={12} />}
                  </button>
                )
              })}
              {ctx === 'decks' && !showAllActions && (
                <button type="button" className={actionFlash.key === 'scan' ? `flash-${actionFlash.status}` : ''} disabled={scanBusy} onClick={scanAccount}>
                  <span>{scanBusy ? 'Scanning…' : 'Scan Deck'}</span>
                  <ScanLine size={12} />
                </button>
              )}
            </div>
          </section>

          <div className="settings-row">
            <div><span className="setting-name"><Gamepad2 size={14} /> Direct ADB Phone Control</span><small>{isLive ? `Live · ${gameState?.adb_device || 'connected'}` : 'Simulation mode'}</small></div>
            <button className={`toggle ${isLive ? 'on' : ''}`} onClick={toggleMode} aria-label="Toggle phone control"><i /></button>
          </div>

          {notice && <div className="notice"><CircleHelp size={15} /><span>{notice}</span></div>}

          <section className="feed-section">
            <div className="section-heading"><span>RECENT ACTIONS</span><span>{events.length} EVENTS</span></div>
            {events.length ? events.slice(0, 6).map((ev) => (
              <article key={ev.event_id} className={`event-row event-${ev.status}`}>
                <span className="event-status"><StatusDot active={ev.status === 'executed'} /></span>
                <div><strong>{ev.card_name} <i>→</i> {ev.zone}</strong><small>{ev.reason || ev.status}</small></div>
                <b>{ev.latency?.total_ms ?? 0}<small>ms</small></b>
              </article>
            )) : <p className="empty-feed">Commands and phone taps appear here in real time.</p>}
          </section>
        </div>}

        {tab === 'account' && <div className="control-content tab-content">
          <section className="tool-card">
            <div className="tool-card-head">
              <div><p className="eyebrow">PLAYER PROFILE</p><h3>Account scan</h3></div>
              <button className="button button-primary" disabled={scanBusy} onClick={scanAccount}><ScanLine size={14} /> {scanBusy ? 'Scanning…' : 'Scan phone'}</button>
            </div>
            {profile ? <>
              <div className="profile-summary"><strong>{profile.player_name || 'Player'}</strong><span>{profile.trophies ? `${profile.trophies.toLocaleString()} trophies` : 'Clash Royale account'}</span></div>
              <div className="resource-row"><span>Gold <b>{profile.gold ?? '—'}</b></span><span>Gems <b>{profile.gems ?? '—'}</b></span></div>
              {profile.detected_deck?.length > 0 && <div className="deck-grid">{profile.detected_deck.map((card) => <div key={card.slot}><img src={`/static/cards/${encodeURIComponent(card.name)}.png`} alt="" /><span>{card.name}</span></div>)}</div>}
            </> : <p className="muted-copy">Open Home or Decks in scrcpy and click Scan phone to extract your deck locally.</p>}
          </section>
          <section className="tool-card">
            <div className="tool-card-head">
              <div><p className="eyebrow">CONTROL SURFACE</p><h3>Calibration</h3></div>
              <button className="button button-secondary" onClick={connectPhone}><RefreshCw size={13} /> Calibrate</button>
            </div>
            {calPreview?.image_b64 ? <img className="cal-preview" src={`data:image/png;base64,${calPreview.image_b64}`} alt="Phone control calibration overlay" /> : <p className="muted-copy">Keep scrcpy visible on the left; LEXI reads it at 60–120 FPS via DXGI.</p>}
          </section>
        </div>}

        {tab === 'review' && <div className="control-content tab-content">
          <section className="tool-card">
            <div className="tool-card-head">
              <div><p className="eyebrow">LOCAL POST-MATCH REVIEW</p><h3>Match coach</h3></div>
              <button className="button button-primary" disabled={coachBusy} onClick={getCoach}><Bot size={15} /> {coachBusy ? 'Reviewing…' : 'Review match'}</button>
            </div>
            <p className="muted-copy">Uses your local Ollama model and recent action history.</p>
            {coach?.summary && <div className="coach-report">{coach.summary}</div>}
          </section>
          <section className="tool-card">
            <div className="section-heading"><span>SESSION ACTIVITY</span><span>{events.length} TOTAL</span></div>
            {events.length ? events.map((ev) => (
              <article key={ev.event_id} className={`event-row event-${ev.status}`}>
                <span className="event-status"><StatusDot active={ev.status === 'executed'} /></span>
                <div><strong>{ev.card_name} <i>→</i> {ev.zone}</strong><small>{ev.reason || ev.status}</small></div>
                <b>{ev.latency?.total_ms ?? 0}<small>ms</small></b>
              </article>
            )) : <p className="empty-feed">No match actions yet.</p>}
          </section>
        </div>}

        <footer className="console-footer">
          <span><Shield size={13} /> Native scrcpy + LEXI Copilot</span>
          <span>{isLive ? (gameState?.adb_connected ? 'ADB AUTHORIZED' : 'DEVICE NOT READY') : 'SIMULATION'}</span>
        </footer>
      </aside>
    </main>
  </div>
}
