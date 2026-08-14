// App.jsx
import React, { useEffect, useRef, useState, useCallback } from 'react'
import { CityScene }   from './scene/CityScene.js'
import { WSClient }    from './ws/WSClient.js'
import { useSimStore } from './store/simulationStore.js'
import HUD             from './hud/HUD.jsx'
import ControlPanel    from './hud/ControlPanel.jsx'
import MiniMap         from './hud/MiniMap.jsx'

const FRAME_INTERVAL_MS = 67   // ~15 fps to backend

export default function App() {
  const canvasRef    = useRef(null)
  const sceneRef     = useRef(null)
  const wsRef        = useRef(null)
  const frameTimer   = useRef(null)
  const npcPosRef    = useRef([])
  const pedPosRef    = useRef([])       // ← pedestrians
  const aiEnabledRef = useRef(true)   // mirrors store default (AI on at load)

  const [collision,  setCollision]  = useState(false)
  const [carPos,     setCarPos]     = useState({ x: 0, z: 0 })
  const [carHeading, setCarHeading] = useState(0)

  const {
    aiEnabled, setAiCommand, setDetections, setLaneLines,
    setWsStatus, setTelemetry, setTrafficLights, setAiMode,
  } = useSimStore()

  useEffect(() => { aiEnabledRef.current = aiEnabled }, [aiEnabled])

  // ── Three.js scene ─────────────────────────────────────────────────────────
  useEffect(() => {
    if (!canvasRef.current || sceneRef.current) return

    const scene = new CityScene(canvasRef.current)
    sceneRef.current = scene

    scene.setOnUpdate(({ telemetry, trafficLights, collisions }) => {
      setTelemetry({
        speed:      telemetry.speed,
        steering:   telemetry.steer,
        gear:       telemetry.gear,
        telemetryX: telemetry.position.x,
        telemetryZ: telemetry.position.z,
      })
      setTrafficLights(trafficLights)
      setCollision(collisions.length > 0)
      setCarPos({ x: telemetry.position.x, z: telemetry.position.z })
      setCarHeading(telemetry.heading)

      // Collect NPC vehicle positions
      npcPosRef.current = scene.npcManager?.getPositions() ?? []

      // ── Collect pedestrian positions ─────────────────────────────────────
      pedPosRef.current = scene.pedManager?.getPositions() ?? []
    })

    scene.start()
    return () => scene.dispose()
  }, [])

  useEffect(() => {
    const enabling = aiEnabled
    sceneRef.current?.setManualMode(!enabling)

    if (enabling) {
      // Zero any manual input so the car doesn't carry over human momentum
      sceneRef.current?.egoCar?.setControls({ throttle: 0, brake: 0, steer: 0 })
      // Tell the backend to reset its driver state (rate-limiter, PID integrators)
      wsRef.current?.send({ type: 'reset' })
    }
  }, [aiEnabled])

  // ── WebSocket ──────────────────────────────────────────────────────────────
  useEffect(() => {
    const ws = new WSClient('ws://localhost:8000/ws')
    wsRef.current = ws
    window.ws = ws

    ws.onStatusChange = (status) => setWsStatus(status)

    ws.onMessage = (msg) => {
      if (msg.type !== 'perception') return
      const { data, drive_command } = msg

      if (aiEnabledRef.current && drive_command && sceneRef.current) {
        sceneRef.current.applyAICommand(drive_command)
        setAiCommand(drive_command)
        setAiMode(drive_command.mode ?? 'NORMAL', drive_command.reason ?? '')
      }

      if (data?.objects) setDetections(data.objects)
      if (data?.lanes)   setLaneLines(
        [data.lanes.left_line, data.lanes.right_line].filter(Boolean)
      )
    }

    ws.connect()

    frameTimer.current = setInterval(() => {
      if (!aiEnabledRef.current) return
      if (!sceneRef.current)     return
      if (!ws.isConnected)       return

      // Use hood-POV camera so lane detector always sees the road ahead,
      // regardless of which camera mode the user has selected.
      const frame = sceneRef.current.captureHoodFrame(0.75)
      if (!frame) return

      const telemetry = sceneRef.current.egoCar.getTelemetry()

      ws.send({
        type: 'frame',
        frame,
        scene_state: {
          car: telemetry,
          // ── Vehicles + pedestrians both sent as obstacles ────────────────
          npc_positions:  npcPosRef.current,
          ped_positions:  pedPosRef.current,   // ← added
          traffic_lights: useSimStore.getState().trafficLights,
        },
      })
    }, FRAME_INTERVAL_MS)

    return () => {
      clearInterval(frameTimer.current)
      ws.disconnect()
    }
  }, [])

  const handleCameraChange = useCallback((mode) => {
    sceneRef.current?.setCameraMode(mode)
  }, [])

  return (
    <div style={{ width: '100vw', height: '100vh', overflow: 'hidden',
                  position: 'relative', background: '#000' }}>
      <canvas
        ref={canvasRef}
        style={{ position: 'absolute', inset: 0, display: 'block' }}
      />
      <HUD collision={collision} />
      <ControlPanel onCameraChange={handleCameraChange} />
      <MiniMap
        carPos={carPos}
        carHeading={carHeading}
        npcPositions={npcPosRef.current}
      />
      <BootScreen />
    </div>
  )
}

function BootScreen() {
  const [visible, setVisible] = useState(true)
  useEffect(() => {
    const t = setTimeout(() => setVisible(false), 2200)
    return () => clearTimeout(t)
  }, [])
  if (!visible) return null
  return (
    <div style={{
      position: 'absolute', inset: 0, zIndex: 200,
      background: '#000a18', display: 'flex',
      flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
      animation: 'bootFade 0.5s 1.8s forwards',
      fontFamily: "'Orbitron', monospace",
    }}>
      <style>{`
        @keyframes bootFade { to { opacity: 0; pointer-events: none; } }
        @keyframes bootBar  { from { width: 0 } to { width: 100% } }
      `}</style>
      <div style={{ fontSize: 34, fontWeight: 900, letterSpacing: 8,
                    color: '#00e5ff', textShadow: '0 0 40px #00e5ff' }}>
        NEURODRIVER
      </div>
      <div style={{ marginTop: 10, fontSize: 11, letterSpacing: 4,
                    color: 'rgba(0,229,255,0.4)' }}>
        AUTONOMOUS CITY SIMULATION
      </div>
      <div style={{ marginTop: 28, width: 220, height: 2,
                    background: 'rgba(0,229,255,0.12)', borderRadius: 2, overflow: 'hidden' }}>
        <div style={{ height: '100%', background: '#00e5ff',
                      boxShadow: '0 0 12px #00e5ff',
                      animation: 'bootBar 1.8s ease-out forwards' }} />
      </div>
    </div>
  )
}
