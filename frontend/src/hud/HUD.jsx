import React from 'react'
import { useSimStore } from '../store/simulationStore.js'

const styles = {
  hud: {
    position: 'absolute', inset: 0, pointerEvents: 'none',
    fontFamily: "'Share Tech Mono', monospace",
    color: '#00e5ff',
  },
  speedometer: {
    position: 'absolute', bottom: 32, right: 32,
    width: 140, height: 140,
    display: 'flex', flexDirection: 'column',
    alignItems: 'center', justifyContent: 'center',
    border: '2px solid rgba(0,229,255,0.3)',
    borderRadius: '50%',
    background: 'rgba(0,5,20,0.75)',
    backdropFilter: 'blur(8px)',
    boxShadow: '0 0 30px rgba(0,229,255,0.2), inset 0 0 20px rgba(0,229,255,0.05)',
  },
  speedValue: {
    fontSize: 38, fontFamily: "'Orbitron', monospace",
    fontWeight: 900, color: '#00e5ff',
    textShadow: '0 0 20px #00e5ff',
    lineHeight: 1,
  },
  speedUnit: { fontSize: 10, color: 'rgba(0,229,255,0.6)', marginTop: 2 },
  gear: { fontSize: 14, color: '#ffd700', marginTop: 4, fontWeight: 700 },

  topBar: {
    position: 'absolute', top: 0, left: 0, right: 0,
    padding: '12px 20px',
    display: 'flex', alignItems: 'center', gap: 20,
    background: 'linear-gradient(to bottom, rgba(0,5,20,0.85) 0%, transparent 100%)',
  },
  logo: {
    fontFamily: "'Orbitron', monospace",
    fontSize: 16, fontWeight: 900,
    letterSpacing: 3,
    color: '#00e5ff',
    textShadow: '0 0 15px #00e5ff',
  },
  badge: {
    padding: '3px 10px',
    border: '1px solid',
    borderRadius: 3,
    fontSize: 11,
    fontWeight: 700,
    letterSpacing: 1,
  },
  aiBadge: (active) => ({
    borderColor: active ? '#00ff88' : '#ff4444',
    color: active ? '#00ff88' : '#ff4444',
    background: active ? 'rgba(0,255,136,0.1)' : 'rgba(255,68,68,0.1)',
    boxShadow: active ? '0 0 10px rgba(0,255,136,0.3)' : 'none',
    animation: active ? 'pulse 2s infinite' : 'none',
  }),
  wsBadge: (status) => ({
    borderColor: status === 'connected' ? '#4d96ff' : '#888',
    color: status === 'connected' ? '#4d96ff' : '#888',
    background: 'rgba(0,0,20,0.5)',
  }),

  bottomLeft: {
    position: 'absolute', bottom: 20, left: 20,
    display: 'flex', flexDirection: 'column', gap: 6,
  },
  dataRow: {
    fontSize: 11, color: 'rgba(0,229,255,0.7)',
    display: 'flex', gap: 10,
  },
  label: { color: 'rgba(255,255,255,0.35)', minWidth: 55 },
  value: { color: '#00e5ff' },

  collisionWarning: {
    position: 'absolute', top: '50%', left: '50%',
    transform: 'translate(-50%, -50%)',
    fontFamily: "'Orbitron', monospace",
    fontSize: 28, fontWeight: 900,
    color: '#ff2020',
    textShadow: '0 0 30px #ff2020',
    letterSpacing: 4,
    animation: 'flashRed 0.3s infinite',
    pointerEvents: 'none',
  },

  crosshair: {
    position: 'absolute',
    top: '50%', left: '50%',
    transform: 'translate(-50%, -50%)',
    width: 20, height: 20,
    pointerEvents: 'none',
  }
}

const keyframes = `
@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.6; }
}
@keyframes flashRed {
  0%, 100% { opacity: 1; }
  50% { opacity: 0; }
}
`

export default function HUD({ collision }) {
  const { speed, gear, heading, position, aiEnabled, wsStatus } = useSimStore(s => ({
    speed: s.speed,
    gear: s.gear,
    heading: s.steering,
    position: s.position,
    aiEnabled: s.aiEnabled,
    wsStatus: s.wsStatus,
  }))

  const spd = typeof speed === 'number' ? speed.toFixed(0) : '0'

  return (
    <div style={styles.hud}>
      <style>{keyframes}</style>

      {/* Top bar */}
      <div style={styles.topBar}>
        <span style={styles.logo}>NEURODRIVER</span>
        <span style={{ ...styles.badge, ...styles.aiBadge(aiEnabled) }}>
          {aiEnabled ? '⬡ AI ACTIVE' : '○ MANUAL'}
        </span>
        <span style={{ ...styles.badge, ...styles.wsBadge(wsStatus) }}>
          {wsStatus === 'connected' ? '◉ BACKEND' : '◌ OFFLINE'}
        </span>
      </div>

      {/* Speedometer */}
      <div style={styles.speedometer}>
        <div style={styles.speedValue}>{spd}</div>
        <div style={styles.speedUnit}>KM/H</div>
        <div style={styles.gear}>{gear || 'D'}</div>
      </div>

      {/* Bottom left data */}
      <div style={styles.bottomLeft}>
        <DataRow label="POS X" value={`${(useSimStore.getState().telemetryX || 0).toFixed(1)}m`} />
        <DataRow label="POS Z" value={`${(useSimStore.getState().telemetryZ || 0).toFixed(1)}m`} />
        <DataRow label="MODE" value={aiEnabled ? 'AUTONOMOUS' : 'MANUAL'} />
        <DataRow label="STATUS" value={collision ? '⚠ COLLISION' : 'NOMINAL'} highlight={collision} />
      </div>

      {/* Collision warning */}
      {collision && (
        <div style={styles.collisionWarning}>⚠ COLLISION ⚠</div>
      )}

      {/* Crosshair (hood cam) */}
      <svg style={styles.crosshair} viewBox="0 0 20 20" fill="none">
        <circle cx="10" cy="10" r="4" stroke="rgba(0,229,255,0.5)" strokeWidth="1" />
        <line x1="10" y1="0" x2="10" y2="6" stroke="rgba(0,229,255,0.5)" strokeWidth="1" />
        <line x1="10" y1="14" x2="10" y2="20" stroke="rgba(0,229,255,0.5)" strokeWidth="1" />
        <line x1="0" y1="10" x2="6" y2="10" stroke="rgba(0,229,255,0.5)" strokeWidth="1" />
        <line x1="14" y1="10" x2="20" y2="10" stroke="rgba(0,229,255,0.5)" strokeWidth="1" />
      </svg>
    </div>
  )
}

function DataRow({ label, value, highlight }) {
  return (
    <div style={styles.dataRow}>
      <span style={styles.label}>{label}</span>
      <span style={{ ...styles.value, color: highlight ? '#ff4444' : '#00e5ff' }}>{value}</span>
    </div>
  )
}
