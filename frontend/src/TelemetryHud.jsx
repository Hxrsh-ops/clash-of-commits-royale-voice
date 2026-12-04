import { useMemo } from 'react'
import { Activity, AudioLines, Cpu, Crosshair, Radio, Zap } from 'lucide-react'

function Sparkline({ data, maxVal, color, unit, label, current, detail }) {
  const w = 260
  const h = 68
  const points = useMemo(() => {
    const vals = data.length >= 2 ? data : [0, ...data, 0]
    const peak = Math.max(maxVal, ...vals, 1)
    return vals.map((v, idx) => {
      const x = (idx / Math.max(1, vals.length - 1)) * w
      const y = h - 6 - (Math.min(v, peak) / peak) * (h - 14)
      return [Number(x.toFixed(1)), Number(y.toFixed(1))]
    })
  }, [data, maxVal])

  const linePath = points.map(([x, y], i) => `${i === 0 ? 'M' : 'L'}${x},${y}`).join(' ')
  const areaPath = `${linePath} L${w},${h} L0,${h} Z`
  const gradId = `grad-${label.replace(/[^a-z0-9]/gi, '').toLowerCase()}`

  return (
    <div className="hud-card">
      <div className="hud-card-head">
        <span>{label}</span>
        <strong style={{ color }}>{current}<small>{unit}</small></strong>
      </div>
      <svg viewBox={`0 0 ${w} ${h}`} className="spark-svg" preserveAspectRatio="none" aria-label={label}>
        <defs>
          <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity="0.32" />
            <stop offset="100%" stopColor={color} stopOpacity="0.0" />
          </linearGradient>
        </defs>
        <line x1="0" y1={h * 0.5} x2={w} y2={h * 0.5} stroke="#1f2923" strokeDasharray="3 4" />
        <path d={areaPath} fill={`url(#${gradId})`} />
        <path d={linePath} fill="none" stroke={color} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
        {points.length > 0 && (
          <circle cx={points[points.length - 1][0]} cy={points[points.length - 1][1]} r="3.2" fill={color} />
        )}
      </svg>
      <div className="hud-card-foot"><span>{detail}</span></div>
    </div>
  )
}

export default function TelemetryHud({
  audioLevel,
  speechActive,
  voiceArmed,
  fpsHistory,
  latencyHistory,
  metrics,
  latestEvent,
  screenContext,
  adbConnected,
}) {
  const bars = useMemo(() => {
    const out = []
    const level = Math.max(0.05, Math.min(1, audioLevel || 0))
    for (let i = 0; i < 28; i += 1) {
      const center = 1 - Math.abs(i - 13.5) / 14
      const wave = 0.55 + 0.45 * Math.sin(i * 0.9 + level * 14)
      const h = voiceArmed
        ? Math.max(10, Math.min(100, Math.round((speechActive ? level * 115 : 16 + level * 38) * (0.45 + 0.55 * center) * wave)))
        : Math.max(8, Math.round(12 * (0.5 + 0.5 * center)))
      out.push(h)
    }
    return out
  }, [audioLevel, speechActive, voiceArmed])

  const avgLatency = useMemo(() => {
    if (!latencyHistory.length) return 0
    return (latencyHistory.reduce((a, b) => a + b, 0) / latencyHistory.length).toFixed(1)
  }, [latencyHistory])

  const lastFps = Math.round(metrics.capture_fps || 0)
  const lastExec = latestEvent ? Number(latestEvent.latency?.exec_ms ?? latestEvent.latency?.total_ms ?? 0).toFixed(1) : '0.0'
  const pingX = latestEvent ? Math.max(8, Math.min(92, (Number(latestEvent.tile_x ?? 9) / 18) * 100)) : 50
  const pingY = latestEvent ? Math.max(8, Math.min(92, (Number(latestEvent.tile_y ?? 16) / 32) * 100)) : 50

  return (
    <section className="telemetry-column" aria-label="Live LEXI Telemetry">
      <div className="hud-card voice-wave-card">
        <div className="hud-card-head">
          <span><AudioLines size={12} /> NEURAL VOICE SPECTRUM</span>
          <span className={`hud-badge ${speechActive ? 'active' : voiceArmed ? 'armed' : ''}`}>
            {speechActive ? 'SPEECH LOCKED' : voiceArmed ? 'PRE-ROLL VAD READY' : 'MIC IDLE'}
          </span>
        </div>
        <div className="eq-bars" aria-hidden="true">
          {bars.map((height, idx) => (
            <i
              key={idx}
              className={speechActive ? 'speaking' : voiceArmed ? 'listening' : ''}
              style={{ height: `${height}%` }}
            />
          ))}
        </div>
        <div className="hud-card-foot">
          <span>180–3600 Hz bandpass · 400 ms pre-roll</span>
          <span>Level {Math.round((audioLevel || 0) * 100)}%</span>
        </div>
      </div>

      <div className="pipeline-strip">
        <div className={`pipe-node ${voiceArmed ? 'live' : ''}`}>
          <Radio size={12} />
          <span>VAD MIC</span>
          <b>{speechActive ? 'ACTIVE' : voiceArmed ? 'ARMED' : 'OFF'}</b>
        </div>
        <div className={`pipe-node ${latestEvent ? 'live' : ''}`}>
          <Cpu size={12} />
          <span>FAST-PATH</span>
          <b>{latestEvent ? `${latestEvent.latency?.parse_ms ?? 0.2} ms` : 'READY'}</b>
        </div>
        <div className={`pipe-node ${lastFps > 0 ? 'live' : ''}`}>
          <Activity size={12} />
          <span>VISION</span>
          <b>{lastFps} FPS</b>
        </div>
        <div className={`pipe-node ${adbConnected ? 'live' : ''}`}>
          <Zap size={12} />
          <span>ADB PIPE</span>
          <b>{adbConnected ? `${lastExec} ms` : 'OFF'}</b>
        </div>
      </div>

      <div className="hud-graphs-grid">
        <Sparkline
          data={fpsHistory}
          maxVal={120}
          color="#67e3b0"
          unit=" FPS"
          label="LIVE DXGI CAPTURE"
          current={lastFps}
          detail={`${String(metrics.capture_backend || 'auto').toUpperCase()} · ${metrics.source_fps || 0} changed FPS`}
        />
        <Sparkline
          data={latencyHistory}
          maxVal={60}
          color="#c4f36b"
          unit=" ms"
          label="ADB EXECUTION LATENCY"
          current={lastExec}
          detail={`Session avg ${avgLatency} ms · Binary LF pipe`}
        />
      </div>

      <div className="hud-card radar-card">
        <div className="hud-card-head">
          <span><Crosshair size={12} /> LIVE 18×32 TAP &amp; ARENA RADAR</span>
          <span className="hud-badge armed">{String(screenContext || 'home').toUpperCase()}</span>
        </div>
        <div className="radar-body">
          <div className="mini-arena">
            <div className="arena-river" />
            <span className="bridge b-left" />
            <span className="bridge b-right" />
            <span className="tower t-e-k" />
            <span className="tower t-e-l" />
            <span className="tower t-e-r" />
            <span className="tower t-p-k" />
            <span className="tower t-p-l" />
            <span className="tower t-p-r" />
            {latestEvent && (
              <span
                key={latestEvent.event_id}
                className="tap-ping"
                style={{ left: `${pingX}%`, top: `${pingY}%` }}
                title={`${latestEvent.card_name} → ${latestEvent.zone}`}
              />
            )}
          </div>
          <div className="radar-meta">
            <div>
              <small>LAST DISPATCH</small>
              <strong>{latestEvent ? `${latestEvent.card_name} → ${latestEvent.zone}` : 'Waiting for command…'}</strong>
            </div>
            <div>
              <small>GRID COORDINATE</small>
              <strong>{latestEvent ? `Tile (${latestEvent.tile_x}, ${latestEvent.tile_y})` : '18 × 32 Grid'}</strong>
            </div>
            <div>
              <small>REASON</small>
              <p>{latestEvent?.reason || 'Every voice or button tap pings the exact coordinate live.'}</p>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}
