"use client"

import { useFrame } from "@react-three/fiber"
import { useMemo, useRef } from "react"
import * as THREE from "three"

import { COUGH_LENGTH, COUGH_PERIOD, coughing } from "@/components/room/fun"
import type { RoomView } from "@/components/room/room-state"

/**
 * A stylised mannequin with a tiny joint hierarchy (no skinning, no external model).
 * Limbs hang along -Y in their joint's frame; +X rotation swings a limb forward, i.e. towards
 * the desk at -Z. Poses are targets the joints ease towards every frame.
 */

type Vec3 = [number, number, number]
type Pose = {
  root: Vec3 // pelvis position
  /** Whole-body rotation (order YXZ: tip over about X, then turn about the vertical). */
  rootRot?: Vec3
  torso: Vec3
  head: Vec3
  shL: Vec3
  shR: Vec3
  elL: number
  elR: number
  hipL: Vec3
  hipR: Vec3
  knL: number
  knR: number
  /** 0 = gone, 1 = fully visible */
  opacity: number
  glassInHand: boolean
  /** Hand targets (root space): solved by IK, overriding shL/shR and elL/elR. */
  ikL?: Reach
  ikR?: Reach
}

/**
 * Where the hand goes and which way the elbow points (pole): in root space, or in torso
 * space (`torso: true`) for targets that move with the upper body, such as the mouth.
 */
type Reach = { hand: Vec3; pole: Vec3; torso?: boolean }

// Drinking, in torso space (head tilted back by HEAD_BACK): the rim of the glass rests on
// the lips, the glass tips toward the face, the right hand holds it from the side.
const HEAD_BACK = 0.2
const GLASS_TILT = 1.1
const GLASS_CENTER: Vec3 = [0, 0.632, -0.145]
const DRINK_HAND: Vec3 = [0.05, 0.62, -0.145]

const SEAT: Vec3 = [0, 0.52, -0.52]
// Keyboard home row (scene: keyboard at z -0.98 on the 0.758 m desk), in root space.
const KEYS_Y = 0.758 + 0.035 - SEAT[1]
const KEYS_Z = -0.95 - SEAT[2]
const UPPER_ARM = 0.28
const FOREARM = 0.27 // elbow to the middle of the hand
const STAND: Vec3 = [0.62, 0.93, -0.12]

const SITTING: Pose = {
  root: SEAT,
  torso: [-0.12, 0, 0],
  head: [0.1, 0, 0],
  shL: [0.55, 0, 0.12],
  shR: [0.55, 0, -0.12],
  elL: 1.15,
  elR: 1.15,
  hipL: [Math.PI / 2, 0, -0.06],
  hipR: [Math.PI / 2, 0, 0.06],
  knL: -Math.PI / 2,
  knR: -Math.PI / 2,
  opacity: 1,
  glassInHand: false,
}

const STANDING: Pose = {
  root: STAND,
  torso: [0, 0, 0],
  head: [0, 0, 0],
  shL: [0.05, 0, -0.12],
  shR: [0.05, 0, 0.12],
  elL: 0.15,
  elR: 0.15,
  hipL: [0, 0, -0.03],
  hipR: [0, 0, 0.03],
  knL: 0,
  knR: 0,
  opacity: 1,
  glassInHand: false,
}

// Tripped on the way to the door: on the back, side-on to the camera, one knee up.
const FALLEN: Pose = {
  root: [1.1, 0.17, 0.4],
  rootRot: [Math.PI / 2, 2.29, 0],
  torso: [0, 0, 0.05],
  head: [0.1, 0.6, 0],
  shL: [0.15, 0, -1.25],
  shR: [0.1, 0, 0.9],
  elL: 0.5,
  elR: 0.9,
  hipL: [0.05, 0, -0.18],
  hipR: [0.6, 0, 0.1],
  knL: -0.15,
  knR: -1.1,
  opacity: 1,
  glassInHand: false,
}

// ---- the fall story (virtual room): stand up, head for the door, trip ----------------

/** Where "away" walks off to: the door is out at the front right. */
const DOOR: Vec3 = [1.6, STAND[1], 0.6]
const TRIP_SPOT: Vec3 = [1.2, STAND[1], 0.42]

const smooth = (x: number) => {
  const c = Math.min(1, Math.max(0, x))
  return c * c * (3 - 2 * c)
}
const lerp3 = (a: Vec3, b: Vec3, k: number): Vec3 => [
  a[0] + (b[0] - a[0]) * k,
  a[1] + (b[1] - a[1]) * k,
  a[2] + (b[2] - a[2]) * k,
]
/** Yaw that turns the body (facing -z at 0) toward the direction from a to b. */
const facing = (a: Vec3, b: Vec3) => Math.atan2(-(b[0] - a[0]), -(b[2] - a[2]))

function walking(from: Vec3, to: Vec3, k: number, t: number): Pose {
  const w = Math.sin(t * 2 * Math.PI * 0.95)
  const pos = lerp3(from, to, smooth(k))
  return {
    ...STANDING,
    root: [pos[0], pos[1] + 0.02 * Math.abs(w), pos[2]],
    rootRot: [0, facing(from, DOOR), 0],
    hipL: [0.4 * w, 0, -0.03],
    hipR: [-0.4 * w, 0, 0.03],
    knL: -0.7 * Math.max(0, -w),
    knR: -0.7 * Math.max(0, w),
    shL: [-0.35 * w, 0, -0.1],
    shR: [0.35 * w, 0, 0.1],
    elL: 0.35,
    elR: 0.35,
  }
}

function storyPose(phase: string, dt: number, t: number): Pose | null {
  if (phase === "stand_up") return { ...STANDING, head: [0.1, 0, 0] }
  if (phase === "walk") return walking(STAND, TRIP_SPOT, dt / 3.0, t)
  if (phase === "falling") {
    if (dt >= 0.45) return FALLEN
    // A foot catches: arms fly out, the body pitches over to the side.
    return {
      ...STANDING,
      root: [TRIP_SPOT[0], TRIP_SPOT[1] - 0.15, TRIP_SPOT[2]],
      rootRot: [-0.4, facing(STAND, DOOR), 0.35],
      torso: [-0.25, 0, 0],
      head: [-0.3, 0, 0],
      shL: [2.0, 0, -0.6],
      shR: [1.8, 0, 0.7],
      elL: 0.4,
      elR: 0.4,
      hipL: [-0.5, 0, -0.1],
      hipR: [0.6, 0, 0.05],
      knL: -0.6,
      knR: -0.2,
    }
  }
  return null // "fallen": the caller adds breathing to FALLEN
}

function pose(view: RoomView, t: number): Pose {
  const away: Pose = { ...STANDING, root: [1.6, 0.93, 0.6], opacity: 0 }
  const sway = Math.sin(t * 1.2)

  const st = view.story
  if (st && st.phase !== "fallen") {
    const p = storyPose(st.phase, (Date.now() - st.startMs) / 1000, t)
    if (p) return p
  }
  if (view.fallen) {
    // Lying still, breathing; an arm twitches now and then.
    const twitch = Math.max(0, Math.sin(t * 0.7)) ** 12
    return { ...FALLEN, shR: [FALLEN.shR[0] + 0.3 * twitch, 0, FALLEN.shR[2]] }
  }

  if (view.presence === "away") return away
  if (view.action === "drink") {
    const base = view.presence === "standing" ? STANDING : SITTING
    const sitting = base === SITTING
    return {
      ...base,
      head: [HEAD_BACK, 0, 0],
      glassInHand: true,
      // Hand beside the mouth, elbow down and out to the side.
      ikR: { hand: DRINK_HAND, pole: [0.35, -1, -0.45], torso: true },
      ikL: sitting ? typingHand(-1, t, false) : undefined,
    }
  }
  if (view.action === "stretch" || (view.presence === "standing" && !view.action)) {
    // Standing: slow overhead stretch, swaying side to side.
    return {
      ...STANDING,
      torso: [0, 0, 0.08 * sway],
      shL: [Math.PI - 0.15, 0, -0.18 + 0.05 * sway],
      shR: [Math.PI - 0.15, 0, 0.18 + 0.05 * sway],
      elL: 0.25,
      elR: 0.25,
      head: [-0.15, 0, 0],
    }
  }
  if (view.action === "exercise") {
    const squat = (Math.sin(t * 3) + 1) / 2
    return {
      ...STANDING,
      root: [STAND[0], STAND[1] - 0.22 * squat, STAND[2]],
      torso: [-0.35 * squat, 0, 0],
      shL: [1.4, 0, -0.1],
      shR: [1.4, 0, 0.1],
      elL: 0.1,
      elR: 0.1,
      hipL: [1.0 * squat, 0, -0.08],
      hipR: [1.0 * squat, 0, 0.08],
      knL: -1.6 * squat,
      knR: -1.6 * squat,
    }
  }
  // Sitting (or unknown: a faded, sitting ghost): hands on the keyboard, typing.
  // A dusty room makes them cough: a short forward jerk of head and chest.
  const c = t % COUGH_PERIOD
  const cough = coughing(view) && c < COUGH_LENGTH ? Math.sin((c / COUGH_LENGTH) * Math.PI) : 0
  return {
    ...SITTING,
    torso: [SITTING.torso[0] - 0.12 * cough, 0, 0],
    ikL: typingHand(-1, t, true),
    ikR: typingHand(1, t, true),
    head: [0.1 + 0.03 * Math.sin(t * 0.7) - 0.3 * cough, 0.08 * Math.sin(t * 0.4), 0],
    opacity: view.presence === "unknown" ? 0.28 : 1,
  }
}

/** A hand resting on the keyboard; `typing` adds small, out-of-step key presses. */
function typingHand(side: -1 | 1, t: number, typing: boolean): Reach {
  const press = typing ? Math.max(0, Math.sin(t * 11 + (side > 0 ? 0 : 1.7))) * 0.015 : 0
  const drift = typing ? Math.sin(t * 0.8 + side) * 0.02 : 0
  return {
    hand: [side * 0.12 + drift, KEYS_Y + 0.02 - press, KEYS_Z],
    pole: [side * 0.6, -1, 0.35],
  }
}

const IK = {
  t: new THREE.Vector3(),
  pole: new THREE.Vector3(),
  hand0: new THREE.Vector3(),
  elbow0: new THREE.Vector3(),
  a: [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()],
  b: [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()],
  ms: new THREE.Matrix4(),
  mt: new THREE.Matrix4(),
  qTorsoInv: new THREE.Quaternion(),
  q: new THREE.Quaternion(),
}

/**
 * Two-bone IK for one arm. The shoulder group hangs the upper arm along -y and the elbow
 * bends about x; solve the elbow angle (law of cosines), then rotate the shoulder so the
 * hand lands on the target with the elbow toward the pole. Eases toward the solution.
 */
function reach(
  shoulder: THREE.Object3D,
  elbow: THREE.Object3D,
  torso: THREE.Object3D,
  target: Reach,
  k: number,
) {
  const { t, pole, hand0, elbow0, a, b, ms, mt, qTorsoInv, q } = IK
  if (target.torso) qTorsoInv.identity()
  else qTorsoInv.copy(torso.quaternion).invert()
  t.set(...target.hand).applyQuaternion(qTorsoInv).sub(shoulder.position)
  pole.set(...target.pole).applyQuaternion(qTorsoInv)

  const d = THREE.MathUtils.clamp(t.length(), 0.08, UPPER_ARM + FOREARM - 0.002)
  const cosInner = (UPPER_ARM ** 2 + FOREARM ** 2 - d * d) / (2 * UPPER_ARM * FOREARM)
  const bend = Math.PI - Math.acos(THREE.MathUtils.clamp(cosInner, -1, 1))

  // Unrotated arm with that bend: elbow at (0,-L1,0), hand further along the forearm.
  elbow0.set(0, -UPPER_ARM, 0)
  hand0.set(0, -UPPER_ARM - FOREARM * Math.cos(bend), -FOREARM * Math.sin(bend))

  // Frame (arm direction, elbow side, normal) before and after; rotation maps one to the other.
  a[0].copy(hand0).normalize()
  a[1].copy(elbow0).addScaledVector(a[0], -elbow0.dot(a[0])).normalize()
  a[2].crossVectors(a[0], a[1])
  b[0].copy(t).normalize()
  b[1].copy(pole).addScaledVector(b[0], -pole.dot(b[0])).normalize()
  b[2].crossVectors(b[0], b[1])
  ms.makeBasis(a[0], a[1], a[2]).transpose()
  mt.makeBasis(b[0], b[1], b[2]).multiply(ms)
  q.setFromRotationMatrix(mt)

  shoulder.quaternion.slerp(q, k)
  elbow.rotation.x += (bend - elbow.rotation.x) * k
}

function easeVec(obj: THREE.Object3D, target: Vec3, k: number) {
  obj.rotation.x += (target[0] - obj.rotation.x) * k
  obj.rotation.y += (target[1] - obj.rotation.y) * k
  obj.rotation.z += (target[2] - obj.rotation.z) * k
}

function Limb({
  length,
  radius,
  material,
}: {
  length: number
  radius: number
  material: THREE.Material
}) {
  return (
    <mesh position={[0, -length / 2, 0]} material={material} castShadow>
      <capsuleGeometry args={[radius, Math.max(length - radius * 2, 0.01), 6, 12]} />
    </mesh>
  )
}

export function Person({ view }: { view: RoomView }) {
  const mats = useMemo(() => {
    const m = (color: string, roughness = 0.6) =>
      new THREE.MeshStandardMaterial({ color, roughness, transparent: true })
    return {
      skin: m("#f2cfb3", 0.55),
      shirt: m("#2a9d8f", 0.7),
      pants: m("#264653", 0.8),
      hair: m("#2b2118", 0.9),
      shoe: m("#1d1d1f", 0.5),
      glass: new THREE.MeshPhysicalMaterial({
        color: "#cfefff",
        roughness: 0.05,
        transmission: 0.9,
        thickness: 0.02,
        transparent: true,
      }),
    }
  }, [])

  const root = useRef<THREE.Group>(null!)
  const torso = useRef<THREE.Group>(null!)
  const head = useRef<THREE.Group>(null!)
  const shL = useRef<THREE.Group>(null!)
  const shR = useRef<THREE.Group>(null!)
  const elL = useRef<THREE.Group>(null!)
  const elR = useRef<THREE.Group>(null!)
  const hipL = useRef<THREE.Group>(null!)
  const hipR = useRef<THREE.Group>(null!)
  const knL = useRef<THREE.Group>(null!)
  const knR = useRef<THREE.Group>(null!)
  const glass = useRef<THREE.Mesh>(null!)
  const opacity = useRef(0)
  const q = useMemo(
    () => ({
      torso: new THREE.Quaternion(),
      parent: new THREE.Quaternion(),
      // Rim tipped toward the lips (+z, the face), bottom raised: drinking, not pouring.
      tilt: new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), GLASS_TILT),
      // Glass centre relative to the hand, in torso space.
      offset: new THREE.Vector3(
        GLASS_CENTER[0] - DRINK_HAND[0],
        GLASS_CENTER[1] - DRINK_HAND[1],
        GLASS_CENTER[2] - DRINK_HAND[2],
      ),
      pos: new THREE.Vector3(),
    }),
    [],
  )

  useFrame((state, dt) => {
    const p = pose(view, state.clock.elapsedTime)
    // A fall is fast; getting up and everything else eases in.
    const k = 1 - Math.exp(-(view.fallen ? 11 : 6) * Math.min(dt, 0.1))
    const r = root.current
    easeVec(r, p.rootRot ?? [0, 0, 0], k)
    r.position.x += (p.root[0] - r.position.x) * k
    r.position.y += (p.root[1] - r.position.y) * k
    r.position.z += (p.root[2] - r.position.z) * k
    easeVec(torso.current, p.torso, k)
    easeVec(head.current, p.head, k)
    if (p.ikL) reach(shL.current, elL.current, torso.current, p.ikL, k)
    else {
      easeVec(shL.current, p.shL, k)
      elL.current.rotation.x += (p.elL - elL.current.rotation.x) * k
    }
    if (p.ikR) reach(shR.current, elR.current, torso.current, p.ikR, k)
    else {
      easeVec(shR.current, p.shR, k)
      elR.current.rotation.x += (p.elR - elR.current.rotation.x) * k
    }
    easeVec(hipL.current, p.hipL, k)
    easeVec(hipR.current, p.hipR, k)
    knL.current.rotation.x += (p.knL - knL.current.rotation.x) * k
    knR.current.rotation.x += (p.knR - knR.current.rotation.x) * k

    // Breathing
    torso.current.scale.setScalar(1 + Math.sin(state.clock.elapsedTime * 1.6) * 0.008)

    opacity.current += (p.opacity - opacity.current) * k * 0.6
    const o = opacity.current
    for (const mat of Object.values(mats)) {
      mat.opacity = o
      mat.depthWrite = o > 0.95
    }
    r.visible = o > 0.02
    const g = glass.current
    g.visible = p.glassInHand
    if (g.visible && g.parent) {
      // The glass hangs off the forearm, which points up while drinking: undo the arm's
      // rotation so it keeps the upper body's orientation (tipped toward the lips), and
      // place it beside the hand so it follows the arm up to the mouth.
      const forearm = g.parent
      torso.current.getWorldQuaternion(q.torso)
      forearm.getWorldQuaternion(q.parent)
      q.pos.set(0, -FOREARM, 0)
      forearm.localToWorld(q.pos)
      q.pos.add(q.offset.clone().applyQuaternion(q.torso))
      g.position.copy(forearm.worldToLocal(q.pos))
      g.quaternion.copy(q.parent.invert()).multiply(q.torso).multiply(q.tilt)
    }
  })

  return (
    <group ref={root} position={SEAT} rotation-order="YXZ">
      {/* pelvis */}
      <mesh material={mats.pants} castShadow>
        <capsuleGeometry args={[0.13, 0.12, 6, 12]} />
      </mesh>
      <group ref={torso}>
        <mesh position={[0, 0.27, 0]} material={mats.shirt} castShadow>
          <capsuleGeometry args={[0.16, 0.26, 8, 16]} />
        </mesh>
        <group ref={head} position={[0, 0.52, 0]}>
          <mesh position={[0, 0.03, 0]} material={mats.skin}>
            <cylinderGeometry args={[0.045, 0.05, 0.08, 12]} />
          </mesh>
          <mesh position={[0, 0.15, 0]} material={mats.skin} castShadow>
            <sphereGeometry args={[0.105, 24, 24]} />
          </mesh>
          <mesh position={[0, 0.18, 0.012]} rotation={[0.25, 0, 0]} material={mats.hair}>
            <sphereGeometry args={[0.112, 24, 24, 0, Math.PI * 2, 0, Math.PI / 2]} />
          </mesh>
        </group>
        {/* arms */}
        {(
          [
            [shL, elL, -0.21],
            [shR, elR, 0.21],
          ] as const
        ).map(([sh, el, x], i) => (
          <group key={i} ref={sh} position={[x, 0.44, 0]}>
            <Limb length={0.28} radius={0.05} material={mats.shirt} />
            <group ref={el} position={[0, -0.28, 0]}>
              <Limb length={0.25} radius={0.042} material={mats.skin} />
              <mesh position={[0, -0.27, 0]} material={mats.skin}>
                <sphereGeometry args={[0.048, 12, 12]} />
              </mesh>
              {i === 1 && (
                <mesh
                  ref={glass}
                  position={[0, -0.3, -0.02]}
                  material={mats.glass}
                  visible={false}
                >
                  <cylinderGeometry args={[0.035, 0.03, 0.1, 16]} />
                </mesh>
              )}
            </group>
          </group>
        ))}
      </group>
      {/* legs */}
      {(
        [
          [hipL, knL, -0.09],
          [hipR, knR, 0.09],
        ] as const
      ).map(([hip, kn, x], i) => (
        <group key={i} ref={hip} position={[x, -0.04, 0]}>
          <Limb length={0.43} radius={0.068} material={mats.pants} />
          <group ref={kn} position={[0, -0.43, 0]}>
            <Limb length={0.42} radius={0.055} material={mats.pants} />
            <mesh position={[0, -0.44, -0.05]} material={mats.shoe} castShadow>
              <boxGeometry args={[0.09, 0.06, 0.2]} />
            </mesh>
          </group>
        </group>
      ))}
    </group>
  )
}
