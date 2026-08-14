// scene/CityScene.js
// Master Three.js scene: owns renderer, all 3D objects, animation loop,
// and exposes applyAICommand() for backend-driven autonomous control.

import * as THREE from 'three'
import { createRoadNetwork, createCrosswalks } from './RoadNetwork.js'
import { createBuildings, createStreetLamps } from './BuildingGenerator.js'
import { TrafficLightController } from './TrafficLight.js'
import { EgoCar }              from './EgoCar.js'
import { NPCVehicleManager }   from './NPCVehicle.js'
import { PedestrianManager }   from './Pedestrian.js'
import { CameraManager }       from './CameraManager.js'
import { CollisionSystem }     from './CollisionDetection.js'

export class CityScene {
  constructor(canvas) {
    this.canvas       = canvas
    this.running      = false
    this._clock       = new THREE.Clock()
    this._manualMode  = true
    this._onUpdate    = null  // ({ telemetry, trafficLights, collisions, delta }) => void

    this._initRenderer()
    this._initScene()
    this._initCamera()
    this._initLighting()
    this._buildWorld()
    this._initInput()
  }

  // ── Renderer ────────────────────────────────────────────────────────────────
  _initRenderer() {
    this.renderer = new THREE.WebGLRenderer({
      canvas: this.canvas, antialias: true, powerPreference: 'high-performance',
    })
    this.renderer.setSize(window.innerWidth, window.innerHeight)
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    this.renderer.shadowMap.enabled   = true
    this.renderer.shadowMap.type      = THREE.PCFSoftShadowMap
    this.renderer.toneMapping         = THREE.ACESFilmicToneMapping
    this.renderer.toneMappingExposure = 1.4           // slightly brighter exposure
    this.renderer.setClearColor(0x87ceeb)             // midday sky blue

    window.addEventListener('resize', () => {
      this.camera.aspect = window.innerWidth / window.innerHeight
      this.camera.updateProjectionMatrix()
      this.renderer.setSize(window.innerWidth, window.innerHeight)
    })
  }

  _initScene() {
    this.scene = new THREE.Scene()
    this.scene.background = new THREE.Color(0x87ceeb)  // sky blue background
    this.scene.fog = new THREE.FogExp2(0xc9e8f5, 0.003) // lighter fog — better far visibility
  }

  _initCamera() {
    this.camera = new THREE.PerspectiveCamera(
      65, window.innerWidth / window.innerHeight, 0.1, 600
    )
    // Dedicated hood-POV camera used exclusively by the AI lane detector.
    // Always faces forward regardless of what camera mode the user has selected.
    this._laneCamera = new THREE.PerspectiveCamera(80, 16 / 9, 0.1, 400)
  }

  _initLighting() {
    // Strong midday ambient — fills shadows so road markings stay visible
    this.scene.add(new THREE.AmbientLight(0xfff8f0, 1.4))

    // Primary sun — high noon, slightly warm, strong enough to cast crisp shadows
    const sun = new THREE.DirectionalLight(0xfffde8, 3.5)
    sun.position.set(60, 200, 80)
    sun.castShadow = true
    sun.shadow.mapSize.set(2048, 2048)
    sun.shadow.camera.left   = -250; sun.shadow.camera.right  =  250
    sun.shadow.camera.top    =  250; sun.shadow.camera.bottom = -250
    sun.shadow.camera.far    = 600
    sun.shadow.bias          = -0.0005   // reduce shadow acne on road
    this.scene.add(sun)

    // Fill light from opposite side — softens harsh shadows, keeps lane markings bright
    const fill = new THREE.DirectionalLight(0xd0e8ff, 1.0)
    fill.position.set(-60, 80, -80)
    this.scene.add(fill)

    // Sky / ground hemisphere light — sky blue top, warm grass green bottom
    this.scene.add(new THREE.HemisphereLight(0x87ceeb, 0x6b8c42, 1.0))
  }

  _buildWorld() {
    this.scene.add(createRoadNetwork())
    this.scene.add(createCrosswalks())
    this.scene.add(createBuildings())
    this.scene.add(createStreetLamps())

    this.trafficLightCtrl = new TrafficLightController()
    this.scene.add(this.trafficLightCtrl.create())

    this.egoCar = new EgoCar()
    this.scene.add(this.egoCar.group)

    this.npcManager = new NPCVehicleManager(14)
    this.scene.add(this.npcManager.group)

    this.pedManager = new PedestrianManager(22)
    this.scene.add(this.pedManager.group)

    this.collisionSystem = new CollisionSystem()
    this.cameraManager   = new CameraManager(this.camera, this.renderer)
  }

  _initInput() {
    this.keys = {}
    window.addEventListener('keydown', (e) => { this.keys[e.code] = true })
    window.addEventListener('keyup',   (e) => { this.keys[e.code] = false })
  }

  // ── Public API ──────────────────────────────────────────────────────────────

  /** Apply keyboard input when in manual mode */
  applyManualInput() {
    const k = this.keys
    this.egoCar.setControls({
      throttle: (k['ArrowUp']   || k['KeyW']) ? 1 : 0,
      brake:    (k['ArrowDown'] || k['KeyS']) ? 1 : 0,
      steer:    (k['ArrowLeft'] || k['KeyA']) ? -1
              : (k['ArrowRight']|| k['KeyD']) ?  1 : 0,
    })
  }

  /** Apply AI drive command returned by backend */
  applyAICommand(cmd) {
    if (!cmd) return
    this.egoCar.setControls({
      throttle: cmd.throttle ?? 0,
      brake:    cmd.brake    ?? 0,
      steer:    cmd.steer    ?? 0,
    })
  }

  /** Capture the current rendered frame as a base64 JPEG string */
  captureFrame(quality = 0.75) {
    // Render before capture so we get the current frame
    this.renderer.render(this.scene, this.camera)
    return this.canvas.toDataURL('image/jpeg', quality)
  }

  /**
   * Capture a frame from the hood-POV camera for AI lane detection.
   * Uses a dedicated camera positioned at windshield height facing forward,
   * so the AI always sees the road ahead regardless of user camera mode.
   * Restores the user's view camera after capture.
   */
  captureHoodFrame(quality = 0.75) {
    const car = this.egoCar
    const h   = car.heading
    const p   = car.position
    const fwdX = Math.sin(h)
    const fwdZ = Math.cos(h)

    // Position at windshield, look 20 units ahead along heading
    this._laneCamera.position.set(
      p.x + fwdX * 1.5,
      p.y + 1.8,
      p.z + fwdZ * 1.5
    )
    this._laneCamera.lookAt(
      p.x + fwdX * 20,
      p.y + 1.4,
      p.z + fwdZ * 20
    )

    // Render through hood cam, capture, then restore user camera
    this.renderer.render(this.scene, this._laneCamera)
    const frame = this.canvas.toDataURL('image/jpeg', quality)
    // Restore the display render immediately (prevents flicker)
    this.renderer.render(this.scene, this.camera)
    return frame
  }

  setOnUpdate(fn)   { this._onUpdate = fn }
  setManualMode(v)  { this._manualMode = v }
  setCameraMode(m)  { this.cameraManager.setMode(m) }

  start() { this.running = true; this._loop() }
  stop()  { this.running = false }

  dispose() {
    this.stop()
    this.renderer.dispose()
    window.removeEventListener('keydown', this._keyDown)
    window.removeEventListener('keyup',   this._keyUp)
  }

  // ── Animation loop ──────────────────────────────────────────────────────────
  _loop() {
    if (!this.running) return
    requestAnimationFrame(() => this._loop())

    const delta = Math.min(this._clock.getDelta(), 0.05)

    if (this._manualMode) this.applyManualInput()

    this.egoCar.update(delta)
    this.npcManager.update(delta, this.egoCar, this.trafficLightCtrl)
    this.pedManager.update(delta)
    this.trafficLightCtrl.update(delta)

    const collisions = this.collisionSystem.check(this.egoCar, this.npcManager)

    this.cameraManager.update(delta, this.egoCar.group, this.egoCar.velocity)
    this.renderer.render(this.scene, this.camera)

    this._onUpdate?.({
      telemetry:     this.egoCar.getTelemetry(),
      trafficLights: this.trafficLightCtrl.getStates(),
      collisions,
      delta,
    })
  }
}
