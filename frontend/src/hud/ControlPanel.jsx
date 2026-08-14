import React, { useState } from 'react'
import { useSimStore } from '../store/simulationStore.js'

const s = {
  panel: {
    position: 'absolute', top: 60, right: 16,
    width: 200,
    background: 'rgba(0,5,20,0.82)',
    border: '1px solid rgba(0,229,255,0.2)',
    borderRadius: 6,
    padding: 14,
    backdropFilter: 'blur(10px)',
    fontFamily: "'Share Tech Mono', monospace",
    fontSize: 11,
    color: '#aaccff',
  },
  section: { marginBottom: 14 },
  sectionTitle: {
    color: 'rgba(0,229,255,0.5)', fontSize: 9,
    letterSpacing: 2, marginBottom: 7,
    borderBottom: '1px solid rgba(0,229,255,0.1)',
    paddingBottom: 4,
  },
  btn: (active) => ({
    display: 'block', width: '100%',
    padding: '5px 8px', marginBottom: 4,
    background: active ? 'rgba(0,229,255,0.15)' : 'rgba(255,255,255,0.03)',
    border: `1px solid ${active ? 'rgba(0,229,255,0.5)' : 'rgba(255,255,255,0.08)'}`,
    borderRadius: 3, color: active ? '#00e5ff' : '#6688aa',
    cursor: 'pointer', fontSize: 11,
    fontFamily: "'Share Tech Mono', monospace",
    textAlign: 'left', letterSpacing: 0.5,
    transition: 'all 0.15s',
    pointerEvents: 'all',
  }),
  aiBtn: (active) => ({
    display: 'block', width: '100%',
    padding: '7px 8px',
    background: active ? 'rgba(0,255,136,0.12)' : 'rgba(255,68,68,0.08)',
    border: `1px solid ${active ? 'rgba(0,255,136,0.4)' : 'rgba(255,68,68,0.3)'}`,
    borderRadius: 3,
    color: active ? '#00ff88' : '#ff6666',
    cursor: 'pointer', fontSize: 12, fontWeight: 700,
    fontFamily: "'Orbitron', monospace",
    letterSpacing: 1,
    pointerEvents: 'all',
    boxShadow: active ? '0 0 15px rgba(0,255,136,0.2)' : 'none',
    transition: 'all 0.2s',
  }),
  keyRow: {
    display: 'flex', justifyContent: 'space-between',
    marginBottom: 3, color: '#445566', fontSize: 10,
  },
  key: {
    background: 'rgba(255,255,255,0.05)',
    border: '1px solid rgba(255,255,255,0.1)',
    borderRadius: 2, padding: '1px 5px',
    color: '#6688aa', fontSize: 10,
  },
}

const CAMERAS = [
  { id: 'chase', label: '⊙ CHASE CAM' },
  { id: 'hood', label: '◈ HOOD CAM' },
  { id: 'bird', label: '◉ BIRD EYE' },
  { id: 'cinematic', label: '◎ CINEMATIC' },
]

export default function ControlPanel({ onCameraChange }) {
  const { aiEnabled, setAiEnabled, cameraMode, setCameraMode } = useSimStore()
  const [cam, setCam] = useState('chase')

  const switchCamera = (id) => {
    setCam(id)
    setCameraMode(id)
    onCameraChange?.(id)
  }

  return (
    <div style={s.panel}>
      {/* AI toggle */}
      <div style={s.section}>
        <div style={s.sectionTitle}>DRIVE MODE</div>
        <button style={s.aiBtn(aiEnabled)} onClick={() => setAiEnabled(!aiEnabled)}>
          {aiEnabled ? '⬡ AUTONOMOUS ON' : '○ ENABLE AI'}
        </button>
      </div>

      {/* Camera */}
      <div style={s.section}>
        <div style={s.sectionTitle}>CAMERA</div>
        {CAMERAS.map(c => (
          <button
            key={c.id}
            style={s.btn(cam === c.id)}
            onClick={() => switchCamera(c.id)}
          >
            {c.label}
          </button>
        ))}
      </div>

      {/* Keyboard help */}
      <div style={s.section}>
        <div style={s.sectionTitle}>MANUAL CONTROLS</div>
        {[
          ['W / ↑', 'Throttle'],
          ['S / ↓', 'Brake'],
          ['A / ←', 'Steer L'],
          ['D / →', 'Steer R'],
        ].map(([k, v]) => (
          <div key={k} style={s.keyRow}>
            <span style={s.key}>{k}</span>
            <span>{v}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
