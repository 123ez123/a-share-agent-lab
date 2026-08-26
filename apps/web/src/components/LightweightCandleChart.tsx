import { useEffect, useRef, useState } from 'react'
import { DrawingOverlay, type DrawingItem } from './DrawingOverlay'
import {
  createChart,
  type IChartApi,
  type CandlestickData,
  type LineData,
  type HistogramData,
  CandlestickSeries,
  LineSeries,
  HistogramSeries,
  type ISeriesApi,
} from 'lightweight-charts'

export interface MaskedBarItem {
  step_index: number
  open: number
  high: number
  low: number
  close: number
  volume: number
  amount: number
  ma5?: number
  ma10?: number
  ma20?: number
  ma60?: number
  is_limit_up?: boolean
  is_limit_down?: boolean
}

export interface KeyLevelOverlay {
  lower: number
  upper: number
  type: 'SUPPORT' | 'RESISTANCE'
  strength: string
}

export interface SignalMarker {
  step_index: number
  type: string
  action: string
}

interface LightweightCandleChartProps {
  bars: MaskedBarItem[]
  warmupLen: number
  onStart: () => void
  isStarting: boolean
  keyLevels?: KeyLevelOverlay[]
  signalMarkers?: SignalMarker[]
  userDrawings?: DrawingItem[]
}

interface DrawingItem {
  drawing_id: string
  drawing_type: 'SUPPORT' | 'RESISTANCE' | 'ENTRY' | 'STOP' | 'TARGET'
  price_lower: number
  price_upper: number
}

interface SeriesBundle {
  candle: ISeriesApi<'Candlestick'>
  ma5: ISeriesApi<'Line'>
  ma10: ISeriesApi<'Line'>
  ma20: ISeriesApi<'Line'>
  ma60: ISeriesApi<'Line'>
  volume: ISeriesApi<'Histogram'>
}

export function LightweightCandleChart({
  bars,
  warmupLen,
  onStart,
  isStarting,
  keyLevels = [],
  signalMarkers = [],
  userDrawings = [],
}: LightweightCandleChartProps) {
  const chartContainerRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const seriesRef = useRef<SeriesBundle | null>(null)
  const priceLinesRef = useRef<any[]>([])
  const [chartInstance, setChartInstance] = useState<IChartApi | null>(null)

  useEffect(() => {
    if (!chartContainerRef.current) return
    const chart = createChart(chartContainerRef.current, {
      width: chartContainerRef.current.clientWidth,
      height: chartContainerRef.current.clientHeight,
      layout: {
        background: { color: 'transparent' },
        textColor: '#7d8ba6',
        fontFamily: 'Inter, PingFang SC, sans-serif',
      },
      grid: {
        vertLines: { color: 'rgba(120,150,200,0.06)' },
        horzLines: { color: 'rgba(120,150,200,0.06)' },
      },
      rightPriceScale: { borderColor: 'rgba(120,150,200,0.12)' },
      timeScale: { borderColor: 'rgba(120,150,200,0.12)', timeVisible: false },
      crosshair: {
        vertLine: { color: 'rgba(0,216,255,0.4)', width: 1, style: 3, labelBackgroundColor: '#0d1526' },
        horzLine: { color: 'rgba(0,216,255,0.4)', width: 1, style: 3, labelBackgroundColor: '#0d1526' },
      },
    })

    const candle = chart.addSeries(CandlestickSeries, {
      upColor: '#ff4d5e',
      downColor: '#00e6a7',
      borderUpColor: '#ff4d5e',
      borderDownColor: '#00e6a7',
      wickUpColor: '#ff4d5e',
      wickDownColor: '#00e6a7',
      priceLineVisible: false,
    })
    const ma5 = chart.addSeries(LineSeries, { color: '#f5a623', lineWidth: 1 })
    const ma10 = chart.addSeries(LineSeries, { color: '#00d8ff', lineWidth: 1 })
    const ma20 = chart.addSeries(LineSeries, { color: '#a78bfa', lineWidth: 1 })
    const ma60 = chart.addSeries(LineSeries, { color: '#64748b', lineWidth: 1 })
    const volume = chart.addSeries(HistogramSeries, {
      priceFormat: { type: 'volume' },
      priceScaleId: 'volume',
    })
    chart.priceScale('volume').applyOptions({
      scaleMargins: { top: 0.82, bottom: 0 },
      visible: false,
    })

    seriesRef.current = { candle, ma5, ma10, ma20, ma60, volume }
    chartRef.current = chart
    setChartInstance(chart)

    const observer = new ResizeObserver(() => {
      if (chartContainerRef.current && chartRef.current) {
        chartRef.current.applyOptions({
          width: chartContainerRef.current.clientWidth,
          height: chartContainerRef.current.clientHeight,
        })
      }
    })
    observer.observe(chartContainerRef.current)

    return () => {
      observer.disconnect()
      chart.remove()
      chartRef.current = null
      seriesRef.current = null
    }
  }, [])

  // K线数据更新（增量 setData，不重建图表）
  useEffect(() => {
    if (!chartRef.current || !seriesRef.current) return
    const s = seriesRef.current
    const hasData = bars && bars.length > 0
    if (!hasData) {
      s.candle.setData([])
      s.ma5.setData([])
      s.ma10.setData([])
      s.ma20.setData([])
      s.ma60.setData([])
      s.volume.setData([])
      return
    }

    const candleData: CandlestickData[] = bars.map((b, idx) => ({
      time: (idx + 1) as unknown as CandlestickData['time'],
      open: b.open,
      high: b.high,
      low: b.low,
      close: b.close,
    }))
    const toLine = (key: 'ma5' | 'ma10' | 'ma20' | 'ma60'): LineData[] =>
      bars
        .filter((b) => b[key] !== undefined && b[key] !== null)
        .map((b, idx) => ({ time: (idx + 1) as unknown as LineData['time'], value: b[key] as number }))
    const volData: HistogramData[] = bars.map((b, idx) => ({
      time: (idx + 1) as unknown as HistogramData['time'],
      value: b.volume,
      color:
        b.close >= b.open
          ? 'rgba(255,77,94,0.45)'
          : 'rgba(0,230,167,0.45)',
    }))

    s.candle.setData(candleData)
    s.ma5.setData(toLine('ma5'))
    s.ma10.setData(toLine('ma10'))
    s.ma20.setData(toLine('ma20'))
    s.ma60.setData(toLine('ma60'))
    s.volume.setData(volData)

    chartRef.current.timeScale().fitContent()
  }, [bars])

  // 关键位区域 + 信号标记绘制
  useEffect(() => {
    if (!chartRef.current || !seriesRef.current) return
    // 清除旧价格线
    priceLinesRef.current.forEach((pl) => {
      try {
        seriesRef.current?.candle.removePriceLine(pl)
      } catch {
        /* ignore */
      }
    })
    priceLinesRef.current = []

    // 关键位区域（支撑绿色 / 压力红色，用上下边界两条价格线表示区域）
    keyLevels.forEach((kl) => {
      const color = kl.type === 'SUPPORT' ? 'rgba(0,230,167,0.6)' : 'rgba(255,77,94,0.6)'
      try {
        const pl = seriesRef.current?.candle.createPriceLine({
          price: kl.lower,
          color,
          lineWidth: 1,
          lineStyle: 2,
          axisLabelVisible: true,
          title: `${kl.type === 'SUPPORT' ? '支撑' : '压力'}-${kl.lower.toFixed(2)}`,
        })
        if (pl) priceLinesRef.current.push(pl)
        const pl2 = seriesRef.current?.candle.createPriceLine({
          price: kl.upper,
          color,
          lineWidth: 1,
          lineStyle: 2,
          axisLabelVisible: true,
          title: `${kl.upper.toFixed(2)}`,
        })
        if (pl2) priceLinesRef.current.push(pl2)
      } catch {
        /* ignore */
      }
    })

    // 信号标记
    if (signalMarkers.length > 0) {
      const markers = signalMarkers.map((m) => ({
        time: (m.step_index + 1) as unknown as number,
        position: m.action === 'BUY' || m.action === 'ADD' ? ('belowBar' as const) : ('aboveBar' as const),
        color: m.action === 'BUY' || m.action === 'ADD' ? '#00e6a7' : m.action === 'SELL' ? '#ff4d5e' : '#ffb84d',
        shape: m.action === 'BUY' ? ('arrowUp' as const) : m.action === 'SELL' ? ('arrowDown' as const) : ('circle' as const),
        text: `${m.type}`,
      }))
      try {
        seriesRef.current.candle.setMarkers(markers)
      } catch {
        /* ignore */
      }
    }
  }, [keyLevels, signalMarkers])

  const hasData = bars && bars.length > 0
  const currentBar = hasData ? bars[bars.length - 1] : null
  const progress = hasData ? Math.max(0, bars.length - warmupLen) : 0

  return (
    <div className="lab-panel relative flex h-full flex-col overflow-hidden">
      {/* 图例头 */}
      <div className="flex items-center justify-between border-b border-slate-700/40 px-3 py-2">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px]">
          <span className="lab-panel-kicker">历史盲测 K线</span>
          <span className="lab-mono text-[12px]" style={{ color: '#f5a623' }}>
            MA5 <b>{currentBar?.ma5?.toFixed(2) ?? '—'}</b>
          </span>
          <span className="lab-mono text-[12px]" style={{ color: '#00d8ff' }}>
            MA10 <b>{currentBar?.ma10?.toFixed(2) ?? '—'}</b>
          </span>
          <span className="lab-mono text-[12px]" style={{ color: '#a78bfa' }}>
            MA20 <b>{currentBar?.ma20?.toFixed(2) ?? '—'}</b>
          </span>
          <span className="lab-mono text-[12px]" style={{ color: '#64748b' }}>
            MA60 <b>{currentBar?.ma60?.toFixed(2) ?? '—'}</b>
          </span>
        </div>
        {hasData && (
          <div className="lab-mono text-[12px] text-slate-400">
            播放进度 <span className="text-cyan-300">{progress}</span> 根 · 已脱敏
          </div>
        )}
      </div>

      {/* 图表主体 / 空状态 */}
      <div className="relative flex-1">
        <div ref={chartContainerRef} className="absolute inset-0" />
        {hasData && (
          <DrawingOverlay chart={chartInstance} drawings={userDrawings} keyLevels={keyLevels} />
        )}

        {!hasData && (
          <div className="absolute inset-0 z-10 flex items-center justify-center lab-grid-bg lab-scanlines">
            <div className="relative mx-auto max-w-md px-8 text-center">
              {/* 淡化的K线占位轮廓 */}
              <div className="pointer-events-none absolute left-1/2 top-1/2 -z-10 -translate-x-1/2 -translate-y-1/2 opacity-25">
                <svg width="180" height="120" viewBox="0 0 180 120" fill="none">
                  {[20, 40, 60, 80, 100, 120, 140].map((x, i) => {
                    const up = i % 2 === 0
                    const y1 = up ? 60 - 18 : 60 + 6
                    const y2 = up ? 60 + 22 : 60 - 14
                    return (
                      <g key={x}>
                        <line x1={x} y1={y1} x2={x} y2={y2} stroke="#3a4a68" strokeWidth="1" />
                        <rect x={x - 4} y={Math.min(y1, y2)} width="8" height={Math.abs(y2 - y1)} rx="1" fill="#26334d" />
                      </g>
                    )
                  })}
                </svg>
              </div>

              <h3 className="text-[16px] font-semibold text-slate-200">历史盲测尚未开始</h3>
              <p className="mt-2 text-[13px] leading-relaxed text-slate-400">
                系统将随机选择一只 A 股与历史时间段，
                <br />
                隐藏股票名称、真实日期与未来行情。
              </p>
              <button
                onClick={onStart}
                disabled={isStarting}
                className="mt-5 inline-flex items-center gap-2 rounded-md border border-cyan-400/40 bg-cyan-400/10 px-5 py-2.5 text-[13px] font-medium text-cyan-300 transition hover:bg-cyan-400/20 disabled:opacity-50"
              >
                {isStarting ? (
                  <>
                    <span className="lab-mono">启动中…</span>
                  </>
                ) : (
                  <>▶ 开始随机盲测</>
                )}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
