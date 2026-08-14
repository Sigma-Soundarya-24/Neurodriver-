import * as THREE from 'three'
import { BLOCK_SIZE, ROAD_WIDTH, CITY_GRID } from './RoadNetwork.js'

const NPC_COLORS = [
  0xff6b35, 0xf7931e, 0xffcd3c, 0x6bcb77,
  0x4d96ff, 0xff6b6b, 0xc77dff, 0xffffff,
  0xaaaaaa, 0xff4444
]

function rand(min, max) { return Math.random() * (max - min) + min }

// Pre-built road center paths (follow road grid)
function buildRoadPaths() {
  const paths = []
  const half = CITY_GRID / 2

  // Horizontal loops per row
  for (let r = 0; r <= CITY_GRID; r++) {
    const z = (r - half) * BLOCK_SIZE
    const lane = ROAD_WIDTH * 0.2
    const pts = []
    for (let c = 0; c <= CITY_GRID; c++) {
      const x = (c - half) * BLOCK_SIZE
      pts.push(new THREE.Vector3(x, 0, z + lane))
    }
    // reverse back
    for (let c = CITY_GRID; c >= 0; c--) {
      const x = (c - half) * BLOCK_SIZE
      pts.push(new THREE.Vector3(x, 0, z - lane))
    }
    paths.push(pts)
  }

  // Vertical loops per column
  for (let c = 0; c <= CITY_GRID; c++) {
    const x = (c - half) * BLOCK_SIZE
    const lane = ROAD_WIDTH * 0.2
    const pts = []
    for (let r = 0; r <= CITY_GRID; r++) {
      const z = (r - half) * BLOCK_SIZE
      pts.push(new THREE.Vector3(x + lane, 0, z))
    }
    for (let r = CITY_GRID; r >= 0; r--) {
      const z = (r - half) * BLOCK_SIZE
      pts.push(new THREE.Vector3(x - lane, 0, z))
    }
    paths.push(pts)
  }

  return paths
}

const ALL_PATHS = buildRoadPaths()

export class NPCVehicleManager {
  constructor(count = 12) {
    this.group = new THREE.Group()
    this.group.name = 'NPCVehicles'
    this.vehicles = []
    this._spawn(count)
  }

  _spawn(count) {
    for (let i = 0; i < count; i++) {
      const path = ALL_PATHS[i % ALL_PATHS.length]
      const startIdx = Math.floor(Math.random() * path.length)
      const color = NPC_COLORS[i % NPC_COLORS.length]
      const mesh = buildCarMesh(color)
      const speed = rand(4, 9)

      const v = {
        mesh, path, pathIdx: startIdx,
        progress: 0, speed,
        position: path[startIdx].clone(),
        heading: 0,
        active: true
      }
      v.position.y = 0
      mesh.position.copy(v.position)
      this.group.add(mesh)
      this.vehicles.push(v)
    }
  }

  update(delta, egoCar, trafficLightCtrl) {
    this.vehicles.forEach(v => {
      if (!v.active) return

      const curr = v.path[v.pathIdx]
      const next = v.path[(v.pathIdx + 1) % v.path.length]

      // Check traffic light
      const light = trafficLightCtrl?.getNearestLightState(v.position.x, v.position.z)
      const shouldStop = light && light.distance < 12 && light.state === 'RED'

      if (!shouldStop) {
        const dir = new THREE.Vector3().subVectors(next, v.position)
        const dist = dir.length()
        dir.normalize()

        const step = v.speed * delta
        if (step >= dist) {
          v.pathIdx = (v.pathIdx + 1) % v.path.length
        } else {
          v.position.addScaledVector(dir, step)
          v.heading = Math.atan2(dir.x, dir.z)
        }
      }

      v.mesh.position.set(v.position.x, 0, v.position.z)
      v.mesh.rotation.y = v.heading
    })
  }

  getPositions() {
    return this.vehicles.map(v => ({
      x: v.position.x, z: v.position.z, heading: v.heading
    }))
  }
}

function buildCarMesh(color) {
  const group = new THREE.Group()
  const mat = new THREE.MeshLambertMaterial({ color })
  const darkMat = new THREE.MeshLambertMaterial({ color: 0x111111 })
  const glassMat = new THREE.MeshLambertMaterial({ color: 0x223344, transparent: true, opacity: 0.6 })

  const body = new THREE.Mesh(new THREE.BoxGeometry(1.9, 0.7, 4.2), mat)
  body.position.y = 0.6
  body.castShadow = true
  group.add(body)

  const cabin = new THREE.Mesh(new THREE.BoxGeometry(1.6, 0.65, 2.4), mat)
  cabin.position.set(0, 1.25, 0.15)
  cabin.castShadow = true
  group.add(cabin)

  const wind = new THREE.Mesh(new THREE.BoxGeometry(1.55, 0.55, 0.1), glassMat)
  wind.position.set(0, 1.25, 1.42)
  wind.rotation.x = 0.25
  group.add(wind)

  // wheels
  const wGeo = new THREE.CylinderGeometry(0.34, 0.34, 0.24, 10)
  ;[[-0.95, 0.3, 1.3], [0.95, 0.3, 1.3], [-0.95, 0.3, -1.3], [0.95, 0.3, -1.3]].forEach(p => {
    const w = new THREE.Mesh(wGeo, darkMat)
    w.rotation.z = Math.PI / 2
    w.position.set(...p)
    group.add(w)
  })

  // headlights
  const hlMat = new THREE.MeshBasicMaterial({ color: 0xffffcc })
  const hlGeo = new THREE.BoxGeometry(0.3, 0.1, 0.05)
  ;[-0.6, 0.6].forEach(x => {
    const hl = new THREE.Mesh(hlGeo, hlMat)
    hl.position.set(x, 0.65, 2.15)
    group.add(hl)
  })

  return group
}
