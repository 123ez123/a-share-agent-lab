import { useEffect, useState } from 'react'

const API = 'http://127.0.0.1:8000'

interface Episode {
  episode_id: string
  real_symbol: string
  real_symbol_name: string
  status: string
  created_at: string
  finished_at?: string
  final_equity?: number
  initial_cash?: number
  max_drawdown?: number
}

interface Decision {
  decision_id: string
  actor: string
  action: string
  bar_time: string
  reasons: string[]
  details?: any
}

export function EpisodeHistoryPanel() {
  const [episodes, setEpisodes] = useState<Episode[]>([])
  const [selected, setSelected] = useState<Episode | null>(null)
  const [detail, setDetail] = useState<any>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [filterSymbol, setFilterSymbol] = useState('')
  const [filterStatus, setFilterStatus] = useState('')

  const loadEpisodes = async () => {
    setLoading(true)
    setError('')
    try {
      const res = await fetch(`${API}/api/episodes`)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      setEpisodes(await res.json())
    } catch (e: any) {
      setError(e.message || '加载失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadEpisodes()
  }, [])

  const openDetail = async (ep: Episode) => {
    setSelected(ep)
    setLoading(true)
    try {
      const res = await fetch(`${API}/api/episodes/${ep.episode_id}`)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      setDetail(await res.json())
    } catch (e: any) {
      setError(e.message || '详情加载失败')
    } finally {
      setLoading(false)
    }
  }

  const filtered = episodes.filter((e) => {
    if (filterSymbol && !e.real_symbol.includes(filterSymbol)) return false
    if (filterStatus && e.status !== filterStatus) return false
    return true
  })

  if (selected && detail) {
    return (
      <div className="lab-panel h-full overflow-y-auto p-4">
        <button onClick={() => { setSelected(null); setDetail(null) }} className="mb-3 rounded border border-slate-600 px-2 py-1 text-[12px] text-slate-300">
          ← 返回列表
        </button>
        <h2 className="text-[16px] font-semibold text-slate-100">Episode 复盘详情</h2>
        <div className="mt-2 text-[12px] text-slate-400">
          <div>股票：{selected.real_symbol_name}（{selected.real_symbol}）</div>
          <div>状态：{selected.status} | 初始资金：{selected.initial_cash}</div>
          <div>最终权益：{selected.final_equity ?? 'NOT_AVAILABLE'}</div>
          <div>最大回撤：{selected.max_drawdown != null ? `${(selected.max_drawdown * 100).toFixed(2)}%` : 'NOT_AVAILABLE'}</div>
        </div>

        <h3 className="mt-4 text-[13px] font-semibold text-slate-200">决策记录（{detail.decisions?.length ?? 0}）</h3>
        <div className="mt-2 space-y-1.5">
          {(detail.decisions || []).map((d: Decision) => (
            <div key={d.decision_id} className="rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-[12px]">
              <span className={d.actor === 'human' ? 'text-cyan-300' : 'text-violet-300'}>
                {d.actor === 'human' ? '用户' : 'Agent'}
              </span>
              <span className="ml-2 text-slate-300">{d.action}</span>
              <span className="ml-2 text-slate-500">{d.bar_time}</span>
              {d.reasons?.length > 0 && <span className="ml-2 text-slate-400">：{d.reasons[0]}</span>}
              {d.details?.setup && <span className="ml-2 text-amber-300">Setup {d.details.setup}</span>}
            </div>
          ))}
        </div>

        <h3 className="mt-4 text-[13px] font-semibold text-slate-200">复盘（{detail.reviews?.length ?? 0}）</h3>
        {(detail.reviews || []).map((r: any) => (
          <div key={r.review_id} className="mt-2 rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-[12px] text-slate-300">
            <div>{r.summary}</div>
            {r.error_categories?.length > 0 && (
              <div className="mt-1 text-amber-300">错误分类：{r.error_categories.join(', ')}</div>
            )}
          </div>
        ))}

        <h3 className="mt-4 text-[13px] font-semibold text-slate-200">用户画线（{detail.drawings?.length ?? 0}）</h3>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {(detail.drawings || []).map((dr: any) => (
            <span key={dr.drawing_id} className="rounded border border-slate-700 px-2 py-0.5 text-[11px] text-slate-300">
              {dr.drawing_type} {dr.price_lower}-{dr.price_upper}
            </span>
          ))}
        </div>
      </div>
    )
  }

  return (
    <div className="lab-panel h-full overflow-y-auto p-4">
      <h2 className="text-[16px] font-semibold text-slate-100">Episode 历史</h2>
      <div className="mt-2 flex gap-2">
        <input value={filterSymbol} onChange={(e) => setFilterSymbol(e.target.value)} placeholder="按股票筛选" className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[12px] text-slate-200" />
        <select value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)} className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[12px] text-slate-200">
          <option value="">全部状态</option>
          <option value="ACTIVE">ACTIVE</option>
          <option value="FINISHED">FINISHED</option>
        </select>
        <button onClick={loadEpisodes} className="rounded border border-cyan-400/40 bg-cyan-400/10 px-2 py-1 text-[12px] text-cyan-300">刷新</button>
      </div>
      {loading && <div className="mt-2 text-[12px] text-slate-500">加载中…</div>}
      {error && <div className="mt-2 text-[12px] text-red-400">{error}</div>}
      {!loading && !error && filtered.length === 0 && (
        <div className="mt-4 text-[12px] text-slate-500">暂无 Episode 记录</div>
      )}
      <div className="mt-3 space-y-2">
        {filtered.map((e) => (
          <div key={e.episode_id} onClick={() => openDetail(e)} className="cursor-pointer rounded border border-slate-700 bg-slate-900 px-3 py-2 text-[12px] hover:border-cyan-500/40">
            <div className="flex justify-between">
              <span className="text-slate-200">{e.real_symbol_name}（{e.real_symbol}）</span>
              <span className={e.status === 'FINISHED' ? 'text-emerald-400' : 'text-amber-400'}>{e.status}</span>
            </div>
            <div className="mt-1 text-slate-500">
              创建 {e.created_at?.slice(0, 16)} | 最终权益 {e.final_equity ?? '—'}
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
