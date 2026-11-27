import { ActionButton } from './ActionButton'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Lock, Wallet } from 'lucide-react'
import { ReplyText } from './ReplyText'
import { api } from '../api/client'
import type { DepositHolding, DepositProduct } from '../api/types'
import { useLang } from '../i18n'
import { useChat } from '../lib/chat'
import { yuan } from '../lib/format'
import { LoadError, Section } from './bits'

/** The two deposits as cards, the same on the Cards page and in the chat: a dark green lock card for the fixed deposit,
 * a light wallet card for the flexible one. Every figure is the bank's; opening goes through the assistant's card. */
export function DepositCards({ products }: { products: DepositProduct[] }) {
  const { tr } = useLang()
  const [open, setOpen] = useState<string | null>(null)
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {products.map((p) => {
        const fixed = p.kind === 'fixed'
        return (
          <article key={p.code} className={`rounded-[18px] p-5 ${fixed ? 'bg-[#14432f] text-white' : 'card border border-[var(--rule)]'}`}>
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className={`text-xs font-semibold tracking-wide ${fixed ? 'text-[#cbe6ac]' : 'text-ink2'}`}>{p.code}</p>
                <h3 className="mt-0.5 text-lg font-bold">{p.name}</h3>
              </div>
              <span aria-hidden className={`grid h-10 w-10 place-items-center rounded-full ${fixed ? 'bg-white/10' : 'bg-[var(--accent-wash)] text-[var(--action)]'}`}>
                {fixed ? <Lock size={18} /> : <Wallet size={18} />}
              </span>
            </div>
            <p className="num mt-3 text-[26px] font-bold leading-tight">{fixed ? '5.00%' : '0.10%'}<span className={`ml-1.5 text-sm font-medium ${fixed ? 'text-white/75' : 'text-ink2'}`}>{fixed ? tr('a year', '年利率') : tr('a month', '月利率')}</span></p>
            <dl className={`mt-3 grid grid-cols-2 gap-x-4 gap-y-1.5 text-sm ${fixed ? 'text-white/90' : ''}`}>
              <dt className={fixed ? 'text-white/65' : 'text-ink2'}>{tr('Term', '期限')}</dt><dd>{p.term}</dd>
              <dt className={fixed ? 'text-white/65' : 'text-ink2'}>{tr('Access', '支取')}</dt><dd>{p.access}</dd>
            </dl>
            {open === p.code && (
              <div className={`mt-3 space-y-1 text-sm ${fixed ? 'text-white/85' : 'text-ink2'}`}>
                <p>{p.rate}</p><p>{p.interest}</p><p>{p.example}</p>
              </div>
            )}
            <div className="mt-4 flex flex-wrap gap-2">
              <button type="button" aria-expanded={open === p.code} onClick={() => setOpen(open === p.code ? null : p.code)}
                className={`btn min-h-10 px-4 text-sm ${fixed ? 'border border-white/40 bg-transparent text-white hover:bg-white/10' : 'btn-line'}`}>
                {open === p.code ? tr('Hide details', '收起') : tr('Details', '详情')}</button>
              <ActionButton action="deposit_open" args={{ product: p.code }} title={p.name} description={p.rate + ' · ' + p.access}
                fields={[{ name: 'amount_yuan', label: tr('Opening amount (CNY)', '首笔存入金额（元）'), type: 'number', min: 0.01, step: 0.01 },
                  ...(!fixed ? [{ name: 'name', label: tr('Savings name (optional)', '存款名称（可选）'), optional: true }] : [])]}
                className={`btn min-h-10 px-4 text-sm ${fixed ? 'bg-white text-[#14432f] hover:bg-white/90' : 'btn-ink'}`}>{tr('Open', '开立')}</ActionButton>
            </div>
          </article>
        )
      })}
    </div>
  )
}

/** What the customer holds: each fixed contract with its maturity and interest, each flexible account with its balance
 * and this month's interest so far, and a top-up and withdrawal for the flexible ones. */
export function DepositHoldings({ held }: { held: DepositHolding[] }) {
  const { tr } = useLang()
  if (!held.length) return <p className="text-sm text-ink2">{tr('No deposits yet.', '还没有存款。')}</p>
  return (
    <ul className="card divide-y divide-[var(--rule)]">
      {held.map((h) => (
        <li key={h.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
          <span aria-hidden className="grid h-9 w-9 place-items-center rounded-full bg-[var(--field)] text-ink2">{h.kind === 'fixed' ? <Lock size={16} /> : <Wallet size={16} />}</span>
          <div className="min-w-0 flex-1">
            <p className="font-semibold">{h.kind === 'fixed' ? tr('Fixed deposit', '定期存款') : tr(`Flexible · ${h.name}`, `灵活存款 · ${h.name}`)}</p>
            <p className="text-xs text-ink2">{h.kind === 'fixed'
              ? (h.status === 'matured' ? tr(`Matured ${h.matures_on}, paid back with ${yuan(h.interest_fen)} interest`, `${h.matures_on} 已到期，本息已回到活期（利息 ${yuan(h.interest_fen)}）`)
                : tr(`Matures ${h.matures_on} · ${yuan(h.interest_fen)} interest then · no early access`, `${h.matures_on} 到期 · 到期利息 ${yuan(h.interest_fen)} · 到期前不能支取`))
              : tr(`About ${yuan(h.interest_fen)} earned this month, credited after it ends`, `本月已累计利息约 ${yuan(h.interest_fen)}，月底入账`)}</p>
          </div>
          <span className="num font-semibold">{yuan(h.balance_fen)}</span>
          {h.kind === 'flexible' && (
            <span className="flex gap-2">
              <ActionButton action="deposit_topup" args={{ name: h.name }} title={tr('Top up · ', '存入 · ') + h.name} className="btn btn-line min-h-9 px-3 text-sm"
                fields={[{ name: 'amount_yuan', label: tr('Amount (CNY)', '金额（元）'), type: 'number', min: 0.01, step: 0.01 }]}>{tr('Top up', '存入')}</ActionButton>
              <ActionButton action="deposit_withdraw" args={{ name: h.name }} title={tr('Withdraw · ', '取出 · ') + h.name} className="btn btn-line min-h-9 px-3 text-sm"
                fields={[{ name: 'amount_yuan', label: tr('Amount (CNY)', '金额（元）'), type: 'number', min: 0.01, step: 0.01, max: h.balance_fen / 100 }]}>{tr('Withdraw', '取出')}</ActionButton>
            </span>
          )}
        </li>
      ))}
    </ul>
  )
}

type PlanCard = {
  intent: 'goal' | 'idle' | 'struggle'; kind: string; goal?: string; target_fen?: number; months?: number; monthly_fen?: number
  headroom_fen?: number; affordable?: boolean; checking_after_fen?: number; reserve_fen?: number; lockable_fen?: number
  interest_fen?: number | null; matures_on?: string | null; product?: string; fixed_excluded?: boolean; longer_months?: number | null
  have_fen?: number; reserve_ok?: boolean; reaches_target?: boolean; cashflow?: string; earmarked_fen?: number; assumptions: string; next?: { label: string; say: string } | null
  basis?: string[]
  sources: { label: string; fen: number; source: string }[]
  projection?: { rows: { month: number; interest_fen: number; balance_fen: number }[]; principal_fen: number; balance_fen: number; interest_fen: number } | null
}

/** A savings plan, read-only: where each input came from, the assumptions, the monthly amount, the cash left and an
 * illustration month by month. It opens nothing; the customer asks to open a deposit separately. */
export function SavingsPlanCard({ card, explanation }: { card: PlanCard; explanation?: string | null }) {
  const { tr } = useLang()
  const { send, pending } = useChat()
  const figure = (label: string, value: string, sub?: string) => (
    <div key={label} className="min-w-0 bg-[var(--card)] px-3.5 py-2.5"><span className="block text-xs text-ink2">{label}</span><span className="num mt-0.5 block font-semibold">{value}</span>{sub && <span className="block text-xs text-ink2">{sub}</span>}</div>
  )
  const figures = card.intent === 'goal' ? [
    figure(tr('Each month', '每月存'), yuan(card.monthly_fen ?? 0), card.affordable ? tr(`${yuan(card.headroom_fen ?? 0)} headroom`, `余量 ${yuan(card.headroom_fen ?? 0)}`) : tr('Above monthly surplus', '超出每月结余')),
    figure(tr('At the end (estimate)', '到期约（估算）'), yuan(card.projection?.balance_fen ?? 0), tr(`${yuan(card.projection?.interest_fen ?? 0)} interest`, `利息 ${yuan(card.projection?.interest_fen ?? 0)}`)),
  ] : card.intent === 'idle' ? [
    figure(tr('Can be locked', '可锁定'), yuan(card.lockable_fen ?? 0)),
    figure(tr('Deposit', '建议产品'), card.product === 'FD01' ? tr('Fixed', '定期存款') : tr('Flexible', '灵活存款')),
    figure(tr('Interest at maturity', '到期利息'), card.interest_fen ? yuan(card.interest_fen) : '—', card.matures_on ?? undefined),
    figure(tr('Emergency cash kept', '保留应急钱'), yuan(card.reserve_fen ?? 0)),
  ] : card.kind === 'gap' ? [
    figure(tr('Monthly cash flow', '每月收支'), card.cashflow === 'negative' ? tr('Short', '不够花') : tr('About even', '基本持平'), tr('No lock-up suggested', '不建议锁定定期')),
  ] : [
    figure(tr('Each month', '每月存'), yuan(card.monthly_fen ?? 0)),
    figure(tr('In a year (estimate)', '一年后约（估算）'), yuan(card.projection?.balance_fen ?? 0)),
  ]
  // Older saved replies carry the same ordered account sources, without the concise explanation.
  const basis = card.basis ?? (card.sources.length >= 3 ? [
    tr(
      'From your account records, ' + card.sources[0].label.toLowerCase() + ' ' + yuan(card.sources[0].fen) +
      ' − ' + card.sources[1].label.toLowerCase() + ' ' + yuan(card.sources[1].fen) + ' = ' + yuan(card.sources[2].fen) + ' left each month.',
      '根据账户流水，' + card.sources[0].label + ' ' + yuan(card.sources[0].fen) + ' − ' + card.sources[1].label + ' ' +
      yuan(card.sources[1].fen) + ' = 每月结余 ' + yuan(card.sources[2].fen) + '。'),
    ...(card.intent === 'goal' ? [tr(
      'Saving ' + yuan(card.monthly_fen ?? 0) + ' a month leaves ' + yuan(card.headroom_fen ?? 0) + ' of monthly headroom.',
      '每月存 ' + yuan(card.monthly_fen ?? 0) + ' 后，还剩 ' + yuan(card.headroom_fen ?? 0) + ' 余量。')] : []),
  ] : [])
  const projection = card.projection
  const balances = [card.have_fen ?? 0, ...(projection?.rows ?? []).map(row => row.balance_fen)]
  const scale = Math.max(1, ...balances)
  const points = balances.map((balance, i) => (i * 300 / (balances.length - 1 || 1)) + ',' + (80 - balance / scale * 74)).join(' ')
  return (
    <div className="card p-4">
      <p className="text-xs font-semibold text-ink2">{tr('Savings plan · read-only, nothing is opened', '存钱计划 · 只读，不会开立或扣款')}</p>
      {card.goal && <p className="mt-1 font-semibold">{card.goal}{card.target_fen ? ` · ${yuan(card.target_fen)}` : ''}{card.months ? tr(` in ${card.months} month${card.months === 1 ? '' : 's'}`, ` · ${card.months} 个月后`) : ''}</p>}
      <div className={`mt-3 grid gap-px overflow-hidden rounded-[14px] border border-[var(--rule)] bg-[var(--rule)] ${figures.length > 2 ? 'grid-cols-2 md:grid-cols-4' : 'grid-cols-2'}`}>{figures}</div>
      {basis.length > 0 && <div className="mt-3 space-y-1.5 text-sm leading-relaxed text-ink2">
        {basis.map((line, index) => <p key={index}>{line}</p>)}
      </div>}
      {projection && projection.rows.length > 0 && <figure className="mt-4">
        <figcaption className="mb-1 text-xs font-medium text-ink2">{tr('Projected savings balance', '预计储蓄余额')}</figcaption>
        <svg viewBox="0 0 300 84" preserveAspectRatio="none" role="img" aria-label={tr(
          'Estimated balance from ' + yuan(balances[0]) + ' to ' + yuan(projection.balance_fen),
          '预计余额从 ' + yuan(balances[0]) + ' 增至 ' + yuan(projection.balance_fen))} className="h-24 w-full">
          <polygon points={'0,80 ' + points + ' 300,80'} fill="var(--accent-wash)" />
          <polyline points={points} fill="none" stroke="var(--action)" strokeWidth="2.5" vectorEffect="non-scaling-stroke" />
        </svg>
        <div className="flex justify-between text-xs text-ink2">
          <span>{tr('Now', '现在')} · {yuan(balances[0])}</span><span>{tr('Month ', '第 ') + projection.rows.length + tr('', ' 个月')}</span>
        </div>
      </figure>}
      {card.reserve_ok === false && <p className="mt-2 text-sm text-cinnabar">{tr('The opening deposit would leave less than your emergency reserve.', '首次存入后，可用现金将低于应急储备。')}</p>}
      {card.reaches_target === false && <p className="mt-2 text-sm">{tr('This projection falls short of your target.', '预计余额未达到目标金额。')}</p>}
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer font-medium text-ink2">{tr('Amounts and assumptions', '金额与估算依据')}</summary>
      {card.projection && card.projection.rows.length > 0 && (
        <table className="mt-3 w-full text-sm">
          <thead><tr className="text-left text-xs text-ink2"><th className="py-1 font-medium">{tr('Month', '月份')}</th><th className="py-1 text-right font-medium">{tr('Interest', '利息')}</th><th className="py-1 text-right font-medium">{tr('Balance', '余额')}</th></tr></thead>
          <tbody>{card.projection.rows.map((r) => <tr key={r.month} className="border-t border-[var(--rule)]"><td className="py-1">{r.month}</td><td className="num py-1 text-right">{yuan(r.interest_fen)}</td><td className="num py-1 text-right">{yuan(r.balance_fen)}</td></tr>)}</tbody>
        </table>
      )}
      <ul className="mt-3 space-y-1 text-xs text-ink2">
        {card.sources.map((s) => <li key={s.label} className="flex justify-between gap-3"><span>{s.label} · {s.source}</span><span className="num">{yuan(s.fen)}</span></li>)}
      </ul>
      <p className="mt-2 text-xs text-ink2">{card.assumptions}</p>
      {explanation && <div className="mt-3"><ReplyText text={explanation} /></div>}
      </details>
      {card.next && (
        <div className="mt-4 border-t border-[var(--rule)] pt-3">
          <button type="button" className="btn btn-ink min-h-11 w-full px-4 text-sm sm:w-auto" disabled={!!pending} onClick={() => void send(card.next!.say)}>{card.next.label}</button>
          <p className="mt-2 text-xs text-ink2">{tr('You see the exact terms on a card and confirm there; nothing moves before that.', '会先给你一张确认卡片，看清条款再确认；确认前不会扣款。')}</p>
        </div>
      )}
    </div>
  )
}

/** The Savings section of the Cards page: both deposits and what the customer holds. */
export function SavingsSection() {
  const { tr, lang } = useLang()
  const q = useQuery({ queryKey: ['deposits', lang], queryFn: () => api.deposits(lang) })
  return (
    <Section title={tr('Savings', '储蓄')} className="mt-6 first:mt-0">
      {q.isError ? <LoadError retry={() => void q.refetch()} /> : !q.data ? <div className="h-48 animate-pulse rounded-box bg-paper2" /> : <>
        <DepositCards products={q.data.products} />
        <h3 className="mb-2 mt-6 text-sm font-semibold">{tr('Your deposits', '我的存款')}</h3>
        <DepositHoldings held={q.data.held} />
        <p className="mt-3 text-xs text-ink2">{q.data.note}</p>
      </>}
    </Section>
  )
}
