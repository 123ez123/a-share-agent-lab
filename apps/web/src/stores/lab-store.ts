import { create } from 'zustand'

export type AgentVisualState =
  | 'IDLE'
  | 'LOADING_DATA'
  | 'REPLAYING'
  | 'TECHNICAL_ANALYSIS'
  | 'GENERATING_INTENT'
  | 'RISK_REVIEW'
  | 'RISK_REJECTED'
  | 'ORDER_SIMULATING'
  | 'ORDER_FILLED'
  | 'ORDER_UNFILLED'
  | 'POSITION_MONITORING'
  | 'REFLECTING'
  | 'PROPOSING_ITERATION'
  | 'VALIDATING_CANDIDATE'
  | 'ITERATION_ACCEPTED'
  | 'ITERATION_REJECTED'
  | 'EMERGENCY_STOP'
  | 'ERROR'
  | 'POINT_IN_TIME_CHECK'
  | 'DATASET_EXPANDING'
  | 'WALK_FORWARD_VALIDATING'
  | 'INSUFFICIENT_SAMPLE'
  | 'VALIDATION_INVALIDATED'

export interface LabEvent {
  event_id: string
  sequence: number
  timestamp: string
  episode_id: string
  agent: string
  state: AgentVisualState
  message: string
  rule_ids: string[]
  strategy_version: string
  metrics: Record<string, unknown>
  severity: 'info' | 'warning' | 'error' | 'success'
}

interface LabState {
  // Live backend-driven state
  state: AgentVisualState
  lastEvent: LabEvent | null
  logs: LabEvent[]
  episodeId: string
  isEmergencyStopped: boolean
  enable3D: boolean
  // Actions
  setState: (s: AgentVisualState) => void
  pushEvent: (e: LabEvent) => void
  setEpisodeId: (id: string) => void
  setEmergencyStopped: (v: boolean) => void
  toggle3D: () => void
  clearLogs: () => void
}

export const useLabStore = create<LabState>((set) => ({
  state: 'IDLE',
  lastEvent: null,
  logs: [],
  episodeId: '',
  isEmergencyStopped: false,
  enable3D: true,
  setState: (s) => set({ state: s }),
  toggle3D: () => set((st) => ({ enable3D: !st.enable3D })),
  pushEvent: (e) =>
    set((st) => {
      // 断线重放与主动拉取可能产生重复事件，按 sequence 去重
      if (st.logs.some((x) => x.sequence === e.sequence)) {
        return { state: e.state, lastEvent: e }
      }
      return {
        state: e.state,
        lastEvent: e,
        logs: [e, ...st.logs].slice(0, 200),
      }
    }),
  setEpisodeId: (id) => set({ episodeId: id }),
  setEmergencyStopped: (v) => set({ isEmergencyStopped: v }),
  clearLogs: () => set({ logs: [] }),
}))

// Selector to avoid re-rendering the whole console on every log event.
export const selectState = (s: LabState) => s.state
export const selectLogs = (s: LabState) => s.logs
