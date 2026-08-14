import * as THREE from 'three'

export class CameraManager {
  constructor(camera, renderer) {
    this.camera = camera
    this.renderer = renderer
    this.mode = 'chase'

    // Smooth positions
    this._smoothPos = new THREE.Vector3()
    this._smoothTarget = new THREE.Vector3()
    this._firstFrame = true
  }

  setMode(mode) {
    this.mode = mode
    this._firstFrame = true
  }

  update(delta, carGroup, carVelocity) {
    const carPos = carGroup.position
    const carHeading = carGroup.rotation.y

    let targetPos = new THREE.Vector3()
    let lookAt = new THREE.Vector3()
    let lerpSpeed = 5

    switch (this.mode) {
      case 'chase': {
        // Behind and above the car
        const behindDist = 10 + Math.abs(carVelocity) * 0.3
        const height = 4.5
        const behindX = carPos.x - Math.sin(carHeading) * behindDist
        const behindZ = carPos.z - Math.cos(carHeading) * behindDist
        targetPos.set(behindX, carPos.y + height, behindZ)
        lookAt.set(
          carPos.x + Math.sin(carHeading) * 5,
          carPos.y + 1,
          carPos.z + Math.cos(carHeading) * 5
        )
        lerpSpeed = 6
        break
      }

      case 'hood': {
        // First person / hood cam
        const fwdX = Math.sin(carHeading)
        const fwdZ = Math.cos(carHeading)
        targetPos.set(
          carPos.x + fwdX * 1.5,
          carPos.y + 1.8,
          carPos.z + fwdZ * 1.5
        )
        lookAt.set(
          carPos.x + fwdX * 20,
          carPos.y + 1.4,
          carPos.z + fwdZ * 20
        )
        lerpSpeed = 20
        break
      }

      case 'bird': {
        // Top-down
        targetPos.set(carPos.x, carPos.y + 50, carPos.z + 5)
        lookAt.set(carPos.x, carPos.y, carPos.z)
        lerpSpeed = 3
        break
      }

      case 'cinematic': {
        // Orbit around car
        const t = Date.now() * 0.0003
        const r = 18
        targetPos.set(
          carPos.x + Math.sin(t) * r,
          carPos.y + 7,
          carPos.z + Math.cos(t) * r
        )
        lookAt.copy(carPos).add(new THREE.Vector3(0, 1.5, 0))
        lerpSpeed = 3
        break
      }
    }

    if (this._firstFrame) {
      this._smoothPos.copy(targetPos)
      this._smoothTarget.copy(lookAt)
      this._firstFrame = false
    }

    const alpha = Math.min(1, lerpSpeed * delta)
    this._smoothPos.lerp(targetPos, alpha)
    this._smoothTarget.lerp(lookAt, alpha)

    this.camera.position.copy(this._smoothPos)
    this.camera.lookAt(this._smoothTarget)
  }
}
