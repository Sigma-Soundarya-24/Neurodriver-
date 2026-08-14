// store/simulationStore.js — Global simulation state (Zustand)
import { create } from 'zustand'

export const useSimStore = create((set) => ({
  // AI toggle — ON by default so autonomous driving starts immediately on load
  aiEnabled:   true,
  setAiEnabled: (v) => set({ aiEnabled: v }),

  // Car telemetry
  speed: 0, steering: 0, gear: 'D',
  telemetryX: 0, telemetryZ: 0,
  setTelemetry: (t) => set(t),

  // Perception overlay data
  detections: [], laneLines: [],
  aiMode: 'NORMAL', aiReason: '',
  setDetections: (d) => set({ detections: d }),
  setLaneLines:  (l) => set({ laneLines: l }),
  setAiMode: (m, r) => set({ aiMode: m, aiReason: r }),

  // AI drive command (latest from backend)
  aiCommand: { steer: 0, throttle: 0, brake: 0 },
  setAiCommand: (c) => set({ aiCommand: c }),

  // Camera
  cameraMode: 'chase',
  setCameraMode: (m) => set({ cameraMode: m }),

  // WebSocket
  wsStatus: 'disconnected',
  setWsStatus: (s) => set({ wsStatus: s }),

  // Traffic lights
  trafficLights: [],
  setTrafficLights: (t) => set({ trafficLights: t }),
}))
