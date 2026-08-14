import * as THREE from 'three'

export class EgoCar {
  constructor() {
    this.group = new THREE.Group()
    this.group.name = 'EgoCar'

    this.velocity    = 0
    this.steerAngle  = 0
    this.heading     = 0
    this.position    = new THREE.Vector3(60, 0, 10)  // N/S road at x=60 (roads at ±60,±180,±300)

    this.throttle   = 0
    this.brake      = 0
    this.steerInput = 0

    // Physics: rebalanced so car can reach ~40-80 km/h
    // OLD drag=2.5 capped speed at 8/2.5=3.2 m/s=11.5 km/h
    // NEW drag=0.6 → max = 14/0.6=23 m/s=84 km/h
    this.maxSpeed        = 25        // m/s (~90 km/h)
    this.maxReverseSpeed = -3        // reduced to make accidental reverse less dramatic
    this.acceleration    = 10        // slightly lower for smoother acceleration
    this.brakeForce      = 16        // slightly lower for smoother stops
    this.drag            = 0.6
    this.wheelbase       = 4.2
    this.maxSteerAngle   = 0.45

    this.halfW = 1.1
    this.halfL = 2.5

    this._buildMesh()
    this.group.position.copy(this.position)
  }

  _buildMesh() {
    const bodyMat  = new THREE.MeshLambertMaterial({ color: 0x00e5ff })
    const glassMat = new THREE.MeshLambertMaterial({ color: 0x001a33, transparent: true, opacity: 0.7 })
    const wheelMat = new THREE.MeshLambertMaterial({ color: 0x1a1a1a })  // dark charcoal tyre
    const rimMat   = new THREE.MeshLambertMaterial({ color: 0xdddddd })  // bright silver rim
    const lightMat = new THREE.MeshBasicMaterial({ color: 0xffffff })
    const brakeMat = new THREE.MeshBasicMaterial({ color: 0xff2020 })

    const body = new THREE.Mesh(new THREE.BoxGeometry(2.2, 0.8, 5), bodyMat)
    body.position.y = 0.7; body.castShadow = true; this.group.add(body)

    const cabin = new THREE.Mesh(new THREE.BoxGeometry(1.8, 0.7, 2.8), bodyMat)
    cabin.position.set(0, 1.35, 0.2); cabin.castShadow = true; this.group.add(cabin)

    const wind = new THREE.Mesh(new THREE.BoxGeometry(1.7, 0.6, 0.1), glassMat)
    wind.position.set(0, 1.35, 1.6); wind.rotation.x = 0.3; this.group.add(wind)

    const rear = new THREE.Mesh(new THREE.BoxGeometry(1.7, 0.6, 0.1), glassMat)
    rear.position.set(0, 1.35, -1.2); rear.rotation.x = -0.3; this.group.add(rear)

    const hlGeo = new THREE.BoxGeometry(0.4, 0.15, 0.1)
    ;[-0.7, 0.7].forEach(x => {
      const hl = new THREE.Mesh(hlGeo, lightMat)
      hl.position.set(x, 0.75, 2.55); this.group.add(hl)
      const light = new THREE.SpotLight(0xffffff, 2, 30, Math.PI/6, 0.3)
      light.position.set(x, 0.75, 2.55)
      light.target.position.set(x*0.5, 0, 15)
      this.group.add(light); this.group.add(light.target)
    })

    const tlGeo = new THREE.BoxGeometry(0.5, 0.15, 0.1)
    ;[-0.8, 0.8].forEach(x => {
      const tl = new THREE.Mesh(tlGeo, brakeMat)
      tl.position.set(x, 0.75, -2.55); this.group.add(tl)
    })

    // Wheels — y=0.38 so bottom just touches ground (radius=0.38, was 0.35 = buried)
    const WHEEL_R = 0.38
    const wheelPos = [
      [-1.1, WHEEL_R, 1.6], [1.1, WHEEL_R, 1.6],
      [-1.1, WHEEL_R, -1.6],[1.1, WHEEL_R, -1.6]
    ]
    this.wheelMeshes = []
    wheelPos.forEach(pos => {
      // Tyre — wider (0.36) and rounder (16 segments)
      const w = new THREE.Mesh(
        new THREE.CylinderGeometry(WHEEL_R, WHEEL_R, 0.36, 16), wheelMat)
      w.rotation.z = Math.PI / 2
      w.position.set(...pos)
      w.castShadow = true
      this.group.add(w)

      // Rim — bright silver, slightly narrower than tyre
      const r = new THREE.Mesh(
        new THREE.CylinderGeometry(0.26, 0.26, 0.37, 10), rimMat)
      r.rotation.z = Math.PI / 2
      r.position.set(...pos)
      r.castShadow = false
      this.group.add(r)

      // Hub cap face — small disc at each outer end so rim face is visible
      const hubGeo = new THREE.CircleGeometry(0.12, 8)
      const hubMat = new THREE.MeshBasicMaterial({ color: 0xffffff })
      const side = pos[0] > 0 ? 1 : -1
      const hub = new THREE.Mesh(hubGeo, hubMat)
      hub.rotation.y = Math.PI / 2
      hub.position.set(pos[0] + side * 0.19, pos[1], pos[2])
      this.group.add(hub)

      this.wheelMeshes.push(w)
    })

    const dome = new THREE.Mesh(new THREE.SphereGeometry(0.25,8,8),
      new THREE.MeshLambertMaterial({ color: 0x333344 }))
    dome.position.set(0, 2.05, 0.2); this.group.add(dome)

    this.carGlow = new THREE.PointLight(0x00e5ff, 0.5, 6)
    this.carGlow.position.set(0, 0.2, 0); this.group.add(this.carGlow)
  }

  setControls({ throttle = 0, brake = 0, steer = 0 }) {
    this.throttle   = Math.max(0, Math.min(1, throttle))
    this.brake      = Math.max(0, Math.min(1, brake))
    this.steerInput = Math.max(-1, Math.min(1, steer))
  }

  update(delta) {
    // Smooth steering interpolation (faster response = 12 vs old 8)
    const targetSteer = this.steerInput * this.maxSteerAngle
    this.steerAngle  += (targetSteer - this.steerAngle) * Math.min(1, delta * 12)

    const traction = this.throttle * this.acceleration
    const drag     = this.velocity * this.drag

    // KEY FIX: only apply brake force if moving in the braked direction
    let brakeAcc = 0
    if (this.velocity > 0.05) {
      brakeAcc = this.brake * this.brakeForce
    } else if (this.velocity < -0.05) {
      brakeAcc = -this.brake * this.brakeForce
    }

    let accel = traction - brakeAcc - drag
    if (Math.abs(this.velocity) < 0.05 && this.throttle === 0) {
      accel = -this.velocity * 15   // snap to zero
    }

    // Smooth velocity integration — limit how fast accel can change each frame
    const rawAccel    = accel
    const maxAccelDt  = 18 * delta   // max velocity change per frame
    const clampedDv   = Math.max(-maxAccelDt, Math.min(maxAccelDt, rawAccel * delta))
    this.velocity    += clampedDv
    this.velocity     = Math.max(this.maxReverseSpeed, Math.min(this.maxSpeed, this.velocity))

    if (Math.abs(this.velocity) > 0.05) {
      const turnRadius = this.wheelbase / Math.tan(Math.abs(this.steerAngle) + 0.001)
      const angularVel = this.velocity / turnRadius
      this.heading    -= angularVel * Math.sign(this.steerAngle) * delta
    }

    this.position.x += Math.sin(this.heading) * this.velocity * delta
    this.position.z += Math.cos(this.heading) * this.velocity * delta

    // Smooth visual position/heading with light lerp to eliminate micro-jitter
    this.group.position.lerp(this.position, Math.min(1, delta * 30))
    const headingDiff = ((this.heading - this.group.rotation.y) + Math.PI) % (2 * Math.PI) - Math.PI
    this.group.rotation.y += headingDiff * Math.min(1, delta * 25)

    const wheelRot = (this.velocity * delta) / 0.38
    this.wheelMeshes.forEach(w => { w.rotation.x += wheelRot })

    if (this.carGlow) {
      this.carGlow.intensity = 0.3 + Math.abs(this.velocity) / this.maxSpeed * 0.8
    }
  }

  getBoundingBox() {
    return { x: this.position.x, z: this.position.z,
             hw: this.halfW, hl: this.halfL, heading: this.heading }
  }

  getTelemetry() {
    return {
      speed:    Math.abs(this.velocity * 3.6),
      velocity: this.velocity,
      heading:  this.heading,   // radians
      position: { x: this.position.x, z: this.position.z },
      steer:    this.steerAngle,
      gear:     this.velocity >= -0.05 ? 'D' : 'R',
    }
  }
}
