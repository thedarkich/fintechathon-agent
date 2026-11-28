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

type SavingsOption = {
  product: 'FD01' | 'FL01'; name: string; recommended: boolean; rate: string; available: boolean
  amount_fen: number; monthly_fen: number; balance_fen: number; interest_fen: number; date: string
  pro: string; con: string; reason: string
  action: { product: string; amount_yuan: number; name?: string; need_months: number } | null
}
type PlanCard = {
  scenario?: { hypothetical: boolean; extra_spending_fen: number; spend_fen: number; surplus_fen: number; available_monthly_fen?: number } | null
  interpretation?: { recommendation: 'FL01' | 'FD01' | 'neither'; takeaway: string; reason: string; watch: string }
  options?: SavingsOption[]
  account?: { income_fen: number; spend_fen: number; surplus_fen: number; available_monthly_fen?: number; commitments_fen?: number; checking_fen: number; savings_fen: number; months: number }
  needed_monthly_fen?: number; capacity_fen?: number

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
export function SavingsPlanCard({ card, explanation, contextShown = false }: { card: PlanCard; explanation?: string | null; contextShown?: boolean }) {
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
      {card.scenario && <section className="mt-3 rounded-xl bg-[var(--field)] p-3" aria-label={tr('What-if comparison', '假设对比')}>
        <p className="text-sm font-semibold">{tr(`What if spending rises ${yuan(card.scenario.extra_spending_fen)}/month?`, `假设每月多花 ${yuan(card.scenario.extra_spending_fen)}`)}</p>
        {[{ label: tr('Available after existing plans', '扣除已有计划后可安排'), value: card.account?.available_monthly_fen ?? card.account?.surplus_fen ?? 0 },
          { label: tr('With higher spending', '假设增加开销后'), value: card.scenario.available_monthly_fen ?? card.scenario.surplus_fen }].map(row => <div key={row.label} className="mt-2">
          <div className="flex justify-between gap-2 text-xs"><span>{row.label}</span><span>{yuan(row.value)}</span></div>
          <div className="mt-1 h-2 rounded bg-[var(--rule)]"><div className="h-2 rounded bg-[var(--action)]" style={{width: `${Math.max(0, Math.min(100, row.value / Math.max(1, card.account?.available_monthly_fen ?? card.account?.surplus_fen ?? 1) * 100))}%`}} /></div>
        </div>)}
        <p className="mt-2 text-xs text-ink2">{tr('A scenario only; your account records have not changed.', '仅为假设，账户流水未改变。')}</p>
      </section>}
      {card.goal && <p className="mt-1 font-semibold">{card.goal}{card.target_fen ? ` · ${yuan(card.target_fen)}` : ''}{card.months ? tr(` in ${card.months} month${card.months === 1 ? '' : 's'}`, ` · ${card.months} 个月后`) : ''}</p>}
      {card.account && !contextShown && <section aria-label={tr('Your financial snapshot', '你的财务状况')} className="mt-3">
        <p className="mb-2 text-xs font-medium text-ink2">{tr('Based on your account records', '依据你的账户流水')}</p>
        <div className="grid grid-cols-2 gap-px overflow-hidden rounded-[14px] border border-rule bg-rule md:grid-cols-4">
          {figure(tr('Monthly income', '每月收入'), yuan(card.account.income_fen))}
          {figure(tr('Average spending', '平均开销'), yuan(card.account.spend_fen), tr(`Last ${card.account.months} full months`, `最近 ${card.account.months} 个完整月`))}
          {figure(tr('After existing plans', '扣除已有计划后'), yuan(card.account.available_monthly_fen ?? card.account.surplus_fen), tr(`Plans ${yuan(card.account.commitments_fen ?? 0)}/month`, `已有计划 ${yuan(card.account.commitments_fen ?? 0)}/月`))}
          {figure(tr('Current account', '活期余额'), yuan(card.account.checking_fen), tr(`Savings ${yuan(card.account.savings_fen)}`, `储蓄 ${yuan(card.account.savings_fen)}`))}
        </div>
      </section>}
      <div className={`mt-3 grid gap-px overflow-hidden rounded-[14px] border border-[var(--rule)] bg-[var(--rule)] ${figures.length > 2 ? 'grid-cols-2 md:grid-cols-4' : 'grid-cols-2'}`}>{figures}</div>
      {basis.length > 0 && !contextShown && <div className="mt-3 space-y-1.5 text-sm leading-relaxed text-ink2">
        {(card.account && card.intent === 'goal' ? basis.slice(1, 2) : basis).map((line, index) => <p key={index}>{line}</p>)}
      </div>}
      {card.interpretation && <section className="mt-3 rounded-box bg-[var(--accent-wash)] p-3 text-sm" aria-label={tr('Foxy’s recommendation', '小狐的建议')}>
        <p className="font-semibold">{card.interpretation.takeaway}</p>
        <p className="mt-1">{card.interpretation.reason}</p>
        <p className="mt-1 text-xs text-ink2">{card.interpretation.watch}</p>
      </section>}
      {projection && projection.rows.length > 0 && <figure className="mt-4">
        <figcaption className="mb-1 text-xs font-medium text-ink2">{tr('Monthly flexible saving · estimated balance', '逐月灵活存款 · 预计余额')}</figcaption>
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
      {card.reaches_target === false && <p className="mt-2 text-sm text-cinnabar">{tr(
        `This plan falls short. The deadline needs ${yuan(card.needed_monthly_fen ?? 0)} each month.${card.longer_months ? ` At this pace, allow about ${card.longer_months} months before interest.` : ''} Reduce spending, lower the budget or travel later.`,
        `当前计划未达到目标。按期攒够需要每月 ${yuan(card.needed_monthly_fen ?? 0)}。${card.longer_months ? `按当前金额，约需 ${card.longer_months} 个月（不计利息）。` : ''}可以减少开销、降低预算或延后出行。`)}</p>}
      {card.options && card.options.length > 0 && <section className="mt-4" aria-label={tr('Choose how to save', '选择存款方案')}>
        <h3 className="text-sm font-semibold">{tr('Two ways to fund your goal', '两种筹备方式，由你选择')}</h3>
        <p className="mt-1 text-xs text-ink2">{tr(`Already saved for this goal: ${yuan(card.have_fen ?? 0)}. Monthly saving and using existing cash are different choices.`, `已为目标存下 ${yuan(card.have_fen ?? 0)}。逐月积累和动用现有余额是两种不同选择。`)}</p>
        <div className="mt-3 grid gap-3 md:grid-cols-2">
          {card.options.map(option => <article key={option.product} className="flex flex-col rounded-[14px] border border-rule p-4">
            <div className="flex flex-wrap items-center gap-2"><h4 className="font-semibold">{option.name}</h4>{(card.interpretation ? card.interpretation.recommendation === option.product : option.recommended) && <span className="rounded-full bg-[var(--accent-wash)] px-2 py-1 text-xs text-[var(--action)]">{card.interpretation ? tr('Foxy suggests', '小狐建议') : tr('Suggested for monthly saving', '适合逐月积累')}</span>}</div>
            <p className="mt-2 text-xs text-ink2">{option.rate} · {tr('Simulated product', '模拟产品')}</p>
            <p className="num mt-2 text-xl font-bold">{yuan(option.product === 'FL01' ? option.monthly_fen : option.amount_fen)}<span className="ml-1 text-xs font-normal text-ink2">{option.product === 'FL01' ? tr('/ month', '/ 月') : tr('today, once', '今天一次存入')}</span></p>
            <p className="mt-1 text-sm">{tr(`${option.date}: about ${yuan(option.balance_fen)} (${yuan(option.interest_fen)} interest)`, `${option.date}：约 ${yuan(option.balance_fen)}（利息 ${yuan(option.interest_fen)}）`)}</p>
            <p className="mt-3 text-sm"><span className="font-medium">{tr('Benefit: ', '优点：')}</span>{option.pro}</p>
            <p className="mt-1 text-sm text-ink2"><span className="font-medium">{tr('Trade-off: ', '取舍：')}</span>{option.con}</p>
            <p className="mb-3 mt-2 text-xs text-ink2">{option.reason}</p>
            {option.action ? <ActionButton action="deposit_open" args={option.action} title={option.name}
              description={`${option.rate} · ${option.reason}`} className="btn btn-line mt-auto min-h-11 w-full px-3 text-sm">
              {option.product === 'FL01' ? tr(`Review first deposit · ${yuan(option.amount_fen)}`, `核对首笔存款 · ${yuan(option.amount_fen)}`) : tr(`Review fixed deposit · ${yuan(option.amount_fen)}`, `核对定期存款 · ${yuan(option.amount_fen)}`)}
            </ActionButton> : <p className="mt-auto rounded-box bg-field p-2 text-xs text-ink2">{tr('Not available for this plan with the current timing or funds.', '当前时间或资金条件不适合此方案。')}</p>}
          </article>)}
        </div>
        <p className="mt-2 text-xs text-ink2">{tr('Planning opens nothing. Review and confirm a first deposit separately; future monthly deposits are not scheduled automatically.', '规划不会开立或扣款；首笔存款须单独核对确认，以后每月存款不会自动安排。')}</p>
      </section>}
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
      {card.next && !card.options?.length && (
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
