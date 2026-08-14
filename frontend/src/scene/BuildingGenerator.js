import * as THREE from 'three'
import { BLOCK_SIZE, ROAD_WIDTH, CITY_GRID } from './RoadNetwork.js'

// Darker, more saturated palette — stands out against the light grey road & green ground
const BUILDING_COLORS = [
  0x7a5c44, // dark warm terracotta
  0x3d4f5c, // deep blue-grey slate
  0x8b4513, // dark brick / saddle brown
  0x4a5568, // charcoal concrete
  0x2d6a4f, // deep forest green
  0x6b4226, // dark rust brick
  0x3c3c54, // dark indigo
  0x5a4a3a, // dark adobe
  0x704214, // deep sienna
  0x2c4a3e, // dark teal
  0x8b2252, // burgundy
  0x4a4040, // dark warm grey
]

const WINDOW_COLORS = [0x9fc8e0, 0x7ab0c8, 0xb8d8f0, 0x6899b8, 0x88c0d8]

function randInt(min, max) { return Math.floor(Math.random() * (max - min + 1)) + min }
function rand(min, max) { return Math.random() * (max - min) + min }

function createBuilding(w, h, d, color, seed) {
  const group = new THREE.Group()

  // Main body
  const geo = new THREE.BoxGeometry(w, h, d)
  const mat = new THREE.MeshLambertMaterial({ color })
  const mesh = new THREE.Mesh(geo, mat)
  mesh.castShadow = true
  mesh.receiveShadow = true
  mesh.position.y = h / 2
  group.add(mesh)

  // Rooftop details
  if (Math.random() > 0.4) {
    const rtH = rand(1, 4)
    const rtGeo = new THREE.BoxGeometry(w * 0.6, rtH, d * 0.6)
    const rtMesh = new THREE.Mesh(rtGeo, new THREE.MeshLambertMaterial({ color: 0xa09080 })) // warm grey roof
    rtMesh.position.y = h + rtH / 2
    rtMesh.castShadow = true
    group.add(rtMesh)
  }

  // Water tower on some buildings
  if (Math.random() > 0.8) {
    const cylGeo = new THREE.CylinderGeometry(0.8, 1, 3, 8)
    const cyl = new THREE.Mesh(cylGeo, new THREE.MeshLambertMaterial({ color: 0x8B7355 }))
    cyl.position.set(w * 0.3, h + 1.5, d * 0.3)
    group.add(cyl)
  }

  // Window grid — daytime: windows are reflective glass (sky-blue tint, mostly transparent)
  const winMat = new THREE.MeshBasicMaterial({
    color: WINDOW_COLORS[seed % WINDOW_COLORS.length],
    transparent: true,
    opacity: Math.random() > 0.5 ? 0.55 : 0.15  // reflective glass in daylight
  })

  const cols = Math.max(2, Math.floor(w / 3))
  const rows = Math.max(2, Math.floor(h / 4))
  const winW = (w * 0.7) / cols
  const winH = (h * 0.7) / rows

  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      if (Math.random() > 0.25) { // some windows dark
        const wGeo = new THREE.PlaneGeometry(winW * 0.6, winH * 0.6)
        const wMat = new THREE.MeshBasicMaterial({
          color: WINDOW_COLORS[Math.floor(Math.random() * WINDOW_COLORS.length)],
          transparent: true,
          opacity: Math.random() > 0.4 ? 0.85 : 0.05
        })
        const wMesh = new THREE.Mesh(wGeo, wMat)
        const wx = -w / 2 + (w / cols) * (c + 0.5)
        const wy = (h / rows) * (r + 0.5) - h * 0.1
        wMesh.position.set(wx, wy, d / 2 + 0.05)
        group.add(wMesh)

        // Back face windows
        const wMesh2 = wMesh.clone()
        wMesh2.rotation.y = Math.PI
        wMesh2.position.z = -d / 2 - 0.05
        group.add(wMesh2)
      }
    }
  }

  // Side windows
  const sideRows = Math.max(2, Math.floor(h / 4))
  const sideCols = Math.max(2, Math.floor(d / 3))
  for (let r = 0; r < sideRows; r++) {
    for (let c = 0; c < sideCols; c++) {
      if (Math.random() > 0.3) {
        const wGeo = new THREE.PlaneGeometry(winH * 0.6, winH * 0.6)
        const wMat = new THREE.MeshBasicMaterial({
          color: WINDOW_COLORS[Math.floor(Math.random() * WINDOW_COLORS.length)],
          transparent: true,
          opacity: Math.random() > 0.4 ? 0.8 : 0.05
        })
        const wMesh = new THREE.Mesh(wGeo, wMat)
        wMesh.rotation.y = Math.PI / 2
        const wz = -d / 2 + (d / sideCols) * (c + 0.5)
        const wy = (h / sideRows) * (r + 0.5) - h * 0.1
        wMesh.position.set(w / 2 + 0.05, wy, wz)
        group.add(wMesh)
        const wMesh2 = wMesh.clone()
        wMesh2.rotation.y = -Math.PI / 2
        wMesh2.position.x = -w / 2 - 0.05
        group.add(wMesh2)
      }
    }
  }

  return group
}

export function createBuildings() {
  const group = new THREE.Group()
  group.name = 'Buildings'

  const innerSize = BLOCK_SIZE - ROAD_WIDTH - 6 // block interior
  const margin = 4

  let seed = 0
  for (let r = 0; r < CITY_GRID; r++) {
    for (let c = 0; c < CITY_GRID; c++) {
      const blockCX = (c - CITY_GRID / 2) * BLOCK_SIZE + BLOCK_SIZE / 2
      const blockCZ = (r - CITY_GRID / 2) * BLOCK_SIZE + BLOCK_SIZE / 2

      // Pack multiple buildings per block
      const bldgCount = randInt(1, 4)
      const usable = innerSize - margin * 2

      for (let b = 0; b < bldgCount; b++) {
        seed++
        const bW = rand(8, usable / bldgCount - 2)
        const bD = rand(8, usable / bldgCount - 2)
        const bH = rand(8, 60)
        const color = BUILDING_COLORS[seed % BUILDING_COLORS.length]

        const building = createBuilding(bW, bH, bD, color, seed)

        // Position within block
        const offsetX = rand(-usable / 4, usable / 4)
        const offsetZ = rand(-usable / 4, usable / 4)
        building.position.set(blockCX + offsetX, 0, blockCZ + offsetZ)
        building.rotation.y = rand(0, Math.PI * 2)

        group.add(building)
      }
    }
  }

  return group
}

// Street lamps at intersections and mid-blocks
export function createStreetLamps() {
  const group = new THREE.Group()
  group.name = 'StreetLamps'

  const poleGeo = new THREE.CylinderGeometry(0.1, 0.15, 6, 6)
  const poleMat = new THREE.MeshLambertMaterial({ color: 0x888899 })
  const lampGeo = new THREE.SphereGeometry(0.4, 8, 8)
  const lampMat = new THREE.MeshBasicMaterial({ color: 0xfffacd })

  const intersections = []
  for (let r = 0; r <= CITY_GRID; r++) {
    for (let c = 0; c <= CITY_GRID; c++) {
      intersections.push({
        x: (c - CITY_GRID / 2) * BLOCK_SIZE,
        z: (r - CITY_GRID / 2) * BLOCK_SIZE
      })
    }
  }

    intersections.forEach(({ x, z }) => {
    const offsets = [
      [ROAD_WIDTH / 2 + 5, ROAD_WIDTH / 2 + 5],
      [-ROAD_WIDTH / 2 - 5, ROAD_WIDTH / 2 + 5],
      [ROAD_WIDTH / 2 + 5, -ROAD_WIDTH / 2 - 5],
      [-ROAD_WIDTH / 2 - 5, -ROAD_WIDTH / 2 - 5],
    ]
    offsets.forEach(([ox, oz]) => {
      const pole = new THREE.Mesh(poleGeo, poleMat)
      pole.position.set(x + ox, 3, z + oz)
      pole.castShadow = true
      group.add(pole)

      const lamp = new THREE.Mesh(lampGeo, lampMat)
      lamp.position.set(x + ox, 6.2, z + oz)
      group.add(lamp)

      // Reduced point light — daylight makes street lamps subtle
      const light = new THREE.PointLight(0xfffacd, 0.3, 20)
      light.position.set(x + ox, 6, z + oz)
      group.add(light)
    })
  })

  return group
}
