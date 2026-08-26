import { useEffect, useState } from 'react'

const API = 'http://127.0.0.1:8000'

interface ParamMeta {
  key: string
  name: string
  unit: string
  min: number
  max: number
  source: string
  desc: string
  impact: string
}

export function ParameterPanel() {
  const [params, setParams] = useState<ParamMeta[]>([])
  const [activeVersion, setActiveVersion] = useState('')
  const [values, setValues] = useState<Record<string, string>>({})
  const [reason, setReason] = useState('')
  const [result, setResult] = useState<any>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const load = async () => {
    setLoading(true)
    setError('')
    try {
      const res = await fetch(`${API}/api/parameters`)
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const d = await res.json()
      setParams(d.parameters || [])
      setActiveVersion(d.active_version || '')
    } catch (e: any) {
      setError(e.message || '加载失败')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  const save = async () => {
    setLoading(true)
    setError('')
    try {
      const body: any = {}
      Object.entries(values).forEach(([k, v]) => {
        if (v !== '') body[k] = Number(v)
      })
      const res = await fetch(`${API}/api/parameters/candidate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ parameters: body, reason: reason || '用户修改参数' }),
      })
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      setResult(await res.json())
    } catch (e: any) {
      setError(e.message || '保存失败')
    } finally {
      setLoading(false)
    }
  }

  const sourceColor: Record<string, string> = {
    BOOK_BASE: 'text-cyan-300',
    USER_CONFIRMED: 'text-emerald-300',
    PROVISIONAL_ENGINEERING_DEFAULT: 'text-amber-300',
    LLM_PROPOSED: 'text-violet-300',
  }

  return (
    <div className="lab-panel h-full overflow-y-auto p-4">
      <div className="flex items-center justify-between">
        <h2 className="text-[16px] font-semibold text-slate-100">我的交易方法（参数确认）</h2>
        <span className="text-[12px] text-slate-400">当前 active：{activeVersion}</span>
      </div>
      {loading && <div className="mt-2 text-[12px] text-slate-500">加载中…</div>}
      {error && <div className="mt-2 text-[12px] text-red-400">{error}</div>}
      <div className="mt-3 space-y-2">
        {params.map((p) => (
          <div key={p.key} className="rounded border border-slate-700 bg-slate-900 p-2">
            <div className="flex items-center justify-between text-[12px]">
              <span className="text-slate-200">{p.name}</span>
              <span className={`${sourceColor[p.source] || 'text-slate-400'}`}>{p.source}</span>
            </div>
            <div className="mt-0.5 text-[11px] text-slate-500">{p.desc}（{p.key}）</div>
            <div className="mt-0.5 text-[11px] text-slate-500">影响：{p.impact}</div>
            <div className="mt-1 flex items-center gap-2">
              <input
                value={values[p.key] ?? ''}
                onChange={(e) => setValues((v) => ({ ...v, [p.key]: e.target.value }))}
                placeholder={`${p.min} ~ ${p.max} ${p.unit}`}
                className="w-32 rounded border border-slate-700 bg-slate-800 px-2 py-1 text-[12px] text-slate-200"
              />
              <span className="text-[11px] text-slate-500">范围 {p.min}~{p.max} {p.unit}</span>
            </div>
          </div>
        ))}
      </div>
      <div className="mt-3">
        <textarea value={reason} onChange={(e) => setReason(e.target.value)} placeholder="修改理由（必填）" className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[12px] text-slate-200" rows={2} />
        <button onClick={save} disabled={loading || !reason} className="mt-2 rounded border border-cyan-400/40 bg-cyan-400/10 px-3 py-1.5 text-[12px] text-cyan-300 disabled:opacity-40">
          保存为候选版本（不覆盖 V0.2）
        </button>
      </div>
      {result && (
        <div className="mt-3 rounded border border-amber-500/30 bg-amber-500/5 p-2 text-[12px]">
          <div className="text-amber-300">候选版本已创建：{result.candidate_version}</div>
          <div className="text-slate-400">状态：{result.status}（等待用户首次批准，active 未改变）</div>
          <div className="mt-1 text-[11px] text-slate-500">注意：首次批准仅进入待验证状态，验证通过后才可激活用于训练。</div>
        </div>
      )}
    </div>
  )
}
