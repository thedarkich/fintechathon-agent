import type { ChartPart, ChartSpec as Spec } from '../api/types'

/**
 * A chart the bank worked out (backend/app/charts.py): the headline figure, then columns over time, bars with share
 * and change, a split of a whole, or progress to a target. Every number and length comes from the bank; this only
 * draws it, the same way the Mini Program does.
 */
export function ChartSpec({ spec, className = '' }: { spec: Spec; className?: string }) {
  return (
    <figure className={`chart-spec ${className}`} aria-label={spec.aria}>
      {spec.title && <figcaption className="mb-2 text-sm font-semibold">{spec.title}</figcaption>}
      {spec.big && (
        <div className="mb-1">
          <p className="text-xs text-ink2">{spec.big.label}</p>
          <p className="mt-0.5 flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <span className="num cond text-[1.9rem] font-semibold leading-tight">{spec.big.value}</span>
            {spec.big.change && <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${tone(spec.big.tone)}`}>{spec.big.change}</span>}
          </p>
          {spec.big.sub && <p className="mt-0.5 text-xs text-ink2">{spec.big.sub}</p>}
        </div>
      )}
      {spec.parts.map((part, i) => <Part key={i} part={part} />)}
      {spec.note && <p className="mt-3 text-xs text-ink2">{spec.note}</p>}
    </figure>
  )
}

function tone(value?: string | null) {
  return value === 'bad' ? 'bg-[var(--cinnabar-wash)] text-cinnabar' : value === 'good' ? 'bg-[var(--accent-wash)] text-jade' : 'bg-[var(--field)] text-ink2'
}

function Part({ part }: { part: ChartPart }) {
  return (
    <div className="mt-4">
      {part.title && <p className="mb-2 text-xs font-semibold text-ink2">{part.title}</p>}
      {part.type === 'columns' && (
        <>
          <div className="flex h-28 items-end gap-[2px] border-b border-[var(--rule)]" aria-hidden>
            {part.points.map((c, i) => (
              <div key={i} className="flex-1 rounded-t-[2px]" style={{ height: `${c.h || 2}%`, background: c.h ? 'var(--action)' : 'var(--rule)', opacity: c.on ? 1 : c.h ? 0.42 : 1 }} />
            ))}
          </div>
          <p className="num mt-1 flex justify-between gap-3 text-xs text-ink2"><span>{part.from}</span><span className="font-semibold text-jade">{part.peak}</span><span>{part.to}</span></p>
        </>
      )}
      {part.type === 'bars' && (
        <ul className="space-y-2.5">
          {part.rows.map((r, i) => (
            <li key={i}>
              <div className="flex items-baseline justify-between gap-3 text-sm">
                <span className="flex min-w-0 items-center gap-2">
                  <span className="h-2.5 w-2.5 shrink-0 rounded-[3px]" style={{ background: r.color }} />
                  <span className="truncate">{r.label}</span>
                  {r.hint && <span className="shrink-0 text-xs text-ink2">{r.hint}</span>}
                </span>
                <span className="num flex shrink-0 items-baseline gap-2 font-semibold">
                  {r.show}
                  {r.delta && <span className={`text-xs ${r.tone === 'bad' ? 'text-cinnabar' : r.tone === 'good' ? 'text-jade' : 'text-ink2'}`}>{r.delta}</span>}
                </span>
              </div>
              <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-[var(--field)]"><div className="h-full rounded-full" style={{ width: `${r.w}%`, background: r.color }} /></div>
            </li>
          ))}
        </ul>
      )}
      {part.type === 'split' && (
        <>
          <div className="flex h-3 gap-[2px] overflow-hidden rounded-md" aria-hidden>
            {part.parts.map((s, i) => <div key={i} className="h-full" style={{ width: `${s.w}%`, background: s.color }} />)}
          </div>
          <ul className="mt-2 space-y-1.5">
            {part.parts.map((s, i) => (
              <li key={i} className="flex items-center gap-2 text-sm">
                <span className="h-2.5 w-2.5 shrink-0 rounded-[3px]" style={{ background: s.color }} />
                <span className="min-w-0 flex-1 truncate">{s.label}</span>
                <span className="text-xs text-ink2">{s.hint}</span>
                <span className="num font-semibold">{s.show}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      {part.type === 'progress' && (
        <>
          <p className="num flex justify-between text-sm"><span>{part.left}</span><span className="font-semibold text-jade">{part.right}</span></p>
          <div className="mt-1 h-2.5 overflow-hidden rounded-full bg-[var(--field)]"><div className="h-full rounded-full bg-[var(--action)]" style={{ width: `${part.w}%` }} /></div>
        </>
      )}
      {part.type === 'line' && (
        <>
          <p className="num mb-1 flex justify-between text-xs text-ink2"><span>{part.high}</span></p>
          <svg viewBox="0 0 300 100" preserveAspectRatio="none" className="h-32 w-full" aria-hidden>
            <polygon points={`0,100 ${line(part.points)} 300,100`} fill={(part.color ?? (part.up ? 'green' : 'red')) === 'green' ? 'var(--accent-wash, #e6f2ec)' : 'var(--cinnabar-wash, #fbe9e9)'} opacity="0.8" />
            <polyline points={line(part.points)} fill="none" stroke={(part.color ?? (part.up ? 'green' : 'red')) === 'green' ? 'var(--jade, #1a7f4f)' : 'var(--cinnabar, #c62828)'} strokeWidth="2"
              vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
          </svg>
          <p className="num mt-1 flex justify-between gap-3 text-xs text-ink2"><span>{part.from}</span><span>{part.low}</span><span>{part.to}</span></p>
        </>
      )}
      {part.type === 'facts' && (
        <ul className="space-y-1.5">
          {part.rows.map((r, i) => (
            <li key={i} className="flex items-start gap-2 text-sm leading-snug">
              <span className="mt-0.5 w-4 shrink-0 text-center text-xs font-bold" style={{ color: r.color ?? undefined }} aria-hidden>{r.mark}</span>
              <span className="min-w-0 flex-1">{r.text}</span>
              {r.hint && <span className="num shrink-0 text-[11px] text-ink2">{r.hint}</span>}
            </li>
          ))}
        </ul>
      )}
      {part.note && <p className="mt-2 text-xs text-ink2">{part.note}</p>}
    </div>
  )
}

/** A line's points (each 0–100 between the period's low and high) as SVG coordinates in a 300×100 box. */
function line(points: { y: number }[]) {
  return points.map((p, i) => `${(i / Math.max(points.length - 1, 1)) * 300},${96 - p.y * 0.92}`).join(' ')
}
