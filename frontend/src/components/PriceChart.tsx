import { useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react'
import type { Candles } from '../api/types'
import { useLang } from '../i18n'

type Period = '1M' | '3M' | '6M' | '1Y'
type Pane = 'macd' | 'rsi' | 'kdj'
type Overlay = 'ma' | 'boll' | 'none'
const DAYS: Record<Period, number> = { '1M': 22, '3M': 66, '6M': 130, '1Y': 252 }
const MA: [string, string, string][] = [['ma5', 'MA5', '#e3a008'], ['ma10', 'MA10', '#2a78d6'], ['ma20', 'MA20', '#8b5cf6'], ['ma60', 'MA60', '#e87ba4']]
const BLUE = '#2a78d6'
const AMBER = '#e3a008'
const PINK = '#e87ba4'
const VIOLET = '#8b5cf6'

/** The container's width, kept current: the chart is drawn to the pixel, not scaled. */
function useWidth() {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(640)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(280, Math.floor(entry.contentRect.width))))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  return [ref, width] as const
}

/** Round steps for an axis: 1, 2 or 5 times a power of ten, about `count` of them. */
function ticks(lo: number, hi: number, count: number) {
  const raw = (hi - lo) / count
  if (!(raw > 0)) return [lo]
  const power = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw) ?? raw
  const out: number[] = []
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(v)
  return out
}

function fmt(value: number | null | undefined, digits: number) {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  return value.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })
}

export function volumeText(v: number | null | undefined, zh: boolean) {
  if (v === null || v === undefined) return '—'
  if (zh) return v >= 1e8 ? `${(v / 1e8).toFixed(2)}亿` : v >= 1e4 ? `${(v / 1e4).toFixed(1)}万` : String(Math.round(v))
  return v >= 1e9 ? `${(v / 1e9).toFixed(2)}B` : v >= 1e6 ? `${(v / 1e6).toFixed(2)}M` : v >= 1e3 ? `${(v / 1e3).toFixed(1)}K` : String(Math.round(v))
}

/** A series as SVG path pieces, broken where a value is missing (an average before it has enough days). */
function path(values: (number | null)[], x: (i: number) => number, y: (v: number) => number) {
  let d = ''
  let open = false
  values.forEach((v, i) => {
    if (v === null || v === undefined) { open = false; return }
    d += `${open ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`
    open = true
  })
  return d
}

/**
 * The full price chart: daily candles (or a line) with moving averages or Bollinger bands, volume, and MACD, RSI or
 * KDJ underneath, a crosshair that reads out the day. Every number (the bars and every indicator) comes worked out by
 * the bank (backend app/indicators.py); this only draws it. Rising days are red and falling green in Chinese, as
 * Chinese markets show them, and the other way round in English.
 */
export function PriceChart({ data }: { data: Candles }) {
  const { tr, lang } = useLang()
  const zh = lang === 'zh'
  const up = zh ? '#e5484d' : '#16a06c'
  const down = zh ? '#16a06c' : '#e5484d'
  const [period, setPeriod] = useState<Period>('3M')
  const [kind, setKind] = useState<'candle' | 'line'>('candle')
  const [overlay, setOverlay] = useState<Overlay>('ma')
  const [pane, setPane] = useState<Pane>('macd')
  const [hover, setHover] = useState<{ i: number; y: number | null } | null>(null)
  const [box, width] = useWidth()

  const total = data.bars.length
  const n = Math.max(2, Math.min(DAYS[period], total))
  const start = total - n
  const bars = data.bars.slice(start)
  const ind = useMemo(() => Object.fromEntries(Object.entries(data.ind).map(([k, v]) => [k, v.slice(start)])), [data.ind, start])
  const d = data.digits

  // geometry: a price pane, volume, and one indicator pane, sharing the x axis; labels on the right
  const narrow = width < 520
  const axis = narrow ? 52 : 64
  const left = 6
  const plotW = width - left - axis
  const H1 = narrow ? 210 : 280
  const H2 = narrow ? 52 : 64
  const H3 = narrow ? 78 : 96
  const gap = 22
  const top1 = 6
  const top2 = top1 + H1 + gap
  const top3 = top2 + H2 + gap
  const height = top3 + H3 + 22
  const bw = plotW / n
  const x = (i: number) => left + (i + 0.5) * bw

  const overlayValues = overlay === 'ma' ? MA.map(([k]) => ind[k] ?? []) : overlay === 'boll' ? [ind.boll_up ?? [], ind.boll_low ?? []] : []
  const lows = [...bars.map((b) => b.l), ...overlayValues.flat().filter((v): v is number => v !== null)]
  const highs = [...bars.map((b) => b.h), ...overlayValues.flat().filter((v): v is number => v !== null)]
  let lo = Math.min(...lows)
  let hi = Math.max(...highs)
  const padY = (hi - lo) * 0.06 || hi * 0.01 || 1
  lo -= padY
  hi += padY
  const y1 = (v: number) => top1 + (1 - (v - lo) / (hi - lo)) * H1
  const price = (py: number) => lo + (1 - (py - top1) / H1) * (hi - lo)
  const vmax = Math.max(...bars.map((b) => b.v), 1)
  const y2 = (v: number) => top2 + H2 - (v / vmax) * H2

  const lower = (() => {
    if (pane === 'rsi') return { lo: 0, hi: 100, lines: [[ind.rsi ?? [], VIOLET]] as [(number | null)[], string][], guides: [30, 70] }
    if (pane === 'kdj') {
      const all = [...(ind.k ?? []), ...(ind.d ?? []), ...(ind.j ?? [])].filter((v): v is number => v !== null)
      return { lo: Math.min(0, ...all), hi: Math.max(100, ...all), lines: [[ind.k ?? [], BLUE], [ind.d ?? [], AMBER], [ind.j ?? [], PINK]] as [(number | null)[], string][], guides: [20, 80] }
    }
    const all = [...(ind.dif ?? []), ...(ind.dea ?? []), ...(ind.hist ?? [])].filter((v): v is number => v !== null)
    const m = Math.max(...all.map(Math.abs), 1e-9)
    return { lo: -m * 1.1, hi: m * 1.1, lines: [[ind.dif ?? [], BLUE], [ind.dea ?? [], AMBER]] as [(number | null)[], string][], guides: [0] }
  })()
  const y3 = (v: number) => top3 + (1 - (v - lower.lo) / (lower.hi - lower.lo)) * H3

  const at = hover ? hover.i : n - 1
  const bar = bars[at]
  const prev = at > 0 ? bars[at - 1].c : (start > 0 ? data.bars[start - 1].c : bar.o)
  const dayMove = prev ? (bar.c - prev) / prev * 100 : 0
  const periodMove = (bars[n - 1].c / bars[0].c - 1) * 100
  const last = bars[n - 1]
  const lastUp = last.c >= (n > 1 ? bars[n - 2].c : last.o)
  const dateEvery = Math.max(1, Math.round(n / (narrow ? 3 : 5)))
  const dateText = (t: string) => (period === '1Y' || period === '6M' ? t.slice(0, 7) : t.slice(5))

  const move = (e: ReactPointerEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect()
    const px = e.clientX - rect.left
    const py = e.clientY - rect.top
    const i = Math.max(0, Math.min(n - 1, Math.floor((px - left) / bw)))
    setHover({ i, y: py >= top1 && py <= top1 + H1 ? py : null })
  }

  const chip = (active: boolean) => `rounded-md px-2.5 py-1 text-xs font-semibold transition ${active ? 'bg-[var(--ink,#111827)] text-white dark:bg-white dark:text-black' : 'text-ink2 hover:bg-[var(--field)]'}`
  const value = (v: number | null | undefined, digits = d) => fmt(v, digits)

  return (
    <div className="price-chart select-none">
      {/* toolbar: period, chart type, what goes over the price, what goes underneath */}
      <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs">
        <div className="flex rounded-lg bg-[var(--field)] p-0.5" role="group" aria-label={tr('Period', '时间范围')}>
          {(['1M', '3M', '6M', '1Y'] as Period[]).map((p) => (
            <button key={p} type="button" aria-pressed={period === p} className={chip(period === p)} onClick={() => setPeriod(p)}>
              {zh ? { '1M': '1月', '3M': '3月', '6M': '6月', '1Y': '1年' }[p] : p}</button>
          ))}
        </div>
        <div className="flex rounded-lg bg-[var(--field)] p-0.5" role="group" aria-label={tr('Chart type', '图表类型')}>
          <button type="button" aria-pressed={kind === 'candle'} className={chip(kind === 'candle')} onClick={() => setKind('candle')}>{tr('Candles', 'K线')}</button>
          <button type="button" aria-pressed={kind === 'line'} className={chip(kind === 'line')} onClick={() => setKind('line')}>{tr('Line', '分时线')}</button>
        </div>
        <div className="flex rounded-lg bg-[var(--field)] p-0.5" role="group" aria-label={tr('Overlay', '主图指标')}>
          {(['ma', 'boll', 'none'] as Overlay[]).map((o) => (
            <button key={o} type="button" aria-pressed={overlay === o} className={chip(overlay === o)} onClick={() => setOverlay(o)}>
              {{ ma: 'MA', boll: 'BOLL', none: tr('None', '无') }[o]}</button>
          ))}
        </div>
        <div className="flex rounded-lg bg-[var(--field)] p-0.5" role="group" aria-label={tr('Indicator', '副图指标')}>
          {(['macd', 'rsi', 'kdj'] as Pane[]).map((p) => (
            <button key={p} type="button" aria-pressed={pane === p} className={chip(pane === p)} onClick={() => setPane(p)}>{p.toUpperCase()}</button>
          ))}
        </div>
        <span className={`num ml-auto font-semibold ${periodMove >= 0 ? '' : ''}`} style={{ color: periodMove >= 0 ? up : down }}>
          {tr(`${period} `, `区间 `)}{periodMove >= 0 ? '+' : ''}{periodMove.toFixed(2)}%</span>
      </div>

      {/* the day under the crosshair (or the latest): open, high, low, close, move, volume */}
      <div className="num mb-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] leading-5 text-ink2">
        <span className="font-semibold text-ink">{bar.t}</span>
        <span>{tr('O', '开')} <b className="text-ink">{value(bar.o)}</b></span>
        <span>{tr('H', '高')} <b className="text-ink">{value(bar.h)}</b></span>
        <span>{tr('L', '低')} <b className="text-ink">{value(bar.l)}</b></span>
        <span>{tr('C', '收')} <b style={{ color: dayMove >= 0 ? up : down }}>{value(bar.c)}</b></span>
        <span style={{ color: dayMove >= 0 ? up : down }}>{dayMove >= 0 ? '+' : ''}{dayMove.toFixed(2)}%</span>
        <span>{tr('Vol', '量')} <b className="text-ink">{volumeText(bar.v, zh)}</b></span>
      </div>
      <div className="num mb-1 flex flex-wrap gap-x-3 text-[11px] leading-5">
        {overlay === 'ma' && MA.map(([k, label, color]) => <span key={k} style={{ color }}>{label} {value(ind[k]?.[at])}</span>)}
        {overlay === 'boll' && <>
          <span style={{ color: BLUE }}>BOLL {value(ind.boll_mid?.[at])}</span>
          <span style={{ color: AMBER }}>UB {value(ind.boll_up?.[at])}</span>
          <span style={{ color: PINK }}>LB {value(ind.boll_low?.[at])}</span>
        </>}
      </div>

      <div ref={box} className="w-full">
        <svg width={width} height={height} className="block touch-none" role="img"
          aria-label={tr(`${data.name}: daily prices, ${period}`, `${data.name}：日K线，${period}`)}
          onPointerMove={move} onPointerDown={move} onPointerLeave={() => setHover(null)}>
          {/* grid and price axis */}
          {ticks(lo, hi, narrow ? 4 : 5).map((v) => (
            <g key={v}>
              <line x1={left} x2={left + plotW} y1={y1(v)} y2={y1(v)} stroke="var(--rule,#e5e7eb)" strokeWidth="1" />
              <text x={left + plotW + 6} y={y1(v) + 4} fontSize="10.5" fill="currentColor" className="num text-ink2">{fmt(v, v >= 1000 ? 0 : d)}</text>
            </g>
          ))}
          {[top2, top3].map((t) => <line key={t} x1={left} x2={left + plotW} y1={t - gap / 2} y2={t - gap / 2} stroke="var(--rule,#e5e7eb)" />)}

          {/* Bollinger band behind the price */}
          {overlay === 'boll' && (() => {
            const upLine = path(ind.boll_up ?? [], x, y1)
            const lowPts = (ind.boll_low ?? []).map((v, i) => (v === null ? null : `${x(i).toFixed(1)},${y1(v).toFixed(1)}`)).filter(Boolean).reverse().join(' L')
            return <>
              {upLine && lowPts && <path d={`${upLine} L${lowPts} Z`} fill={BLUE} opacity="0.07" />}
              <path d={path(ind.boll_up ?? [], x, y1)} fill="none" stroke={AMBER} strokeWidth="1.2" />
              <path d={path(ind.boll_mid ?? [], x, y1)} fill="none" stroke={BLUE} strokeWidth="1.2" />
              <path d={path(ind.boll_low ?? [], x, y1)} fill="none" stroke={PINK} strokeWidth="1.2" />
            </>
          })()}

          {/* the price: candles, or a line over a soft area */}
          {kind === 'candle' ? bars.map((b, i) => {
            const rising = b.c >= b.o
            const color = rising ? up : down
            const body = Math.max(1, Math.abs(y1(b.o) - y1(b.c)))
            const w = Math.max(1, bw * 0.68)
            return (
              <g key={b.t}>
                <line x1={x(i)} x2={x(i)} y1={y1(b.h)} y2={y1(b.l)} stroke={color} strokeWidth="1" />
                <rect x={x(i) - w / 2} y={Math.min(y1(b.o), y1(b.c))} width={w} height={body} fill={rising && zh ? 'var(--paper,#fff)' : color} stroke={color} strokeWidth={rising && zh ? 1 : 0} />
              </g>
            )
          }) : <>
            <path d={`${path(bars.map((b) => b.c), x, y1)} L${x(n - 1)},${top1 + H1} L${x(0)},${top1 + H1} Z`} fill={periodMove >= 0 ? up : down} opacity="0.08" />
            <path d={path(bars.map((b) => b.c), x, y1)} fill="none" stroke={periodMove >= 0 ? up : down} strokeWidth="1.8" strokeLinejoin="round" />
          </>}

          {overlay === 'ma' && MA.map(([k, , color]) => <path key={k} d={path(ind[k] ?? [], x, y1)} fill="none" stroke={color} strokeWidth="1.2" />)}

          {/* the latest close, marked on the axis */}
          <line x1={left} x2={left + plotW} y1={y1(last.c)} y2={y1(last.c)} stroke={lastUp ? up : down} strokeDasharray="3 3" strokeWidth="1" />
          <rect x={left + plotW + 1} y={y1(last.c) - 9} width={axis - 2} height="18" rx="3" fill={lastUp ? up : down} />
          <text x={left + plotW + 6} y={y1(last.c) + 4} fontSize="10.5" fill="#fff" className="num" fontWeight="600">{fmt(last.c, last.c >= 1000 ? 0 : d)}</text>

          {/* volume */}
          <text x={left + 2} y={top2 - 4} fontSize="10.5" fill="currentColor" className="num text-ink2">
            {tr('VOL', '成交量')} {volumeText(bar.v, zh)} · MA5 {volumeText(ind.vol_ma5?.[at], zh)}</text>
          {bars.map((b, i) => (
            <rect key={b.t} x={x(i) - Math.max(1, bw * 0.68) / 2} y={y2(b.v)} width={Math.max(1, bw * 0.68)} height={Math.max(0.5, top2 + H2 - y2(b.v))}
              fill={b.c >= b.o ? up : down} opacity="0.55" />
          ))}
          <path d={path(ind.vol_ma5 ?? [], x, y2)} fill="none" stroke={AMBER} strokeWidth="1.1" />

          {/* the indicator underneath */}
          <text x={left + 2} y={top3 - 4} fontSize="10.5" fill="currentColor" className="num text-ink2">
            {pane === 'macd' && <>MACD(12,26,9) <tspan fill={BLUE}>DIF {fmt(ind.dif?.[at], d + 1)}</tspan> <tspan fill={AMBER}>DEA {fmt(ind.dea?.[at], d + 1)}</tspan> <tspan fill={(ind.hist?.[at] ?? 0) >= 0 ? up : down}>MACD {fmt(ind.hist?.[at], d + 1)}</tspan></>}
            {pane === 'rsi' && <>RSI(14) <tspan fill={VIOLET}>{fmt(ind.rsi?.[at], 2)}</tspan></>}
            {pane === 'kdj' && <>KDJ(9,3,3) <tspan fill={BLUE}>K {fmt(ind.k?.[at], 2)}</tspan> <tspan fill={AMBER}>D {fmt(ind.d?.[at], 2)}</tspan> <tspan fill={PINK}>J {fmt(ind.j?.[at], 2)}</tspan></>}
          </text>
          {lower.guides.map((g) => (
            <g key={g}>
              <line x1={left} x2={left + plotW} y1={y3(g)} y2={y3(g)} stroke="var(--rule,#d1d5db)" strokeDasharray={g === 0 ? undefined : '3 3'} />
              <text x={left + plotW + 6} y={y3(g) + 4} fontSize="10" fill="currentColor" className="num text-ink2">{g}</text>
            </g>
          ))}
          {pane === 'macd' && (ind.hist ?? []).map((v, i) => v === null ? null : (
            <rect key={i} x={x(i) - Math.max(1, bw * 0.5) / 2} y={Math.min(y3(0), y3(v))} width={Math.max(1, bw * 0.5)} height={Math.max(0.5, Math.abs(y3(v) - y3(0)))}
              fill={v >= 0 ? up : down} opacity="0.75" />
          ))}
          {lower.lines.map(([values, color], k) => <path key={k} d={path(values, x, y3)} fill="none" stroke={color} strokeWidth="1.2" />)}

          {/* dates */}
          {bars.map((b, i) => (i % dateEvery === 0 && i < n - dateEvery / 3) ? (
            <text key={b.t} x={x(i)} y={height - 6} fontSize="10.5" textAnchor={x(i) < left + 24 ? 'start' : 'middle'} fill="currentColor" className="num text-ink2">{dateText(b.t)}</text>
          ) : null)}

          {/* crosshair */}
          {hover && <>
            <line x1={x(hover.i)} x2={x(hover.i)} y1={top1} y2={top3 + H3} stroke="currentColor" className="text-ink2" strokeDasharray="4 3" strokeWidth="1" />
            {hover.y !== null && <>
              <line x1={left} x2={left + plotW} y1={hover.y} y2={hover.y} stroke="currentColor" className="text-ink2" strokeDasharray="4 3" strokeWidth="1" />
              <rect x={left + plotW + 1} y={hover.y - 9} width={axis - 2} height="18" rx="3" fill="var(--ink,#111827)" />
              <text x={left + plotW + 6} y={hover.y + 4} fontSize="10.5" fill="#fff" className="num">{fmt(price(hover.y), d)}</text>
            </>}
            <rect x={Math.min(Math.max(x(hover.i) - 38, left), left + plotW - 76)} y={height - 19} width="76" height="17" rx="3" fill="var(--ink,#111827)" />
            <text x={Math.min(Math.max(x(hover.i), left + 38), left + plotW - 38)} y={height - 7} fontSize="10.5" textAnchor="middle" fill="#fff" className="num">{bars[hover.i].t}</text>
          </>}
        </svg>
      </div>
    </div>
  )
}
