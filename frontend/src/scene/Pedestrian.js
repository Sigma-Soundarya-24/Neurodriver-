import * as THREE from 'three'
import { BLOCK_SIZE, ROAD_WIDTH, CITY_GRID } from './RoadNetwork.js'

function rand(min, max) { return Math.random() * (max - min) + min }

const SKIN_TONES   = [0xffdbac, 0xf1c27d, 0xe0ac69, 0xc68642, 0x8d5524]
const SHIRT_COLORS = [0xff6b6b, 0x4d96ff, 0x6bcb77, 0xffd93d, 0xc77dff, 0xff9f1c]
const PANT_COLORS  = [0x1a1a2e, 0x2c3e50, 0x34495e, 0x6c757d, 0x495057]

function buildPedestrianMesh() {
  const group   = new THREE.Group()
  const skin    = SKIN_TONES[Math.floor(Math.random() * SKIN_TONES.length)]
  const shirt   = SHIRT_COLORS[Math.floor(Math.random() * SHIRT_COLORS.length)]
  const pants   = PANT_COLORS[Math.floor(Math.random() * PANT_COLORS.length)]

  const skinMat  = new THREE.MeshLambertMaterial({ color: skin })
  const shirtMat = new THREE.MeshLambertMaterial({ color: shirt })
  const pantsMat = new THREE.MeshLambertMaterial({ color: pants })

  const torso = new THREE.Mesh(new THREE.BoxGeometry(0.35, 0.5, 0.22), shirtMat)
  torso.position.y = 1.0
  torso.castShadow = true
  group.add(torso)

  const head = new THREE.Mesh(new THREE.SphereGeometry(0.17, 8, 8), skinMat)
  head.position.y = 1.55
  head.castShadow = true
  group.add(head)

  const legGeo = new THREE.BoxGeometry(0.13, 0.46, 0.13)
  const legL   = new THREE.Mesh(legGeo, pantsMat)
  legL.position.set(-0.1, 0.52, 0)
  group.add(legL)

  const legR = new THREE.Mesh(legGeo, pantsMat)
  legR.position.set(0.1, 0.52, 0)
  group.add(legR)

  const armGeo = new THREE.BoxGeometry(0.1, 0.42, 0.1)
  const armL   = new THREE.Mesh(armGeo, shirtMat)
  armL.position.set(-0.26, 0.98, 0)
  group.add(armL)

  const armR = new THREE.Mesh(armGeo, shirtMat)
  armR.position.set(0.26, 0.98, 0)
  group.add(armR)

  return { group, legL, legR, armL, armR }
}

export class PedestrianManager {
  constructor(count = 22) {
    this.group = new THREE.Group()
    this.group.name = 'Pedestrians'
    this.peds = []
    this._spawn(count)
  }

  _spawn(count) {
    for (let i = 0; i < count; i++) {
      const { group, legL, legR, armL, armR } = buildPedestrianMesh()

      const col      = Math.floor(Math.random() * CITY_GRID)
      const row      = Math.floor(Math.random() * CITY_GRID)
      const bx       = (col - CITY_GRID / 2) * BLOCK_SIZE + BLOCK_SIZE / 2
      const bz       = (row - CITY_GRID / 2) * BLOCK_SIZE + BLOCK_SIZE / 2
      const side     = Math.floor(Math.random() * 4)
      const halfInner = (BLOCK_SIZE - ROAD_WIDTH) / 2 - 2

      let px, pz, heading
      switch (side) {
        case 0: px = bx + rand(-halfInner, halfInner); pz = bz - halfInner; heading = 0;           break
        case 1: px = bx + rand(-halfInner, halfInner); pz = bz + halfInner; heading = Math.PI;     break
        case 2: px = bx - halfInner; pz = bz + rand(-halfInner, halfInner); heading = Math.PI / 2; break
        default:px = bx + halfInner; pz = bz + rand(-halfInner, halfInner); heading = -Math.PI / 2
      }

      group.position.set(px, 0, pz)
      group.rotation.y = heading

      const ped = {
        group, legL, legR, armL, armR,
        position:  new THREE.Vector3(px, 0, pz),
        heading,
        speed:     rand(0.8, 1.8),
        walkPhase: rand(0, Math.PI * 2),
        waypoints: generateSidewalkWaypoints(bx, bz, halfInner),
        wpIdx:     0,
        waitTimer: 0,
      }

      this.group.add(group)
      this.peds.push(ped)
    }
  }

  update(delta) {
    this.peds.forEach(ped => {
      if (ped.waitTimer > 0) { ped.waitTimer -= delta; return }

      const target = ped.waypoints[ped.wpIdx]
      const dx   = target.x - ped.position.x
      const dz   = target.z - ped.position.z
      const dist = Math.sqrt(dx * dx + dz * dz)

      if (dist < 0.5) {
        ped.wpIdx     = (ped.wpIdx + 1) % ped.waypoints.length
        ped.waitTimer = rand(0, 1.5)
        return
      }

      ped.heading     = Math.atan2(dx, dz)
      const step      = ped.speed * delta
      ped.position.x += (dx / dist) * step
      ped.position.z += (dz / dist) * step

      ped.group.position.copy(ped.position)
      ped.group.rotation.y = ped.heading

      ped.walkPhase     += delta * ped.speed * 5
      const swing        = Math.sin(ped.walkPhase) * 0.4
      ped.legL.rotation.x =  swing
      ped.legR.rotation.x = -swing
      ped.armL.rotation.x = -swing * 0.6
      ped.armR.rotation.x =  swing * 0.6
    })
  }

  // ── Returns positions for backend obstacle awareness ──────────────────────
  getPositions() {
    return this.peds.map(p => ({
      x:       p.position.x,
      z:       p.position.z,
      heading: p.heading,
      type:    'pedestrian',
    }))
  }
}

function generateSidewalkWaypoints(bx, bz, halfInner) {
  const margin = 3
  const h = halfInner - margin
  return [
    { x: bx - h, z: bz - h },
    { x: bx + h, z: bz - h },
    { x: bx + h, z: bz + h },
    { x: bx - h, z: bz + h },
  ]
}
