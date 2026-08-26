import { useEffect, useRef, useState } from 'react'
import type { IChartApi } from 'lightweight-charts'

export interface DrawingItem {
  drawing_id: string
  drawing_type: 'SUPPORT' | 'RESISTANCE' | 'ENTRY' | 'STOP' | 'TARGET'
  price_lower: number
  price_upper: number
}

interface DrawingOverlayProps {
  chart: IChartApi | null
  drawings: DrawingItem[]
  keyLevels: { lower: number; upper: number; type: 'SUPPORT' | 'RESISTANCE' }[]
}

const TYPE_COLOR: Record<string, string> = {
  SUPPORT: 'rgba(0,230,167,0.35)',
  RESISTANCE: 'rgba(255,77,94,0.35)',
  ENTRY: 'rgba(0,216,255,0.8)',
  STOP: 'rgba(255,77,94,0.8)',
  TARGET: 'rgba(0,230,167,0.8)',
}

const AGENT_COLOR: Record<string, string> = {
  SUPPORT: 'rgba(0,230,167,0.18)',
  RESISTANCE: 'rgba(255,77,94,0.18)',
}

export function DrawingOverlay({ chart, drawings, keyLevels }: DrawingOverlayProps) {
  const svgRef = useRef<SVGSVGElement>(null)
  const [height, setHeight] = useState(0)

  useEffect(() => {
    if (!chart || !svgRef.current) return
    const container = svgRef.current.parentElement
    if (!container) return
    setHeight(container.clientHeight)

    const ro = new ResizeObserver(() => {
      setHeight(container.clientHeight)
      forceRender()
    })
    ro.observe(container)
    return () => ro.disconnect()
  }, [chart])

  const priceToY = (price: number): number => {
    if (!chart) return 0
    try {
      const coord = chart.priceScale('right').priceToCoordinate(price)
      return coord ?? 0
    } catch {
      return 0
    }
  }

  const forceRender = () => setHeight((h) => h + 1 - 1)

  // 渲染时也随图表滚动更新
  useEffect(() => {
    if (!chart) return
    const update = () => forceRender()
    chart.timeScale().subscribeVisibleLogicalRangeChange(update)
    return () => chart.timeScale().unsubscribeVisibleLogicalRangeChange(update)
  }, [chart])

  const allItems = [
    ...drawings.map((d) => ({ id: d.drawing_id, type: d.drawing_type, lower: d.price_lower, upper: d.price_upper, isUser: true })),
    ...keyLevels.map((k, i) => ({ id: `agent-${i}`, type: k.type, lower: k.lower, upper: k.upper, isUser: false })),
  ]

  return (
    <svg ref={svgRef} className="pointer-events-none absolute inset-0 z-[5]" width="100%" height={height || 400}>
      {allItems.map((item) => {
        const y1 = priceToY(item.upper)
        const y2 = priceToY(item.lower)
        if (y1 === 0 && y2 === 0) return null
        const color = item.isUser ? TYPE_COLOR[item.type] : AGENT_COLOR[item.type]
        if (item.type === 'SUPPORT' || item.type === 'RESISTANCE') {
          // 区域带
          const top = Math.min(y1, y2)
          const h = Math.abs(y1 - y2) || 2
          return (
            <g key={item.id}>
              <rect x={0} y={top} width="100%" height={h} fill={color} stroke={item.isUser ? 'rgba(255,255,255,0.4)' : 'none'} strokeWidth={0.5} />
              <text x={8} y={top + 10} fill={item.isUser ? '#fff' : '#9aa'} fontSize={10}>
                {item.isUser ? (item.type === 'SUPPORT' ? '用户支撑' : '用户压力') : (item.type === 'SUPPORT' ? 'Agent支撑' : 'Agent压力')} {item.lower.toFixed(2)}-{item.upper.toFixed(2)}
              </text>
            </g>
          )
        }
        // 单线（入场/止损/目标）
        return (
          <g key={item.id}>
            <line x1={0} y1={y2} x2="100%" y2={y2} stroke={color} strokeWidth={1.5} strokeDasharray={item.type === 'ENTRY' ? '4 2' : undefined} />
            <text x={8} y={y2 - 4} fill="#fff" fontSize={10}>
              {item.type} {item.lower.toFixed(2)}
            </text>
          </g>
        )
      })}
    </svg>
  )
}
