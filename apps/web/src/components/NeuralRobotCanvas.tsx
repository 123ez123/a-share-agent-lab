import { memo, useLayoutEffect, useMemo, useRef } from 'react'
import { Canvas, useFrame } from '@react-three/fiber'
import { Float } from '@react-three/drei'
import * as THREE from 'three'
import { useLabStore, selectState, type AgentVisualState } from '@/stores/lab-store'

/* ============================================================
 * 神经网络机器人核心 — 程序化构建（无外部模型资产）
 * 半透明头部 + 内部神经节点 + 扫描眼 + 发光胸口 + 环绕 Agent 节点
 * 环境动画本地循环；业务状态由 WebSocket 事件驱动（通过 useLabStore）
 * ============================================================ */

const STATE_COLOR: Record<AgentVisualState, string> = {
  IDLE: '#00d8ff',
  LOADING_DATA: '#00d8ff',
  REPLAYING: '#00d8ff',
  TECHNICAL_ANALYSIS: '#00d8ff',
  GENERATING_INTENT: '#8b7bff',
  RISK_REVIEW: '#ffb84d',
  RISK_REJECTED: '#ff4d5e',
  ORDER_SIMULATING: '#ffb84d',
  ORDER_FILLED: '#00e6a7',
  ORDER_UNFILLED: '#ffb84d',
  POSITION_MONITORING: '#00e6a7',
  REFLECTING: '#ffb84d',
  PROPOSING_ITERATION: '#8b7bff',
  VALIDATING_CANDIDATE: '#8b7bff',
  ITERATION_ACCEPTED: '#00e6a7',
  ITERATION_REJECTED: '#ff4d5e',
  EMERGENCY_STOP: '#ff4d5e',
  ERROR: '#ff4d5e',
  POINT_IN_TIME_CHECK: '#00d8ff',
  DATASET_EXPANDING: '#2979ff',
  WALK_FORWARD_VALIDATING: '#8b7bff',
  INSUFFICIENT_SAMPLE: '#ffb84d',
  VALIDATION_INVALIDATED: '#ffb84d',
}

// 环绕 Agent 节点（固定方位）
const AGENT_NODES = [
  { key: 'technical', label: '技术分析', pos: [0, 1.65, 0.4] as const, color: '#00d8ff' },
  { key: 'trader', label: '交易决策', pos: [1.7, 0.25, 0.2] as const, color: '#8b7bff' },
  { key: 'risk', label: '硬风控', pos: [0, -1.6, 0.35] as const, color: '#ff4d5e' },
  { key: 'memory', label: '记忆复盘', pos: [-1.7, 0.25, 0.2] as const, color: '#ffb84d' },
] as const

// 头部内部神经节点（预置固定坐标）
const BRAIN_NODES: [number, number, number][] = [
  [0.12, 0.55, 0.5], [-0.16, 0.62, 0.42], [0.2, 0.7, 0.2], [-0.22, 0.48, 0.3],
  [0.05, 0.78, 0.1], [-0.08, 0.32, 0.55], [0.25, 0.38, 0.45], [-0.3, 0.6, 0.12],
]

// 外层环绕神经节点（球形壳，20 个）
const SHELL_NODES: [number, number, number][] = (() => {
  const pts: [number, number, number][] = []
  const N = 20
  for (let i = 0; i < N; i++) {
    const theta = (i / N) * Math.PI * 2
    const phi = Math.acos(2 * ((i * 2654435761) % 1000) / 1000 - 1)
    const r = 2.5
    pts.push([
      r * Math.sin(phi) * Math.cos(theta),
      r * Math.sin(phi) * Math.sin(theta) * 0.6,
      r * Math.cos(phi) * 0.55,
    ])
  }
  return pts
})()

interface RobotRigProps {
  state: AgentVisualState
}

function RobotRig({ state }: RobotRigProps) {
  const coreRef = useRef<THREE.Mesh>(null)
  const chestRef = useRef<THREE.Group>(null)
  const headRef = useRef<THREE.Group>(null)
  const ringRef = useRef<THREE.Mesh>(null)
  const leftEyeRef = useRef<THREE.Mesh>(null)
  const rightEyeRef = useRef<THREE.Mesh>(null)
  const nodeRef = useRef<THREE.InstancedMesh>(null)
  const pulseRef = useRef<THREE.InstancedMesh>(null)
  // 预分配临时对象，避免 useFrame 每帧分配导致 GC 卡顿
  const tmpColor = useRef(new THREE.Color())
  const tmpDummy = useRef(new THREE.Object3D())
  const tmpVector = useRef(new THREE.Vector3())

  const accent = STATE_COLOR[state]

  const nodeCount = BRAIN_NODES.length + SHELL_NODES.length
  const allNodes = useMemo(() => [...BRAIN_NODES, ...SHELL_NODES], [])

  // 数据脉冲线路（节点 -> 头部/胸口/Agent 节点）
  const pulsePaths = useMemo(() => {
    const paths: { a: THREE.Vector3; b: THREE.Vector3 }[] = []
    // 头部节点 -> 胸口核心
    paths.push({ a: new THREE.Vector3(0, 0.55, 0.5), b: new THREE.Vector3(0, -0.1, 0.75) })
    // 胸口核心 -> 4 个 Agent 节点
    for (const node of AGENT_NODES) {
      paths.push({
        a: new THREE.Vector3(0, -0.1, 0.75),
        b: new THREE.Vector3(node.pos[0], node.pos[1], node.pos[2] + 0.2),
      })
    }
    // 外层节点 -> 头部
    for (let i = 0; i < 6; i++) {
      const p = SHELL_NODES[i]
      paths.push({ a: new THREE.Vector3(p[0], p[1], p[2]), b: new THREE.Vector3(0, 0.55, 0.4) })
    }
    return paths
  }, [])

  const pulseCount = pulsePaths.length

  // 一次性初始化 instanced mesh 矩阵（节点定位）
  useLayoutEffect(() => {
    if (!nodeRef.current) return
    const dummy = new THREE.Object3D()
    allNodes.forEach((p, i) => {
      dummy.position.set(p[0], p[1], p[2])
      dummy.scale.setScalar(1)
      dummy.updateMatrix()
      nodeRef.current!.setMatrixAt(i, dummy.matrix)
    })
    nodeRef.current.instanceMatrix.needsUpdate = true
  }, [allNodes])

  useFrame((frameState, delta) => {
    const t = frameState.clock.elapsedTime

    // 胸口核心呼吸
    if (coreRef.current) {
      const s = 1 + Math.sin(t * 2.1) * 0.14
      coreRef.current.scale.setScalar(s)
      const mat = coreRef.current.material as THREE.MeshStandardMaterial
      mat.emissiveIntensity = 1.4 + Math.sin(t * 2.1) * 0.5
    }

    // 头部轻微悬浮 + 呼吸
    if (headRef.current) {
      headRef.current.position.y = Math.sin(t * 1.1) * 0.06
      headRef.current.rotation.y = Math.sin(t * 0.35) * 0.18
    }
    if (chestRef.current) {
      chestRef.current.position.y = -0.55 + Math.sin(t * 1.1 + 0.6) * 0.04
    }

    // 状态环缓慢旋转
    if (ringRef.current) {
      ringRef.current.rotation.z += delta * 0.6
      ringRef.current.rotation.x += delta * 0.2
    }

    // 眼睛扫描
    const eyeScan = Math.sin(t * 0.8) * 0.12
    if (leftEyeRef.current) leftEyeRef.current.position.x = -0.22 + eyeScan
    if (rightEyeRef.current) rightEyeRef.current.position.x = 0.22 + eyeScan

    // 神经节点随机微弱点亮（instanced mesh 颜色，复用临时对象避免每帧分配）
    if (nodeRef.current) {
      const c = tmpColor.current.set(accent)
      for (let i = 0; i < nodeCount; i++) {
        const twinkle = 0.5 + 0.5 * Math.sin(t * 1.8 + i * 1.3)
        c.set(accent).multiplyScalar(0.5 + twinkle * 0.7)
        nodeRef.current.setColorAt(i, c)
      }
      if (nodeRef.current.instanceColor) nodeRef.current.instanceColor.needsUpdate = true
    }

    // 数据脉冲沿线路移动（复用临时对象避免每帧分配）
    if (pulseRef.current) {
      const dummy = tmpDummy.current
      const c = tmpColor.current.set(accent)
      const p = tmpVector.current
      for (let i = 0; i < pulseCount; i++) {
        const path = pulsePaths[i]
        const tt = (t * 0.55 + i * 0.31) % 1
        p.lerpVectors(path.a, path.b, tt)
        dummy.position.copy(p)
        dummy.scale.setScalar(0.05 + 0.04 * Math.sin(tt * Math.PI))
        dummy.updateMatrix()
        pulseRef.current.setMatrixAt(i, dummy.matrix)
        pulseRef.current.setColorAt(i, c)
      }
      pulseRef.current.instanceMatrix.needsUpdate = true
      if (pulseRef.current.instanceColor) pulseRef.current.instanceColor.needsUpdate = true
    }
  })

  const eyeMat = useMemo(
    () => new THREE.MeshBasicMaterial({ color: '#ffffff' }),
    []
  )
  const glassMat = useMemo(
    () =>
      new THREE.MeshPhysicalMaterial({
        color: '#1b3a52',
        transparent: true,
        opacity: 0.28,
        roughness: 0.1,
        metalness: 0.2,
        transmission: 0.3,
        clearcoat: 0.6,
      }),
    []
  )

  return (
    <group position={[0, 0.2, 0]}>
      {/* 状态环 */}
      <mesh ref={ringRef} position={[0, 0, -0.3]}>
        <torusGeometry args={[1.55, 0.015, 16, 80]} />
        <meshBasicMaterial color={accent} transparent opacity={0.5} />
      </mesh>

      {/* 头部（半透明玻璃壳） */}
      <group ref={headRef} position={[0, 0.55, 0]}>
        <mesh material={glassMat}>
          <sphereGeometry args={[0.62, 48, 48]} />
        </mesh>
        {/* 头部轮廓线 */}
        <mesh>
          <sphereGeometry args={[0.63, 32, 32]} />
          <meshBasicMaterial color={accent} wireframe transparent opacity={0.14} />
        </mesh>
        {/* 眼睛扫描光 */}
        <mesh ref={leftEyeRef} position={[-0.22, 0.1, 0.52]} material={eyeMat}>
          <sphereGeometry args={[0.05, 16, 16]} />
        </mesh>
        <mesh ref={rightEyeRef} position={[0.22, 0.1, 0.52]} material={eyeMat}>
          <sphereGeometry args={[0.05, 16, 16]} />
        </mesh>
      </group>

      {/* 颈部 */}
      <mesh position={[0, 0.05, 0.1]}>
        <cylinderGeometry args={[0.16, 0.2, 0.3, 24]} />
        <meshStandardMaterial color="#13233a" roughness={0.4} metalness={0.6} />
      </mesh>

      {/* 胸腔 / AI 核心座 */}
      <group ref={chestRef} position={[0, -0.55, 0]}>
        <mesh>
          <capsuleGeometry args={[0.42, 0.5, 16, 32]} />
          <meshStandardMaterial color="#0d1a2e" roughness={0.35} metalness={0.55} />
        </mesh>
        {/* 胸口发光核心 */}
        <mesh ref={coreRef} position={[0, 0, 0.4]}>
          <sphereGeometry args={[0.26, 32, 32]} />
          <meshStandardMaterial
            color={accent}
            emissive={accent}
            emissiveIntensity={1.5}
            roughness={0.2}
            metalness={0.1}
          />
        </mesh>
        <mesh position={[0, 0, 0.41]}>
          <sphereGeometry args={[0.34, 32, 32]} />
          <meshBasicMaterial color={accent} transparent opacity={0.15} />
        </mesh>
      </group>

      {/* 神经节点（InstancedMesh：头部内 + 外层壳） */}
      <instancedMesh ref={nodeRef} args={[undefined, undefined, nodeCount]}>
        <sphereGeometry args={[0.05, 12, 12]} />
        <meshBasicMaterial color={accent} transparent opacity={0.9} />
      </instancedMesh>

      {/* 数据脉冲（InstancedMesh） */}
      <instancedMesh ref={pulseRef} args={[undefined, undefined, pulseCount]}>
        <sphereGeometry args={[1, 8, 8]} />
        <meshBasicMaterial color={accent} transparent opacity={0.9} />
      </instancedMesh>
    </group>
  )
}

function Scene({ state }: { state: AgentVisualState }) {
  return (
    <>
      <ambientLight intensity={0.5} />
      <pointLight position={[6, 6, 6]} intensity={1.4} color="#00d8ff" />
      <pointLight position={[-6, -3, -4]} intensity={0.9} color="#8b7bff" />
      <Float speed={1.4} rotationIntensity={0.2} floatIntensity={0.4}>
        <RobotRig state={state} />
      </Float>
    </>
  )
}

export const NeuralRobotCanvas = memo(function NeuralRobotCanvas() {
  const state = useLabStore(selectState)
  const enable3D = useLabStore((s) => s.enable3D)
  return (
    <div className="relative h-full w-full overflow-hidden rounded-xl border border-slate-700/40 bg-[#050814]">
      <div className="pointer-events-none absolute inset-0 lab-grid-bg opacity-60" />
      <div className="pointer-events-none absolute inset-0 lab-scanlines" />
      {/* 顶部状态 */}
      <div className="absolute left-3 top-3 z-10 flex items-center gap-2">
        <span className="relative flex h-2 w-2">
          <span className="lab-ring" style={{ borderColor: STATE_COLOR[state] }} />
          <span
            className="inline-flex h-2 w-2 rounded-full"
            style={{ background: STATE_COLOR[state], boxShadow: `0 0 8px ${STATE_COLOR[state]}` }}
          />
        </span>
        <span className="lab-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-400">
          Neural Core · {state} {!enable3D && '· 3D OFF'}
        </span>
      </div>
      {/* 四周 Agent 标签（HTML 覆盖层） */}
      <div className="pointer-events-none absolute left-3 top-12 z-10 text-[11px] font-medium text-cyan-300/80">
        技术分析
      </div>
      <div className="pointer-events-none absolute right-3 top-1/2 z-10 -translate-y-1/2 text-[11px] font-medium text-violet-300/80">
        交易决策
      </div>
      <div className="pointer-events-none absolute left-3 bottom-3 z-10 text-[11px] font-medium text-red-300/80">
        硬风控
      </div>
      <div className="pointer-events-none absolute left-1/2 top-1/2 z-10 -translate-x-[130%] -translate-y-1/2 text-[11px] font-medium text-amber-300/80">
        记忆复盘
      </div>
      {enable3D ? (
        <Canvas
          dpr={[1, 1.75]}
          camera={{ position: [0, 0, 5.2], fov: 48 }}
          gl={{ antialias: true, alpha: true, powerPreference: 'high-performance' }}
        >
          <Scene state={state} />
        </Canvas>
      ) : (
        <div className="absolute inset-0 flex items-center justify-center">
          <div
            className="flex h-24 w-24 items-center justify-center rounded-full border-2"
            style={{ borderColor: STATE_COLOR[state], boxShadow: `0 0 30px ${STATE_COLOR[state]}40` }}
          >
            <div
              className="h-10 w-10 rounded-full"
              style={{ background: STATE_COLOR[state], boxShadow: `0 0 20px ${STATE_COLOR[state]}` }}
            />
          </div>
        </div>
      )}
    </div>
  )
})
