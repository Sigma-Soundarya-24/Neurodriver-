import React, { useRef, useEffect } from 'react'
import { BLOCK_SIZE, ROAD_WIDTH, CITY_GRID } from '../scene/RoadNetwork.js'

const SIZE = 160
const SCALE = SIZE / ((CITY_GRID + 0.5) * BLOCK_SIZE)

function worldToMap(x, z) {
  return {
    mx: SIZE / 2 + x * SCALE,
    mz: SIZE / 2 + z * SCALE,
  }
}

export default function MiniMap({ carPos, carHeading, npcPositions }) {
  const canvasRef = useRef()

  useEffect(() => {
    const ctx = canvasRef.current?.getContext('2d')
    if (!ctx) return

    ctx.clearRect(0, 0, SIZE, SIZE)

    // Background
    ctx.fillStyle = 'rgba(0,5,20,0.88)'
    ctx.fillRect(0, 0, SIZE, SIZE)

    // Roads grid
    ctx.strokeStyle = 'rgba(0,229,255,0.2)'
    ctx.lineWidth = ROAD_WIDTH * SCALE

    for (let i = 0; i <= CITY_GRID; i++) {
      const worldCoord = (i - CITY_GRID / 2) * BLOCK_SIZE
      const sc = SIZE / 2 + worldCoord * SCALE

      // Horizontal
      ctx.beginPath()
      ctx.moveTo(0, sc)
      ctx.lineTo(SIZE, sc)
      ctx.stroke()

      // Vertical
      ctx.beginPath()
      ctx.moveTo(sc, 0)
      ctx.lineTo(sc, SIZE)
      ctx.stroke()
    }

    // NPC vehicles
    if (npcPositions) {
      ctx.fillStyle = 'rgba(255,150,50,0.8)'
      npcPositions.forEach(({ x, z }) => {
        const { mx, mz } = worldToMap(x, z)
        ctx.beginPath()
        ctx.arc(mx, mz, 2.5, 0, Math.PI * 2)
        ctx.fill()
      })
    }

    // Ego car
    if (carPos) {
      const { mx, mz } = worldToMap(carPos.x, carPos.z)
      ctx.save()
      ctx.translate(mx, mz)
      ctx.rotate(carHeading || 0)

      // Car triangle
      ctx.fillStyle = '#00e5ff'
      ctx.shadowColor = '#00e5ff'
      ctx.shadowBlur = 8
      ctx.beginPath()
      ctx.moveTo(0, -5)
      ctx.lineTo(-3, 4)
      ctx.lineTo(3, 4)
      ctx.closePath()
      ctx.fill()
      ctx.restore()
    }

    // Border
    ctx.strokeStyle = 'rgba(0,229,255,0.3)'
    ctx.lineWidth = 1
    ctx.strokeRect(0, 0, SIZE, SIZE)

    // Label
    ctx.fillStyle = 'rgba(0,229,255,0.4)'
    ctx.font = '8px Share Tech Mono'
    ctx.fillText('MAP', 6, 14)

  }, [carPos, carHeading, npcPositions])

  return (
    <div style={{
      position: 'absolute', bottom: 20, left: 20,
      width: SIZE, height: SIZE,
      border: '1px solid rgba(0,229,255,0.25)',
      borderRadius: 4,
      overflow: 'hidden',
      boxShadow: '0 0 20px rgba(0,229,255,0.1)',
    }}>
      <canvas ref={canvasRef} width={SIZE} height={SIZE} />
    </div>
  )
}
