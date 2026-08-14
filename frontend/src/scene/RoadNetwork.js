import * as THREE from 'three'

export const ROAD_WIDTH = 16
export const BLOCK_SIZE = 120
export const CITY_GRID = 5 // 5x5 grid of blocks

// Returns array of { x, z } intersection centers
export function getIntersections() {
  const pts = []
  for (let r = 0; r <= CITY_GRID; r++) {
    for (let c = 0; c <= CITY_GRID; c++) {
      pts.push({
        x: (c - CITY_GRID / 2) * BLOCK_SIZE,
        z: (r - CITY_GRID / 2) * BLOCK_SIZE
      })
    }
  }
  return pts
}

export function createRoadNetwork() {
  const group = new THREE.Group()
  group.name = 'RoadNetwork'

  const roadMat     = new THREE.MeshLambertMaterial({ color: 0x555566 })  // warm medium-grey asphalt
  const lineMat     = new THREE.MeshLambertMaterial({ color: 0xffffff })  // bright white edge lines
  const yellowMat   = new THREE.MeshLambertMaterial({ color: 0xffe840 })  // vivid yellow centre dashes
  const sidewalkMat = new THREE.MeshLambertMaterial({ color: 0xc8b89a })  // light beige concrete

  const half = (CITY_GRID / 2) * BLOCK_SIZE

  // ── Ground plane ──────────────────────────────────────────────────
  const groundGeo = new THREE.PlaneGeometry(half * 2 + ROAD_WIDTH * 2, half * 2 + ROAD_WIDTH * 2)
  const groundMesh = new THREE.Mesh(groundGeo, new THREE.MeshLambertMaterial({ color: 0x6b8c42 })) // grassy green
  groundMesh.rotation.x = -Math.PI / 2
  groundMesh.receiveShadow = true
  group.add(groundMesh)

  // ── Helper: horizontal road segment ───────────────────────────────
  function addRoadH(x, z, length) {
    const geo = new THREE.PlaneGeometry(length, ROAD_WIDTH)
    const mesh = new THREE.Mesh(geo, roadMat)
    mesh.rotation.x = -Math.PI / 2
    mesh.position.set(x, 0.01, z)
    mesh.receiveShadow = true
    group.add(mesh)
  }

  function addRoadV(x, z, length) {
    const geo = new THREE.PlaneGeometry(ROAD_WIDTH, length)
    const mesh = new THREE.Mesh(geo, roadMat)
    mesh.rotation.x = -Math.PI / 2
    mesh.position.set(x, 0.01, z)
    mesh.receiveShadow = true
    group.add(mesh)
  }

  // ── Intersection squares ───────────────────────────────────────────
  function addIntersection(x, z) {
    const geo = new THREE.PlaneGeometry(ROAD_WIDTH, ROAD_WIDTH)
    const mesh = new THREE.Mesh(geo, roadMat)
    mesh.rotation.x = -Math.PI / 2
    mesh.position.set(x, 0.015, z)
    mesh.receiveShadow = true
    group.add(mesh)
  }

  // ── Dashed center line ─────────────────────────────────────────────
  function addCenterDashH(x, z, length) {
    const dashLen = 4, gap = 4
    const count = Math.floor(length / (dashLen + gap))
    for (let i = 0; i < count; i++) {
      const geo = new THREE.PlaneGeometry(dashLen, 0.40)  // wider for CV visibility
      const m = new THREE.Mesh(geo, yellowMat)
      m.rotation.x = -Math.PI / 2
      const startX = x - length / 2 + i * (dashLen + gap) + dashLen / 2
      m.position.set(startX, 0.03, z)
      group.add(m)
    }
  }

  function addCenterDashV(x, z, length) {
    const dashLen = 4, gap = 4
    const count = Math.floor(length / (dashLen + gap))
    for (let i = 0; i < count; i++) {
      const geo = new THREE.PlaneGeometry(0.40, dashLen)  // wider for CV visibility
      const m = new THREE.Mesh(geo, yellowMat)
      m.rotation.x = -Math.PI / 2
      const startZ = z - length / 2 + i * (dashLen + gap) + dashLen / 2
      m.position.set(x, 0.03, startZ)
      group.add(m)
    }
  }

  // ── Lane edge lines ─────────────────────────────────────────────────
  function addEdgeLinesH(x, z, length) {
    [-ROAD_WIDTH / 2 + 0.3, ROAD_WIDTH / 2 - 0.3].forEach(offset => {
      const geo = new THREE.PlaneGeometry(length, 0.40)  // wider white lines for CV
      const m = new THREE.Mesh(geo, lineMat)
      m.rotation.x = -Math.PI / 2
      m.position.set(x, 0.03, z + offset)
      group.add(m)
    })
  }

  function addEdgeLinesV(x, z, length) {
    [-ROAD_WIDTH / 2 + 0.3, ROAD_WIDTH / 2 - 0.3].forEach(offset => {
      const geo = new THREE.PlaneGeometry(0.40, length)  // wider white lines for CV
      const m = new THREE.Mesh(geo, lineMat)
      m.rotation.x = -Math.PI / 2
      m.position.set(x + offset, 0.03, z)
      group.add(m)
    })
  }

  // ── Sidewalks ───────────────────────────────────────────────────────
  function addSidewalk(x, z, w, h) {
    const geo = new THREE.PlaneGeometry(w, h)
    const m = new THREE.Mesh(geo, sidewalkMat)
    m.rotation.x = -Math.PI / 2
    m.position.set(x, 0.02, z)
    m.receiveShadow = true
    group.add(m)
  }

  // ── Build the grid ──────────────────────────────────────────────────
  const segLen = BLOCK_SIZE - ROAD_WIDTH

  for (let r = 0; r <= CITY_GRID; r++) {
    for (let c = 0; c <= CITY_GRID; c++) {
      const ix = (c - CITY_GRID / 2) * BLOCK_SIZE
      const iz = (r - CITY_GRID / 2) * BLOCK_SIZE

      addIntersection(ix, iz)

      // Horizontal road going right
      if (c < CITY_GRID) {
        const midX = ix + BLOCK_SIZE / 2
        addRoadH(midX, iz, segLen)
        addCenterDashH(midX, iz, segLen)
        addEdgeLinesH(midX, iz, segLen)
      }

      // Vertical road going down
      if (r < CITY_GRID) {
        const midZ = iz + BLOCK_SIZE / 2
        addRoadV(ix, midZ, segLen)
        addCenterDashV(ix, midZ, segLen)
        addEdgeLinesV(ix, midZ, segLen)
      }
    }
  }

  // ── Sidewalks around each block ─────────────────────────────────────
  const swW = 3
  for (let r = 0; r < CITY_GRID; r++) {
    for (let c = 0; c < CITY_GRID; c++) {
      const bx = (c - CITY_GRID / 2) * BLOCK_SIZE + BLOCK_SIZE / 2
      const bz = (r - CITY_GRID / 2) * BLOCK_SIZE + BLOCK_SIZE / 2
      const inner = BLOCK_SIZE - ROAD_WIDTH
      // top/bottom
      addSidewalk(bx, bz - inner / 2 + swW / 2, inner - ROAD_WIDTH, swW)
      addSidewalk(bx, bz + inner / 2 - swW / 2, inner - ROAD_WIDTH, swW)
      // left/right
      addSidewalk(bx - inner / 2 + swW / 2, bz, swW, inner - ROAD_WIDTH)
      addSidewalk(bx + inner / 2 - swW / 2, bz, swW, inner - ROAD_WIDTH)
    }
  }

  return group
}

// Zebra crossing at each intersection
export function createCrosswalks() {
  const group = new THREE.Group()
  group.name = 'Crosswalks'
  const mat = new THREE.MeshLambertMaterial({ color: 0xe0e0e0 })
  const intersections = getIntersections()

  intersections.forEach(({ x, z }) => {
    for (let side = 0; side < 4; side++) {
      const angle = side * Math.PI / 2
      for (let i = -2; i <= 2; i++) {
        const geo = new THREE.PlaneGeometry(0.8, ROAD_WIDTH * 0.35)
        const m = new THREE.Mesh(geo, mat)
        m.rotation.x = -Math.PI / 2
        m.rotation.z = angle
        const dist = ROAD_WIDTH / 2 + 1.5
        const ox = Math.sin(angle) * dist
        const oz = Math.cos(angle) * dist
        const px = i * 1.2 * Math.cos(angle)
        const pz = i * 1.2 * -Math.sin(angle)
        m.position.set(x + ox + px, 0.025, z + oz + pz)
        group.add(m)
      }
    }
  })
  return group
}
