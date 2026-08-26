import { useEffect, useState } from 'react'

const API = 'http://127.0.0.1:8000'

interface ComparisonStats {
  human_sample_count: number
  agent_sample_count: number
  compared_count: number
  uncomparable_count: number
  action_agreement_rate: number | null
  setup_agreement_rate: number | null
  confusion_matrix: Record<string, number>
  setup_agreement: Record<string, number>
  note: string
}

export function ComparisonPanel() {
  const [stats, setStats] = useState<ComparisonStats | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const load = async () => {
    setLoading(true)
    setError('')
    try {
      const res = await fetch(`${API}/api/comparison/stats`)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      setStats(await res.json())
    } catch (e: any) {
      setError(e.message || '加载失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  const fmtPct = (v: number | null) => (v === null || v === undefined ? '—' : `${v.toFixed(1)}%`)

  return (
    <div className="lab-panel h-full overflow-y-auto p-4">
      <div className="flex items-center justify-between">
        <h2 className="text-[16px] font-semibold text-slate-100">用户 vs Agent 对比统计</h2>
        <button onClick={load} className="rounded border border-cyan-400/40 bg-cyan-400/10 px-2 py-1 text-[12px] text-cyan-300">刷新</button>
      </div>
      {loading && <div className="mt-2 text-[12px] text-slate-500">加载中…</div>}
      {error && <div className="mt-2 text-[12px] text-red-400">{error}</div>}
      {!loading && !error && !stats && <div className="mt-4 text-[12px] text-slate-500">暂无统计（需要先有用户和 Agent 决策）</div>}
      {stats && (
        <div className="mt-3 space-y-3">
          <div className="grid grid-cols-3 gap-2 text-[12px]">
            <div className="rounded border border-slate-700 bg-slate-900 p-2">
              <div className="text-slate-500">用户决策样本</div>
              <div className="lab-mono text-[18px] text-slate-100">{stats.human_sample_count}</div>
            </div>
            <div className="rounded border border-slate-700 bg-slate-900 p-2">
              <div className="text-slate-500">Agent 决策样本</div>
              <div className="lab-mono text-[18px] text-slate-100">{stats.agent_sample_count}</div>
            </div>
            <div className="rounded border border-slate-700 bg-slate-900 p-2">
              <div className="text-slate-500">可比较 / 无法比较</div>
              <div className="lab-mono text-[18px] text-slate-100">{stats.compared_count} / {stats.uncomparable_count}</div>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2 text-[12px]">
            <div className="rounded border border-slate-700 bg-slate-900 p-2">
              <div className="text-slate-500">动作一致率（非准确率）</div>
              <div className="lab-mono text-[18px] text-cyan-300">{fmtPct(stats.action_agreement_rate)}</div>
            </div>
            <div className="rounded border border-slate-700 bg-slate-900 p-2">
              <div className="text-slate-500">Setup 一致率</div>
              <div className="lab-mono text-[18px] text-violet-300">{fmtPct(stats.setup_agreement_rate)}</div>
            </div>
          </div>
          <div>
            <h3 className="text-[13px] font-semibold text-slate-200">动作混淆矩阵</h3>
            <div className="mt-1 overflow-x-auto">
              <table className="w-full text-[12px]">
                <tbody>
                  {Object.entries(stats.confusion_matrix).map(([k, v]) => (
                    <tr key={k} className="border-b border-slate-800">
                      <td className="py-1 text-slate-300">{k}</td>
                      <td className="py-1 lab-mono text-slate-200">{v}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {Object.keys(stats.confusion_matrix).length === 0 && (
                <div className="text-[12px] text-slate-500">—</div>
              )}
            </div>
          </div>
          <div className="text-[11px] text-slate-500">{stats.note}</div>
        </div>
      )}
    </div>
  )
}
