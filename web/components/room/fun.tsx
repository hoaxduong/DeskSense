"use client"

/**
 * The fun bits of the room: bed corner with a nightstand and a tissue box, a cat that
 * steals the chair when you leave, a rubber duck, a sticky note that nags when you have
 * not drunk for a while, "Zzz" in a stuffy room and a cough when the air is dusty.
 * All procedural (no extra downloads) and all driven by the same RoomView.
 */
import { RoundedBox } from "@react-three/drei"
import { type ThreeElements, useFrame } from "@react-three/fiber"
import { useEffect, useMemo, useRef, useState } from "react"
import * as THREE from "three"

import type { RoomView } from "@/components/room/room-state"

const ease = (dt: number, speed = 4) => 1 - Math.exp(-speed * Math.min(dt, 0.1))

/** Coughing rhythm, shared with the person's head jerk: one cough every 3.2 s. */
export const COUGH_PERIOD = 3.2
export const COUGH_LENGTH = 0.5
export const coughing = (view: RoomView) =>
  view.dust > 0.35 && view.presence === "sitting" && !view.fallen

// ---------------------------------------------------------------------------------------
// Bed corner: along the left wall (the scene turns it head-to-the-front).

const BED_TOP = 0.43
const WOOD = "#b08158"

export function Bed(props: ThreeElements["group"]) {
  return (
    <group {...props}>
      {/* frame */}
      <mesh position={[0, 0.13, 0]} castShadow receiveShadow>
        <boxGeometry args={[0.94, 0.2, 1.96]} />
        <meshStandardMaterial color={WOOD} roughness={0.7} />
      </mesh>
      {[-0.42, 0.42].flatMap((x) =>
        [-0.93, 0.93].map((z) => (
          <mesh key={`${x}${z}`} position={[x, 0.03, z]}>
            <boxGeometry args={[0.06, 0.06, 0.06]} />
            <meshStandardMaterial color="#8a6243" />
          </mesh>
        )),
      )}
      {/* headboard */}
      <RoundedBox args={[0.96, 0.78, 0.05]} radius={0.02} position={[0, 0.39, -1]} castShadow>
        <meshStandardMaterial color={WOOD} roughness={0.7} />
      </RoundedBox>
      {/* mattress */}
      <RoundedBox args={[0.9, 0.17, 1.9]} radius={0.05} position={[0, 0.315, 0]} receiveShadow>
        <meshStandardMaterial color="#f5f3ef" roughness={0.95} />
      </RoundedBox>
      {/* pillow */}
      <RoundedBox args={[0.6, 0.1, 0.34]} radius={0.05} position={[0, 0.44, -0.72]} castShadow>
        <meshStandardMaterial color="#ffffff" roughness={1} />
      </RoundedBox>
      {/* blanket, folded back at the top */}
      <RoundedBox args={[0.94, 0.06, 1.25]} radius={0.03} position={[0, 0.41, 0.33]} castShadow>
        <meshStandardMaterial color="#8fb3d9" roughness={1} />
      </RoundedBox>
      <RoundedBox args={[0.94, 0.05, 0.18]} radius={0.025} position={[0, 0.45, -0.2]}>
        <meshStandardMaterial color="#a9c6e4" roughness={1} />
      </RoundedBox>
    </group>
  )
}

/** Nightstand with a tissue box; a tissue pokes out further while someone is coughing. */
export function Nightstand({ view, ...props }: { view: RoomView } & ThreeElements["group"]) {
  const tissue = useRef<THREE.Group>(null!)
  useFrame((_, dt) => {
    const out = coughing(view) ? 1.6 : 1
    tissue.current.scale.y += (out - tissue.current.scale.y) * ease(dt, 3)
  })
  return (
    <group {...props}>
      <RoundedBox args={[0.42, 0.5, 0.38]} radius={0.015} position={[0, 0.25, 0]} castShadow>
        <meshStandardMaterial color={WOOD} roughness={0.7} />
      </RoundedBox>
      {/* drawer + knob, facing the room (+x) */}
      <mesh position={[0.211, 0.33, 0]}>
        <boxGeometry args={[0.005, 0.16, 0.32]} />
        <meshStandardMaterial color="#9a6f4b" />
      </mesh>
      <mesh position={[0.222, 0.33, 0]}>
        <sphereGeometry args={[0.014, 12, 12]} />
        <meshStandardMaterial color="#d4b483" metalness={0.6} roughness={0.3} />
      </mesh>
      {/* tissue box */}
      <group position={[0.02, 0.5, 0.02]} rotation={[0, 0.3, 0]}>
        <RoundedBox args={[0.13, 0.1, 0.23]} radius={0.01} position={[0, 0.05, 0]} castShadow>
          <meshStandardMaterial color="#f7d6e0" roughness={0.8} />
        </RoundedBox>
        <mesh position={[0, 0.1005, 0]} rotation={[-Math.PI / 2, 0, 0]}>
          <planeGeometry args={[0.05, 0.12]} />
          <meshStandardMaterial color="#e8a5b8" />
        </mesh>
        <group ref={tissue} position={[0, 0.1, 0]}>
          <mesh position={[0, 0.04, 0]} rotation={[0.25, 0, 0.15]}>
            <planeGeometry args={[0.09, 0.08, 4, 4]} />
            <meshStandardMaterial color="#ffffff" side={THREE.DoubleSide} roughness={1} />
          </mesh>
          <mesh position={[0, 0.035, 0.005]} rotation={[-0.3, 0.8, -0.1]}>
            <planeGeometry args={[0.08, 0.07]} />
            <meshStandardMaterial color="#fbfbfb" side={THREE.DoubleSide} roughness={1} />
          </mesh>
        </group>
      </group>
    </group>
  )
}

// ---------------------------------------------------------------------------------------
// Cat: sleeps curled up on the bed; when you leave the desk it hops onto your chair.

const CAT_BED = new THREE.Vector3(-1.4, BED_TOP + 0.03, 0.5)
const CAT_CHAIR = new THREE.Vector3(0, 0.5, -0.44)
const FUR = "#e0913f"

export function Cat({ view }: { view: RoomView }) {
  const group = useRef<THREE.Group>(null!)
  const body = useRef<THREE.Mesh>(null!)
  const head = useRef<THREE.Group>(null!)
  const tail = useRef<THREE.Group>(null!)
  const eyes = useRef<THREE.Group>(null!)
  const onChair = view.presence === "away"
  const hop = useRef({ from: CAT_BED.clone(), p: 1, sit: 0 })

  useEffect(() => {
    // Start a hop from wherever the cat is now.
    hop.current.from.copy(group.current?.position ?? CAT_BED)
    hop.current.p = 0
  }, [onChair])

  useFrame((state, dt) => {
    const t = state.clock.elapsedTime
    const h = hop.current
    const to = onChair ? CAT_CHAIR : CAT_BED
    h.p = Math.min(1, h.p + dt / 1.4)
    const e = h.p < 0.5 ? 2 * h.p * h.p : 1 - (-2 * h.p + 2) ** 2 / 2
    const g = group.current
    g.position.lerpVectors(h.from, to, e)
    g.position.y += Math.sin(Math.PI * h.p) * 0.45
    // Face the room while lying on the bed, face the camera side on the chair.
    const yaw = onChair ? 0.4 : Math.PI / 2 + 0.3
    g.rotation.y += (yaw - g.rotation.y) * ease(dt, 3)

    // 0 = curled up asleep, 1 = sitting up and alert (also while hopping).
    const target = onChair || h.p < 1 ? 1 : 0
    h.sit += (target - h.sit) * ease(dt, 3)
    const s = h.sit
    const breathe = 1 + Math.sin(t * (s > 0.5 ? 2.2 : 1.1)) * 0.03
    body.current.scale.set(1 - 0.25 * s, (0.62 + 0.55 * s) * breathe, 1 - 0.1 * s)
    body.current.position.set(0, 0.06 + 0.05 * s, -0.02 * s)
    head.current.position.set(0, 0.06 + 0.12 * s, 0.1 - 0.02 * s)
    head.current.rotation.set(0.5 * (1 - s), 0.3 * Math.sin(t * 0.5) * s, 0.35 * (1 - s))
    eyes.current.scale.y = 0.15 + 0.85 * s
    tail.current.rotation.y = Math.sin(t * (s > 0.5 ? 3 : 0.8)) * (0.25 + 0.3 * s)
  })

  const fur = useMemo(() => new THREE.MeshStandardMaterial({ color: FUR, roughness: 0.9 }), [])
  return (
    <group ref={group} position={CAT_BED}>
      <mesh ref={body} material={fur} castShadow>
        <sphereGeometry args={[0.11, 20, 16]} />
      </mesh>
      <group ref={head}>
        <mesh material={fur} castShadow>
          <sphereGeometry args={[0.065, 20, 16]} />
        </mesh>
        {[-1, 1].map((side) => (
          <mesh
            key={side}
            position={[side * 0.035, 0.055, 0]}
            rotation={[0, 0, -side * 0.3]}
            material={fur}
          >
            <coneGeometry args={[0.022, 0.05, 4]} />
          </mesh>
        ))}
        <group ref={eyes} position={[0, 0.012, 0.058]}>
          {[-1, 1].map((side) => (
            <mesh key={side} position={[side * 0.024, 0, 0]}>
              <sphereGeometry args={[0.01, 8, 8]} />
              <meshBasicMaterial color="#1f2937" />
            </mesh>
          ))}
        </group>
        <mesh position={[0, -0.008, 0.064]}>
          <sphereGeometry args={[0.008, 8, 8]} />
          <meshStandardMaterial color="#f9a8d4" />
        </mesh>
      </group>
      <group ref={tail} position={[0, 0.03, -0.1]}>
        <mesh rotation={[Math.PI / 2, 0, 0]} position={[0.06, 0, -0.02]} material={fur}>
          <torusGeometry args={[0.08, 0.016, 8, 20, Math.PI * 0.9]} />
        </mesh>
      </group>
    </group>
  )
}

// ---------------------------------------------------------------------------------------
// Rubber duck on the desk: keeps an eye on you; click it for a squeak-hop.

export function Duck(props: ThreeElements["group"]) {
  const g = useRef<THREE.Group>(null!)
  const hopAt = useRef(-10)
  useFrame((state) => {
    const t = state.clock.elapsedTime
    const since = t - hopAt.current
    g.current.position.y = since < 0.5 ? Math.sin((since / 0.5) * Math.PI) * 0.08 : 0
    g.current.rotation.z = Math.sin(t * 1.3) * 0.06
  })
  return (
    <group {...props}>
      <group ref={g}>
        <DuckBody onSqueak={(t) => (hopAt.current = t)} />
      </group>
    </group>
  )
}

function DuckBody({ onSqueak }: { onSqueak: (t: number) => void }) {
  const clock = useRef(0)
  useFrame((state) => {
    clock.current = state.clock.elapsedTime
  })
  const yellow = "#facc15"
  return (
    <group
      onClick={(e) => {
        e.stopPropagation()
        onSqueak(clock.current)
      }}
    >
      <mesh position={[0, 0.03, 0]} scale={[1, 0.75, 1.25]} castShadow>
        <sphereGeometry args={[0.04, 16, 12]} />
        <meshStandardMaterial color={yellow} roughness={0.4} />
      </mesh>
      <mesh position={[0, 0.072, 0.025]} castShadow>
        <sphereGeometry args={[0.025, 16, 12]} />
        <meshStandardMaterial color={yellow} roughness={0.4} />
      </mesh>
      <mesh position={[0, 0.068, 0.054]} rotation={[Math.PI / 2, 0, 0]} scale={[1.4, 1, 0.6]}>
        <coneGeometry args={[0.012, 0.025, 10]} />
        <meshStandardMaterial color="#f97316" />
      </mesh>
      {[-1, 1].map((side) => (
        <mesh key={side} position={[side * 0.013, 0.08, 0.045]}>
          <sphereGeometry args={[0.004, 6, 6]} />
          <meshBasicMaterial color="#111827" />
        </mesh>
      ))}
    </group>
  )
}

// ---------------------------------------------------------------------------------------
// Sticky note on the monitor bezel.

function useNoteTexture(thirsty: boolean) {
  const [texture] = useState(() => {
    const canvas = document.createElement("canvas")
    canvas.width = canvas.height = 256
    const tex = new THREE.CanvasTexture(canvas)
    tex.colorSpace = THREE.SRGBColorSpace
    tex.anisotropy = 4
    return tex
  })
  useEffect(() => {
    const canvas = texture.image as HTMLCanvasElement
    const ctx = canvas.getContext("2d")!
    ctx.fillStyle = thirsty ? "#fca5a5" : "#fde68a"
    ctx.fillRect(0, 0, 256, 256)
    ctx.fillStyle = "rgba(0,0,0,0.06)"
    ctx.fillRect(0, 0, 256, 34)
    ctx.fillStyle = "#1f2937"
    ctx.textAlign = "center"
    ctx.font = "bold 44px 'Comic Sans MS', 'Marker Felt', cursive"
    const lines = thirsty ? ["KHÁT", "QUÁÁ!!", "💧💧💧"] : ["Nhớ", "uống nước", "nhé ♥"]
    lines.forEach((line, i) => ctx.fillText(line, 128, 100 + i * 58))
    texture.needsUpdate = true
  }, [texture, thirsty])
  return texture
}

export function StickyNote({ view, ...props }: { view: RoomView } & ThreeElements["group"]) {
  const texture = useNoteTexture(view.thirsty)
  const g = useRef<THREE.Group>(null!)
  useFrame((state) => {
    // Flaps a little when it is nagging.
    g.current.rotation.x = view.thirsty ? Math.sin(state.clock.elapsedTime * 8) * 0.12 : 0
  })
  return (
    <group {...props}>
      <group ref={g}>
        <mesh position={[0, -0.035, 0]}>
          <planeGeometry args={[0.07, 0.07]} />
          <meshStandardMaterial map={texture} roughness={0.9} side={THREE.DoubleSide} />
        </mesh>
      </group>
    </group>
  )
}

/** Wraps a plant: it droops when you have not drunk for a while (it is thirsty too). */
export function Wilting({
  view,
  children,
  ...props
}: { view: RoomView; children: React.ReactNode } & ThreeElements["group"]) {
  const g = useRef<THREE.Group>(null!)
  useFrame((_, dt) => {
    const w = view.thirsty ? 1 : 0
    const k = ease(dt, 1.5)
    g.current.rotation.z += (0.28 * w - g.current.rotation.z) * k
    g.current.rotation.x += (0.12 * w - g.current.rotation.x) * k
    g.current.scale.y += (1 - 0.18 * w - g.current.scale.y) * k
  })
  return (
    <group {...props}>
      <group ref={g}>{children}</group>
    </group>
  )
}

// ---------------------------------------------------------------------------------------
// Zzz over a sleepy head (stuffy room) and a puff when coughing (dusty room).

function useLetterTexture(letter: string) {
  return useMemo(() => {
    const canvas = document.createElement("canvas")
    canvas.width = canvas.height = 128
    const ctx = canvas.getContext("2d")!
    ctx.font = "bold 104px 'Comic Sans MS', 'Marker Felt', cursive"
    ctx.textAlign = "center"
    ctx.textBaseline = "middle"
    ctx.lineWidth = 10
    ctx.strokeStyle = "#ffffff"
    ctx.strokeText(letter, 64, 68)
    ctx.fillStyle = "#4f46e5"
    ctx.fillText(letter, 64, 68)
    const tex = new THREE.CanvasTexture(canvas)
    tex.colorSpace = THREE.SRGBColorSpace
    return tex
  }, [letter])
}

/** Head position for the overlays, matching person.tsx poses. */
function headAt(view: RoomView): [number, number, number] {
  return view.presence === "standing" ? [0.62, 1.62, -0.15] : [0, 1.2, -0.62]
}

export function Zzz({ view }: { view: RoomView }) {
  const texture = useLetterTexture("Z")
  const sprites = useRef<THREE.Sprite[]>([])
  const amount = useRef(0)
  useFrame((state, dt) => {
    const sleepy = view.haze > 0.3 && view.presence !== "away" && !view.action && !view.fallen
    amount.current += ((sleepy ? 1 : 0) - amount.current) * ease(dt, 2)
    const [hx, hy, hz] = headAt(view)
    sprites.current.forEach((sp, i) => {
      if (!sp) return
      const p = (state.clock.elapsedTime * 0.35 + i / 3) % 1
      sp.position.set(hx + 0.12 + p * 0.18 + Math.sin(p * 6 + i) * 0.03, hy + 0.12 + p * 0.4, hz)
      sp.scale.setScalar(0.05 + p * 0.09)
      ;(sp.material as THREE.SpriteMaterial).opacity = amount.current * Math.sin(p * Math.PI)
      sp.visible = amount.current > 0.02
    })
  })
  return (
    <>
      {[0, 1, 2].map((i) => (
        <sprite key={i} ref={(el) => void (el && (sprites.current[i] = el))}>
          <spriteMaterial map={texture} transparent depthWrite={false} />
        </sprite>
      ))}
    </>
  )
}

export function CoughPuff({ view }: { view: RoomView }) {
  const puff = useRef<THREE.Mesh>(null!)
  const mat = useRef<THREE.MeshStandardMaterial>(null!)
  useFrame((state) => {
    const c = state.clock.elapsedTime % COUGH_PERIOD
    const active = coughing(view) && c < 0.9
    puff.current.visible = active
    if (!active) return
    const p = c / 0.9
    const [hx, hy, hz] = headAt(view)
    puff.current.position.set(hx, hy - 0.04 + p * 0.05, hz - 0.12 - p * 0.18)
    puff.current.scale.setScalar(0.03 + p * 0.1)
    mat.current.opacity = 0.55 * (1 - p)
  })
  return (
    <mesh ref={puff} visible={false}>
      <sphereGeometry args={[1, 12, 10]} />
      <meshStandardMaterial
        ref={mat}
        color="#9ca3af"
        transparent
        depthWrite={false}
        roughness={1}
      />
    </mesh>
  )
}

// ---------------------------------------------------------------------------------------
// Sweat drops in a hot room (until the air conditioner is on).

export function Sweat({ view }: { view: RoomView }) {
  const drops = useRef<THREE.Mesh[]>([])
  const amount = useRef(0)
  useFrame((state, dt) => {
    const sweaty = view.hot && !view.actuators.ac && view.presence !== "away" && !view.fallen
    amount.current += ((sweaty ? 1 : 0) - amount.current) * ease(dt, 1.5)
    const [hx, hy, hz] = headAt(view)
    drops.current.forEach((d, i) => {
      if (!d) return
      const p = (state.clock.elapsedTime * 0.6 + i / 3) % 1
      const side = i % 2 ? 1 : -1
      d.position.set(hx + side * (0.11 + 0.02 * i), hy + 0.08 - p * 0.22, hz + 0.04)
      d.scale.setScalar(amount.current * (1 - p * 0.4))
      d.visible = amount.current > 0.02
    })
  })
  return (
    <>
      {[0, 1, 2].map((i) => (
        <mesh key={i} ref={(el) => void (el && (drops.current[i] = el))} visible={false}>
          <sphereGeometry args={[0.018, 12, 10]} />
          <meshStandardMaterial
            color="#7dd3fc"
            transparent
            opacity={0.85}
            roughness={0.05}
            metalness={0.1}
          />
        </mesh>
      ))}
    </>
  )
}
