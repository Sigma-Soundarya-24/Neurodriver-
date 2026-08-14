import * as THREE from 'three'
import { getIntersections, ROAD_WIDTH } from './RoadNetwork.js'

export const LIGHT_STATES = { RED: 'RED', YELLOW: 'YELLOW', GREEN: 'GREEN' }
const DURATIONS = { RED: 5000, YELLOW: 1500, GREEN: 5000 }

const COLOR_MAP = { RED: 0xff2020, YELLOW: 0xffcc00, GREEN: 0x00ff88 }
const DIM = 0x222222

export class TrafficLightController {
  constructor() {
    this.lights = []
  }

  create() {
    const group = new THREE.Group()
    group.name = 'TrafficLights'

    const intersections = getIntersections()
    let id = 0

    intersections.forEach(({ x, z }) => {
      const placements = [
        { ox:  ROAD_WIDTH / 2 + 5, oz: -ROAD_WIDTH / 2 - 5, ry: Math.PI },
        { ox: -ROAD_WIDTH / 2 - 5, oz:  ROAD_WIDTH / 2 + 5, ry: 0 },
      ]

      const initialState = Math.random() > 0.5 ? LIGHT_STATES.RED : LIGHT_STATES.GREEN
      const timer = Math.random() * DURATIONS[initialState]

      placements.forEach(({ ox, oz, ry }) => {
        const { lightGroup, meshes } = buildLightMesh()
        const wx = x + ox
        const wz = z + oz
        lightGroup.position.set(wx, 0, wz)
        lightGroup.rotation.y = ry
        group.add(lightGroup)

        this.lights.push({
          group: lightGroup,
          meshes,
          state: initialState,
          timer,
          id: id++,
          // ── Store world position + facing direction for backend ──────────
          wx,
          wz,
          ry,  // facing rotation in radians: 0=faces +Z(north), π=faces -Z(south)
        })
        applyState(meshes, initialState)
      })
    })

    return group
  }

  update(delta) {
    this.lights.forEach(light => {
      light.timer -= delta * 1000
      if (light.timer <= 0) {
        const next = getNextState(light.state)
        light.state = next
        light.timer = DURATIONS[next]
        applyState(light.meshes, next)
      }
    })
  }

  getNearestLightState(x, z) {
    let nearest = null
    let minDist = Infinity
    this.lights.forEach(light => {
      const dx = light.group.position.x - x
      const dz = light.group.position.z - z
      const dist = Math.sqrt(dx * dx + dz * dz)
      if (dist < minDist) {
        minDist = dist
        nearest = { state: light.state, distance: dist }
      }
    })
    return nearest
  }

  // ── Now includes world position so backend can compute distance ──────────
  getStates() {
    return this.lights.map(l => ({
      id:    l.id,
      state: l.state,
      position: { x: l.wx, z: l.wz },
      facing_ry: l.ry,  // light faces direction: ry=0→+Z, ry=π→-Z
    }))
  }
}

function getNextState(current) {
  if (current === LIGHT_STATES.GREEN)  return LIGHT_STATES.YELLOW
  if (current === LIGHT_STATES.YELLOW) return LIGHT_STATES.RED
  return LIGHT_STATES.GREEN
}

function applyState(meshes, state) {
  meshes.red.material.color.setHex(state === LIGHT_STATES.RED    ? COLOR_MAP.RED    : DIM)
  meshes.red.material.emissive?.setHex(state === LIGHT_STATES.RED    ? COLOR_MAP.RED    : 0)
  meshes.yellow.material.color.setHex(state === LIGHT_STATES.YELLOW ? COLOR_MAP.YELLOW : DIM)
  meshes.yellow.material.emissive?.setHex(state === LIGHT_STATES.YELLOW ? COLOR_MAP.YELLOW : 0)
  meshes.green.material.color.setHex(state === LIGHT_STATES.GREEN  ? COLOR_MAP.GREEN  : DIM)
  meshes.green.material.emissive?.setHex(state === LIGHT_STATES.GREEN  ? COLOR_MAP.GREEN  : 0)
}

function buildLightMesh() {
  const group = new THREE.Group()

  const poleMat = new THREE.MeshLambertMaterial({ color: 0x555566 })
  const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.15, 5, 8), poleMat)
  pole.position.y = 2.5
  pole.castShadow = true
  group.add(pole)

  const arm = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.08, 2, 6), poleMat)
  arm.rotation.z = Math.PI / 2
  arm.position.set(1, 5, 0)
  group.add(arm)

  const house = new THREE.Mesh(
    new THREE.BoxGeometry(0.6, 1.8, 0.5),
    new THREE.MeshLambertMaterial({ color: 0x111111 })
  )
  house.position.set(2, 5, 0)
  house.castShadow = true
  group.add(house)

  const bulbGeo  = new THREE.SphereGeometry(0.18, 8, 8)
  const makeBulb = (col) => new THREE.MeshStandardMaterial({
    color: col, emissive: col, emissiveIntensity: 1,
  })

  const red = new THREE.Mesh(bulbGeo, makeBulb(DIM))
  red.position.set(2, 5.55, 0.26)
  group.add(red)

  const yellow = new THREE.Mesh(bulbGeo, makeBulb(DIM))
  yellow.position.set(2, 5, 0.26)
  group.add(yellow)

  const green = new THREE.Mesh(bulbGeo, makeBulb(DIM))
  green.position.set(2, 4.45, 0.26)
  group.add(green)

  return { lightGroup: group, meshes: { red, yellow, green } }
}
