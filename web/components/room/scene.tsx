"use client"

import {
  Environment,
  Lightformer,
  OrbitControls,
  RoundedBox,
  useGLTF,
  useProgress,
} from "@react-three/drei"
import { Canvas, type ThreeElements, useFrame, useThree } from "@react-three/fiber"
import { Bloom, EffectComposer, Vignette } from "@react-three/postprocessing"
import { Suspense, useEffect, useMemo, useRef, useState } from "react"
import * as THREE from "three"

import {
  Dust,
  AirConditioner,
  Purifier,
  RoomWindow,
  SensorBox,
  skyColor,
  useScreenTexture,
  WINDOW,
} from "@/components/room/appliances"
import {
  Bed,
  Cat,
  CoughPuff,
  Duck,
  Nightstand,
  StickyNote,
  Sweat,
  Wilting,
  Zzz,
} from "@/components/room/fun"
import { Person } from "@/components/room/person"
import type { Actuator, RoomView } from "@/components/room/room-state"

const MODELS = [
  "desk",
  "chair",
  "monitor",
  "keyboard",
  "mouse",
  "glass",
  "mug",
  "clock",
  "orchid",
] as const
type ModelName = (typeof MODELS)[number]
const url = (name: ModelName) => `/models/${name}.glb`

const DESK_TOP = 0.758
const BG_LIGHT = new THREE.Color("#f3f4f6")
const BG_DARK = new THREE.Color("#3a3f4b")
const PURIFIER_POS = new THREE.Vector3(1.45, 0, -1.45)
const LAMP_POS = new THREE.Vector3(-0.7, DESK_TOP, -1.5)

/** SimReady glass/clear plastic comes through the converter opaque: make it see-through. */
function fixMaterial(o: THREE.Object3D) {
  const mesh = o as THREE.Mesh
  if (!mesh.isMesh) return
  mesh.castShadow = true
  mesh.receiveShadow = true
  const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
  for (const m of mats as THREE.MeshStandardMaterial[]) {
    if (/trans|glass/i.test(m.name) && !m.transparent) {
      m.transparent = true
      m.opacity = 0.18
      m.roughness = 0.05
      m.depthWrite = false
      mesh.castShadow = false
    }
  }
}

/** A SimReady model as-is (cloned so it can be placed more than once). */
function Model({ name, ...props }: { name: ModelName } & ThreeElements["group"]) {
  const { scene } = useGLTF(url(name))
  const object = useMemo(() => {
    const clone = scene.clone(true)
    clone.traverse(fixMaterial)
    return clone
  }, [scene])
  return (
    <group {...props}>
      <primitive object={object} />
    </group>
  )
}

/** Wall clock: SimReady model with its hands turned to the real time. */
function WallClock(props: ThreeElements["group"]) {
  const { nodes } = useGLTF(url("clock"))
  const hands = useRef<Record<"h" | "m" | "s", THREE.Group | null>>({ h: null, m: null, s: null })
  const pivot = 0.1375 // face centre (model space, faces +X)

  useFrame(() => {
    const now = new Date()
    const s = now.getSeconds() + now.getMilliseconds() / 1000
    const m = now.getMinutes() + s / 60
    const h = (now.getHours() % 12) + m / 60
    // Looking at the face from +X, clockwise is a negative rotation about X.
    if (hands.current.s) hands.current.s.rotation.x = -(s / 60) * Math.PI * 2
    if (hands.current.m) hands.current.m.rotation.x = -(m / 60) * Math.PI * 2
    if (hands.current.h) hands.current.h.rotation.x = -(h / 12) * Math.PI * 2
  })

  const part = (name: string) => nodes[name] as THREE.Mesh | undefined
  const hand = (key: "h" | "m" | "s", name: string) => {
    const mesh = part(name)
    return mesh ? (
      <group
        position={[0, pivot, 0]}
        ref={(g) => {
          hands.current[key] = g
        }}
      >
        <mesh geometry={mesh.geometry} material={mesh.material} position={[0, -pivot, 0]} />
      </group>
    ) : null
  }
  const body = part("body_01_mesh_00")
  const glass = part("glass_01_mesh_00")
  useMemo(() => glass && fixMaterial(glass), [glass])
  return (
    <group {...props}>
      {body && <primitive object={body.clone()} />}
      {glass && <primitive object={glass.clone()} />}
      {hand("h", "hours_01_mesh_00")}
      {hand("m", "minutes_01_mesh_00")}
      {hand("s", "seconds_01_mesh_00")}
    </group>
  )
}

function Monitor({ view }: { view: RoomView }) {
  const texture = useScreenTexture(view)
  return (
    <group position={[0, DESK_TOP, -1.42]}>
      <Model name="monitor" />
      {/* the model's screen faces +Z at z=0.003, x ±0.268, y 0.101..0.391 */}
      <mesh position={[0, 0.246, 0.0045]}>
        <planeGeometry args={[0.532, 0.286]} />
        <meshBasicMaterial map={texture} toneMapped={false} />
      </mesh>
      {/* screen glow on the person and the desk */}
      <pointLight position={[0, 0.25, 0.25]} intensity={0.35} distance={1.2} color="#93c5fd" />
    </group>
  )
}

/** A thin rod between two points (lamp arms). */
function Rod({ from, to, radius = 0.008 }: { from: Vec3; to: Vec3; radius?: number }) {
  const { position, quaternion, length } = useMemo(() => {
    const a = new THREE.Vector3(...from)
    const b = new THREE.Vector3(...to)
    const dir = b.clone().sub(a)
    return {
      position: a.clone().add(b).multiplyScalar(0.5),
      quaternion: new THREE.Quaternion().setFromUnitVectors(
        new THREE.Vector3(0, 1, 0),
        dir.clone().normalize(),
      ),
      length: dir.length(),
    }
  }, [from, to])
  return (
    <mesh position={position} quaternion={quaternion} castShadow>
      <cylinderGeometry args={[radius, radius, length, 12]} />
      <meshStandardMaterial color="#d4d4d8" metalness={0.8} roughness={0.25} />
    </mesh>
  )
}

type Vec3 = [number, number, number]
const ELBOW: Vec3 = [0, 0.38, -0.05]
const HEAD: Vec3 = [0, 0.43, 0.2]

/** No SimReady desk lamp exists: a simple architect lamp (base, two arms, shade). */
function DeskLamp({ on }: { on: boolean }) {
  const light = useRef<THREE.SpotLight>(null!)
  const bulb = useRef<THREE.MeshStandardMaterial>(null!)
  const target = useMemo(() => new THREE.Object3D(), [])
  useFrame((_, dt) => {
    const k = 1 - Math.exp(-5 * Math.min(dt, 0.1))
    light.current.intensity += ((on ? 6 : 0) - light.current.intensity) * k
    bulb.current.emissiveIntensity += ((on ? 2.2 : 0) - bulb.current.emissiveIntensity) * k
  })
  return (
    <group position={LAMP_POS} rotation={[0, 0.55, 0]}>
      <mesh position={[0, 0.012, 0]} castShadow>
        <cylinderGeometry args={[0.07, 0.075, 0.024, 32]} />
        <meshStandardMaterial color="#27272a" metalness={0.6} roughness={0.35} />
      </mesh>
      <Rod from={[0, 0.02, 0]} to={ELBOW} />
      <Rod from={ELBOW} to={HEAD} />
      <mesh position={ELBOW}>
        <sphereGeometry args={[0.014, 12, 12]} />
        <meshStandardMaterial color="#27272a" />
      </mesh>
      <group position={HEAD} rotation={[0.35, 0, 0]}>
        {/* cone opens downwards */}
        <mesh position={[0, -0.03, 0]} castShadow>
          <coneGeometry args={[0.07, 0.1, 32, 1, true]} />
          <meshStandardMaterial
            color="#27272a"
            metalness={0.5}
            roughness={0.4}
            side={THREE.DoubleSide}
          />
        </mesh>
        <mesh position={[0, -0.06, 0]}>
          <sphereGeometry args={[0.022, 16, 16]} />
          <meshStandardMaterial
            ref={bulb}
            color="#fff3d6"
            emissive="#ffd9a0"
            emissiveIntensity={0}
            toneMapped={false}
          />
        </mesh>
        <primitive object={target} position={[0, -1, 0.15]} />
        <spotLight
          ref={light}
          position={[0, -0.06, 0]}
          target={target}
          angle={0.9}
          penumbra={0.8}
          color="#ffd9a0"
          intensity={0}
          distance={2.5}
          decay={1.5}
        />
      </group>
    </group>
  )
}

/** Floor, two walls (the left one cut around the window), skirting and a rug. */
function Shell({ hour, view }: { hour: number; view: RoomView }) {
  const wall = "#f4f0ea"
  const { z0, z1, y0, y1 } = WINDOW
  const H = 2.7
  const T = 0.08
  const wallMat = <meshStandardMaterial color={wall} roughness={0.95} envMapIntensity={0.6} />
  const leftPieces: [number, number, number, number][] = [
    // [zCenter, yCenter, depth(z), height]
    [(-2 + z0) / 2, H / 2, z0 + 2, H],
    [(z1 + 2) / 2, H / 2, 2 - z1, H],
    [(z0 + z1) / 2, y0 / 2, z1 - z0, y0],
    [(z0 + z1) / 2, (y1 + H) / 2, z1 - z0, H - y1],
  ]
  const sunColor = useMemo(() => {
    const c = skyColor(hour, 1)
    return c.lerp(new THREE.Color("#fff4e0"), 0.6)
  }, [hour])
  const daylight = hour > 6 && hour < 18.5 ? Math.sin((Math.PI * (hour - 6)) / 12.5) : 0
  const sun = Math.max(0, daylight) * (0.4 + view.brightness * 0.9)

  return (
    <group>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0, 0]} receiveShadow>
        <planeGeometry args={[4, 4]} />
        <meshStandardMaterial color="#c8a27a" roughness={0.7} />
      </mesh>
      {/* back wall: reaches into the corner with the left wall, ends flush with the open side */}
      <mesh position={[-T / 2, H / 2, -2 - T / 2]} receiveShadow>
        <boxGeometry args={[4 + T, H, T]} />
        {wallMat}
      </mesh>
      {/* left wall around the window */}
      {leftPieces.map(([z, y, d, h], i) => (
        <mesh key={i} position={[-2 - T / 2, y, z]} receiveShadow>
          <boxGeometry args={[T, h, d]} />
          {wallMat}
        </mesh>
      ))}
      {/* skirting */}
      <mesh position={[0, 0.04, -1.995]}>
        <boxGeometry args={[4, 0.08, 0.02]} />
        <meshStandardMaterial color="#f8f8f6" />
      </mesh>
      <mesh position={[-1.995, 0.04, 0]}>
        <boxGeometry args={[0.02, 0.08, 4]} />
        <meshStandardMaterial color="#f8f8f6" />
      </mesh>
      {/* rug */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.004, -0.75]} receiveShadow>
        <circleGeometry args={[1.05, 64]} />
        <meshStandardMaterial color="#7c8b9a" roughness={1} />
      </mesh>
      {/* poster */}
      <group position={[-0.95, 1.65, -1.995]}>
        <RoundedBox args={[0.6, 0.8, 0.02]} radius={0.01}>
          <meshStandardMaterial color="#1f2937" />
        </RoundedBox>
        <mesh position={[0, 0, 0.011]}>
          <planeGeometry args={[0.52, 0.72]} />
          <meshStandardMaterial color="#2a9d8f" roughness={0.8} />
        </mesh>
        <mesh position={[0.06, -0.08, 0.012]}>
          <circleGeometry args={[0.16, 48]} />
          <meshStandardMaterial color="#e9c46a" roughness={0.8} />
        </mesh>
      </group>
      {/* daylight through the window */}
      <directionalLight
        position={[-4, 6.5, (z0 + z1) / 2 + 1]}
        intensity={sun * 2.6}
        color={sunColor}
        castShadow
        shadow-mapSize={[2048, 2048]}
        shadow-camera-left={-3}
        shadow-camera-right={3}
        shadow-camera-top={3}
        shadow-camera-bottom={-3}
        shadow-bias={-0.0002}
        shadow-normalBias={0.03}
      />
    </group>
  )
}

/**
 * Pins a plain DOM element (the reminder bubble, rendered by the page) above the person's
 * head by projecting a 3D point every frame. Plain DOM instead of drei's <Html>, whose
 * separate React root broke ("removeChild … not a child") when the bubble came and went.
 */
function BubbleAnchor({
  view,
  target,
}: {
  view: RoomView
  target: React.RefObject<HTMLDivElement | null>
}) {
  const v = useMemo(() => new THREE.Vector3(), [])
  const standing = view.presence === "standing"
  useFrame(({ camera, size }) => {
    const el = target.current
    if (!el) return
    if (standing) v.set(0.62, 2.05, -0.12)
    else v.set(0, 1.65, -0.45)
    v.project(camera)
    const x = ((v.x + 1) / 2) * size.width
    const y = ((1 - v.y) / 2) * size.height
    el.style.setProperty("--anchor-x", `${x.toFixed(1)}px`)
    el.style.setProperty("--anchor-y", `${y.toFixed(1)}px`)
    el.style.visibility = v.z < 1 ? "visible" : "hidden"
  })
  return null
}

/** A red ring pulsing on the floor around someone who fell (WiFi sensing alert). */
function FallMarker({ view }: { view: RoomView }) {
  const ring = useRef<THREE.Mesh>(null!)
  const glow = useRef<THREE.Mesh>(null!)
  useFrame((state) => {
    const on = view.fallen
    ring.current.visible = glow.current.visible = on
    if (!on) return
    const p = (state.clock.elapsedTime % 1.4) / 1.4
    ring.current.scale.setScalar(0.6 + 0.7 * p)
    ;(ring.current.material as THREE.MeshBasicMaterial).opacity = 0.75 * (1 - p)
    ;(glow.current.material as THREE.MeshBasicMaterial).opacity =
      0.18 + 0.1 * Math.sin(state.clock.elapsedTime * 4)
  })
  return (
    <group position={[1.17, 0.012, 0.3]} rotation={[-Math.PI / 2, 0, 0]}>
      <mesh ref={glow} visible={false}>
        <circleGeometry args={[0.95, 48]} />
        <meshBasicMaterial color="#ef4444" transparent depthWrite={false} />
      </mesh>
      <mesh ref={ring} visible={false}>
        <ringGeometry args={[1.0, 1.08, 64]} />
        <meshBasicMaterial color="#dc2626" transparent depthWrite={false} toneMapped={false} />
      </mesh>
    </group>
  )
}

function useHour(): number {
  const get = () => {
    const d = new Date()
    return d.getHours() + d.getMinutes() / 60
  }
  const [hour, setHour] = useState(get)
  useEffect(() => {
    const id = setInterval(() => setHour(get()), 60_000)
    return () => clearInterval(id)
  }, [])
  return hour
}

function SceneContents({
  view,
  onToggle,
  bubbleRef,
  autoRotate,
}: {
  view: RoomView
  onToggle?: (a: Actuator) => void
  bubbleRef: React.RefObject<HTMLDivElement | null>
  autoRotate: boolean
}) {
  const hour = useHour()
  const fogRef = useRef<THREE.Fog>(null!)
  const intake = useMemo(() => PURIFIER_POS.clone().setY(0.62), [])
  const hemi = useRef<THREE.HemisphereLight>(null!)
  const gl = useThree((s) => s.gl)
  const scene = useThree((s) => s.scene)

  useFrame((_, dt) => {
    const k = 1 - Math.exp(-2 * Math.min(dt, 0.1))
    // Stuffy air thickens a warm haze; fresh air clears it.
    const far = 26 - 19 * view.haze
    fogRef.current.far += (far - fogRef.current.far) * k
    fogRef.current.near += (2 + 2 * (1 - view.haze) - fogRef.current.near) * k
    // Measured light drives the whole picture: a dim room looks dim.
    const b = view.brightness
    hemi.current.intensity += (0.12 + 1.3 * b - hemi.current.intensity) * k
    gl.toneMappingExposure += (0.5 + 0.6 * b - gl.toneMappingExposure) * k
    scene.environmentIntensity += (0.15 + 0.65 * b - scene.environmentIntensity) * k
    if (scene.background instanceof THREE.Color) {
      scene.background.lerp(BG_DARK.clone().lerp(BG_LIGHT, b), k)
    }
  })

  const fogColor = view.haze > 0.3 ? "#d6ccb4" : "#e9edf2"

  return (
    <>
      <color attach="background" args={["#f3f4f6"]} />
      <fog ref={fogRef} attach="fog" args={[fogColor, 4, 26]} />
      <hemisphereLight ref={hemi} args={["#ffffff", "#b49b80", 0.8]} />
      <Environment resolution={64}>
        <Lightformer intensity={2} position={[0, 4, 0]} rotation-x={Math.PI / 2} scale={[6, 6, 1]} />
        <Lightformer intensity={1.5} position={[-5, 1.5, -1]} rotation-y={Math.PI / 2} scale={[3, 2, 1]} color="#dbeafe" />
        <Lightformer intensity={0.8} position={[5, 2, 3]} rotation-y={-Math.PI / 2} scale={[4, 2, 1]} color="#fde68a" />
      </Environment>

      <Shell hour={hour} view={view} />
      <RoomWindow view={view} hour={hour} onToggle={onToggle && (() => onToggle("window"))} />

      {/* desk: SimReady model's long side runs along Z, so turn it to face the room */}
      <Model name="desk" position={[0, 0, -1.2]} rotation={[0, Math.PI / 2, 0]} />
      <Monitor view={view} />
      <Model name="keyboard" position={[0, DESK_TOP, -0.98]} />
      <Model name="mouse" position={[0.36, DESK_TOP, -0.98]} />
      <Model name="mug" position={[-0.38, DESK_TOP, -1.12]} rotation={[0, 2.2, 0]} />
      {view.action !== "drink" && <Model name="glass" position={[0.56, DESK_TOP, -1.2]} />}
      <SensorBox view={view} position={[-0.42, DESK_TOP, -1.5]} />
      <DeskLamp on={view.actuators.lamp} />
      <Model name="chair" position={[0, 0, -0.48]} rotation={[0, Math.PI, 0]} />
      <Wilting view={view} position={[-1.55, 0, -1.62]}>
        <Model name="orchid" />
      </Wilting>

      {/* bed corner along the left wall, head toward the front of the room */}
      <Bed position={[-1.52, 0, 1.0]} rotation={[0, Math.PI, 0]} />
      <Nightstand view={view} position={[-0.8, 0, 1.78]} />
      <Cat view={view} />
      <Duck position={[0.33, DESK_TOP, -1.25]} rotation={[0, -0.42, 0]} />
      <StickyNote
        view={view}
        position={[0.235, DESK_TOP + 0.385, -1.413]}
        rotation={[0, 0, -0.12]}
      />
      <Zzz view={view} />
      <CoughPuff view={view} />
      <WallClock position={[0.85, 1.5, -1.995]} rotation={[0, -Math.PI / 2, 0]} scale={1.6} />
      <AirConditioner
        view={view}
        position={[0.85, 2.32, -1.9]}
        onToggle={onToggle && (() => onToggle("ac"))}
      />
      <Sweat view={view} />
      <Purifier
        view={view}
        position={PURIFIER_POS}
        onToggle={onToggle && (() => onToggle("purifier"))}
      />
      <group
        onClick={(e) => {
          e.stopPropagation()
          onToggle?.("lamp")
        }}
      >
        {/* invisible hit area around the lamp shade */}
        <mesh position={[LAMP_POS.x + 0.1, LAMP_POS.y + 0.35, LAMP_POS.z + 0.15]}>
          <sphereGeometry args={[0.18]} />
          <meshBasicMaterial transparent opacity={0} depthWrite={false} />
        </mesh>
      </group>

      <Person view={view} />
      <FallMarker view={view} />
      <Dust view={view} intake={intake} />
      <BubbleAnchor view={view} target={bubbleRef} />

      <OrbitControls
        makeDefault
        target={[0, 0.85, -0.9]}
        enablePan={false}
        enableDamping
        minDistance={2.6}
        maxDistance={8}
        minPolarAngle={0.45}
        maxPolarAngle={1.38}
        minAzimuthAngle={-0.15}
        maxAzimuthAngle={Math.PI / 2 + 0.1}
        autoRotate={autoRotate && !view.reminder && !view.fallen}
        autoRotateSpeed={0.35}
      />
      <EffectComposer multisampling={4}>
        <Bloom mipmapBlur luminanceThreshold={1} intensity={0.6} radius={0.5} />
        <Vignette offset={0.25} darkness={0.55} />
      </EffectComposer>
    </>
  )
}

export default function RoomScene(props: {
  view: RoomView
  onToggle?: (a: Actuator) => void
  bubbleRef: React.RefObject<HTMLDivElement | null>
  autoRotate: boolean
}) {
  return (
    <Canvas
      shadows
      dpr={[1, 1.75]}
      camera={{ position: [3.7, 2.7, 3.3], fov: 36, near: 0.1, far: 60 }}
      gl={{ antialias: false }}
    >
      <Suspense fallback={null}>
        <SceneContents {...props} />
      </Suspense>
    </Canvas>
  )
}

/** Loading overlay (lives here so three.js stays in this one lazy chunk). */
export function Loader() {
  const { progress, active } = useProgress()
  if (!active && progress >= 100) return null
  return (
    <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
      <div className="rounded-2xl border border-white/60 bg-white/75 px-5 py-3 text-sm text-zinc-600 shadow-lg backdrop-blur-md">
        Đang dựng căn phòng… {Math.round(progress)}%
      </div>
    </div>
  )
}

for (const m of MODELS) useGLTF.preload(url(m))
