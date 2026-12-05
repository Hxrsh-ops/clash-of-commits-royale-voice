import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity, ArrowUpRight, BarChart3, Bot, Check, ChevronDown, Clock, Crown,
  Crosshair, Flame, Gamepad2, Headphones, Keyboard, Layers, Lightbulb, Loader2, Mic,
  RefreshCw, ScanLine, Send, Settings, Shield, Smartphone, Sparkles,
  Swords, User, Volume2, VolumeX, Zap,
} from 'lucide-react'
import ArenaCanvas from './ArenaCanvas'
import CommandBuilder from './CommandBuilder'

const QUICK_NAV = [
  ['Start Battle', 'start battle'],
  ['Switch Mode', 'switch mode'],
  ['Open Decks', 'open decks'],
  ['Open Shop', 'open shop'],
  ['Open Social', 'open social'],
  ['Open Events', 'open events'],
  ['Tap OK', 'tap ok'],
  ['Click Cancel', 'click cancel'],
  ['Go Home', 'go home'],
]

const QUICK_BATTLE = [
  ['Defend Left', 'defend left'],
  ['Defend Right', 'defend right'],
  ['Attack Left', 'attack left'],
  ['Attack Right', 'attack right'],
  ['Counter Air', 'counter air'],
  ['Use Ability', 'use ability'],
  ['Good Game', 'good game'],
  ['Cancel Queue', 'cancel queue'],
  ['Go Back', 'go back'],
]

function downsampleFloatTo16kPcm(float32, inputRate) {
  const ratio = inputRate / 16000
  const outLen = Math.max(1, Math.floor(float32.length / ratio))
  const pcm = new Int16Array(outLen)
  for (let i = 0; i < outLen; i += 1) {
    // Area-average each source interval before reducing the sample rate.
    // Taking every Nth sample aliases speech consonants and harms ASR.
    const start = i * ratio
    const end = Math.min(float32.length, (i + 1) * ratio)
    let total = 0
    let weight = 0
    for (let sourceIndex = Math.floor(start); sourceIndex < Math.ceil(end); sourceIndex += 1) {
      const overlap = Math.max(0, Math.min(end, sourceIndex + 1) - Math.max(start, sourceIndex))
      total += float32[sourceIndex] * overlap
      weight += overlap
    }
    const s = Math.max(-1, Math.min(1, total / Math.max(weight, 1)))
    pcm[i] = s < 0 ? s * 32768 : s * 32767
  }
  return pcm.buffer
}

function LivePhoneCanvas({ onRendered, onConnection, onTargetClick, placementArmed }) {
  const canvasRef = useRef(null)
  const onRenderedRef = useRef(onRendered)
  const onConnectionRef = useRef(onConnection)
  useEffect(() => { onRenderedRef.current = onRendered; onConnectionRef.current = onConnection }, [onRendered, onConnection])

  useEffect(() => {
    let stopped = false
    let socket
    let retryTimer
    const connect = () => {
      const scheme = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      socket = new WebSocket(`${scheme}//${window.location.host}/ws/video`)
      socket.binaryType = 'arraybuffer'
      // A connected websocket is not proof that a phone frame is arriving.
      socket.onopen = () => onConnectionRef.current?.(false)
      socket.onmessage = async (event) => {
        if (!(event.data instanceof ArrayBuffer) || event.data.byteLength <= 8) return
        const bytes = new Uint8Array(event.data)
        const frameId = Number(new DataView(event.data).getBigUint64(0, false))
        const started = performance.now()
        try {
          const bitmap = await createImageBitmap(new Blob([bytes.subarray(8)], { type: 'image/jpeg' }))
          const decodeMs = performance.now() - started
          if (stopped) { bitmap.close(); return }
          const canvas = canvasRef.current
          const paintStart = performance.now()
          if (canvas) {
            if (canvas.width !== bitmap.width || canvas.height !== bitmap.height) {
              canvas.width = bitmap.width
              canvas.height = bitmap.height
            }
            canvas.getContext('2d', { alpha: false, desynchronized: true }).drawImage(bitmap, 0, 0)
          }
          bitmap.close()
          const renderMs = performance.now() - paintStart
          onRenderedRef.current?.(decodeMs, renderMs)
          onConnectionRef.current?.(true)
          if (socket?.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({ type: 'frame_rendered', frame_id: frameId, decode_ms: decodeMs, render_ms: renderMs }))
          }
        } catch { /* skip corrupt frame */ }
      }
      socket.onclose = () => { onConnectionRef.current?.(false); if (!stopped) retryTimer = window.setTimeout(connect, 900) }
      socket.onerror = () => socket.close()
    }
    connect()
    return () => { stopped = true; window.clearTimeout(retryTimer); socket?.close() }
  }, [])

  return <canvas ref={canvasRef} className={`live-canvas ${placementArmed ? 'placement-armed' : ''}`} aria-label="Live Android screen"
    onClick={(event) => {
      if (!placementArmed) return
      const rect = event.currentTarget.getBoundingClientRect()
      if (rect.width && rect.height) onTargetClick?.((event.clientX - rect.left) / rect.width, (event.clientY - rect.top) / rect.height)
    }} />
}

function Sparkline({ data, maxVal, color, label }) {
  const w = 280
  const h = 88
  const vals = data.length >= 2 ? data : [0, ...data, 0]
  const peak = Math.max(maxVal, ...vals, 1)
  const pts = vals.map((v, i) => [
    Number(((i / Math.max(1, vals.length - 1)) * w).toFixed(1)),
    Number((h - 8 - (Math.min(v, peak) / peak) * (h - 16)).toFixed(1)),
  ])
  const d = pts.map(([x, y], i) => `${i === 0 ? 'M' : 'L'}${x},${y}`).join(' ')
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="spark-svg" preserveAspectRatio="none" aria-label={label}>
      <line x1="0" y1={h * 0.5} x2={w} y2={h * 0.5} stroke="rgba(124,136,214,0.18)" strokeDasharray="4 4" />
      <path d={d} fill="none" stroke={color} strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
      {pts.length > 0 && <circle cx={pts[pts.length - 1][0]} cy={pts[pts.length - 1][1]} r="3.4" fill={color} />}
    </svg>
  )
}

export default function App() {
  const [nav, setNav] = useState('battle') // battle | commands | tactics | voice | profiles | analytics | settings
  const [stageMode, setStageMode] = useState('phone') // phone | arena; real phone is the default experience
  const [gameState, setGameState] = useState(null)
  const [cardsCatalog, setCardsCatalog] = useState([])
  const [selectedHandSlot, setSelectedHandSlot] = useState(null)
  const [queue, setQueue] = useState([])
  const [events, setEvents] = useState([])
  const [arena, setArena] = useState(null)
  const [transcript, setTranscript] = useState({ raw_text: '', consumed_len: 0, audio_level: 0, speech_active: false })
  const [voice, setVoice] = useState({ armed: false, engine: 'faster_whisper', awake: true, require_wake_word: false, error: null })
  const [voiceMode, setVoiceMode] = useState('stream_voice')
  const [handsFreeOn, setHandsFreeOn] = useState(() => window.localStorage.getItem('lexi.voiceEnabled') !== 'false' && window.localStorage.getItem('lexi.dictationAutoSend') !== 'true')
  const [micConnecting, setMicConnecting] = useState(false)
  const [voiceErr, setVoiceErr] = useState('')
  const [aiReply, setAiReply] = useState('')
  const [browserMics, setBrowserMics] = useState([])
  const [selectedBrowserMic, setSelectedBrowserMic] = useState('')
  const [micDevices, setMicDevices] = useState([])
  const [selectedMic, setSelectedMic] = useState('')
  const [metrics, setMetrics] = useState({})
  const [fpsHistory, setFpsHistory] = useState([])
  const [latencyHistory, setLatencyHistory] = useState([])
  const [manualText, setManualText] = useState('')
  const [dictationHint, setDictationHint] = useState('')
  const [dictationAutoSend, setDictationAutoSend] = useState(() => window.localStorage.getItem('lexi.dictationAutoSend') === 'true')
  const [profile, setProfile] = useState(null)
  const [scanBusy, setScanBusy] = useState(false)
  const [coachBusy, setCoachBusy] = useState(false)
  const [connectBusy, setConnectBusy] = useState(false)
  const [coach, setCoach] = useState(null)
  const [calPreview, setCalPreview] = useState(null)
  const [wsConnected, setWsConnected] = useState(false)
  const [videoLive, setVideoLive] = useState(false)
  const [talkBack, setTalkBack] = useState(true)
  const [asrInfo, setAsrInfo] = useState(null)
  const [micTestBusy, setMicTestBusy] = useState(false)
  const [micTestRes, setMicTestRes] = useState(null)
  const [flashKey, setFlashKey] = useState('')
  const [notice, setNotice] = useState('')
  const [cloudDemo, setCloudDemo] = useState(false)

  const wsRef = useRef(null)
  const commandInputRef = useRef(null)
  const micWsRef = useRef(null)
  const autoMicStartRef = useRef(false)
  const micStartGenerationRef = useRef(0)
  const audioCtxRef = useRef(null)
  const audioStreamRef = useRef(null)
  const silentTicksRef = useRef(0)
  const talkBackRef = useRef(true)
  const dictationAutoRef = useRef(window.localStorage.getItem('lexi.dictationAutoSend') === 'true')
  const dictationTimerRef = useRef(null)
  const backpressureWarnedRef = useRef(false)
  const dictationRestoreMicRef = useRef(false)

  useEffect(() => { talkBackRef.current = talkBack }, [talkBack])

  const speakFeedback = useCallback((line) => {
    if (!talkBackRef.current || !line || typeof window === 'undefined' || !window.speechSynthesis) return
    try {
      window.speechSynthesis.cancel()
      const u = new SpeechSynthesisUtterance(line)
      u.rate = 1.18
      u.pitch = 1.05
      u.volume = 0.85
      window.speechSynthesis.speak(u)
    } catch { /* optional TTS */ }
  }, [])

  const request = useCallback(async (url, body, method = 'POST') => {
    try {
      const res = await fetch(url, { method, ...(body ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}) })
      const data = await res.json()
      if (!res.ok || data.error) setNotice(data.error || `Request failed (${res.status})`)
      else setNotice('')
      return data
    } catch { setNotice('LEXI backend is offline. Run .\\launch_lexi_app.ps1'); return null }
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
          if (msg.type === 'init') {
            setGameState(msg.state)
            setEvents((msg.history || []).slice().reverse())
            if (msg.state?.adb_connected) setStageMode('phone')
          }
          if (msg.type === 'tick') {
            setGameState(msg.state)
            setQueue(msg.queue || [])
            if (msg.arena !== undefined) setArena(msg.arena)
            if (msg.transcript && !micWsRef.current) setTranscript(msg.transcript)
            if (msg.voice) setVoice(msg.voice)
            if (msg.new_events?.length) {
              setEvents((old) => [...msg.new_events.slice().reverse(), ...old].slice(0, 50))
            }
          }
          if (msg.type === 'transcript') {
            if (msg.transcript) setTranscript((prev) => ({ ...prev, ...msg.transcript }))
            if (msg.ai_reply) {
              setAiReply(msg.ai_reply)
              speakFeedback(msg.ai_reply)
            }
            if (msg.events?.length) {
              const last = msg.events[msg.events.length - 1]
              if (last?.status === 'executed' && !msg.ai_reply) {
                speakFeedback(`${last.card_name} ${last.zone}`.replace('MENU ', ''))
              }
              setEvents((old) => [...msg.events.slice().reverse(), ...old].slice(0, 50))
            }
          }
        } catch { /* ignore */ }
      }
    }
    connect()
    return () => { stopped = true; window.clearTimeout(retry); wsRef.current?.close() }
  }, [speakFeedback])

  useEffect(() => {
    const refreshMics = async () => {
      try {
        if (!navigator.mediaDevices?.enumerateDevices) return
        const list = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === 'audioinput')
        setBrowserMics(list)
        const preferred = list.find((device) => /^Headset \(OnePlus Buds/i.test(device.label))
        const saved = window.localStorage.getItem('lexi.browserMic') || ''
        setSelectedBrowserMic((current) => {
          const currentDevice = list.find((device) => device.deviceId === current)
          const savedDevice = list.find((device) => device.deviceId === saved)
          if (currentDevice && !/^Default\b/i.test(currentDevice.label)) return current
          if (savedDevice && !/^Default\b/i.test(savedDevice.label)) return saved
          return preferred?.deviceId || currentDevice?.deviceId || savedDevice?.deviceId || ''
        })
      } catch { /* ignore */ }
    }
    refreshMics()
    fetch('/api/voice/devices').then((r) => r.json()).then((d) => {
      setMicDevices(d.devices || [])
      if (d.selected !== null && d.selected !== undefined) setSelectedMic(String(d.selected))
      else { const def = d.devices?.find((x) => x.recommended || x.is_default); if (def) setSelectedMic(String(def.index)) }
    }).catch(() => {})
    fetch('/api/lexi/profile').then((r) => r.json()).then((d) => setProfile(d.profile)).catch(() => {})
    fetch('/api/cards').then((r) => {
      if (!r.ok) throw new Error('backend update required')
      return r.json()
    }).then((d) => {
      if (d.api_version < 2 || !d.features?.dictation_auto_send || !d.features?.expanded_voice_phrases) {
        throw new Error('backend update required')
      }
      setCardsCatalog(d.cards || [])
    }).catch(() => {
      setNotice('Backend update required: run .\\launch_lexi_app.ps1 from E:\\ANTIGRAVITY\\VIT HACKATHON to restart the matching LEXI server, then refresh this app.')
    })
    fetch('/api/voice/status').then((r) => r.json()).then((d) => setAsrInfo(d.asr)).catch(() => {})
    fetch('/api/health').then((r) => r.json()).then((d) => {
      if (d?.cloud_demo) {
        setCloudDemo(true)
        setStageMode('arena')
      }
    }).catch(() => {})
    const poll = () => fetch('/api/diagnostics/stream').then((r) => r.json()).then((d) => {
      setMetrics(d)
      setFpsHistory((prev) => [...prev.slice(-29), Number(d.capture_fps || 0)])
    }).catch(() => {})
    poll()
    const id = window.setInterval(poll, 850)
    return () => window.clearInterval(id)
  }, [])

  const stopHandsFreeMic = useCallback(() => {
    micStartGenerationRef.current += 1
    setHandsFreeOn(false)
    window.localStorage.setItem('lexi.voiceEnabled', 'false')
    setMicConnecting(false)
    backpressureWarnedRef.current = false
    silentTicksRef.current = 0
    if (micWsRef.current) { try { micWsRef.current.close() } catch { /* ignore */ } micWsRef.current = null }
    if (audioStreamRef.current) { audioStreamRef.current.getTracks().forEach((t) => t.stop()); audioStreamRef.current = null }
    if (audioCtxRef.current) { try { audioCtxRef.current.close() } catch { /* ignore */ } audioCtxRef.current = null }
    setTranscript((t) => ({ ...t, speech_active: false, audio_level: 0 }))
  }, [])

  const startHandsFreeMic = useCallback(async (overrideDeviceId = null) => {
    autoMicStartRef.current = true
    stopHandsFreeMic()
    const generation = ++micStartGenerationRef.current
    setMicConnecting(true)
    setVoiceErr('')
    setTranscript({ raw_text: '', consumed_len: 0, audio_level: 0, speech_active: false })
    try {
      const devId = overrideDeviceId !== null ? overrideDeviceId : selectedBrowserMic
      const audioConstraints = {
          // Gaming headsets already isolate playback acoustically; browser AEC
          // can aggressively gate Bluetooth speech and clip the first word.
          echoCancellation: false,
          // Browser noise suppression can erase quiet consonants on Bluetooth HFP.
          // The speech gate and Whisper VAD handle noise downstream instead.
          noiseSuppression: false,
          autoGainControl: true,
          channelCount: 1,
          ...(devId ? { deviceId: { ideal: devId } } : {}),
      }
      let stream = await navigator.mediaDevices.getUserMedia({ audio: audioConstraints })
      if (generation !== micStartGenerationRef.current) { stream.getTracks().forEach((track) => track.stop()); return }
      let refreshedDevices = []
      try {
        refreshedDevices = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === 'audioinput')
        if (refreshedDevices.length) setBrowserMics(refreshedDevices)
      } catch { /* use the stream already opened */ }
      // Device labels are often hidden until microphone permission is granted.
      // Prefer the user's OnePlus Buds when labels become available after permission.
      const preferred = !devId && refreshedDevices.find((device) => /^Headset \(OnePlus Buds/i.test(device.label))
      if (preferred) {
        setSelectedBrowserMic(preferred.deviceId)
        window.localStorage.setItem('lexi.browserMic', preferred.deviceId)
        const activeId = stream.getAudioTracks()[0]?.getSettings?.().deviceId
        if (activeId !== preferred.deviceId) {
          stream.getTracks().forEach((track) => track.stop())
          try {
            stream = await navigator.mediaDevices.getUserMedia({
              audio: { ...audioConstraints, deviceId: { exact: preferred.deviceId } },
            })
            if (generation !== micStartGenerationRef.current) { stream.getTracks().forEach((track) => track.stop()); return }
          } catch {
            stream = await navigator.mediaDevices.getUserMedia({ audio: audioConstraints })
            setSelectedBrowserMic('')
          }
        }
      }
      if (generation !== micStartGenerationRef.current) { stream.getTracks().forEach((track) => track.stop()); return }
      audioStreamRef.current = stream

      const scheme = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const ws = new WebSocket(`${scheme}//${window.location.host}/ws/mic-stream`)
      ws.binaryType = 'arraybuffer'
      micWsRef.current = ws

      const Ctx = window.AudioContext || window.webkitAudioContext
      const ctx = new Ctx()
      await ctx.resume()
      audioCtxRef.current = ctx
      const src = ctx.createMediaStreamSource(stream)
      const hp = ctx.createBiquadFilter()
      hp.type = 'highpass'
      hp.frequency.value = 100
      const lp = ctx.createBiquadFilter()
      lp.type = 'lowpass'
      lp.frequency.value = 7200
      const proc = ctx.createScriptProcessor(2048, 1, 1)
      const silentOutput = ctx.createGain()
      silentOutput.gain.value = 0

      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data)
          if (msg.text) setTranscript((t) => ({ ...t, raw_text: msg.text }))
        } catch { /* ignore */ }
      }
      ws.onopen = () => {
        if (micWsRef.current === ws) { setMicConnecting(false); setHandsFreeOn(true); window.localStorage.setItem('lexi.voiceEnabled', 'true') }
      }
      ws.onerror = () => setVoiceErr('LEXI voice stream connection failed. Check that the updated backend is running, then toggle Listening again.')
      ws.onclose = () => {
        if (micWsRef.current === ws) {
          setHandsFreeOn(false)
          window.localStorage.setItem('lexi.voiceEnabled', 'false')
          setMicConnecting(false)
          setVoiceErr('LEXI voice stream disconnected. Toggle Listening to reconnect.')
        }
      }

      proc.onaudioprocess = (ev) => {
        const ch = ev.inputBuffer.getChannelData(0)
        let sum = 0
        let peak = 0
        for (let i = 0; i < ch.length; i += 1) {
          const v = ch[i]
          sum += v * v
          if (Math.abs(v) > peak) peak = Math.abs(v)
        }
        const rms = Math.sqrt(sum / ch.length)
        if (peak < 0.0003) {
          silentTicksRef.current += 1
          if (silentTicksRef.current === 35) {
            setVoiceErr('Selected mic is outputting 0% silence (hardware muted). Pick your active headset/mic in the dropdown!')
          }
        } else {
          silentTicksRef.current = 0
          setVoiceErr((prev) => (prev.includes('0% silence') ? '' : prev))
        }
        setTranscript((t) => ({ ...t, audio_level: Math.min(1, rms * 18), speech_active: rms > 0.0045 }))
        if (ws.readyState === WebSocket.OPEN && ws.bufferedAmount < 48_000) {
          ws.send(downsampleFloatTo16kPcm(ch, ctx.sampleRate))
          if (backpressureWarnedRef.current) {
            backpressureWarnedRef.current = false
            setVoiceErr((prev) => prev.startsWith('Voice input is catching up') ? '' : prev)
          }
        } else if (ws.readyState === WebSocket.OPEN && !backpressureWarnedRef.current) {
          backpressureWarnedRef.current = true
          setVoiceErr('Voice input is catching up; trimming buffered audio to keep commands responsive.')
        }
      }
      src.connect(hp); hp.connect(lp); lp.connect(proc); proc.connect(silentOutput); silentOutput.connect(ctx.destination)
    } catch (e) {
      if (generation !== micStartGenerationRef.current) return
      setMicConnecting(false)
      window.localStorage.setItem('lexi.voiceEnabled', 'false')
      setVoiceErr(`Mic permission blocked: ${e.message}`)
      stopHandsFreeMic()
    }
  }, [selectedBrowserMic, stopHandsFreeMic])

  useEffect(() => {
    if (!handsFreeOn || autoMicStartRef.current || micWsRef.current || micConnecting) return
    autoMicStartRef.current = true
    startHandsFreeMic()
    return () => { autoMicStartRef.current = false }
  }, [handsFreeOn])

  useEffect(() => () => stopHandsFreeMic(), [stopHandsFreeMic])

  const sendCommand = async (text, key = '') => {
    if (!text.trim()) return
    setFlashKey(key || text)
    const d = await request('/api/command/text', { text: text.trim(), is_final: true, asr_ms: 0, bypass_wake: true })
    if (d?.ai_reply) setAiReply(d.ai_reply)
    window.setTimeout(() => setFlashKey(''), 900)
  }

  const updateCommandText = (value) => {
    setManualText(value)
    if (!dictationAutoRef.current) { setDictationHint(''); return }
    window.clearTimeout(dictationTimerRef.current)
    if (!value.trim()) return
    setDictationHint('Windows dictation active · auto-processing after you pause…')
    // Windows Voice Typing inserts text in bursts. Leave enough quiet time for
    // the next location/action words to arrive before treating the utterance as done.
    dictationTimerRef.current = window.setTimeout(async () => {
      const result = await request('/api/command/dictation', { text: value.trim(), is_final: true, bypass_wake: true })
      setManualText((current) => current === value ? '' : current)
      const executed = result?.events?.some((event) => event.status === 'executed' || event.status === 'queued')
      setDictationHint(executed ? 'Command processed automatically.' : 'No command matched that phrase; nothing was sent.')
    }, 1250)
  }

  const assignHandCard = async (slot, cardName) => {
    const d = await request('/api/hand/slot', { slot, card_name: cardName || null })
    if (d?.ok === false) setNotice(d.error || 'Could not update hand card')
    else setNotice(cardName ? `Hand slot ${slot + 1} identified as ${cardName}` : `Hand slot ${slot + 1} cleared`)
  }

  const placeSelectedCard = async (nx, ny) => {
    if (selectedHandSlot === null) return
    if (nx < 0.07 || nx > 0.93 || ny < 0.425 || ny > 0.74) {
      setNotice('Choose a spot on your half of the arena, below the river.')
      return
    }
    const tileX = ((nx - 0.07) / 0.86) * 18
    const tileY = ((ny - 0.11) / 0.63) * 32
    const d = await request('/api/game/play-at', {
      slot: selectedHandSlot,
      tile_x: Number(Math.max(0, Math.min(18, tileX)).toFixed(2)),
      tile_y: Number(Math.max(16, Math.min(32, tileY)).toFixed(2)),
    })
    if (d?.ok) { setSelectedHandSlot(null); setNotice('Placement sent to phone') }
    else setNotice(d?.error || 'Placement did not reach the phone')
  }

  const placeArenaCard = async (slot, tileX, tileY) => {
    const d = await request('/api/arena/play-at', { slot, tile_x: Number(tileX.toFixed(2)), tile_y: Number(tileY.toFixed(2)) })
    if (d?.ok) { setSelectedHandSlot(null); setNotice('Sandbox placement sent') }
    else setNotice(d?.error || 'Sandbox placement was not accepted')
  }

  const prepareWindowsDictation = () => {
    const next = !dictationAutoRef.current
    dictationAutoRef.current = next
    window.localStorage.setItem('lexi.dictationAutoSend', String(next))
    setDictationAutoSend(next)
    window.clearTimeout(dictationTimerRef.current)
    if (next) {
      dictationRestoreMicRef.current = voiceMode === 'stream_voice' && handsFreeOn
        if (handsFreeOn) stopHandsFreeMic()
      commandInputRef.current?.focus()
      setDictationHint('Auto-send is on. Press Win+H and speak; LEXI pauses its mic to prevent competing recognizers. The phrase runs after a short pause.')
    } else {
      setDictationHint('Auto-send is off. Typed commands use Enter or the send button.')
      if (dictationRestoreMicRef.current && voiceMode === 'stream_voice') startHandsFreeMic()
      dictationRestoreMicRef.current = false
    }
  }

  useEffect(() => () => window.clearTimeout(dictationTimerRef.current), [])

  const connectPhone = async () => {
    setConnectBusy(true)
    const d = await request('/api/scrcpy/launch')
    setConnectBusy(false)
    if (d?.device) {
      setStageMode('phone')
      window.setTimeout(async () => {
        const cal = await request('/api/calibration/auto-scrcpy')
        if (cal?.ok) setCalPreview(await request('/api/calibration/preview', null, 'GET'))
      }, 1000)
    }
  }

  const isVoiceArmed = voiceMode === 'stream_voice' ? handsFreeOn : voice.armed

  const toggleVoice = async () => {
    if (voiceMode === 'stream_voice') {
      if (handsFreeOn) { window.localStorage.setItem('lexi.voiceEnabled', 'false'); stopHandsFreeMic() }
      else {
        window.localStorage.setItem('lexi.voiceEnabled', 'true')
        autoMicStartRef.current = false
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

  const changeVoiceMode = async (next) => {
    const was = isVoiceArmed
    stopHandsFreeMic()
    if (voice.armed) await request('/api/voice/arm', { armed: false })
    setVoiceMode(next)
    setVoiceErr('')
    if (next === 'stream_voice') { if (was) startHandsFreeMic() }
    else {
      await request('/api/voice/engine', { engine: next })
      if (was) {
        const d = await request('/api/voice/arm', { armed: true })
        if (d) setVoice((v) => ({ ...v, armed: d.armed, engine: d.engine, error: d.error }))
      }
    }
  }

  const toggleArena = async (active) => {
    const d = await request('/api/arena/toggle', { active })
    if (d?.arena) setArena(d.arena)
    if (d?.mode) setGameState((s) => (s ? { ...s, mode: d.mode } : s))
    if (active) setStageMode('arena')
  }
  const toggleAutoPlay = async (auto_play) => { const d = await request('/api/arena/autoplay', { auto_play }); if (d?.arena) setArena(d.arena) }
  const resetArena = async () => { const d = await request('/api/arena/reset'); if (d?.arena) setArena(d.arena) }
  const spawnWave = async () => { const d = await request('/api/arena/wave', {}); if (d?.arena) setArena(d.arena) }
  const runMicTest = async () => {
    const restoreLiveMic = handsFreeOn && !dictationAutoRef.current
    if (handsFreeOn) stopHandsFreeMic()
    setMicTestBusy(true)
    setMicTestRes(null)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: true,
          ...(selectedBrowserMic ? { deviceId: { ideal: selectedBrowserMic } } : {}),
        },
      })
      const Ctx = window.AudioContext || window.webkitAudioContext
      const ctx = new Ctx()
      await ctx.resume()
      const src = ctx.createMediaStreamSource(stream)
      const proc = ctx.createScriptProcessor(2048, 1, 1)
      const silentOutput = ctx.createGain()
      silentOutput.gain.value = 0
      const chunks = []
      proc.onaudioprocess = (ev) => chunks.push(new Float32Array(ev.inputBuffer.getChannelData(0)))
      src.connect(proc); proc.connect(silentOutput); silentOutput.connect(ctx.destination)
      await new Promise((r) => window.setTimeout(r, 2200))
      stream.getTracks().forEach((t) => t.stop())
      try { await ctx.close() } catch { /* ignore */ }
      let len = 0
      for (const c of chunks) len += c.length
      const merged = new Float32Array(len)
      let off = 0
      for (const c of chunks) { merged.set(c, off); off += c.length }
      const pcm = downsampleFloatTo16kPcm(merged, ctx.sampleRate)
      const res = await fetch('/api/voice/test-wav', {
        method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream' },
        body: pcm,
      })
      const d = await res.json()
      setMicTestRes(d)
      fetch('/api/voice/status').then((r) => r.json()).then((s) => setAsrInfo(s.asr)).catch(() => {})
    } catch (e) {
      setMicTestRes({ ok: false, error: e.message })
    } finally {
      setMicTestBusy(false)
      if (restoreLiveMic) {
        window.localStorage.setItem('lexi.voiceEnabled', 'true')
        startHandsFreeMic()
      }
    }
  }

  const scanAccount = async () => { setScanBusy(true); const d = await request('/api/lexi/scan-account'); if (d?.ok) setProfile(d.profile); setScanBusy(false) }
  const getCoach = async () => { setCoachBusy(true); setCoach(await request('/api/coach/report')); setCoachBusy(false) }
  const toggleWake = async () => { const d = await request('/api/lexi/wake', { require_wake_word: !voice.require_wake_word, awake: voice.require_wake_word }); if (d) setVoice((v) => ({ ...v, ...d })) }
  const reportRendered = useCallback(() => setVideoLive(true), [])
  const reportVideoConn = useCallback((c) => { if (!c) setVideoLive(false) }, [])

  useEffect(() => {
    if (!events.length) return
    setLatencyHistory(events.slice(0, 20).reverse().map((e) => Number(e.latency?.total_ms ?? 0)))
  }, [events])

  // Symmetric glowing voice waveform bars (matching target mockup!)
  const waveBars = useMemo(() => {
    const lvl = Math.max(0.06, Math.min(1, transcript.audio_level || 0))
    return Array.from({ length: 27 }, (_, i) => {
      const dist = 1 - Math.abs(i - 13) / 13.5
      const osc = 0.55 + 0.45 * Math.sin(i * 1.15 + lvl * 16)
      const px = isVoiceArmed
        ? Math.max(5, Math.min(44, Math.round((transcript.speech_active ? lvl * 48 : 8 + lvl * 18) * (0.35 + 0.65 * dist) * osc)))
        : Math.max(4, Math.round(7 * (0.4 + 0.6 * dist)))
      return px
    })
  }, [isVoiceArmed, transcript.audio_level, transcript.speech_active])

  const latestExec = useMemo(() => events.find((e) => e.status === 'executed') || null, [events])
  const accuracyPct = useMemo(() => {
    if (!events.length) return 0
    const good = events.filter((e) => e.status === 'executed').length
    return Math.round((good / events.length) * 100)
  }, [events])
  const avgSec = useMemo(() => {
    if (!latestExec) return '—'
    return (Number(latestExec.latency?.total_ms || 0) / 1000).toFixed(2)
  }, [latestExec])

  const dynamicInsight = useMemo(() => {
    if (aiReply) return aiReply
    if (arena?.active && arena.ai_thought) return arena.ai_thought
    if (gameState?.mode === 'scrcpy_adb' && gameState?.screen_context !== 'battle' && !arena?.active) {
      return `Phone screen: ${String(gameState?.screen_context || 'home').toUpperCase()}. LEXI is waiting for a voice command.`
    }
    if (gameState?.mode === 'scrcpy_adb' && gameState?.hand?.some((slot) => slot.card_name === 'Unknown')) {
      return 'Card art is uncertain. Tap a numbered hand slot or say “play slot two at left bridge”; LEXI will use the selected slot without guessing its card name.'
    }
    if (gameState?.threat?.lane && gameState.threat.lane !== 'none') {
      return `Incoming ${gameState.threat.lane} lane pressure detected. Say "defend ${gameState.threat.lane}" or drop a building in the middle to pull.`
    }
    if (latestExec) {
      return `Executed ${latestExec.card_name} → ${latestExec.zone} in ${latestExec.latency?.total_ms ?? 0} ms. Mid-sentence chaining is armed for follow-up combos.`
    }
    return videoLive ? 'Phone connected. Start live voice control or enter a command to begin.' : 'Waiting for a real phone frame. Connect or wake the OnePlus device to begin.'
  }, [aiReply, arena, gameState, latestExec, videoLive])

  const transcriptDone = transcript.raw_text.slice(0, transcript.consumed_len || 0)
  const transcriptPending = transcript.raw_text.slice(transcript.consumed_len || 0)
  const activeVoiceErr = voiceMode === 'stream_voice' ? voiceErr : voice.error
  const elixirVal = Number(gameState?.elixir ?? 8.0)

  return (
    <div className="lexi-app">
      <a className="skip-link" href="#top">Skip to main content</a>
      <header className="lexi-topbar" role="banner">
        <a className="lexi-brand" href="#top" aria-label="LEXI Home — Live Battle" onClick={(e) => { e.preventDefault(); setNav('battle') }}>
          <span className="lexi-logo" aria-hidden="true"><Zap size={18} fill="currentColor" /></span>
          <span><strong>LEXI</strong><small>AI Gaming Controller</small></span>
        </a>

        <nav className="lexi-topnav" aria-label="Primary navigation" role="tablist">
          <button type="button" role="tab" aria-selected={nav === 'battle'} className={nav === 'battle' ? 'active' : ''} onClick={() => setNav('battle')}><Swords size={14} aria-hidden="true" /> Battle</button>
          <button type="button" role="tab" aria-selected={nav === 'commands'} className={nav === 'commands' ? 'active' : ''} onClick={() => setNav('commands')}><Layers size={14} aria-hidden="true" /> Commands</button>
          <button type="button" role="tab" aria-selected={nav === 'tactics'} className={nav === 'tactics' ? 'active' : ''} onClick={() => setNav('tactics')}><Layers size={14} aria-hidden="true" /> Strategy</button>
          <button type="button" role="tab" aria-selected={nav === 'voice'} className={nav === 'voice' ? 'active' : ''} onClick={() => setNav('voice')}><Mic size={14} aria-hidden="true" /> Voice</button>
          <button type="button" role="tab" aria-selected={nav === 'analytics'} className={nav === 'analytics' ? 'active' : ''} onClick={() => setNav('analytics')}><BarChart3 size={14} aria-hidden="true" /> Analytics</button>
          <button type="button" role="tab" aria-selected={nav === 'profiles'} className={nav === 'profiles' ? 'active' : ''} onClick={() => setNav('profiles')}><User size={14} aria-hidden="true" /> Profiles</button>
          <button type="button" role="tab" aria-selected={nav === 'settings'} className={nav === 'settings' ? 'active' : ''} onClick={() => setNav('settings')}><Settings size={14} aria-hidden="true" /> Settings</button>
        </nav>

        <div className="lexi-top-right">
          <button type="button" className="btn btn-icon" aria-label={talkBack ? 'Mute talk-back voice' : 'Enable talk-back voice'} aria-pressed={talkBack} title={talkBack ? 'Talk-back voice ON' : 'Talk-back voice muted'} onClick={() => setTalkBack((v) => !v)}>
            {talkBack ? <Volume2 size={15} aria-hidden="true" /> : <VolumeX size={15} aria-hidden="true" />}
          </button>
          <button type="button" className="device-pill" aria-label={gameState?.adb_connected ? 'Android device connected via ADB' : 'Connect Android device over ADB'} aria-busy={connectBusy} onClick={connectPhone} disabled={connectBusy}>
            <span className={`dot ${gameState?.adb_connected ? 'live' : ''}`} aria-hidden="true" />
            <span>
              <strong>{gameState?.adb_connected ? 'Device Connected' : 'Connect Android'}</strong>
              <small>{gameState?.adb_device ? `${gameState.adb_device} · ADB` : (wsConnected ? 'Click to link ADB' : 'Backend offline')}</small>
            </span>
          </button>
        </div>
      </header>

      <div className="lexi-body">
        <aside className="lexi-sidebar" aria-label="System pipeline and live game objects">
          {nav === 'battle' ? <>
            <section className="pipeline-panel">
              <h2>System Pipeline</h2>
              {[
                ['Audio Capture', handsFreeOn || voice.armed ? 'Live' : 'Standby', <Mic size={15} />],
                ['Speech Recognition', asrInfo?.device && asrInfo.device !== 'unloaded' ? asrInfo.device : 'Local engine ready', <Activity size={15} />],
                ['Intent Parser', 'Incremental commands', <Layers size={15} />],
                ['Game State (Vision)', `${Math.round(metrics.capture_fps || 0)} FPS · ${metrics.capture_backend || 'waiting'}`, <ScanLine size={15} />],
                ['Action Executor', gameState?.adb_connected ? 'ADB input ready' : 'Device not connected', <Gamepad2 size={15} />],
              ].map(([name, detail, icon], i) => <div className="pipeline-step" key={name}>
                <span className={`pipeline-node ${i < 3 && (handsFreeOn || voice.armed) ? 'on' : ''}`} />
                <span className="pipeline-icon">{icon}</span><span><b>{name}</b><small>{detail}</small></span>
              </div>)}
            </section>
            <section className="objects-panel">
              <h2>Game Objects <small>(Live)</small></h2>
              <div>Hand <b>{gameState?.hand?.length || 0}</b></div>
              <div>Elixir bar <b>{gameState?.mode === 'scrcpy_adb' && gameState?.screen_context !== 'battle' ? '—' : `${elixirVal.toFixed(1)} / 10`}</b></div>
              <div>Crowns &amp; towers <b>{gameState?.screen_context === 'battle' ? 'Tracking' : 'Waiting'}</b></div>
              <div>Arena grid <b>{arena?.active ? 'Sandbox' : 'Live view'}</b></div>
              <div>Detected troops <b>{arena?.units?.length ?? '—'}</b></div>
            </section>
          </> : <>
            <div className="side-nav">
              <button className={nav === 'battle' ? 'active' : ''} onClick={() => setNav('battle')}><Gamepad2 size={15} /> Live Battle</button>
              <button className={nav === 'commands' ? 'active' : ''} onClick={() => setNav('commands')}><Layers size={15} /> Command Builder</button>
              <button className={nav === 'tactics' ? 'active' : ''} onClick={() => setNav('tactics')}><Activity size={15} /> Tactics Lab</button>
              <button className={nav === 'voice' ? 'active' : ''} onClick={() => setNav('voice')}><Mic size={15} /> Voice Training</button>
              <button className={nav === 'profiles' ? 'active' : ''} onClick={() => setNav('profiles')}><User size={15} /> Profiles</button>
            </div>
            <div className="game-badge">
              <span className="game-crown"><Crown size={16} /></span>
              <span><strong>Clash Royale</strong><small>{wsConnected ? 'Active' : 'Offline'}</small></span>
            </div>
          </>}
        </aside>

        <main className="lexi-main" id="top">
          {cloudDemo && (
            <div style={{
              background: 'linear-gradient(135deg, rgba(16, 185, 129, 0.14), rgba(99, 102, 241, 0.14))',
              border: '1px solid rgba(103, 227, 176, 0.42)',
              borderRadius: 12,
              padding: '12px 16px',
              marginBottom: 14,
              display: 'flex',
              flexWrap: 'wrap',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 10,
              fontSize: 13,
              lineHeight: 1.5,
            }}>
              <div style={{ maxWidth: 820 }}>
                <strong style={{ color: '#67e3b0', display: 'block', marginBottom: 2 }}>
                  LIVE CLOUD DEMO — Real LEXI FastAPI Engine + Interactive 18×32 Arena Sandbox
                </strong>
                <span style={{ color: '#cbd5e1' }}>
                  Test real incremental command parsing, elixir queueing, tactics, and custom macros right here (try typing <code>deploy giant left bridge and then defend right tower</code>).{' '}
                  <strong style={{ color: '#f8fafc' }}>Physical Android phone control runs locally on Windows</strong> because it needs a USB-connected Android phone (USB Debugging), <code>adb</code>, <code>scrcpy</code>, Windows DXGI capture (<code>dxcam</code>), local Faster-Whisper/Vosk mic, and optional <code>GEMINI_API_KEY</code> via <code>.\launch_lexi_app.ps1</code>.
                </span>
              </div>
              <a
                href="https://github.com/Hxrsh-ops/clash-of-commits-royale-voice"
                target="_blank"
                rel="noreferrer"
                className="btn btn-primary btn-sm"
                style={{ textDecoration: 'none', whiteSpace: 'nowrap' }}
              >
                GitHub Setup Guide
              </a>
            </div>
          )}
          {notice && <div className="error-box" role="alert" aria-live="assertive">{notice}</div>}

          {nav === 'battle' && (
            <>
              <div className="battle-header">
                <div className="battle-title">
                  <h1>Live Battle</h1>
            <span className={`live-chip ${videoLive && stageMode === 'phone' ? '' : 'standby'}`} role="status" aria-live="polite"><span className={`dot ${videoLive && stageMode === 'phone' ? 'live' : ''}`} aria-hidden="true" /> {stageMode === 'arena' ? 'SIMULATION · NOT PHONE' : videoLive ? 'PHONE FRAME RECEIVED' : 'WAITING FOR PHONE FRAME'}</span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  <div className="stage-switch" role="group" aria-label="Stage view mode">
                    <button type="button" aria-pressed={stageMode === 'phone'} className={stageMode === 'phone' ? 'active' : ''} onClick={() => { setStageMode('phone'); if (arena?.active || gameState?.mode !== 'scrcpy_adb') toggleArena(false) }}>Phone Mirror</button>
                    <button type="button" aria-pressed={stageMode === 'arena'} className={stageMode === 'arena' ? 'active' : ''} onClick={() => { setStageMode('arena'); if (!arena?.active) toggleArena(true) }}>Sandbox</button>
                  </div>
                </div>
              </div>

              <div className="battle-grid">
                {/* Column 1: Live Phone Mirror OR Direct-Engine Arena Sandbox */}
                <div className="phone-stage">
                  {stageMode === 'phone' ? (
                    <>
                      <LivePhoneCanvas onRendered={reportRendered} onConnection={reportVideoConn} onTargetClick={placeSelectedCard} placementArmed={selectedHandSlot !== null} />
                      {selectedHandSlot !== null && gameState?.screen_context === 'battle' && (
                        <div className="placement-hint">Slot {selectedHandSlot + 1} selected · click your half below the river</div>
                      )}
                      {!videoLive && (
                        <div className="phone-empty">
                          <Smartphone size={28} color="#a78bfa" />
                          <strong>Waiting for the OnePlus screen</strong>
                          <p>Start scrcpy to send phone frames to LEXI. The sandbox is practice only and cannot control the game.</p>
                          <div style={{ display: 'flex', gap: 8 }}>
                            <button className="btn btn-primary btn-sm" onClick={connectPhone}>Launch scrcpy</button>
                            <button className="btn btn-sm" onClick={() => { setStageMode('arena'); toggleArena(true) }}>Open practice sandbox</button>
                          </div>
                        </div>
                      )}
                      {latestExec && (
                        <div className="stage-toast">
                          <strong>{latestExec.card_name} → {latestExec.zone}</strong>
                          <span>{latestExec.latency?.total_ms ?? 0} ms</span>
                        </div>
                      )}
                    </>
                  ) : (
                    <ArenaCanvas
                      arena={arena}
                      gameState={gameState}
                      onToggleArena={toggleArena}
                      onToggleAutoPlay={toggleAutoPlay}
                      onReset={resetArena}
                      onWave={spawnWave}
                      onSelectSlot={(slot) => setSelectedHandSlot((current) => current === slot ? null : slot)}
                      onPlaceAt={placeArenaCard}
                      selectedSlot={selectedHandSlot}
                    />
                  )}
                </div>

                {/* Column 2: Game State, Your Hand, Lexi Perception */}
                <div className="mid-col">
                  <div className="glass-card">
                    <div className="card-head">
                      <div>
                        <h3>Game State</h3>
                        <span className="card-sub">Real-time detection</span>
                      </div>
                      <span className="q-icon done"><Check size={12} /></span>
                    </div>
                    <div className="elixir-row">
                      <span style={{ display: 'flex', alignItems: 'center', gap: 6, color: '#d8b4fe' }}><Flame size={14} /> Elixir</span>
                      {gameState?.mode === 'scrcpy_adb' && gameState?.screen_context !== 'battle' ? (
                        <strong>Standby <span>({String(gameState?.screen_context || 'menu').toUpperCase()})</span></strong>
                      ) : (
                        <strong>{elixirVal.toFixed(1)} <span>/ 10</span></strong>
                      )}
                    </div>
                    <div
                      className="elixir-bar"
                      role="progressbar"
                      aria-label="Current Elixir"
                      aria-valuemin={0}
                      aria-valuemax={10}
                      aria-valuenow={Number(elixirVal.toFixed(1))}
                    ><i style={{ width: `${gameState?.mode === 'scrcpy_adb' && gameState?.screen_context !== 'battle' ? 0 : Math.min(100, elixirVal * 10)}%` }} /></div>
                  </div>

                  <div className="glass-card">
                    <div className="card-head">
                      <h3>Your Hand</h3>
                      <span className="card-sub">Select card, then choose position</span>
                    </div>
                    <div className="hand-grid">
                      {(gameState?.hand || []).slice(0, 4).map((slot) => (
                        (() => {
                          const known = slot.card_name && slot.card_name !== 'Unknown' && Number(slot.confidence || 0) >= 0.45
                          const phoneBattle = gameState?.mode === 'scrcpy_adb' && gameState?.screen_context === 'battle'
                          const canSelect = phoneBattle || (gameState?.mode === 'simulation' && Boolean(arena?.active))
                          return <div className="hand-slot-wrap" key={slot.slot}>
                            <button
                              type="button"
                              className={`hand-slot ${known ? '' : 'unknown'} ${selectedHandSlot === slot.slot ? 'selected' : ''}`}
                              title={`Select slot ${slot.slot + 1}, then click a position on your half of the arena`}
                              disabled={!canSelect}
                              onClick={() => setSelectedHandSlot((current) => current === slot.slot ? null : slot.slot)}
                            >
                              {known
                                ? <img src={`/static/cards/${encodeURIComponent(slot.card_name)}.png`} alt={slot.card_name} onError={(e) => { e.currentTarget.style.visibility = 'hidden' }} />
                                : <span className="slot-unknown"><b>{slot.slot + 1}</b><small>Slot</small></span>}
                              <span className="slot-cost">{known ? slot.elixir_cost : '—'}</span>
                            </button>
                            {phoneBattle && <select aria-label={`Identify card in hand slot ${slot.slot + 1}`} value={known ? slot.card_name : ''} onChange={(e) => assignHandCard(slot.slot, e.target.value)}>
                              <option value="">Identify card…</option>
                              {cardsCatalog.map((card) => <option key={card.name} value={card.name}>{card.name}</option>)}
                            </select>}
                          </div>
                        })()
                      ))}
                    </div>
                    {gameState?.mode === 'scrcpy_adb' && gameState?.screen_context === 'battle' && (gameState?.hand || []).some((s) => s.card_name === 'Unknown') && (
                      <div className="hand-scan-note">Identify the four current cards here if art scanning is uncertain. Then use “barrel right tower”, “gang left bridge”, or “king defend right”. A card click selects only; click your side of the arena to place.</div>
                    )}
                  </div>

                  <div className="glass-card" style={{ flex: 1 }}>
                    <div className="card-head">
                      <h3>Lexi Perception</h3>
                    </div>
                    <div className="perception-list">
                      <div className="perc-item">
                        <span>
                          <span className={`dot ${gameState?.threat?.lane && gameState.threat.lane !== 'none' ? '' : 'live'}`} style={gameState?.threat?.lane && gameState.threat.lane !== 'none' ? { background: '#f87171' } : {}} />
                          {gameState?.threat?.lane && gameState.threat.lane !== 'none' ? `Threat: ${gameState.threat.lane} lane` : 'No immediate threat'}
                        </span>
                      </div>
                      <div className="perc-item">
                        <span><Shield size={13} color="#a78bfa" /> Enemy elixir (est.)</span>
                        <b>{gameState?.mode === 'scrcpy_adb' && gameState?.screen_context !== 'battle' && !arena?.active ? 'Standby' : `${Math.max(1, Math.min(10, Math.round(elixirVal)) - 1)}–${Math.min(10, Math.round(elixirVal) + 1)}`}</b>
                      </div>
                      <div className="perc-item">
                        <span><Clock size={13} color="#a78bfa" /> Context</span>
                        <b>{arena?.active ? 'Arena Sandbox' : String(gameState?.screen_context || 'home').toUpperCase()}</b>
                      </div>
                      <div className="perc-item">
                        <span><Activity size={13} color="#34d399" /> Capture</span>
                        <b>{Math.round(metrics.capture_fps || 0)} FPS</b>
                      </div>
                    </div>
                  </div>
                </div>

                {/* Column 3: Voice Command, Action Queue, LEXI Insights, 3 KPI Cards */}
                <div className="right-col">
                  <div className="glass-card">
                    <div className="card-head">
                      <h3><Mic size={15} color="#34d399" /> Live Voice Control</h3>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                        <span className={`voice-status-text ${isVoiceArmed || micConnecting ? '' : 'off'}`} role="status" aria-live="polite">{micConnecting ? 'Opening microphone…' : isVoiceArmed ? (transcript.speech_active ? 'Speech detected' : 'Listening for commands') : 'Microphone off'}</span>
                        <button type="button" role="switch" aria-checked={isVoiceArmed} className={`toggle ${isVoiceArmed || micConnecting ? 'on' : ''}`} onClick={toggleVoice} aria-label={isVoiceArmed ? 'Pause microphone' : 'Start microphone'} title={isVoiceArmed ? 'Pause microphone' : 'Start live voice commands'} disabled={micConnecting}><i /></button>
                      </div>
                    </div>

                    <div className="wave-box" aria-hidden="true">
                      {waveBars.map((h, i) => (
                        <i key={i} className={isVoiceArmed && (transcript.speech_active || i % 2 === 0) ? 'active' : ''} style={{ height: `${h}px` }} />
                      ))}
                    </div>

                    <div className="quote-box" role="status" aria-live="polite" aria-atomic="true">
                      <span>
                        <span className="transcript-label">Live transcript</span>{' '}
                        “<span className="quote-done">{transcriptDone}</span>
                        {transcriptPending || (isVoiceArmed ? 'Speak a command; recognized words appear here' : 'Start the microphone to use live voice commands')}”
                      </span>
                      <span className="proc-pill">{transcript.speech_active ? 'Hearing OnePlus mic' : isVoiceArmed ? 'Mic open' : 'Mic off'}</span>
                    </div>

                    <div className="voice-controls-row">
                      <div className="select-wrap">
                        <Headphones size={13} />
                        <select
                          value={voiceMode === 'stream_voice' ? selectedBrowserMic : selectedMic}
                          onChange={(e) => {
                            if (voiceMode === 'stream_voice') { setSelectedBrowserMic(e.target.value); window.localStorage.setItem('lexi.browserMic', e.target.value); if (handsFreeOn) startHandsFreeMic(e.target.value) }
                            else { setSelectedMic(e.target.value); request('/api/voice/device', { device_index: e.target.value === '' ? null : Number(e.target.value) }) }
                          }}
                          aria-label="Microphone"
                        >
                          {voiceMode === 'stream_voice'
                            ? (
                              <>
                                <option value="">Default System Mic (Recommended)</option>
                                {browserMics.map((d, i) => <option key={d.deviceId || i} value={d.deviceId}>{d.label || `Mic ${i + 1}`}</option>)}
                              </>
                            )
                            : (micDevices.length ? micDevices.map((d) => <option key={d.index} value={d.index}>{d.name}</option>) : <option value="">Default Mic</option>)}
                        </select>
                        <ChevronDown size={12} />
                      </div>
                    </div>

                    <label className="transcript-label" htmlFor="typed-command">
                      {dictationAutoSend ? 'Windows dictation · auto-send on pause' : isVoiceArmed ? 'Live voice is automatic · optional typed command' : 'Manual command · press Enter to send'}
                    </label>
                    <form className="cmd-input-row" onSubmit={(e) => { e.preventDefault(); sendCommand(manualText, 'typed'); setManualText(''); setDictationHint('') }}>
                      <input ref={commandInputRef} id="typed-command" value={manualText} onChange={(e) => updateCommandText(e.target.value)} placeholder={dictationAutoSend ? 'Win+H phrase auto-runs after a short pause' : isVoiceArmed ? 'Voice commands execute live; e.g. play 4 on right' : 'e.g. barrel right tower · play 4 on right'} />
                      <button type="button" className={`btn btn-dictation ${dictationAutoSend ? 'active' : ''}`} onClick={prepareWindowsDictation} aria-pressed={dictationAutoSend} title={dictationAutoSend ? 'Turn off Windows dictation auto-send' : 'Arm auto-send, then start Windows Voice Typing with Win+H'}><Keyboard size={13} /><span>{dictationAutoSend ? 'Auto ON' : 'Auto-send'}</span></button>
                      {!dictationAutoSend && !isVoiceArmed && <button type="submit" className="btn btn-primary btn-icon" aria-label="Send typed command"><Send size={14} /></button>}
                    </form>
                    {dictationHint && <div className="dictation-hint">{dictationHint}</div>}
                    {activeVoiceErr && <div className="error-box">{activeVoiceErr}</div>}
                  </div>

                  <div className="glass-card">
                    <div className="card-head">
                      <h3>Action Queue</h3>
                      <span className="card-sub">{queue.length ? `${queue.length} waiting` : `${events.length} logged`}</span>
                    </div>
                    <div className="queue-list">
                      {queue.slice(0, 2).map((q, idx) => (
                        <div key={`q-${idx}`} className="queue-row">
                          <span className="q-left"><span className="q-icon wait"><Loader2 size={11} className="spin" /></span><strong>{q.card} – {q.zone}</strong></span>
                          <span className="q-status wait">Waiting for elixir</span>
                        </div>
                      ))}
                      {events.slice(0, queue.length ? 2 : 3).map((ev) => (
                        <div key={ev.event_id} className="queue-row">
                          <span className="q-left">
                            <span className={`q-icon ${ev.status === 'executed' ? 'done' : 'wait'}`}>{ev.status === 'executed' ? <Check size={11} /> : <Clock size={11} />}</span>
                            <strong>{ev.card_name} – {ev.zone}</strong>
                          </span>
                          <span className={`q-status ${ev.status === 'executed' ? 'done' : 'wait'}`}>
                            {ev.status === 'executed' ? `Executed (${((ev.latency?.total_ms || 0) / 1000).toFixed(2)}s)` : ev.reason || ev.status}
                          </span>
                        </div>
                      ))}
                      {!queue.length && !events.length && (
                        <div className="queue-row">
                          <span className="q-left"><span className="q-icon done"><Check size={11} /></span><strong>Ready for voice or click</strong></span>
                          <span className="q-status wait">Speak or enter a command</span>
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="glass-card">
                    <div className="card-head">
                      <h3><Lightbulb size={15} color="#a78bfa" /> LEXI Insights</h3>
                      <span className="live-pill-violet">Live</span>
                    </div>
                    <p className="insight-text">“{dynamicInsight}”</p>
                  </div>

                </div>
              </div>

              <section className="battle-bottom">
                <div className="bottom-panel performance-panel">
                  <h3>Performance</h3>
                  <div className="perf-values">
                    <span><small>Capture</small><b>{Number(metrics.capture_fps || 0).toFixed(0)} FPS</b></span>
                    <span><small>Voice → action</small><b>{latestExec ? `${avgSec}s` : '—'}</b></span>
                    <span><small>Decode / render</small><b>{Number(metrics.decode_ms || 0).toFixed(1)} / {Number(metrics.render_ms || 0).toFixed(1)} ms</b></span>
                    <span><small>Capture / encode</small><b>{Number(metrics.capture_ms || 0).toFixed(1)} / {Number(metrics.encode_ms || 0).toFixed(1)} ms</b></span>
                  </div>
                  <Sparkline data={fpsHistory} maxVal={Math.max(60, Number(metrics.configured_capture_ceiling_fps || 60))} color="#a78bfa" label="Measured capture FPS" />
                </div>
                <div className="bottom-panel log-panel">
                  <h3>Event Log <span>{events.length} events</span></h3>
                  {events.slice(0, 4).map((ev) => <div className="log-line" key={ev.event_id}>
                    <time>{new Date(ev.timestamp || Date.now()).toLocaleTimeString()}</time><b>{ev.status}</b><span>{ev.card_name} → {ev.zone}</span><small>{ev.latency?.total_ms ?? '—'} ms</small>
                  </div>)}
                  {!events.length && <p className="log-empty">Commands and device actions will appear here.</p>}
                </div>
                <div className="bottom-panel control-panel">
                  <h3>Controls</h3>
                  <div className="control-actions">
                    <button onClick={toggleVoice}><Mic size={15} />{isVoiceArmed ? 'Pause Voice' : 'Resume Voice'}</button>
                    <button onClick={() => request('/api/command/text', { text: 'cancel queue', is_final: true, bypass_wake: true })}><Shield size={15} />Stop Queue</button>
                    <button onClick={() => setTalkBack((v) => !v)}>{talkBack ? <VolumeX size={15} /> : <Volume2 size={15} />}{talkBack ? 'Mute Feedback' : 'Enable Feedback'}</button>
                  </div>
                </div>
              </section>
            </>
          )}

          {nav === 'commands' && (
            <CommandBuilder
              onSendCommand={sendCommand}
              flashKey={flashKey}
            />
          )}

          {nav === 'tactics' && (
              <div className="sub-grid simulation-page">
              <div className="glass-card">
                <div className="simulation-notice"><b>LOCAL SIMULATION</b><span>This practice arena is generated by LEXI. It is not Clash Royale and does not send actions to your OnePlus phone.</span></div>
                <div className="card-head"><h3><Bot size={15} color="#a78bfa" /> Sandbox &amp; Strategy Lab</h3></div>
                <ArenaCanvas
                  arena={arena}
                  gameState={gameState}
                  onToggleArena={toggleArena}
                  onToggleAutoPlay={toggleAutoPlay}
                  onReset={resetArena}
                  onWave={spawnWave}
                  onSelectSlot={(slot) => setSelectedHandSlot((current) => current === slot ? null : slot)}
                  onPlaceAt={placeArenaCard}
                  selectedSlot={selectedHandSlot}
                />
              </div>
              <div className="glass-card">
                <div className="card-head"><h3><Sparkles size={15} color="#34d399" /> Match Speed &amp; Strategy</h3></div>
                <div className="quick-grid">
                  {[['1x Standard', 'standard_1v1'], ['2x Double Elixir', 'double_elixir'], ['3x Triple Elixir', 'triple_elixir']].map(([label, mode]) => (
                    <button key={mode} className={`quick-btn ${gameState?.game_mode === mode ? 'ok' : ''}`} onClick={() => request('/api/game-mode', { game_mode: mode })}>
                      <span>{label}</span><Check size={12} />
                    </button>
                  ))}
                </div>
                <div className="card-head" style={{ marginTop: 8 }}><h3>Post-Match AI Coach</h3><button className="btn btn-primary btn-sm" disabled={coachBusy} onClick={getCoach}>{coachBusy ? 'Analyzing…' : 'Review Match'}</button></div>
                {coach?.summary ? <div className="coach-report">{coach.summary}</div> : <p className="insight-text">Play a live match or sandbox round, then click Review Match for local Ollama tactical analysis.</p>}
              </div>
            </div>
          )}

          {(nav === 'voice' || nav === 'settings') && (
            <div className="sub-grid">
              <div className="glass-card">
                <div className="card-head">
                  <h3><Mic size={15} color="#34d399" /> Voice Engine &amp; Mic Calibration</h3>
                  <span className="live-pill-violet">{asrInfo?.device && asrInfo.device !== 'unloaded' ? asrInfo.device.toUpperCase() : 'GPU WHISPER + SILERO VAD'}</span>
                </div>
                <div className="select-wrap">
                  <Sparkles size={13} />
                  <select value={voiceMode} onChange={(e) => changeVoiceMode(e.target.value)}>
                    <option value="stream_voice">Browser mic · local rolling Faster-Whisper (GPU)</option>
                    <option value="faster_whisper">Backend Local Faster-Whisper (WASAPI Mic)</option>
                    <option value="vosk_en_in">Backend Vosk Offline (Ultra-Light)</option>
                  </select>
                </div>
                {voiceMode === 'stream_voice' && <div className="select-wrap mic-device-select">
                  <Headphones size={13} />
                  <select aria-label="OnePlus microphone" value={selectedBrowserMic} onChange={(e) => {
                    setSelectedBrowserMic(e.target.value)
                    window.localStorage.setItem('lexi.browserMic', e.target.value)
                    if (handsFreeOn) startHandsFreeMic(e.target.value)
                  }}>
                    <option value="">System default microphone</option>
                    {browserMics.map((device, index) => <option key={device.deviceId || index} value={device.deviceId}>{device.label || `Microphone ${index + 1}`}</option>)}
                  </select>
                  <ChevronDown size={12} />
                </div>}
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span className="card-sub">Hands-Free Mid-Sentence Listening</span>
                  <button className={`toggle ${isVoiceArmed ? 'on' : ''}`} onClick={toggleVoice}><i /></button>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span className="card-sub">Require Wake Word (“Lexi”)</span>
                  <button className={`toggle ${voice.require_wake_word ? 'on' : ''}`} onClick={toggleWake}><i /></button>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span className="card-sub">Spoken Talk-Back Voice (TTS)</span>
                  <button className={`toggle ${talkBack ? 'on' : ''}`} onClick={() => setTalkBack((v) => !v)}><i /></button>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, paddingTop: 6, borderTop: '1px solid var(--line)' }}>
                  <button className="btn btn-primary btn-sm" disabled={micTestBusy} onClick={runMicTest}>
                    {micTestBusy ? <Loader2 size={12} className="spin" /> : <Mic size={12} />}
                    {micTestBusy ? 'Speak now (2.2s)…' : 'Test My Mic (2s)'}
                  </button>
                  <span className="card-sub">Say “microphone check, Clash Royale tower”; this test transcribes only and never sends a game command</span>
                </div>
                {micTestRes && (
                  <div className={micTestRes.silent || !micTestRes.ok ? 'error-box' : 'queue-row'}>
                    {micTestRes.error ? micTestRes.error : micTestRes.silent
                      ? `No audio came from the selected microphone (peak ${micTestRes.peak}). Check OnePlus Bluetooth input and Windows microphone permission, then retry.`
                      : <span>Heard: <b>“{micTestRes.text || '(no speech)'}”</b> · Peak {(micTestRes.peak * 100).toFixed(0)}% · {micTestRes.asr_ms} ms ({micTestRes.device})</span>}
                  </div>
                )}
                {activeVoiceErr && <div className="error-box">{activeVoiceErr}</div>}
              </div>

              <div className="glass-card">
                <div className="card-head"><h3><Smartphone size={15} color="#a78bfa" /> Android ADB &amp; scrcpy Link</h3><button className="btn btn-primary btn-sm" onClick={connectPhone}><RefreshCw size={12} /> Launch &amp; Calibrate</button></div>
                <p className="insight-text">Device: <b>{gameState?.adb_device || 'Not connected'}</b> · Capture backend: <b>{String(metrics.capture_backend || 'auto').toUpperCase()}</b> · Current rate: <b>{Math.round(metrics.capture_fps || 0)} FPS</b>.</p>
                {calPreview?.image_b64 && <img className="cal-preview" src={`data:image/png;base64,${calPreview.image_b64}`} alt="Calibration preview" />}
              </div>
            </div>
          )}

          {nav === 'profiles' && (
            <div className="sub-grid">
              <div className="glass-card">
                <div className="card-head">
                  <h3><User size={15} color="#a78bfa" /> Clash Royale Account &amp; Deck</h3>
                  <button className="btn btn-primary btn-sm" disabled={scanBusy} onClick={scanAccount}><ScanLine size={12} /> {scanBusy ? 'Scanning…' : 'Scan Phone'}</button>
                </div>
                {profile ? (
                  <>
                    <div className="perc-item"><span>Player: <b>{profile.player_name || 'Player'}</b></span><b>{profile.trophies ? `${profile.trophies.toLocaleString()} trophies` : ''}</b></div>
                    <div className="perc-item"><span>Gold: <b>{profile.gold ?? '—'}</b></span><span>Gems: <b>{profile.gems ?? '—'}</b></span></div>
                    {profile.detected_deck?.length > 0 && (
                      <div className="deck-grid">
                        {profile.detected_deck.map((c) => <div key={c.slot}><img src={`/static/cards/${encodeURIComponent(c.name)}.png`} alt={c.name} /><span>{c.name}</span></div>)}
                      </div>
                    )}
                  </>
                ) : <p className="insight-text">Open your Home or Decks screen on Clash Royale and click Scan Phone to learn your 8-card deck locally.</p>}
              </div>
              <div className="glass-card">
                <div className="card-head"><h3>Recent Session Actions</h3><span className="card-sub">{events.length} total</span></div>
                <div className="queue-list">
                  {events.slice(0, 8).map((ev) => (
                    <div key={ev.event_id} className="queue-row">
                      <span className="q-left"><span className={`q-icon ${ev.status === 'executed' ? 'done' : 'wait'}`}><Check size={11} /></span><strong>{ev.card_name} → {ev.zone}</strong></span>
                      <span className="q-status done">{ev.latency?.total_ms ?? 0} ms</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {nav === 'analytics' && (
            <div className="sub-grid">
              <div className="glass-card">
                <div className="card-head"><h3>Live DXGI Capture FPS</h3><strong style={{ color: '#34d399' }}>{Math.round(metrics.capture_fps || 0)} FPS</strong></div>
                <Sparkline data={fpsHistory} maxVal={120} color="#34d399" label="FPS" />
                <span className="card-sub">Backend: {String(metrics.capture_backend || 'auto').toUpperCase()} · Changed FPS: {metrics.source_fps || 0}</span>
              </div>
              <div className="glass-card">
                <div className="card-head"><h3>Observed Command Latency</h3><strong style={{ color: '#a78bfa' }}>{latestExec ? `${avgSec} s` : '—'}</strong></div>
                <Sparkline data={latencyHistory} maxVal={250} color="#a78bfa" label="Latency" />
                <span className="card-sub">Executed event share: {events.length ? `${accuracyPct}%` : 'No commands recorded yet'} · session data</span>
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  )
}
