import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Play,
  FastForward,
  Pause,
  RefreshCcw,
  Bot,
  ShieldAlert,
  Activity,
  Database,
  Cpu,
  ChevronRight,
} from 'lucide-react'
import { NeuralRobotCanvas } from './NeuralRobotCanvas'
import { LightweightCandleChart, type MaskedBarItem } from './LightweightCandleChart'
import { EpisodeHistoryPanel } from './panels/EpisodeHistoryPanel'
import { ComparisonPanel } from './panels/ComparisonPanel'
import { ParameterPanel } from './panels/ParameterPanel'
import { useLabStore, selectLogs, selectState, type LabEvent, type AgentVisualState } from '@/stores/lab-store'

const API = 'http://127.0.0.1:8000'

/* ================= 类型 ================= */
interface AccountData {
  cash: number
  total_equity: number
  market_value: number
  pnl: number
  pnl_ratio: number
  max_drawdown: number
  total_trades: number
  training_rounds: number
  risk_reject_count: number
  rule_compliance_pct: number | null
  ai_human_alignment_pct: number | null
  active_strategy: string
  llm_mode?: string
  has_market_data?: boolean
  data_integrity_locked?: boolean
}

interface VersionItem {
  version_tag: string
  name: string
  status: string
  is_active: boolean
  executable?: boolean
  excess_return_pct?: number
  max_drawdown_pct?: number
  sharpe?: number
  win_rate_pct?: number
  recommendation?: string
  explanation?: string
  validation_status?: string
  validation_note?: string
}

interface IterationData {
  active_version: string
  timeline: VersionItem[]
}

const EMPTY_ACCOUNT: AccountData = {
  cash: 100000,
  total_equity: 100000,
  market_value: 0,
  pnl: 0,
  pnl_ratio: 0,
  max_drawdown: 0,
  total_trades: 0,
  training_rounds: 0,
  risk_reject_count: 0,
  rule_compliance_pct: null,
  ai_human_alignment_pct: null,
  active_strategy: 'V1.0',
}

/* ================= 工具 ================= */
function fmtTime(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '--:--:--'
  return d.toLocaleTimeString('zh-CN', { hour12: false })
}

const AGENT_LABEL: Record<string, string> = {
  technical: '技术分析',
  trader: '交易决策',
  'risk-gate': '硬风控',
  'risk-reviewer': '风控复核',
  'memory-reviewer': '记忆复盘',
  evaluator: '验证器',
  system: '系统',
  human: '人工',
}

function agentLabel(agent: string): string {
  return AGENT_LABEL[agent] ?? agent
}

/* ================= 顶部状态栏 ================= */
function StatusBar({ account }: { account: AccountData }) {
  const state = useLabStore(selectState)
  const isEmergencyStopped = useLabStore((s) => s.isEmergencyStopped)

  const stateColor: Record<AgentVisualState, string> = {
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

  const llmModeLabel = account.llm_mode === 'MockLLMProvider' ? 'Mock' : account.llm_mode ?? '—'
  const dataLabel = account.data_integrity_locked
    ? '数据异常锁定'
    : account.has_market_data
    ? 'BAOSTOCK'
    : '未下载'

  const chips: { icon: React.ReactNode; label: string; value: string; color: string }[] = [
    { icon: <Activity size={12} />, label: '运行模式', value: '历史盲测', color: '#00d8ff' },
    {
      icon: <Database size={12} />,
      label: '数据',
      value: dataLabel,
      color: account.data_integrity_locked ? '#ff4d5e' : account.has_market_data ? '#00e6a7' : '#ffb84d',
    },
    { icon: <Cpu size={12} />, label: 'LLM', value: llmModeLabel, color: account.llm_mode === 'MockLLMProvider' ? '#ffb84d' : '#00e6a7' },
  ]

  return (
    <header className="flex h-14 shrink-0 items-center justify-between border-b border-slate-700/40 bg-[#0a1020] px-4">
      {/* 品牌 */}
      <div className="flex items-center gap-3">
        <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-cyan-400/30 bg-cyan-400/10">
          <Activity size={16} className="text-cyan-300" />
        </div>
        <div className="leading-tight">
          <div className="text-[14px] font-semibold tracking-wide text-slate-100">
            A-SHARE AGENT LAB
          </div>
          <div className="text-[11px] text-slate-500">神经网络 AI 交易训练舱</div>
        </div>
      </div>

      {/* 状态 chips */}
      <div className="flex items-center gap-5">
        {chips.map((c) => (
          <div key={c.label} className="flex items-center gap-1.5 text-[12px]">
            <span style={{ color: c.color }}>{c.icon}</span>
            <span className="text-slate-500">{c.label}</span>
            <span className="lab-mono" style={{ color: c.color }}>
              {c.value}
            </span>
          </div>
        ))}

        <div className="flex items-center gap-1.5 text-[12px]">
          <span className="text-slate-500">Agent</span>
          <span className="flex items-center gap-1.5">
            <span
              className="inline-block h-2 w-2 rounded-full"
              style={{ background: stateColor[state], boxShadow: `0 0 7px ${stateColor[state]}` }}
            />
            <span className="lab-mono uppercase" style={{ color: stateColor[state] }}>
              {state}
            </span>
          </span>
        </div>

        <div className="flex items-center gap-1.5 text-[12px]">
          <span className="text-slate-500">策略版本</span>
          <span className="lab-mono rounded border border-cyan-400/30 bg-cyan-400/10 px-1.5 py-0.5 text-cyan-300">
            {account.active_strategy}
          </span>
        </div>

        <div className="flex items-center gap-1.5 text-[12px]">
          <span className="text-slate-500">账户</span>
          <span className="lab-mono text-slate-100">¥{account.total_equity.toLocaleString('zh-CN')}</span>
          <span className={`lab-mono ${account.pnl >= 0 ? 'text-[#ff4d5e]' : 'text-[#00e6a7]'}`}>
            {account.pnl >= 0 ? '+' : ''}
            {account.pnl_ratio.toFixed(2)}%
          </span>
        </div>

        <EmergencyStopButton stopped={isEmergencyStopped} />
      </div>
    </header>
  )
}

function EmergencyStopButton({ stopped }: { stopped: boolean }) {
  const setEmergencyStopped = useLabStore((s) => s.setEmergencyStopped)
  const [busy, setBusy] = useState(false)

  const toggle = async () => {
    setBusy(true)
    try {
      await fetch(`${API}/api/system/emergency-stop?enable=${!stopped}`, { method: 'POST' })
      setEmergencyStopped(!stopped)
    } catch {
      /* ignore */
    } finally {
      setBusy(false)
    }
  }

  return (
    <button
      onClick={toggle}
      disabled={busy}
      className={`flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-[12px] font-medium transition ${
        stopped
          ? 'animate-pulse border-red-500/60 bg-red-500/20 text-red-300'
          : 'border-red-500/30 bg-red-500/5 text-red-400 hover:bg-red-500/15'
      }`}
    >
      <ShieldAlert size={13} />
      {stopped ? '解除紧急停止' : '紧急熔断'}
    </button>
  )
}

/* ================= 左侧：机器人 + Agent 节点 ================= */
const AGENT_ROWS = [
  { key: 'technical', label: '技术分析', desc: 'K线结构 / 均线 / 量价', color: '#00d8ff', stateKey: 'TECHNICAL_ANALYSIS' as AgentVisualState },
  { key: 'trader', label: '交易决策', desc: 'TradeIntent 结构化生成', color: '#8b7bff', stateKey: 'GENERATING_INTENT' as AgentVisualState },
  { key: 'risk', label: '硬风控', desc: 'T+1 / 涨跌停 / 仓位红线', color: '#ff4d5e', stateKey: 'RISK_REVIEW' as AgentVisualState },
  { key: 'memory', label: '记忆复盘', desc: '错误样本 / 候选规则迭代', color: '#ffb84d', stateKey: 'REFLECTING' as AgentVisualState },
]

function AgentNodeList() {
  const state = useLabStore(selectState)

  const nodeStatus = (row: (typeof AGENT_ROWS)[number]): { text: string; active: boolean } => {
    if (row.stateKey === state) return { text: '工作中', active: true }
    if (state === 'RISK_REJECTED' && row.key === 'risk') return { text: '风控拒绝', active: true }
    if (state === 'ITERATION_ACCEPTED' && row.key === 'memory') return { text: '写入记忆', active: true }
    if (state === 'ERROR') return { text: '异常', active: row.key === 'risk' }
    return { text: '待命', active: false }
  }

  return (
    <div className="lab-panel p-3">
      <div className="mb-2 flex items-center justify-between">
        <span className="lab-panel-title">Agent 协同节点</span>
        <span className="lab-panel-kicker">MULTI-AGENT</span>
      </div>
      <div className="space-y-1.5">
        {AGENT_ROWS.map((row) => {
          const st = nodeStatus(row)
          return (
            <div
              key={row.key}
              className={`flex items-center justify-between rounded-md border px-2.5 py-2 transition ${
                st.active ? 'border-slate-600/50 bg-slate-800/40' : 'border-slate-700/30 bg-slate-900/20'
              }`}
            >
              <div className="flex items-center gap-2.5">
                <span
                  className={`h-1.5 w-1.5 rounded-full ${st.active ? 'lab-blink' : ''}`}
                  style={{ background: row.color, boxShadow: st.active ? `0 0 8px ${row.color}` : 'none' }}
                />
                <div>
                  <div className="text-[13px] font-medium text-slate-200">{row.label}</div>
                  <div className="text-[11px] text-slate-500">{row.desc}</div>
                </div>
              </div>
              <span
                className="lab-mono text-[11px]"
                style={{ color: st.active ? row.color : '#4a5670' }}
              >
                {st.text}
              </span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

/* ================= 中部：控制条 ================= */
interface ControlBarProps {
  onStart: () => void
  onStep: (n: number) => void
  onAutoplay: () => void
  onAction: (action: string) => void
  onAgent: () => void
  hasEpisode: boolean
  isStarting: boolean
  isAutoplaying: boolean
  isAgentBusy: boolean
  isHumanBusy: boolean
}

function ControlBar({
  onStart,
  onStep,
  onAutoplay,
  onAction,
  onAgent,
  hasEpisode,
  isStarting,
  isAutoplaying,
  isAgentBusy,
  isHumanBusy,
}: ControlBarProps) {
  const humanActions: { action: string; label: string; tone: 'buy' | 'sell' | 'ai' | 'neutral' }[] = [
    { action: 'WATCH', label: '观望', tone: 'neutral' },
    { action: 'BUY', label: '买入', tone: 'buy' },
    { action: 'HOLD', label: '持有', tone: 'neutral' },
    { action: 'ADD', label: '加仓', tone: 'buy' },
    { action: 'REDUCE', label: '减仓', tone: 'sell' },
    { action: 'SELL', label: '卖出', tone: 'sell' },
  ]
  return (
    <div className="lab-panel flex flex-wrap items-center justify-between gap-3 px-3 py-2.5">
      {/* 回放控制 */}
      <div className="flex items-center gap-2">
        <ControlButton onClick={onStart} disabled={isStarting} primary>
          <RefreshCcw size={13} />
          {isStarting ? '启动中…' : '随机新局'}
        </ControlButton>
        <ControlButton onClick={() => onStep(1)} disabled={!hasEpisode}>
          <Play size={13} />
          下一根
        </ControlButton>
        <ControlButton onClick={() => onStep(5)} disabled={!hasEpisode}>
          <FastForward size={13} />
          前进5根
        </ControlButton>
        <ControlButton onClick={onAutoplay} disabled={!hasEpisode} accent={isAutoplaying}>
          {isAutoplaying ? <Pause size={13} /> : <Play size={13} />}
          {isAutoplaying ? '暂停' : '自动播放'}
        </ControlButton>
      </div>

      {/* 用户交易动作（完整状态机动作） */}
      <div className="flex items-center gap-1.5">
        {humanActions.map((a) => (
          <TradeButton key={a.action} onClick={() => onAction(a.action)} disabled={!hasEpisode || isHumanBusy} tone={a.tone === 'neutral' ? 'ai' : a.tone}>
            {a.label}
          </TradeButton>
        ))}
        <TradeButton onClick={onAgent} disabled={!hasEpisode || isAgentBusy} tone="ai">
          <Bot size={13} />
          {isAgentBusy ? 'AI 分析中…' : '让 AI 分析'}
        </TradeButton>
      </div>
    </div>
  )
}

function ControlButton({
  children,
  onClick,
  disabled,
  primary,
  accent,
}: {
  children: React.ReactNode
  onClick: () => void
  disabled?: boolean
  primary?: boolean
  accent?: boolean
}) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-[12px] font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${
        primary
          ? 'border-cyan-400/50 bg-cyan-400/15 text-cyan-200 hover:bg-cyan-400/25'
          : accent
          ? 'border-amber-400/40 bg-amber-400/10 text-amber-200 hover:bg-amber-400/20'
          : 'border-slate-600/50 bg-slate-800/50 text-slate-300 hover:bg-slate-700/50'
      }`}
    >
      {children}
    </button>
  )
}

function TradeButton({
  children,
  onClick,
  disabled,
  tone,
}: {
  children: React.ReactNode
  onClick: () => void
  disabled?: boolean
  tone: 'buy' | 'sell' | 'ai'
}) {
  const tones = {
    buy: 'border-[#ff4d5e]/40 bg-[#ff4d5e]/10 text-[#ff8a94] hover:bg-[#ff4d5e]/20',
    sell: 'border-[#00e6a7]/40 bg-[#00e6a7]/10 text-[#00e6a7] hover:bg-[#00e6a7]/20',
    ai: 'border-violet-400/40 bg-violet-400/10 text-violet-300 hover:bg-violet-400/20',
  }
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className={`inline-flex items-center gap-1.5 rounded-md border px-3.5 py-1.5 text-[12px] font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${tones[tone]}`}
    >
      {children}
    </button>
  )
}

/* ================= 右侧：事件流日志 ================= */
function EventLog() {
  const logs = useLabStore(selectLogs)
  const [filter, setFilter] = useState<string>('all')

  const filtered = filter === 'all' ? logs : logs.filter((l) => l.agent === filter)

  return (
    <div className="lab-panel flex h-full flex-col overflow-hidden">
      <div className="flex items-center justify-between border-b border-slate-700/40 px-3 py-2">
        <span className="lab-panel-title">实时事件流</span>
        <span className="lab-panel-kicker">WEBSOCKET</span>
      </div>

      {/* 筛选 */}
      <div className="flex flex-wrap gap-1.5 border-b border-slate-700/30 px-3 py-2">
        {['all', 'technical', 'trader', 'risk-gate', 'memory-reviewer', 'system'].map((a) => (
          <button
            key={a}
            onClick={() => setFilter(a)}
            className={`rounded border px-2 py-0.5 text-[11px] transition ${
              filter === a
                ? 'border-cyan-400/40 bg-cyan-400/10 text-cyan-300'
                : 'border-slate-700/40 text-slate-500 hover:text-slate-300'
            }`}
          >
            {a === 'all' ? '全部' : agentLabel(a)}
          </button>
        ))}
      </div>

      {/* 事件流 */}
      <div className="lab-scroll flex-1 overflow-y-auto px-3 py-2">
        {filtered.length === 0 ? (
          <div className="flex h-full items-center justify-center text-[12px] text-slate-600">
            尚无事件 · 等待训练开始
          </div>
        ) : (
          <div className="relative space-y-0 pl-4">
            {/* 时间轴竖线 */}
            <div className="absolute left-[3px] top-1 bottom-1 w-px bg-slate-700/40" />
            {filtered.map((e) => (
              <EventRow key={`${e.sequence}-${e.event_id}`} event={e} />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

function EventRow({ event }: { event: LabEvent }) {
  const dotClass =
    event.severity === 'error'
      ? 'lab-dot-error'
      : event.severity === 'warning'
      ? 'lab-dot-warning'
      : event.severity === 'success'
      ? 'lab-dot-success'
      : 'lab-dot-info'

  const duration = event.metrics?.duration_ms ?? event.metrics?.token_count ?? null

  return (
    <div className="lab-fade-in relative py-1.5">
      <span className={`lab-dot absolute -left-[4px] ${dotClass}`} />
      <div className="flex items-center gap-2 text-[11px]">
        <span className="lab-mono text-slate-500">{fmtTime(event.timestamp)}</span>
        <span
          className="font-medium"
          style={{
            color:
              event.severity === 'error'
                ? '#ff4d5e'
                : event.severity === 'warning'
                ? '#ffb84d'
                : event.severity === 'success'
                ? '#00e6a7'
                : '#00d8ff',
          }}
        >
          {agentLabel(event.agent)}
        </span>
        {duration !== null && duration !== undefined && (
          <span className="lab-mono text-slate-600">{String(duration)}</span>
        )}
      </div>
      <p className="mt-0.5 text-[12.5px] leading-relaxed text-slate-300">{event.message}</p>
      {event.rule_ids && event.rule_ids.length > 0 && (
        <div className="mt-1 flex flex-wrap gap-1">
          {event.rule_ids.map((r) => (
            <span
              key={r}
              className="lab-mono rounded border border-slate-700/50 bg-slate-800/50 px-1 py-px text-[10px] text-cyan-300/80"
            >
              {r}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

/* ================= 底部：训练指标 ================= */
interface MetricsBarProps {
  account: AccountData
  iteration: IterationData | null
  loading: boolean
}

function MetricsBar({ account, iteration, loading }: MetricsBarProps) {
  const fmtNullablePct = (v: number | null | undefined) =>
    v === null || v === undefined ? '—' : `${v.toFixed(1)}%`

  const activeVersion = iteration?.timeline?.find((v) => v.is_active)

  const metricCards = [
    { label: '训练轮数', value: String(account.training_rounds), mono: true },
    { label: '当前策略版本', value: account.active_strategy, mono: true },
    {
      label: '验证集超额收益',
      value: activeVersion?.excess_return_pct !== undefined ? fmtNullablePct(activeVersion.excess_return_pct) : '—',
      mono: true,
    },
    { label: '最大回撤', value: `${account.max_drawdown.toFixed(1)}%`, mono: true, tone: 'warn' },
    { label: '规则遵守率', value: fmtNullablePct(account.rule_compliance_pct), mono: true, tone: 'ok' },
    { label: '用户/AI一致率', value: fmtNullablePct(account.ai_human_alignment_pct), mono: true },
  ]

  const hasTimeline = iteration && iteration.timeline.length > 1

  return (
    <div className="lab-panel px-4 py-2.5">
      <div className="flex h-full items-stretch gap-4">
        {/* 六个核心指标 */}
        <div className="grid flex-1 grid-cols-6 gap-3">
          {metricCards.map((m) => (
            <div
              key={m.label}
              className="flex flex-col justify-center rounded-md border border-slate-700/30 bg-slate-900/30 px-3 py-1.5"
            >
              <span className="text-[11px] text-slate-500">{m.label}</span>
              <span
                className={`mt-0.5 text-[18px] font-semibold ${
                  m.mono ? 'lab-mono' : ''
                } ${
                  m.tone === 'warn'
                    ? 'text-amber-300'
                    : m.tone === 'ok'
                    ? 'text-emerald-300'
                    : 'text-slate-100'
                }`}
              >
                {m.value}
              </span>
            </div>
          ))}
        </div>

        {/* 迭代时间轴 */}
        <div className="flex w-[340px] shrink-0 flex-col justify-center border-l border-slate-700/40 pl-4">
          <div className="mb-1 flex items-center justify-between">
            <span className="lab-panel-kicker">迭代有效性</span>
            {loading && <span className="lab-mono text-[10px] text-slate-600">加载中…</span>}
          </div>
          {!hasTimeline ? (
            <div className="text-[12px] leading-relaxed text-slate-500">
              尚无训练结果
              <br />
              <span className="text-[11px] text-slate-600">完成历史训练后生成迭代报告</span>
            </div>
          ) : (
            <IterationTimeline items={iteration!.timeline} />
          )}
        </div>
      </div>
    </div>
  )
}

function IterationTimeline({ items }: { items: VersionItem[] }) {
  const isInvalidated = (v: VersionItem) =>
    v.validation_status?.startsWith('INVALIDATED') || v.validation_status === 'INSUFFICIENT_SAMPLE'
  return (
    <div className="flex items-center gap-1">
      {items.map((v, i) => {
        const isActive = v.is_active
        const isCandidate = v.status === 'CANDIDATE'
        const isRejected = v.status === 'REJECTED'
        const invalidated = isInvalidated(v)
        const color = invalidated ? '#ffb84d' : isActive ? '#00d8ff' : isCandidate ? '#8b7bff' : isRejected ? '#ff4d5e' : '#4a5670'
        const subLabel = invalidated ? '⚠ 验证失效' : isActive ? 'ACTIVE' : isCandidate ? '候选' : isRejected ? '已否决' : '归档'
        return (
          <div key={v.version_tag} className="flex items-center gap-1">
            <div className="flex flex-col items-center">
              <span
                className="lab-mono rounded border px-1.5 py-0.5 text-[11px]"
                style={{
                  color,
                  borderColor: `${color}55`,
                  background: `${color}14`,
                  boxShadow: isActive || isCandidate ? `0 0 8px ${color}40` : 'none',
                }}
              >
                {v.version_tag}
              </span>
              <span className="mt-0.5 text-[10px]" style={{ color: invalidated ? '#ffb84d' : '#64748b' }}>
                {subLabel}
              </span>
            </div>
            {i < items.length - 1 && <ChevronRight size={12} className="text-slate-600" />}
          </div>
        )
      })}
    </div>
  )
}

/* ================= 主组件 ================= */
export function ConsolePage() {
  const [bars, setBars] = useState<MaskedBarItem[]>([])
  const [warmupLen, setWarmupLen] = useState(120)
  const [keyLevels, setKeyLevels] = useState<any[]>([])
  const [signalMarkers, setSignalMarkers] = useState<any[]>([])
  // 用户决策表单 state
  const [isHumanBusy, setIsHumanBusy] = useState(false)
  const [decisionReason, setDecisionReason] = useState('')
  const [decisionSetup, setDecisionSetup] = useState('')
  const [decisionInvalidation, setDecisionInvalidation] = useState<number | null>(null)
  const [decisionEntry, setDecisionEntry] = useState<number | null>(null)
  const [decisionStop, setDecisionStop] = useState<number | null>(null)
  const [decisionTarget, setDecisionTarget] = useState<number | null>(null)
  const [decisionConfidence, setDecisionConfidence] = useState(50)
  const [agentJudgment, setAgentJudgment] = useState<any>(null)
  const [humanFeedback, setHumanFeedback] = useState<string>('')
  // 画线 state
  const [userDrawings, setUserDrawings] = useState<any[]>([])
  const [drawType, setDrawType] = useState('SUPPORT')
  const [drawLower, setDrawLower] = useState('')
  const [drawUpper, setDrawUpper] = useState('')
  const [hasEpisode, setHasEpisode] = useState(false)
  const [isStarting, setIsStarting] = useState(false)
  const [isAutoplaying, setIsAutoplaying] = useState(false)
  const [isAgentBusy, setIsAgentBusy] = useState(false)
  const [revealed, setRevealed] = useState<Record<string, string> | null>(null)
  const [account, setAccount] = useState<AccountData>(EMPTY_ACCOUNT)
  const [iteration, setIteration] = useState<IterationData | null>(null)
  const [iterLoading, setIterLoading] = useState(true)

  const pushEvent = useLabStore((s) => s.pushEvent)
  const setEpisodeId = useLabStore((s) => s.setEpisodeId)
  const episodeId = useLabStore((s) => s.episodeId)
  const enable3D = useLabStore((s) => s.enable3D)
  const toggle3D = useLabStore((s) => s.toggle3D)
  const setState = useLabStore((s) => s.setState)
  const autoplayRef = useRef<number | null>(null)
  const [view, setView] = useState<'training' | 'episodes' | 'comparison' | 'params'>('training')

  /* WebSocket 事件接入 */
  useEffect(() => {
    const ws = new WebSocket('ws://127.0.0.1:8000/ws/training-events')
    ws.onmessage = (msg) => {
      try {
        const evt = JSON.parse(msg.data) as LabEvent
        pushEvent(evt)
      } catch {
        /* ignore */
      }
    }
    ws.onopen = () => {
      // 连接后拉取真实日志，确保刷新后状态恢复
      fetch(`${API}/api/logs?limit=100`)
        .then((r) => r.json())
        .then((events: LabEvent[]) => {
          events.forEach((e) => pushEvent(e))
        })
        .catch(() => {})
    }
    return () => {
      ws.close()
    }
  }, [pushEvent])

  const fetchAccount = useCallback(async () => {
    try {
      const r = await fetch(`${API}/api/dashboard/summary`)
      setAccount(await r.json())
    } catch {
      /* ignore */
    }
  }, [])

  const fetchIteration = useCallback(async () => {
    try {
      const r = await fetch(`${API}/api/dashboard/iteration`)
      setIteration(await r.json())
    } catch {
      /* ignore */
    } finally {
      setIterLoading(false)
    }
  }, [])

  useEffect(() => {
    const t = window.setInterval(fetchAccount, 3000)
    return () => window.clearInterval(t)
  }, [fetchAccount])

  // 首次加载延迟到事件循环之后，避免 effect 内同步 setState
  useEffect(() => {
    const id = window.setTimeout(() => {
      fetchAccount()
      fetchIteration()
    }, 0)
    return () => window.clearTimeout(id)
  }, [fetchAccount, fetchIteration])

  const handleStart = async () => {
    setIsStarting(true)
    setRevealed(null)
    setState('LOADING_DATA')
    try {
      const res = await fetch(`${API}/api/replay/start`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ max_steps: 60 }),
      })
      if (res.status === 409) {
        // 无正式数据 或 数据完整性锁定 → 机器人进入红色锁定状态
        setState('ERROR')
        return
      }
      const data = await res.json()
      setEpisodeId(data.episode_id)
      setWarmupLen(data.warmup_len)
      setBars(data.visible_bars ?? [])
      setHasEpisode(true)
      setState('REPLAYING')
    } catch {
      setState('ERROR')
    } finally {
      setIsStarting(false)
      fetchAccount()
    }
  }

  const handleStep = useCallback(
    async (n: number) => {
      try {
        const res = await fetch(`${API}/api/replay/step?steps=${n}`, { method: 'POST' })
        const data = await res.json()
        setBars(data.all_visible_bars ?? data.visible_bars ?? [])
        if (data.revealed) {
          setRevealed(data.revealed)
          setState('REFLECTING')
        }
        fetchAccount()
      } catch {
        /* ignore */
      }
    },
    [fetchAccount, setState]
  )

  const toggleAutoplay = useCallback(() => {
    if (isAutoplaying) {
      if (autoplayRef.current) {
        window.clearInterval(autoplayRef.current)
        autoplayRef.current = null
      }
      setIsAutoplaying(false)
      return
    }
    setIsAutoplaying(true)
    autoplayRef.current = window.setInterval(() => {
      handleStep(1)
    }, 900)
  }, [isAutoplaying, handleStep])

  useEffect(() => {
    return () => {
      if (autoplayRef.current) window.clearInterval(autoplayRef.current)
    }
  }, [])

  const handleHuman = async (action: string) => {
    setIsHumanBusy(true)
    try {
      // 价格行为动作映射为后端 TradeIntent 动作（ADD→BUY, REDUCE→SELL, WATCH→WAIT）
      const backendAction = action === 'WATCH' ? 'WAIT' : action === 'ADD' ? 'BUY' : action === 'REDUCE' ? 'SELL' : action
      const res = await fetch(`${API}/api/decisions/human`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          action: backendAction,
          position_pct: action === 'BUY' ? 0.2 : action === 'ADD' ? 0.1 : action === 'REDUCE' ? 0.5 : 1.0,
          reason: decisionReason || `用户控制台${action}`,
          invalidation_price: decisionInvalidation || undefined,
          entry_price: decisionEntry || undefined,
          stop_price: decisionStop || undefined,
          target_price: decisionTarget || undefined,
          confidence: decisionConfidence,
        }),
      })
      const data = await res.json().catch(() => null)
      // 显示 Agent 同时点判断（用户提交后才返回）
      if (data?.agent_judgment) {
        setAgentJudgment(data.agent_judgment)
      }
      if (data?.risk_decision && !data.risk_decision.passed) {
        setHumanFeedback(data.risk_decision.reason)
      } else {
        setHumanFeedback(action === 'WATCH' ? '已记录观望' : `${action} 已提交`)
      }
      fetchAccount()
    } catch {
      setHumanFeedback('请求失败：后端未启动或网络错误')
    } finally {
      setIsHumanBusy(false)
    }
  }

  const handleAgent = async () => {
    setIsAgentBusy(true)
    try {
      const res = await fetch(`${API}/api/decisions/agent`, { method: 'POST' })
      const data = await res.json()
      // 提取价格行为分析，绘制关键位与信号
      const pa = data.price_action_analysis
      if (pa) {
        const levels: any[] = []
        ;(pa.support_zones || []).forEach((z: any) => {
          levels.push({ lower: z.lower, upper: z.upper, type: 'SUPPORT', strength: z.strength })
        })
        ;(pa.resistance_zones || []).forEach((z: any) => {
          levels.push({ lower: z.lower, upper: z.upper, type: 'RESISTANCE', strength: z.strength })
        })
        setKeyLevels(levels)
        const step = bars.length > 0 ? bars[bars.length - 1].step_index : 0
        setSignalMarkers([
          { step_index: step, type: pa.signal?.type || 'NONE', action: pa.action || 'WATCH' },
        ])
      }
      fetchAccount()
    } catch {
      /* ignore */
    } finally {
      setIsAgentBusy(false)
    }
  }

  // 画线相关
  const fetchDrawings = useCallback(async () => {
    if (!episodeId) return
    try {
      const res = await fetch(`${API}/api/drawings?episode_id=${episodeId}`)
      setUserDrawings(await res.json())
    } catch {
      /* ignore */
    }
  }, [episodeId])

  useEffect(() => {
    if (episodeId) fetchDrawings()
  }, [episodeId, fetchDrawings])

  const addDrawing = async () => {
    if (!episodeId || !drawLower) return
    const lower = Number(drawLower)
    const upper = drawUpper ? Number(drawUpper) : lower
    try {
      await fetch(`${API}/api/drawings`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          episode_id: episodeId,
          visible_bar_time: bars.length ? bars[bars.length - 1].step_index.toString() : '',
          drawing_type: drawType,
          price_lower: lower,
          price_upper: upper,
        }),
      })
      setDrawLower('')
      setDrawUpper('')
      fetchDrawings()
    } catch {
      /* ignore */
    }
  }

  const deleteDrawing = async (id: string) => {
    try {
      await fetch(`${API}/api/drawings/${id}`, { method: 'DELETE' })
      fetchDrawings()
    } catch {
      /* ignore */
    }
  }

  const clearDrawings = async () => {
    if (!episodeId) return
    try {
      await fetch(`${API}/api/drawings/clear?episode_id=${episodeId}`, { method: 'POST' })
      fetchDrawings()
    } catch {
      /* ignore */
    }
  }

  return (
    <div className="lab-root flex h-[100dvh] flex-col overflow-hidden">
      <StatusBar account={account} />

      {/* 视图导航 */}
      <nav className="flex shrink-0 items-center gap-1 border-b border-slate-700/40 bg-[#0a1020] px-4 py-1.5">
        {[
          { key: 'training', label: '历史训练' },
          { key: 'episodes', label: 'Episode 历史/复盘' },
          { key: 'comparison', label: '对比统计' },
          { key: 'params', label: '我的交易方法' },
        ].map((t) => (
          <button
            key={t.key}
            onClick={() => setView(t.key as any)}
            className={`rounded px-3 py-1 text-[12px] transition ${
              view === t.key ? 'bg-cyan-400/15 text-cyan-300' : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            {t.label}
          </button>
        ))}
        <button
          onClick={toggle3D}
          className={`ml-auto rounded px-3 py-1 text-[12px] transition ${
            enable3D ? 'text-amber-300' : 'text-emerald-300'
          }`}
        >
          {enable3D ? '关闭3D特效（省电）' : '开启3D特效'}
        </button>
      </nav>

      {/* 面板视图 */}
      {view !== 'training' && (
        <main className="min-h-0 flex-1 p-3">
          {view === 'episodes' && <EpisodeHistoryPanel />}
          {view === 'comparison' && <ComparisonPanel />}
          {view === 'params' && <ParameterPanel />}
        </main>
      )}

      {/* 主要工作区（训练台） */}
      {view === 'training' && (
      <main className="grid min-h-0 flex-1 grid-cols-12 gap-3 p-3">
        {/* 左：机器人 + Agent 节点 */}
        <section className="col-span-3 flex min-h-0 flex-col gap-3">
          <div className="min-h-0 flex-[1.35]">
            <NeuralRobotCanvas />
          </div>
          <div className="flex-[1]">
            <AgentNodeList />
          </div>
        </section>

        {/* 中：K线 + 控制条 */}
        <section className="col-span-6 flex min-h-0 flex-col gap-3">
          <div className="min-h-0 flex-1">
            <LightweightCandleChart
              bars={bars}
              warmupLen={warmupLen}
              onStart={handleStart}
              isStarting={isStarting}
              keyLevels={keyLevels}
              signalMarkers={signalMarkers}
              userDrawings={userDrawings}
            />
          </div>
          <ControlBar
            onStart={handleStart}
            onStep={handleStep}
            onAutoplay={toggleAutoplay}
            onAction={handleHuman}
            onAgent={handleAgent}
            hasEpisode={hasEpisode}
            isStarting={isStarting}
            isAutoplaying={isAutoplaying}
            isAgentBusy={isAgentBusy}
            isHumanBusy={isHumanBusy}
          />
          {/* 画线工具栏 */}
          <div className="lab-panel px-3 py-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] text-slate-500">画线：</span>
              <select value={drawType} onChange={(e) => setDrawType(e.target.value)} className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[12px] text-slate-200">
                <option value="SUPPORT">支撑区</option>
                <option value="RESISTANCE">压力区</option>
                <option value="ENTRY">入场线</option>
                <option value="STOP">止损线</option>
                <option value="TARGET">目标线</option>
              </select>
              <input value={drawLower} onChange={(e) => setDrawLower(e.target.value)} placeholder="价格(下沿)" className="w-24 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[12px] text-slate-200" />
              <input value={drawUpper} onChange={(e) => setDrawUpper(e.target.value)} placeholder="上沿(可选)" className="w-24 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[12px] text-slate-200" />
              <button onClick={addDrawing} disabled={!hasEpisode || !drawLower} className="rounded border border-cyan-400/40 bg-cyan-400/10 px-2 py-1 text-[12px] text-cyan-300 disabled:opacity-40">
                添加画线
              </button>
              <button onClick={clearDrawings} disabled={!hasEpisode} className="rounded border border-slate-600 px-2 py-1 text-[12px] text-slate-400 disabled:opacity-40">
                清空
              </button>
            </div>
            {userDrawings.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-2">
                {userDrawings.map((d: any) => (
                  <span key={d.drawing_id} className="flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-[11px] text-slate-300">
                    {d.drawing_type} {d.price_lower}{d.price_upper !== d.price_lower ? `-${d.price_upper}` : ''}
                    <button onClick={() => deleteDrawing(d.drawing_id)} className="text-red-400 hover:text-red-300">×</button>
                  </span>
                ))}
              </div>
            )}
          </div>
          {/* 用户决策表单 + Agent 对比 */}
          <div className="lab-panel px-3 py-2.5">
            <div className="flex flex-wrap items-end gap-3">
              <div className="flex flex-col gap-1">
                <label className="text-[11px] text-slate-500">主 Setup</label>
                <select
                  value={decisionSetup}
                  onChange={(e) => setDecisionSetup(e.target.value)}
                  className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[12px] text-slate-200"
                >
                  <option value="">— 选择 —</option>
                  <option value="BULLISH_PINBAR">看涨 Pinbar</option>
                  <option value="FALSE_BREAK">假突破收回</option>
                  <option value="BREAKOUT">压力突破</option>
                  <option value="RETEST">突破回踩</option>
                  <option value="COMBINATION">组合信号</option>
                  <option value="NONE">无信号</option>
                </select>
              </div>
              <div className="flex flex-1 flex-col gap-1">
                <label className="text-[11px] text-slate-500">判断理由</label>
                <input
                  value={decisionReason}
                  onChange={(e) => setDecisionReason(e.target.value)}
                  placeholder="例如：支撑区看涨Pinbar + 放量收回"
                  className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[12px] text-slate-200"
                />
              </div>
              <div className="flex flex-col gap-1">
                <label className="text-[11px] text-slate-500">结构失效价</label>
                <input
                  type="number"
                  value={decisionInvalidation ?? ''}
                  onChange={(e) => setDecisionInvalidation(e.target.value ? Number(e.target.value) : null)}
                  className="w-24 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[12px] text-slate-200"
                />
              </div>
              <div className="flex flex-col gap-1">
                <label className="text-[11px] text-slate-500">信心 {decisionConfidence}%</label>
                <input
                  type="range"
                  min={0}
                  max={100}
                  value={decisionConfidence}
                  onChange={(e) => setDecisionConfidence(Number(e.target.value))}
                  className="w-24"
                />
              </div>
            </div>
            {humanFeedback && (
              <div className={`mt-2 rounded px-2 py-1 text-[12px] ${humanFeedback.includes('拒绝') || humanFeedback.includes('失败') ? 'bg-red-500/10 text-red-300' : 'bg-emerald-500/10 text-emerald-300'}`}>
                {humanFeedback}
              </div>
            )}
            {agentJudgment && (
              <div className="mt-2 rounded border border-violet-500/30 bg-violet-500/5 px-2 py-1.5 text-[12px]">
                <span className="text-violet-300 font-medium">Agent 同时点判断：</span>
                <span className="text-slate-300">
                  {agentJudgment.action} / 结构 {agentJudgment.market_structure} / 信号 {agentJudgment.signal}
                  {agentJudgment.primary_setup ? ` / Setup ${agentJudgment.primary_setup}` : ''}
                  {agentJudgment.reward_risk_ratio != null ? ` / 盈亏比 ${agentJudgment.reward_risk_ratio.toFixed(2)}` : ''}
                </span>
              </div>
            )}
          </div>
          {revealed && (
            <div className="lab-fade-in rounded-lg border border-cyan-400/30 bg-cyan-400/5 px-3 py-2 text-[12.5px]">
              <span className="text-cyan-300">盲测揭晓：</span>
              <span className="text-slate-200">
                {revealed.symbol_name}（{revealed.symbol}）· {revealed.start_date} ~ {revealed.current_date}
              </span>
              <span className="ml-2 text-slate-500">复盘样本已记录</span>
            </div>
          )}
        </section>

        {/* 右：事件流 */}
        <section className="col-span-3 min-h-0">
          <EventLog />
        </section>
      </main>
      )}

      {/* 底部：训练指标 */}
      <footer className="shrink-0 px-3 pb-3">
        <MetricsBar account={account} iteration={iteration} loading={iterLoading} />
      </footer>
    </div>
  )
}
