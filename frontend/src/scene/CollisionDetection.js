import * as THREE from 'three'

// Simple AABB collision check (axis-aligned for now, good enough for grid roads)
export function checkCollisionAABB(a, b) {
  // a, b: { x, z, hw, hl } (half-width, half-length)
  return (
    Math.abs(a.x - b.x) < a.hw + b.hw &&
    Math.abs(a.z - b.z) < a.hl + b.hl
  )
}

// OBB (Oriented Bounding Box) separating axis test
export function checkOBB(a, b) {
  // a, b: { x, z, hw, hl, heading }
  const dx = b.x - a.x
  const dz = b.z - a.z

  const axes = [
    { x: Math.cos(a.heading), z: Math.sin(a.heading) },
    { x: -Math.sin(a.heading), z: Math.cos(a.heading) },
    { x: Math.cos(b.heading), z: Math.sin(b.heading) },
    { x: -Math.sin(b.heading), z: Math.cos(b.heading) },
  ]

  for (const axis of axes) {
    const proj_d = Math.abs(dx * axis.x + dz * axis.z)

    const ra = Math.abs(a.hw * Math.cos(a.heading - Math.atan2(axis.z, axis.x))) +
               Math.abs(a.hl * Math.sin(a.heading - Math.atan2(axis.z, axis.x)))
    const rb = Math.abs(b.hw * Math.cos(b.heading - Math.atan2(axis.z, axis.x))) +
               Math.abs(b.hl * Math.sin(b.heading - Math.atan2(axis.z, axis.x)))

    if (proj_d > ra + rb) return false
  }
  return true
}

// Raycast from car forward to detect obstacles
export function forwardRaycast(scene, carPosition, carHeading, maxDist = 25) {
  const raycaster = new THREE.Raycaster()
  const origin = new THREE.Vector3(carPosition.x, 1, carPosition.z)
  const dir = new THREE.Vector3(Math.sin(carHeading), 0, Math.cos(carHeading)).normalize()
  raycaster.set(origin, dir)
  raycaster.far = maxDist

  const hits = raycaster.intersectObjects(scene.children, true)
  const filtered = hits.filter(h => {
    const name = h.object?.parent?.name || h.object?.name || ''
    return name !== 'RoadNetwork' && name !== 'Crosswalks' && h.distance > 2
  })

  return filtered.length > 0 ? filtered[0].distance : Infinity
}

export class CollisionSystem {
  constructor() {
    this.collisions = []
  }

  check(egoCar, npcManager) {
    const egoBox = egoCar.getBoundingBox()
    this.collisions = []

    npcManager.vehicles.forEach((npc, i) => {
      const npcBox = {
        x: npc.position.x, z: npc.position.z,
        hw: 0.95, hl: 2.1, heading: npc.heading
      }
      if (checkOBB(egoBox, npcBox)) {
        this.collisions.push({ type: 'vehicle', index: i })
      }
    })

    return this.collisions
  }

  hasCollision() { return this.collisions.length > 0 }
}
