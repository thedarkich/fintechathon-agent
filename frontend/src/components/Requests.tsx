import { useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import type { PlanRow } from '../api/types'
import { useLang } from '../i18n'
import { usePlans } from '../lib/bank'
import { useModal } from '../lib/modal'
import { auditKind, describeAudit } from '../lib/audit'
import { clock, stamp, yuan } from '../lib/format'
import { AskButton, LoadError, Section } from './bits'
import { Icon } from './Icon'
import { ConfirmCard, markColor, markFor, statusLabel } from './PlanView'
import { SealMark } from './Seal'

/** Everything the customer has asked for, newest first; a row opens its card and its trail in the history. */
export function Requests() {
  const { tr } = useLang()
  const plans = usePlans()
  const [search, setSearch] = useState('')
  const [selected, setSelected] = useState<string | null>(null)
  const rows = plans.data?.items ?? []
  const shown = search ? rows.filter((p) => p.request.toLowerCase().includes(search.toLowerCase())) : rows
  return (
    <Section title={tr('What you asked for', '你办过的事')}
      aside={<label className="flex w-full items-center gap-2 rounded-box border border-rule2 bg-card px-3 py-2 focus-within:border-[var(--action)] focus-within:shadow-[0_0_0_1px_var(--action)] sm:w-60"><Icon name="search" size={16} className="text-ink2" /><input autoComplete="off" className="min-w-0 w-full bg-transparent text-sm" aria-label={tr('Search', '搜索')} placeholder={tr('Search…', '搜索…')} value={search} onChange={(e) => setSearch(e.target.value)} /></label>}>
      <RequestList rows={shown} loading={plans.isLoading} selected={selected} onSelect={setSelected} />
      {selected && <RequestModal planId={selected} row={rows.find((r) => r.id === selected)} onClose={() => setSelected(null)} />}
    </Section>
  )
}

function RequestList({ rows, loading, selected, onSelect }: { rows: PlanRow[]; loading: boolean; selected: string | null; onSelect: (id: string) => void }) {
  const { t, tr } = useLang()
  if (loading) return <div className="h-48 animate-pulse rounded-box bg-paper2" aria-hidden />
  // nothing asked yet: a few things to try, so the page is never a dead end
  if (rows.length === 0) return (
    <div className="card space-y-3 p-5 max-sm:p-4">
      <p className="text-ink2">{tr('Nothing yet. Everything you ask the assistant, and everything you confirm, will be listed here with its full trail.', '还没有记录。你让助手办的每件事、确认过的每一步，都会连同完整过程列在这里。')}</p>
      <div className="flex flex-wrap gap-2">
        <AskButton label={tr('How much did I spend this month?', '这个月花了多少')} hint={tr('How much did I spend this month?', '这个月花了多少')} />
        <AskButton label={tr('Send Mum 200', '给妈妈转200')} hint={tr('Send Mum 200', '给妈妈转200')} />
        <AskButton label={tr('Any unusual charges?', '有没有异常交易')} hint={tr('Any unusual charges?', '有没有异常交易')} />
      </div>
    </div>
  )
  return (
    <ul className="card divide-y divide-[var(--rule)] overflow-hidden">
      {rows.map((p) => {
        const mark = p.outcome === 'returned' || p.outcome === 'cancelled' ? 'undone' : p.outcome === 'waiting' ? 'scheduled' : markFor(p)
        const label = p.outcome === 'returned' ? tr('Returned', '已退回') : p.outcome === 'cancelled' ? tr('Cancelled', '已撤销')
          : p.outcome === 'waiting' ? tr('On its way', '等待到账') : statusLabel(p.status, t)
        const active = p.id === selected
        return (
          <li key={p.id}>
            <button type="button" onClick={() => onSelect(p.id)} aria-current={active || undefined}
              className={`flex w-full items-center gap-3 px-3 py-2.5 text-left ${active ? 'bg-sheet' : 'hover:bg-sheet'}`}>
              <SealMark kind={mark} size={28} />
              <span className="min-w-0 flex-1">
                <span className="block truncate font-semibold" title={p.request}>{p.request}</span>
                <span className="block truncate text-xs text-ink2" title={p.reason ?? undefined}>
                  <span className="font-semibold" style={{ color: p.outcome === 'returned' ? 'var(--cinnabar)' : markColor(mark) }}>{label}</span>
                  {' · '}{stamp(p.created_at)}{p.reason ? ` · ${p.reason}` : ''}
                </span>
              </span>
              {p.fen ? <span className="num shrink-0 font-semibold">{yuan(p.fen)}</span> : null}
            </button>
          </li>
        )
      })}
    </ul>
  )
}

/** The stages a request goes through, in order; each audit kind belongs to one (the rest are listed last). */
const STAGES: [string, string, string, string[]][] = [
  ['request', 'Your message, screened', '收到请求并筛查', ['request', 'screening', 'upload', 'lock']],
  ['plan', 'Understood and planned', '理解与规划', ['plan_proposed', 'plan_rejected', 'model_unavailable', 'followup_error', 'followup_invalid', 'resolution', 'clarification', 'edited', 'places_search', 'sandbox_run']],
  ['rules', 'The bank’s rules decided', '银行规则判定', ['policy', 'compliance', 'purpose']],
  ['you', 'Your yes', '你的确认', ['approval_requested', 'approved', 'challenge_sent', 'verified', 'verification_failed', 'cancelled', 'step_removed']],
  ['run', 'Carried out', '执行', ['step_started', 'step_done', 'step_failed', 'step_unknown', 'compensated', 'scheduled_check', 'scheduled_run', 'reserve_released', 'transfer', 'notification']],
]
const STAGE_OF = new Map(STAGES.flatMap(([key, , , kinds]) => kinds.map((k) => [k, key] as const)))
// what an empty stage means, so a gap reads as intended rather than missing
const EMPTY: Record<string, [string, string]> = {
  rules: ['Nothing here needed a rule: a question is answered at once.', '只是查询，不需要规则判定。'],
  you: ['Nothing waited for a yes.', '没有需要你确认的步骤。'],
  run: ['Nothing has run yet.', '还没有执行任何步骤。'],
}

/** A request's whole trail, in the stages it went through, with the audit chain's check: opened from the requests list
 * and from "How this was decided" under each reply in the chat. */
export function RequestModal({ planId, row, onClose }: { planId: string; row?: Pick<PlanRow, 'request' | 'created_at'>; onClose: () => void }) {
  const { tr, lang } = useLang()
  const trail = useQuery({ queryKey: ['audit', 'plan', planId], queryFn: () => api.audit(200, planId) })
  const chain = useQuery({ queryKey: ['audit', 'verify'], queryFn: api.auditVerify })
  const oldestFirst = trail.data ? trail.data.items.slice().reverse() : []
  const stages = [...STAGES.map(([key, en, zh]) => ({ key, en, zh, items: oldestFirst.filter((e) => STAGE_OF.get(e.kind) === key) })),
    { key: 'other', en: 'Also recorded', zh: '其他记录', items: oldestFirst.filter((e) => !STAGE_OF.has(e.kind)) }]
    .filter((s) => s.key !== 'other' || s.items.length)
  const dialog = useRef<HTMLDivElement>(null)
  useModal(dialog, onClose)
  // drawn into <body>: inside a page, the page's opening animation (a transform) made it the box `fixed` measures
  // from, so the dialog took the page's size and slid under the header
  return createPortal(
    <div className="fade-in fixed inset-0 z-50 flex justify-center bg-black/50 sm:items-center sm:p-6" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={dialog} role="dialog" aria-modal="true" aria-label={tr('What happened', '办理详情')} tabIndex={-1} className="modal-in flex h-full w-full flex-col overflow-hidden bg-card outline-none sm:h-auto sm:max-h-[92dvh] sm:max-w-5xl sm:rounded-box sm:border sm:border-rule2">
        <div className="flex items-start justify-between gap-3 border-b border-rule px-4 py-3">
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold" title={row?.request}>“{row?.request ?? ''}”</p>
            <p className="text-xs text-ink2">{row ? stamp(row.created_at) : ''}</p>
          </div>
          <button type="button" onClick={onClose} className="shrink-0 rounded-box px-2 py-1 text-lg text-ink2 hover:bg-paper2" aria-label={tr('Close', '关闭')}>✕</button>
        </div>
        <div className="grid flex-1 content-start gap-6 overflow-y-auto p-4 lg:grid-cols-2 lg:p-6">
          <div className="min-w-0"><ConfirmCard planId={planId} /></div>
          <div className="min-w-0">
            <h3 className="cond text-lg font-semibold">{tr('How this was decided', '怎么决定的')}</h3>
            <p className="mb-2 text-xs text-ink2">{tr('From the audit log, stage by stage; the small type is the codes as recorded.', '来自审计日志，按办理的先后分段；小字是原样记录的代码。')}</p>
            {chain.data && (
              <p className={`mb-3 rounded-box px-3 py-2 text-xs font-semibold ${chain.data.ok ? 'bg-[var(--row-new)] text-[var(--jade)]' : 'bg-[var(--cinnabar-wash)] text-cinnabar'}`} data-testid="chain-status">
                {chain.data.ok
                  ? tr(`Audit chain intact: all ${chain.data.entries} entries re-hashed, none altered.`, `哈希链完整：${chain.data.entries} 条记录逐条重算，没有被改动。`)
                  : tr(`Audit chain broken at entry #${chain.data.broken_at}: entries from there on can't be trusted.`, `哈希链在第 ${chain.data.broken_at} 条断开：这一条之后的记录不可信。`)}
              </p>
            )}
            {!trail.data ? (trail.isError ? <LoadError retry={() => void trail.refetch()} /> : <div className="h-40 animate-pulse rounded-box bg-paper2" />) : (
              <ol className="space-y-4">
                {stages.map((stage, n) => (
                  <li key={stage.key} data-stage={stage.key}>
                    <p className="mb-1 flex items-center gap-2 text-sm font-semibold">
                      <span className={`num inline-flex h-5 w-5 items-center justify-center rounded-full text-[11px] ${stage.items.length ? 'bg-ink text-card' : 'bg-paper2 text-ink2'}`}>{stage.key === 'other' ? '·' : n + 1}</span>
                      {tr(stage.en, stage.zh)}
                    </p>
                    {stage.items.length === 0 ? (
                      <p className="ml-7 text-xs text-ink2">{EMPTY[stage.key] ? tr(...EMPTY[stage.key]) : '—'}</p>
                    ) : (
                      <ol className="ml-7 divide-y divide-rule ruled">
                        {stage.items.map((e) => {
                          const said = describeAudit(e, trail.data.labels, lang)
                          return (
                            <li key={e.seq} className="px-3 py-2 text-sm">
                              <p className="flex items-baseline justify-between gap-3"><span className="font-semibold">#{e.seq} {lang === 'zh' ? auditKind(e.kind).zh : auditKind(e.kind).en}</span><span className="num font-mono text-xs text-ink2">{clock(e.at)}</span></p>
                              {said.text && <p className="mt-0.5">{said.text}</p>}
                              {said.codes && <p className="mt-0.5 break-all font-mono text-[0.75rem] text-ink2">{said.codes}</p>}
                              <p className="mt-0.5 font-mono text-[0.7rem] text-ink2">hash {e.hash.slice(0, 12)}</p>
                            </li>
                          )
                        })}
                      </ol>
                    )}
                  </li>
                ))}
              </ol>
            )}
          </div>
        </div>
      </div>
    </div>,
    document.body,
  )
}
