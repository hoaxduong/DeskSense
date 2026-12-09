"use client"

import { Html, RoundedBox, Sparkles, useCursor } from "@react-three/drei"
import { type ThreeElements, type ThreeEvent, useFrame } from "@react-three/fiber"
import { useEffect, useMemo, useRef, useState } from "react"
import * as THREE from "three"

import type { RoomView } from "@/components/room/room-state"
import type { Level } from "@/lib/format"

const LEVEL_COLOR: Record<Level, string> = {
  good: "#34d399",
  fair: "#fbbf24",
  poor: "#f87171",
  unknown: "#94a3b8",
}

/** Frame-rate independent easing factor. */
const ease = (dt: number, speed: number) => 1 - Math.exp(-speed * Math.min(dt, 0.1))

/** Hover label + pointer cursor for clickable appliances. */
function useHover(enabled: boolean) {
  const [hovered, setHovered] = useState(false)
  useCursor(hovered && enabled)
  return {
    hovered,
    bind: {
      onPointerOver: (e: ThreeEvent<PointerEvent>) => {
        e.stopPropagation()
        setHovered(true)
      },
      onPointerOut: () => setHovered(false),
    },
  }
}

/**
 * Hover label. Always mounted and shown/hidden from inside: unmounting drei's <Html> (its
 * own React root) throws "removeChild … not a child of this node" in React 19.
 */
function Tag({ children, y, show }: { children: React.ReactNode; y: number; show: boolean }) {
  return (
    <Html position={[0, y, 0]} center distanceFactor={6} zIndexRange={[20, 0]}>
      {show && (
        <div className="pointer-events-none whitespace-nowrap rounded-full bg-black/75 px-2.5 py-1 text-[11px] font-medium text-white shadow-lg backdrop-blur">
          {children}
        </div>
      )}
    </Html>
  )
}

// ---------------------------------------------------------------------------------------
// Air purifier (no SimReady model exists, so it is built here)

export function Purifier({
  view,
  onToggle,
  ...props
}: { view: RoomView; onToggle?: () => void } & ThreeElements["group"]) {
  const on = view.actuators.purifier
  const fan = useRef<THREE.Group>(null!)
  const led = useRef<THREE.MeshStandardMaterial>(null!)
  const speed = useRef(0)
  const { hovered, bind } = useHover(!!onToggle)
  const ledColor = useMemo(() => new THREE.Color(LEVEL_COLOR[view.levels.pm25]), [view.levels.pm25])

  useFrame((_, dt) => {
    speed.current += ((on ? 14 : 0) - speed.current) * ease(dt, 1.5)
    fan.current.rotation.y += speed.current * dt
    led.current.color.lerp(on ? ledColor : new THREE.Color("#3f3f46"), ease(dt, 4))
    led.current.emissive.copy(led.current.color)
    led.current.emissiveIntensity += ((on ? 3.2 : 0) - led.current.emissiveIntensity) * ease(dt, 4)
  })

  return (
    <group
      {...props}
      {...bind}
      onClick={(e) => {
        e.stopPropagation()
        onToggle?.()
      }}
    >
      <mesh position={[0, 0.3, 0]} castShadow receiveShadow>
        <cylinderGeometry args={[0.17, 0.18, 0.6, 48]} />
        <meshStandardMaterial color="#f4f4f5" roughness={0.35} />
      </mesh>
      {/* perforated band */}
      <mesh position={[0, 0.22, 0]}>
        <cylinderGeometry args={[0.1805, 0.1805, 0.32, 48, 1, true]} />
        <meshStandardMaterial color="#d4d4d8" roughness={0.9} />
      </mesh>
      {/* top intake + fan */}
      <mesh position={[0, 0.601, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <circleGeometry args={[0.15, 48]} />
        <meshStandardMaterial color="#27272a" roughness={0.6} />
      </mesh>
      <group ref={fan} position={[0, 0.603, 0]}>
        {[0, 1, 2, 3, 4].map((i) => (
          <mesh key={i} rotation={[-Math.PI / 2, 0, (i * Math.PI * 2) / 5]} position={[0, 0, 0]}>
            <planeGeometry args={[0.025, 0.24]} />
            <meshStandardMaterial color="#71717a" side={THREE.DoubleSide} />
          </mesh>
        ))}
      </group>
      {/* LED ring */}
      <mesh position={[0, 0.6, 0]} rotation={[-Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.162, 0.009, 12, 64]} />
        <meshStandardMaterial ref={led} color="#3f3f46" toneMapped={false} />
      </mesh>
      {on && (
        <Sparkles
          count={30}
          scale={[0.3, 0.6, 0.3]}
          position={[0, 0.95, 0]}
          size={2}
          speed={2}
          color="#a5f3fc"
          opacity={0.6}
        />
      )}
      <Tag y={0.85} show={hovered}>
        Máy lọc không khí · {on ? "đang chạy" : "tắt"}
        {onToggle && " · bấm để " + (on ? "tắt" : "bật")}
      </Tag>
    </group>
  )
}

// ---------------------------------------------------------------------------------------
// Wall-mounted air conditioner (split unit) on the back wall

export function AirConditioner({
  view,
  onToggle,
  ...props
}: { view: RoomView; onToggle?: () => void } & ThreeElements["group"]) {
  const on = view.actuators.ac
  const flap = useRef<THREE.Mesh>(null!)
  const led = useRef<THREE.MeshStandardMaterial>(null!)
  const { hovered, bind } = useHover(!!onToggle)

  useFrame((state, dt) => {
    const k = ease(dt, 2)
    // The flap swings open and sweeps gently while running.
    const target = on ? 0.9 + Math.sin(state.clock.elapsedTime * 0.8) * 0.15 : 0
    flap.current.rotation.x += (target - flap.current.rotation.x) * k
    led.current.emissiveIntensity += ((on ? 3 : 0) - led.current.emissiveIntensity) * k
  })

  return (
    <group
      {...props}
      {...bind}
      onClick={(e) => {
        e.stopPropagation()
        onToggle?.()
      }}
    >
      <RoundedBox args={[0.82, 0.27, 0.2]} radius={0.04} castShadow>
        <meshStandardMaterial color="#fafafa" roughness={0.3} />
      </RoundedBox>
      {/* intake grille on top */}
      {[-0.06, -0.02, 0.02, 0.06].map((z) => (
        <mesh key={z} position={[0, 0.136, z]}>
          <boxGeometry args={[0.72, 0.004, 0.012]} />
          <meshStandardMaterial color="#d4d4d8" />
        </mesh>
      ))}
      {/* outlet + swinging flap */}
      <mesh position={[0, -0.1, 0.06]} rotation={[Math.PI / 2, 0, 0]}>
        <planeGeometry args={[0.7, 0.08]} />
        <meshStandardMaterial color="#3f3f46" side={THREE.DoubleSide} />
      </mesh>
      <mesh ref={flap} position={[0, -0.118, 0.1]}>
        <boxGeometry args={[0.7, 0.006, 0.07]} />
        <meshStandardMaterial color="#f4f4f5" />
      </mesh>
      {/* status LED + temperature digits area */}
      <mesh position={[0.3, -0.03, 0.101]}>
        <circleGeometry args={[0.008, 16]} />
        <meshStandardMaterial ref={led} color="#38bdf8" emissive="#38bdf8" toneMapped={false} />
      </mesh>
      {on && (
        <Sparkles
          count={45}
          scale={[0.8, 0.9, 0.7]}
          position={[0, -0.55, 0.45]}
          size={3}
          speed={1.5}
          color="#e0f2fe"
          opacity={0.7}
        />
      )}
      <Tag y={0.3} show={hovered}>
        Điều hoà · {on ? "đang làm mát" : "tắt"}
        {view.tempC != null && ` · ${view.tempC.toFixed(1)}°C`}
        {onToggle && " · bấm để " + (on ? "tắt" : "bật")}
      </Tag>
    </group>
  )
}

// ---------------------------------------------------------------------------------------
// Window on the left wall (the wall itself is cut around it in the scene)

export const WINDOW = { z0: -1.55, z1: -0.45, y0: 0.95, y1: 2.1 }

export function skyColor(hour: number, daylight: number): THREE.Color {
  const night = new THREE.Color("#0b1530")
  const dawn = new THREE.Color("#f59e7b")
  const day = new THREE.Color("#8ecaf2")
  let c: THREE.Color
  if (hour < 5.5 || hour > 19) c = night
  else if (hour < 7) c = night.clone().lerp(dawn, (hour - 5.5) / 1.5)
  else if (hour < 9) c = dawn.clone().lerp(day, (hour - 7) / 2)
  else if (hour < 16.5) c = day
  else if (hour < 18) c = day.clone().lerp(dawn, (hour - 16.5) / 1.5)
  else c = dawn.clone().lerp(night, (hour - 18) / 1)
  // Overcast / dark scenario greys the sky
  return c.lerp(new THREE.Color("#5b6470"), (1 - daylight) * 0.6)
}

export function RoomWindow({
  view,
  hour,
  onToggle,
}: {
  view: RoomView
  hour: number
  onToggle?: () => void
}) {
  const open = view.actuators.window
  const left = useRef<THREE.Group>(null!)
  const right = useRef<THREE.Group>(null!)
  const { hovered, bind } = useHover(!!onToggle)
  const { z0, z1, y0, y1 } = WINDOW
  const w = z1 - z0
  const h = y1 - y0
  const sky = useMemo(() => skyColor(hour, view.brightness), [hour, view.brightness])

  useFrame((_, dt) => {
    const target = open ? 1.15 : 0
    const k = ease(dt, 2.5)
    left.current.rotation.y += (target - left.current.rotation.y) * k
    right.current.rotation.y += (-target - right.current.rotation.y) * k
  })

  const frame = "#f5f5f4"
  return (
    <group>
      {/* sky behind the opening */}
      <mesh position={[-2.6, (y0 + y1) / 2, (z0 + z1) / 2]} rotation={[0, Math.PI / 2, 0]}>
        <planeGeometry args={[w * 3, h * 3]} />
        <meshBasicMaterial color={sky} toneMapped={false} />
      </mesh>
      {/* frame */}
      <group position={[-2, 0, 0]}>
        {[
          [0, y0, (z0 + z1) / 2, 0.12, 0.05, w + 0.1],
          [0, y1, (z0 + z1) / 2, 0.12, 0.05, w + 0.1],
          [0, (y0 + y1) / 2, z0, 0.12, h, 0.05],
          [0, (y0 + y1) / 2, z1, 0.12, h, 0.05],
        ].map(([x, y, z, sx, sy, sz], i) => (
          <mesh key={i} position={[x, y, z]} castShadow>
            <boxGeometry args={[sx, sy, sz]} />
            <meshStandardMaterial color={frame} roughness={0.4} />
          </mesh>
        ))}
        {/* sill */}
        <mesh position={[0.08, y0 - 0.03, (z0 + z1) / 2]}>
          <boxGeometry args={[0.22, 0.03, w + 0.16]} />
          <meshStandardMaterial color={frame} roughness={0.4} />
        </mesh>
        {/* casements hinged on the outer edges, opening inwards */}
        {(
          [
            [left, z0, 1],
            [right, z1, -1],
          ] as const
        ).map(([ref, hinge, dir], i) => (
          <group
            key={i}
            ref={ref}
            position={[0.02, (y0 + y1) / 2, hinge]}
            {...bind}
            onClick={(e) => {
              e.stopPropagation()
              onToggle?.()
            }}
          >
            <mesh position={[0, 0, (dir * w) / 4]}>
              <boxGeometry args={[0.03, h - 0.06, w / 2 - 0.03]} />
              <meshPhysicalMaterial
                color="#dbeafe"
                roughness={0.05}
                transmission={0.92}
                thickness={0.01}
                transparent
                opacity={0.35}
              />
            </mesh>
            <mesh position={[0, 0, (dir * w) / 4]}>
              <boxGeometry args={[0.045, h - 0.04, 0.03]} />
              <meshStandardMaterial color={frame} />
            </mesh>
          </group>
        ))}
      </group>
      {/* curtain rod + fabric curtain gathered beside the window */}
      <mesh position={[-1.9, y1 + 0.18, (z0 + z1) / 2 + 0.15]} rotation={[Math.PI / 2, 0, 0]}>
        <cylinderGeometry args={[0.012, 0.012, w + 0.7, 12]} />
        <meshStandardMaterial color="#3f3f46" metalness={0.7} roughness={0.3} />
      </mesh>
      <Curtain open={open} top={y1 + 0.17} bottom={0.08} z={z1 + 0.26} />
      {open && (
        <Sparkles
          count={40}
          scale={[1.2, h, w]}
          position={[-1.3, (y0 + y1) / 2, (z0 + z1) / 2]}
          size={2.5}
          speed={1.5}
          color="#e0f2fe"
          opacity={0.7}
          noise={2}
        />
      )}
      <group position={[-1.8, y1 + 0.25, (z0 + z1) / 2]}>
        <Tag y={0} show={hovered}>
          Cửa sổ · {open ? "đang mở" : "đóng"}
          {onToggle && " · bấm để " + (open ? "đóng" : "mở")}
        </Tag>
      </group>
    </group>
  )
}

/**
 * Fabric curtain hanging from the rod: a subdivided plane with vertical folds. With the
 * window open the breeze billows it into the room, more at the hem than at the rod.
 */
function Curtain({
  open,
  top,
  bottom,
  z,
}: {
  open: boolean
  top: number
  bottom: number
  z: number
}) {
  const width = 0.42
  const height = top - bottom
  const wind = useRef(0)
  const geometry = useMemo(() => {
    const g = new THREE.PlaneGeometry(width, height, 24, 32)
    g.rotateY(Math.PI / 2) // hang in the YZ plane, facing +X (into the room)
    return g
  }, [height])
  const base = useMemo(
    () => Float32Array.from(geometry.attributes.position.array as Float32Array),
    [geometry],
  )

  useFrame((state, dt) => {
    wind.current += ((open ? 1 : 0) - wind.current) * ease(dt, 1.2)
    const t = state.clock.elapsedTime
    const pos = geometry.attributes.position.array as Float32Array
    for (let i = 0; i < pos.length; i += 3) {
      const z0 = base[i + 2] // across the curtain
      const y0 = base[i + 1] // along the drop (+height/2 at the rod)
      const drop = (height / 2 - y0) / height // 0 at the rod, 1 at the hem
      const folds = Math.sin((z0 / width) * Math.PI * 7) * 0.025
      const gust = Math.sin(t * 1.8 + z0 * 6 + drop * 2.5) * 0.5 + 0.5
      const billow = wind.current * drop * drop * (0.18 + 0.12 * gust)
      pos[i] = base[i] + folds + billow
      pos[i + 1] = base[i + 1] + wind.current * drop * drop * 0.05 * gust // hem lifts a little
    }
    geometry.attributes.position.needsUpdate = true
    geometry.computeVertexNormals()
  })

  return (
    <mesh geometry={geometry} position={[-1.9, bottom + height / 2, z]} castShadow>
      <meshStandardMaterial color="#efe6da" roughness={0.95} side={THREE.DoubleSide} />
    </mesh>
  )
}

// ---------------------------------------------------------------------------------------
// The ESP32 sensor node on the desk

export function SensorBox({ view, ...props }: { view: RoomView } & ThreeElements["group"]) {
  const led = useRef<THREE.MeshStandardMaterial>(null!)
  const pulse = useRef(0)
  const { hovered, bind } = useHover(true)

  useEffect(() => {
    pulse.current = 1 // new measurement
  }, [view.measuredAt])

  useFrame((_, dt) => {
    pulse.current = Math.max(0, pulse.current - dt * 1.5)
    led.current.emissiveIntensity = view.stale ? 0 : 0.6 + pulse.current * 5
  })

  const color = view.stale ? "#71717a" : view.sim ? "#a78bfa" : "#22d3ee"
  return (
    <group {...props} {...bind}>
      <mesh position={[0, 0.025, 0]} castShadow>
        <boxGeometry args={[0.1, 0.05, 0.07]} />
        <meshStandardMaterial color="#fafafa" roughness={0.5} />
      </mesh>
      {/* vents */}
      {[-0.025, 0, 0.025].map((x) => (
        <mesh key={x} position={[x, 0.0505, 0]}>
          <boxGeometry args={[0.012, 0.002, 0.045]} />
          <meshStandardMaterial color="#a1a1aa" />
        </mesh>
      ))}
      <mesh position={[0.038, 0.035, 0.0352]}>
        <sphereGeometry args={[0.006, 12, 12]} />
        <meshStandardMaterial
          ref={led}
          color={color}
          emissive={color}
          emissiveIntensity={1}
          toneMapped={false}
        />
      </mesh>
      <Tag y={0.16} show={hovered}>
        {view.sim ? "Cảm biến ảo" : "Cảm biến"} · {view.stale ? "mất kết nối" : "đang đo"}
      </Tag>
    </group>
  )
}

// ---------------------------------------------------------------------------------------
// Dust (PM2.5) particles; drawn towards the purifier when it runs

const DUST_MAX = 900

function dotTexture(): THREE.Texture {
  const c = document.createElement("canvas")
  c.width = c.height = 64
  const g = c.getContext("2d")!
  const grad = g.createRadialGradient(32, 32, 0, 32, 32, 32)
  grad.addColorStop(0, "rgba(255,255,255,1)")
  grad.addColorStop(1, "rgba(255,255,255,0)")
  g.fillStyle = grad
  g.fillRect(0, 0, 64, 64)
  return new THREE.CanvasTexture(c)
}

const BOUNDS = { x: [-1.9, 1.9], y: [0.05, 2.5], z: [-1.9, 1.6] } as const

export function Dust({ view, intake }: { view: RoomView; intake: THREE.Vector3 }) {
  const points = useRef<THREE.Points>(null!)
  const shown = useRef(0)
  const { geometry, velocity, texture } = useMemo(() => {
    const pos = new Float32Array(DUST_MAX * 3)
    const vel = new Float32Array(DUST_MAX * 3)
    for (let i = 0; i < DUST_MAX; i++) {
      pos[i * 3] = THREE.MathUtils.randFloat(BOUNDS.x[0], BOUNDS.x[1])
      pos[i * 3 + 1] = THREE.MathUtils.randFloat(BOUNDS.y[0], BOUNDS.y[1])
      pos[i * 3 + 2] = THREE.MathUtils.randFloat(BOUNDS.z[0], BOUNDS.z[1])
    }
    const geo = new THREE.BufferGeometry()
    geo.setAttribute("position", new THREE.BufferAttribute(pos, 3))
    geo.setDrawRange(0, 0)
    return { geometry: geo, velocity: vel, texture: dotTexture() }
  }, [])

  useFrame((state, dt) => {
    dt = Math.min(dt, 0.05)
    const target = Math.round(DUST_MAX * Math.pow(view.dust, 0.7))
    shown.current += (target - shown.current) * ease(dt, 0.8)
    const n = Math.round(shown.current)
    geometry.setDrawRange(0, n)

    const pos = geometry.attributes.position.array as Float32Array
    const t = state.clock.elapsedTime
    const pull = view.actuators.purifier
    for (let i = 0; i < n; i++) {
      const ix = i * 3
      let x = pos[ix]
      let y = pos[ix + 1]
      let z = pos[ix + 2]
      // Gentle swirl (cheap curl-ish noise) + damping
      velocity[ix] += Math.sin(y * 1.7 + t * 0.3 + i) * 0.02 * dt
      velocity[ix + 1] += Math.cos(x * 1.3 + t * 0.25 + i * 0.5) * 0.015 * dt
      velocity[ix + 2] += Math.sin(x * 1.1 - t * 0.2 + i * 0.3) * 0.02 * dt
      if (pull) {
        const dx = intake.x - x
        const dy = intake.y - y
        const dz = intake.z - z
        const d = Math.hypot(dx, dy, dz) + 0.05
        const f = (0.9 / (d * d + 0.4)) * dt
        velocity[ix] += (dx / d) * f
        velocity[ix + 1] += (dy / d) * f
        velocity[ix + 2] += (dz / d) * f
        if (d < 0.12) {
          // swallowed: respawn somewhere in the room
          x = THREE.MathUtils.randFloat(BOUNDS.x[0], BOUNDS.x[1])
          y = THREE.MathUtils.randFloat(BOUNDS.y[0], BOUNDS.y[1])
          z = THREE.MathUtils.randFloat(BOUNDS.z[0], BOUNDS.z[1])
          velocity[ix] = velocity[ix + 1] = velocity[ix + 2] = 0
        }
      }
      velocity[ix] *= 0.985
      velocity[ix + 1] *= 0.985
      velocity[ix + 2] *= 0.985
      x += velocity[ix] * dt * 10
      y += velocity[ix + 1] * dt * 10
      z += velocity[ix + 2] * dt * 10
      // wrap inside the room
      if (x < BOUNDS.x[0]) x = BOUNDS.x[1]
      if (x > BOUNDS.x[1]) x = BOUNDS.x[0]
      if (y < BOUNDS.y[0]) y = BOUNDS.y[1]
      if (y > BOUNDS.y[1]) y = BOUNDS.y[0]
      if (z < BOUNDS.z[0]) z = BOUNDS.z[1]
      if (z > BOUNDS.z[1]) z = BOUNDS.z[0]
      pos[ix] = x
      pos[ix + 1] = y
      pos[ix + 2] = z
    }
    geometry.attributes.position.needsUpdate = true
    points.current.visible = n > 0
  })

  const color = view.levels.pm25 === "poor" ? "#7c5a3a" : "#8a8178"
  return (
    <points ref={points} geometry={geometry} frustumCulled={false}>
      <pointsMaterial
        size={0.07}
        map={texture}
        color={color}
        transparent
        opacity={0.9}
        depthWrite={false}
        sizeAttenuation
      />
    </points>
  )
}

// ---------------------------------------------------------------------------------------
// Monitor screen: a tiny live status display drawn into a canvas texture

const fmt = (v: number | null, digits = 0) =>
  v == null ? "—" : v.toLocaleString("vi-VN", { maximumFractionDigits: digits })

export function useScreenTexture(view: RoomView): THREE.CanvasTexture {
  const { canvas, texture } = useMemo(() => {
    const c = document.createElement("canvas")
    c.width = 768
    c.height = 416
    const tex = new THREE.CanvasTexture(c)
    tex.colorSpace = THREE.SRGBColorSpace
    tex.anisotropy = 4
    return { canvas: c, texture: tex }
  }, [])

  useEffect(() => {
    const draw = () => {
      const g = canvas.getContext("2d")!
      const W = canvas.width
      const H = canvas.height
      const bg = g.createLinearGradient(0, 0, W, H)
      bg.addColorStop(0, "#0f172a")
      bg.addColorStop(1, "#1e293b")
      g.fillStyle = bg
      g.fillRect(0, 0, W, H)

      g.fillStyle = "#e2e8f0"
      g.font = "600 30px Inter, system-ui, sans-serif"
      g.fillText("DeskSense", 36, 58)
      g.font = "500 28px Inter, system-ui, sans-serif"
      g.fillStyle = "#94a3b8"
      const time = new Date().toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" })
      g.fillText(time, W - 36 - g.measureText(time).width, 58)

      const tiles: [string, string, string, Level][] = [
        ["CO₂", fmt(view.co2), "ppm", view.levels.co2],
        ["PM2.5", fmt(view.pm25, 1), "µg/m³", view.levels.pm25],
        ["Ánh sáng", fmt(view.lux), "lux", view.levels.lux],
      ]
      tiles.forEach(([label, value, unit, level], i) => {
        const x = 36 + i * 236
        const y = 100
        g.fillStyle = "rgba(255,255,255,0.06)"
        g.beginPath()
        g.roundRect(x, y, 216, 150, 18)
        g.fill()
        g.fillStyle = LEVEL_COLOR[level]
        g.beginPath()
        g.arc(x + 26, y + 32, 8, 0, Math.PI * 2)
        g.fill()
        g.fillStyle = "#cbd5e1"
        g.font = "500 24px Inter, system-ui, sans-serif"
        g.fillText(label, x + 44, y + 40)
        g.fillStyle = "#f8fafc"
        g.font = "700 52px Inter, system-ui, sans-serif"
        g.fillText(value, x + 20, y + 108)
        g.fillStyle = "#94a3b8"
        g.font = "500 22px Inter, system-ui, sans-serif"
        g.fillText(unit, x + 22, y + 136)
      })

      const r = view.reminder
      g.fillStyle = r ? "rgba(251,191,36,0.15)" : "rgba(52,211,153,0.12)"
      g.beginPath()
      g.roundRect(36, 278, W - 72, 100, 18)
      g.fill()
      g.fillStyle = r ? "#fcd34d" : "#6ee7b7"
      g.font = "600 30px Inter, system-ui, sans-serif"
      g.fillText(r ? "● Có lời nhắc" : "● Mọi thứ ổn", 60, 324)
      g.fillStyle = "#cbd5e1"
      g.font = "400 22px Inter, system-ui, sans-serif"
      const sub = r ? r.reason : "Không khí và ánh sáng đang tốt"
      g.fillText(sub.length > 52 ? sub.slice(0, 51) + "…" : sub, 60, 358)
      texture.needsUpdate = true
    }
    draw()
    const id = setInterval(draw, 15_000) // keeps the clock fresh
    return () => clearInterval(id)
  }, [canvas, texture, view.co2, view.pm25, view.lux, view.levels, view.reminder])

  return texture
}
