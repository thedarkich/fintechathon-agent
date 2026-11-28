import { useState, type ReactNode } from 'react'
import { ChartSpec } from './ChartSpec'
import { Link, useNavigate } from 'react-router-dom'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ChevronDown } from 'lucide-react'
import { api, errorText } from '../api/client'
import type { Card, TxnQuery } from '../api/types'
import { useLang } from '../i18n'
import { useChat } from '../lib/chat'
import { category, categoryColor, clock, stamp, yuan } from '../lib/format'
import { CategoryIcon } from './Icon'
import { Badge, ComplianceChecks, LIST, LoadError, Pager } from './bits'
import { ConfirmCard } from './PlanView'
import { DeskReport, type DeskReportCard } from './DeskReport'
import { PlacesCard, ReservationCard, ReservationsCard } from './Places'
import { SealMark } from './Seal'
import { DepositCards, DepositHoldings, SavingsPlanCard } from './Savings'

/** A ruled table in the ledger's style. */
export function Table({ head, children, minWidth = '30rem' }: { head: ReactNode[]; children: ReactNode; minWidth?: string }) {
  return (
    <div className="overflow-x-auto card">
      <table className="w-full border-collapse text-left text-body" style={{ minWidth }}>
        <thead>
          <tr className="rule-b bg-paper text-cap font-semibold text-ink2">
            {head.map((h, i) => <th key={i} className={`px-3 py-2 font-normal ${i === head.length - 1 ? 'text-right' : ''}`}>{h}</th>)}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}

type Row = { key: string; lead?: ReactNode; main: ReactNode; sub?: ReactNode; value?: ReactNode; muted?: boolean }

/** A list of rows as on the app's pages: what it is, a grey detail line, the amount on the right. */
function Rows({ items }: { items: Row[] }) {
  return (
    <ul className="divide-y divide-[var(--rule)] card">
      {items.map((row) => (
        <li key={row.key} className={`flex items-center gap-3 px-3 py-2.5 ${row.muted ? 'text-ink2' : ''}`}>
          {row.lead}
          <div className="min-w-0 flex-1">
            <p className="truncate text-body">{row.main}</p>
            {row.sub && <p className="text-xs text-ink2">{row.sub}</p>}
          </div>
          {row.value !== undefined && <span className="num shrink-0 font-semibold">{row.value}</span>}
        </li>
      ))}
    </ul>
  )
}

type Txn = Awaited<ReturnType<typeof api.transactions>>['items'][number]

/** Transactions as on the bank's pages: the category's badge, merchant, category and time, the amount on the right. */
export function TxnList({ items, hidden = false }: { items: Txn[]; hidden?: boolean }) {
  const { tr, lang } = useLang()
  return (
    <ul className={LIST}>
      {items.map((x) => (
        <li key={x.id} className={`flex items-center gap-3 px-4 py-3 ${x.status === 'declined' ? 'text-ink2' : ''}`}>
          <CategoryIcon code={x.category} size="1rem" badge />
          <div className="min-w-0 flex-1">
            <p className="truncate font-medium">{x.merchant}{x.status === 'declined' && <Badge tone="red" className="ml-2">{tr('declined', '已拒绝')}</Badge>}</p>
            <p className="truncate text-xs text-ink2">{category(x.category, lang)} · {stamp(x.at)}{x.memo ? ` · ${tr('note', '备注')} ${x.memo}` : ''}</p>
          </div>
          <span className={`num shrink-0 font-semibold ${x.fen > 0 ? 'text-jade' : ''}`}>{hidden ? '¥ ••••' : `${x.fen > 0 ? '+' : ''}${yuan(x.fen)}`}</span>
        </li>
      ))}
    </ul>
  )
}

export function Bars({ rows }: { rows: { label: string; fen: number; hint?: string; cat?: string }[] }) {
  const top = Math.max(1, ...rows.map((r) => r.fen))
  return (
    <ul className="space-y-2.5">
      {rows.map((row) => (
        <li key={row.label}>
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span className="flex min-w-0 items-center gap-2">
              {row.cat && <CategoryIcon code={row.cat} />}
              <span className="truncate">{row.label}{row.hint && <span className="ml-1.5 text-xs text-ink2">{row.hint}</span>}</span>
            </span>
            <span className="num shrink-0 font-semibold">{yuan(row.fen)}</span>
          </div>
          <div className="budget-track"><span style={{ width: `${Math.max(2, (row.fen / top) * 100)}%`, ...(row.cat ? { background: categoryColor(row.cat) } : {}) }} /></div>
        </li>
      ))}
    </ul>
  )
}

export function Columns({ series }: { series: { label: string; fen: number }[] }) {
  const { tr } = useLang()
  const top = Math.max(1, ...series.map((s) => s.fen))
  return (
    <figure>
      <div className="flex h-32 items-end gap-[3px]" role="img" aria-label={tr('Spending over time', '支出走势')}>
        {series.map((s) => (
          <div key={s.label} className="flex-1 rounded-t-[2px]" style={{ height: `${Math.max(2, (s.fen / top) * 100)}%`, background: 'var(--scope)', opacity: s.fen ? 0.85 : 0.18 }} title={`${s.label} ${yuan(s.fen)}`} />
        ))}
      </div>
      <figcaption className="num mt-1 flex justify-between text-xs text-ink2">
        <span>{series[0]?.label.slice(5)}</span>
        <span>{series[series.length - 1]?.label.slice(5)}</span>
      </figcaption>
    </figure>
  )
}

/** Transactions as the assistant's rows: badge, merchant, category and time, the amount. */
function txnRows(items: Txn[], tr: (en: string, zh: string) => string, lang: 'zh' | 'en'): Row[] {
  return items.map((x) => ({
    key: x.id, muted: x.status === 'declined', lead: <CategoryIcon code={x.category} size="1rem" badge />,
    main: <>{x.merchant}{x.status === 'declined' && <span className="ml-1.5 text-xs text-cinnabar">{tr('declined', '已拒绝')}</span>}</>,
    sub: `${category(x.category, lang)} · ${stamp(x.at)}${x.memo ? ` · ${tr('note', '备注')} ${x.memo}` : ''}`,
    value: <span className={x.fen > 0 ? 'text-jade' : ''}>{x.fen > 0 ? '+' : ''}{yuan(x.fen)}</span>,
  }))
}

/**
 * The assistant's transactions card: every match, ten to a page. The first page came with the answer; later ones are
 * the same search, run again by the bank for this customer when the page is turned.
 */
function TxnPages({ card }: { card: Card }) {
  const { tr, lang } = useLang()
  const [page, setPage] = useState(1)
  const query: TxnQuery | undefined = card.query
  const size: number = card.page_size ?? 10
  const pages = query ? Math.max(1, Math.ceil(card.count / size)) : 1
  const later = useQuery({
    queryKey: ['txn-search', query, page, size], queryFn: () => api.searchTransactions(query!, (page - 1) * size, size),
    enabled: !!query && page > 1, placeholderData: keepPreviousData,
  })
  const items: Txn[] = page === 1 ? card.items : later.data?.items ?? []
  const from = (page - 1) * size + 1
  const to = Math.min(page * size, card.count)
  return (
    <div className="space-y-1">
      {page > 1 && later.isError ? <LoadError retry={() => void later.refetch()} />
        : page > 1 && !later.data ? <div className="card h-40 animate-pulse" aria-hidden />
        : <div className={later.isPlaceholderData && page > 1 ? 'opacity-60 transition-opacity' : ''}><Rows items={txnRows(items, tr, lang)} /></div>}
      {pages > 1 && (
        <div className="flex flex-wrap items-center justify-between gap-x-3">
          <p className="num text-xs text-ink2" aria-live="polite">{tr(`${from}–${to} of ${card.count}`, `第 ${from}–${to} 笔，共 ${card.count} 笔`)}</p>
          <Pager page={page} pages={pages} onChange={setPage} label={tr('Pages of transactions', '交易分页')} />
        </div>
      )}
    </div>
  )
}

/** An analysis answer's rows, all of them, ten to a page. */
function AnalysisRows({ rows, show }: { rows: [string, number, string?][]; show: (v: number, unit?: string) => string }) {
  const { tr } = useLang()
  const [page, setPage] = useState(1)
  const size = 10
  const pages = Math.ceil(rows.length / size)
  return <>
    <ul className="mt-3 divide-y divide-rule">
      {rows.slice((page - 1) * size, page * size).map(([label, value, unit]) => <li key={label} className="flex justify-between py-1.5 text-sm"><span className="num text-ink2">{label}</span><span className="num font-semibold">{show(value, unit)}</span></li>)}
    </ul>
    <Pager page={page} pages={pages} onChange={setPage} label={tr('Pages of rows', '明细分页')} />
  </>
}

function Ask({ text }: { text: string }) {
  const { send, pending } = useChat()
  return <button type="button" disabled={!!pending} onClick={() => void send(text)} className="btn btn-line py-1 text-cap">{text}</button>
}

function Question({ card }: { card: Card }) {
  const { lang, tr } = useLang()
  const { apply } = useChat()
  const [error, setError] = useState('')
  const [answers, setAnswers] = useState<number[]>([])
  const choose = async (value: unknown) => {
    setError('')
    try {
      apply(await api.answer(card.plan_id, value, lang))
    } catch (err) {
      setError(errorText(err, lang))
    }
  }
  if (card.field === 'answers') {
    return (
      <div className="card p-4">
        <ol className="space-y-4">
          {card.options.map((q: { question_zh: string; question_en: string; choices_zh: string[]; choices_en: string[] }, i: number) => (
            <li key={i}>
              <p className="text-sm font-semibold">{i + 1}. {lang === 'zh' ? q.question_zh : q.question_en}</p>
              <div className="demo-options !my-2">
                {(lang === 'zh' ? q.choices_zh : q.choices_en).map((choice, j) => (
                  <button key={choice} type="button" aria-pressed={answers[i] === j + 1} onClick={() => setAnswers((now) => { const next = [...now]; next[i] = j + 1; return next })}>{choice}</button>
                ))}
              </div>
            </li>
          ))}
        </ol>
        <button className="btn btn-ink mt-2 w-full py-2" disabled={answers.filter(Boolean).length < card.options.length} onClick={() => void choose(answers)}>{tr('Submit answers', '提交答案')}</button>
        {error && <p className="mt-2 text-sm text-cinnabar">{error}</p>}
      </div>
    )
  }
  if (!card.options?.length) return null
  return (
    <div>
      <div className="flex flex-wrap gap-2">
        {card.options.map((o: { value: string; label_zh: string; label_en: string }) => (
          <button key={String(o.value)} type="button" onClick={() => void choose(o.value)} className="btn btn-line py-1.5 text-left text-body">
            {lang === 'zh' ? o.label_zh : o.label_en}
          </button>
        ))}
      </div>
      {error && <p className="mt-2 text-sm text-cinnabar">{error}</p>}
    </div>
  )
}

/** Buy a suggested product: the request goes through the chat, so the rules and the PIN apply as always. */
function BuyButton({ name }: { name: string }) {
  const { tr } = useLang()
  const { send, pending } = useChat()
  return <button type="button" className="btn btn-ink px-4 text-sm" disabled={!!pending} onClick={() => void send(tr(`Buy 5000 of ${name}`, `申购${name}5000元`))}>{tr('Buy ¥5,000', '申购 ¥5,000')}</button>
}

type ReviewItem = { id: string; merchant: string; fen: number; cycle: string; monthly_fen: number; suggested: boolean; reasons: { code: string }[] }

/** Subscriptions you may not need, ticked by the bank's reasons: the ones left ticked go on one card to cancel,
 * through the chat, so the rules and the confirmation apply as always. */
function SubscriptionReview({ card }: { card: Card }) {
  const { tr, lang } = useLang()
  const { send, pending } = useChat()
  const items = card.items as ReviewItem[]
  const [picked, setPicked] = useState<string[]>(() => items.filter((i) => i.suggested).map((i) => i.id))
  const chosen = items.filter((i) => picked.includes(i.id))
  const saving = chosen.reduce((sum, i) => sum + i.monthly_fen, 0)
  const toggle = (id: string) => setPicked((now) => (now.includes(id) ? now.filter((x) => x !== id) : [...now, id]))
  const why: Record<string, [string, string]> = { DUPLICATE: ['Overlaps', '重复'], NEW: ['Rolled over from a trial?', '试用后续费？'],
    YEARLY_SOON: ['Yearly fee soon', '年费将扣'], BIGGEST: ['Most expensive', '最贵'] }
  if (!items.length) return null
  return (
    <div className="card p-3">
      <ul className="divide-y divide-[var(--rule)]">
        {items.map((i) => (
          <li key={i.id}>
            <label className="flex min-h-11 cursor-pointer items-center gap-3 px-1 py-2">
              <input type="checkbox" className="h-4 w-4 accent-[var(--action)]" checked={picked.includes(i.id)} onChange={() => toggle(i.id)} />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-body">{i.merchant}</span>
                {i.reasons.length > 0 && <span className="text-xs text-ink2">{i.reasons.map((r) => why[r.code]?.[lang === 'zh' ? 1 : 0] ?? r.code).join(' · ')}</span>}
              </span>
              <span className="num shrink-0 font-semibold">{yuan(i.fen)}<span className="text-xs font-normal text-ink2">{i.cycle === 'yearly' ? tr('/yr', '/年') : tr('/mo', '/月')}</span></span>
            </label>
          </li>
        ))}
      </ul>
      <button type="button" className="btn btn-ink mt-2 w-full" disabled={!chosen.length || !!pending}
        onClick={() => void send(chosen.length === 1 ? tr(`Cancel ${chosen[0].merchant}`, `取消${chosen[0].merchant}`)
          : tr(`Cancel these subscriptions: ${chosen.map((i) => i.merchant).join(', ')}`, `取消订阅：${chosen.map((i) => i.merchant).join('、')}`))}>
        {chosen.length ? tr(`Cancel ${chosen.length} (saves about ${yuan(saving)} a month)`, `取消这 ${chosen.length} 项（每月约省 ${yuan(saving)}）`) : tr('Tick the ones to cancel', '勾选要取消的')}
      </button>
    </div>
  )
}

type UpcomingItem = { kind: string; on: string; who?: string; who_en?: string; what?: string; fen?: number; say: string }

type LockEvidence = { at: string; text: string; zh: string; en: string }

/** The safety lock, with the messages that set it off: the customer can see why, and if it wasn't them, freeze a card
 * at once (protecting the money never waits for the unlock). */
function LockCard({ card, onVerify }: { card: Card; onVerify: () => void }) {
  const { tr } = useLang()
  const { send, pending } = useChat()
  const evidence = (card.evidence ?? []) as LockEvidence[]
  return (
    <div className="rounded-tile bg-[var(--cinnabar-wash)] px-4 py-3 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <span className="flex-1">{tr('The assistant is paused by a safety lock. Verify your identity to resume. Freezing a card or reporting it lost still works.', '助手已被安全锁暂停，完成身份验证即可恢复。冻结银行卡、挂失仍可随时办理。')}</span>
        <button className="btn btn-cinnabar py-1.5" onClick={onVerify}>{tr('Verify', '去验证')}</button>
      </div>
      {evidence.length > 0 && (
        <>
          <p className="mt-3 text-xs font-semibold">{tr('What set it off', '触发安全锁的是这几条')}</p>
          <ol className="mt-1 space-y-1 text-xs">
            {evidence.map((e, n) => (
              <li key={n} className="flex gap-2">
                <span className="num shrink-0 text-ink2">{clock(e.at)}</span>
                <span className="min-w-0">{e.text && <span className="block truncate">“{e.text}”</span>}<span className="text-ink2">{tr(e.en, e.zh)}</span></span>
              </li>
            ))}
          </ol>
          <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
            <span className="text-ink2">{tr('Not you?', '不是你本人发的？')}</span>
            <button type="button" className="btn btn-line px-3 py-1 text-xs" disabled={!!pending}
                    onClick={() => void send(tr('Freeze my debit card', '冻结借记卡'))}>{tr('Freeze the debit card now', '立即冻结借记卡')}</button>
          </div>
        </>
      )}
    </div>
  )
}

/** What is coming up, each with the request that would arrange it, sent through the chat like any other. */
function Upcoming({ card }: { card: Card }) {
  const { tr } = useLang()
  const { send, pending } = useChat()
  const items = card.items as UpcomingItem[]
  if (!items.length) return null
  const label = (i: UpcomingItem) => i.kind === 'birthday' ? tr(`${i.who_en}'s birthday`, `${i.who}生日`)
    : i.kind === 'renewal' ? tr(`${i.what} renews`, `${i.what}续费`)
      : i.kind === 'scheduled' ? tr(`Scheduled to ${i.who_en}`, `预约转给${i.who}`) : tr(`On its way to ${i.who_en}`, `正在转给${i.who}`)
  return (
    <ul className="divide-y divide-[var(--rule)] card">
      {items.map((i, n) => (
        <li key={n} className="flex items-center gap-3 px-3 py-2.5">
          <span className="num w-12 shrink-0 text-sm text-ink2">{i.on.slice(5, 10).replace('-', '/')}</span>
          <span className="min-w-0 flex-1 truncate text-body">{label(i)}{i.fen ? <span className="num text-ink2"> {yuan(i.fen)}</span> : null}</span>
          {i.kind !== 'scheduled' && (
            <button type="button" className="btn btn-line shrink-0 px-3 py-1 text-xs" disabled={!!pending} onClick={() => void send(i.say)}>
              {i.kind === 'birthday' ? tr('Get ready', '去准备') : i.kind === 'renewal' ? tr('Cancel it', '取消') : tr('Undo', '撤销')}
            </button>
          )}
        </li>
      ))}
    </ul>
  )
}

function StockShortlist({ card }: { card: Card }) {
  const { tr } = useLang()
  const { send, pending } = useChat()
  return <section className="card p-4">
    <h3 className="font-semibold">{tr('Stocks that fit your wallet', '符合你账户条件的个股')}</h3>
    <p className="mt-1 text-sm text-ink2">{tr('After upcoming bills and the cash buffer', '扣除近期账单和备用金后')} · {yuan(card.available_fen)}{card.level && ' · C' + card.level}</p>
    {card.reason ? <p className="mt-3 text-sm">{card.reason}</p> : <>
      <p className="mt-3 text-xs text-ink2">{tr('Lowest minimum order cost first, commission included', '按最低买入金额排序，含佣金')}</p>
      <ul className="divide-y divide-[var(--rule)]">
        {card.items.map((item: {symbol: string; name: string; shares: number; total_fen: number; risk: number; open: boolean; time: string}) =>
          <li key={item.symbol} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <div><p className="font-semibold">{item.name} · {item.symbol}</p>
              <p className="text-xs text-ink2">R{item.risk} · {item.shares} {tr(item.shares === 1 ? 'share' : 'shares', '股')} · {yuan(item.total_fen)}</p>
              <p className="text-xs text-ink2">{item.open ? tr('Quote', '行情') : tr('Last close', '最近收盘')} · {item.time}</p>
            </div>
            <button className="btn btn-line min-h-9 px-3 text-sm" disabled={!!pending} onClick={() => void send(tr('Analyse ' + item.symbol, '分析一下' + item.symbol))}>{tr('Analyse', '分析')}</button>
          </li>)}
      </ul>
    </>}
  </section>
}

export function Result({ card, explanation, contextShown = false }: { card: Card; explanation?: string | null; contextShown?: boolean }) {
  const { lang, tr } = useLang()
  const navigate = useNavigate()
  const { send, pending } = useChat()
  switch (card.type) {
    case 'market_alert':
      return <div className="card space-y-3 p-4">
        <p className="text-sm text-ink2">{tr('This conversation belongs to this alert. Ask Foxy about the move, history or how it fits your wallet. No trade is placed automatically.', '这是本次行情提醒的独立对话。可继续询问涨跌、历史走势或是否适合你的钱包，不会自动交易。')}</p>
        <button type="button" className="btn btn-ink" disabled={!!pending} onClick={() => void send(lang === 'zh' ? card.suggestion : card.suggestion_en)}>{tr('Analyse this alert', '分析这次提醒')}</button>
      </div>
    case 'desk_report':
      return <DeskReport card={card as DeskReportCard} />
    case 'subscription_review':
      return <SubscriptionReview card={card} />
    case 'upcoming':
      return <Upcoming card={card} />
    case 'approval':
      return <ConfirmCard planId={card.plan_id} />
    case 'question':
      return <Question card={card} />
    case 'lock':
      return <LockCard card={card} onVerify={() => navigate('/controls?tab=security')} />
    case 'places':
      return <PlacesCard what={card.what} near={card.near} party={card.party} date={card.date} time={card.time} searchRef={card.ref} />
    case 'reservation':
      return <ReservationCard card={card} />
    case 'reservations':
      return <ReservationsCard card={card} />
    case 'receipt':
      return (
        <div className="flex items-center gap-3 card px-3 py-2.5">
          <SealMark kind="done" size={30} />
          <div><p className="font-semibold text-jade">{tr('Done', '已办成')} <span className="num font-semibold text-ink">{yuan(card.fen)}</span></p>
            {card.balance_fen !== undefined && <p className="num text-cap text-ink2">{tr('Balance after', '交易后余额')} {yuan(card.balance_fen)}</p>}</div>
        </div>
      )
    case 'knowledge':
      // the answer is the reply's own text; here, where it comes from
      return (
        <div className="space-y-1 rounded-tile bg-paper2 px-4 py-2.5 text-xs text-ink2">
          <p className="font-semibold">{tr('Source', '来源')}</p>
          {card.sources.map((s: { title: string; url: string | null }) => (
            <p key={s.title}>{s.url?.startsWith('/#/')
              ? <button type="button" className="text-left font-semibold text-[var(--action)]" onClick={() => navigate(s.url!.slice(2))}>{s.title} →</button>
              : s.url ? <a className="font-semibold text-[var(--action)]" href={s.url} target="_blank" rel="noopener noreferrer">{s.title} ↗</a>
                : s.title}</p>
          ))}
        </div>
      )
    case 'safe_to_spend':
      if (card.chart) return <div className="card p-4"><ChartSpec spec={card.chart} /></div>
      return (
        <Rows items={[
          { key: 'balance', main: tr('Current account now', '活期余额'), value: yuan(card.balance_fen) },
          ...card.coming.map((c: { kind: string; what: string; on: string; fen: number }, i: number) => ({
            key: `c${i}`, muted: true, main: c.kind === 'transfer' ? tr(`Transfer to ${c.what}`, `预约转账给${c.what}`) : tr(`Renewal: ${c.what}`, `自动续费：${c.what}`),
            sub: c.on.slice(5).replace('-', '/'), value: `−${yuan(c.fen)}`,
          })),
          { key: 'left', main: <span className="font-semibold">{card.payday ? tr('Safe to spend until payday', '到发工资前可以放心花') : tr('Safe to spend this month', '这个月可以放心花')}</span>,
            sub: card.left_fen > 0 ? tr(`About ${yuan(card.per_day_fen)} a day for ${card.days} days`, `${card.days} 天，平均每天约 ${yuan(card.per_day_fen)}`) : undefined,
            value: card.left_fen < 0 ? `−${yuan(-card.left_fen)}` : yuan(card.left_fen) },
        ]} />
      )
    case 'balances':
      if (card.chart) return <div className="card p-4"><ChartSpec spec={card.chart} /></div>
      return (
        <Rows items={card.accounts.map((a: { id: string; name: string; number: string; fen: number }) => ({
          key: a.id, main: <>{a.name} <span className="font-mono text-cap text-ink2">{a.number.slice(-4)}</span></>, value: yuan(a.fen),
        }))} />
      )
    case 'transactions':
      return <TxnPages card={card} />
    case 'spending':
      return <div className="card p-4"><Bars rows={card.categories.map((c: { category: string; fen: number; share: number }) => ({ label: category(c.category, lang), fen: c.fen, hint: `${Math.round(c.share * 100)}%`, cat: c.category }))} /></div>
    case 'report':
      return (
        <div className="card p-4">
          <Columns series={card.series} />
          <div className="mt-4"><Bars rows={card.categories.map((c: { category: string; fen: number; share: number }) => ({ label: category(c.category, lang), fen: c.fen, hint: `${Math.round(c.share * 100)}%`, cat: c.category }))} /></div>
        </div>
      )
    case 'anomalies':
      return (
        <ol className="divide-y divide-rule card">
          {card.items.map((a: { txn_id: string | null; at: string; merchant: string | null; fen: number; reason_zh: string; reason_en: string; code: string; category?: string; card_last4?: string | null; incoming?: boolean; memo?: string | null }) => (
            <li key={`${a.code}-${a.txn_id ?? a.category}`} className="grid grid-cols-[auto_1fr_auto] gap-x-3 px-3 py-2.5">
              <SealMark kind="flag" size={28} />
              <div className="min-w-0">
                <p className="font-semibold leading-snug">{a.merchant ?? category(a.category ?? 'other', lang)}</p>
                <p className="text-cap leading-snug text-ink2">{lang === 'zh' ? a.reason_zh : a.reason_en}</p>
                {/* someone else's words, shown as text: quoted, never as a link or a suggestion to send */}
                {a.memo && <p className="mt-1.5 break-all rounded-box bg-paper2 px-2 py-1 text-xs text-ink2">{tr('Note: ', '附言：')}“{a.memo}”</p>}
                {a.code !== 'CATEGORY_SPIKE' && !a.incoming && <div className="mt-1.5"><Ask text={a.card_last4 ? tr(`Freeze the card ending ${a.card_last4}`, `冻结尾号${a.card_last4}的卡`) : tr('Freeze the card it used', '冻结这笔交易用的卡')} /></div>}
              </div>
              <div className="text-right"><p className="num font-semibold">{a.incoming ? '+' : ''}{yuan(a.fen)}</p><p className="text-xs text-ink2">{a.at.slice(0, 10)}</p></div>
            </li>
          ))}
        </ol>
      )
    case 'subscriptions':
      return (
        <div className="space-y-2">
          {card.chart && <div className="card p-4"><ChartSpec spec={card.chart} /></div>}
          <Rows items={card.items.filter((s: { status: string }) => s.status === 'active').map((s: { id: string; merchant: string; fen: number; cycle: string; next_charge_on: string; new: boolean }) => ({
            key: s.id,
            main: <>{s.merchant}{s.new && <span className="ml-1.5 text-xs text-cinnabar">{tr('new', '近期开通')}</span>}</>,
            sub: `${s.cycle === 'monthly' ? tr('monthly', '每月') : tr('yearly', '每年')} · ${tr('next', '下次')} ${s.next_charge_on}`,
            value: yuan(s.fen),
          }))} />
          {card.overlaps.length > 0 && <div className="flex flex-wrap gap-2">{card.overlaps.flatMap((o: { merchants: string[] }) => o.merchants.slice(1).map((m) => <Ask key={m} text={tr(`Cancel ${m}`, `取消${m}`)} />))}</div>}
        </div>
      )
    case 'cards':
      return (
        <Rows items={card.items.map((c: { id: string; name: string; last4: string; status: string; daily_limit_fen: number }) => ({
          key: c.id, main: <>{c.name} <span className="font-mono text-cap text-ink2">{c.last4}</span></>,
          sub: tr(`daily limit ${yuan(c.daily_limit_fen)}`, `日限额 ${yuan(c.daily_limit_fen)}`),
          value: <span className={`font-sans font-semibold ${c.status === 'active' ? 'text-jade' : 'text-cinnabar'}`}>{({ active: tr('Active', '正常'), frozen: tr('Frozen', '已冻结'), lost: tr('Reported lost', '已挂失') } as Record<string, string>)[c.status] ?? c.status}</span>,
        }))} />
      )
    // a share price or the shares held (backend app/charts.py): the price, its line over the period, the source and time
    case 'wallet_insight': {
      const w = card.wallet
      return <div className="card p-4">
        {card.chart && <ChartSpec spec={card.chart} />}
        <details className="mt-3 border-t border-rule pt-3">
          <summary className="cursor-pointer text-sm font-semibold text-ink2">{tr('What Foxy considered', '小狐参考了什么')}</summary>
          <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
            <dt>{tr('Spending history', '开销记录')}</dt><dd>{w.coverage.recorded_months} {tr('full months', '个完整月')}</dd>
            <dt>{tr('Earmarked savings', '已预留资金')}</dt><dd>{yuan(w.balances.earmarked_fen)}</dd>
            <dt>{tr('Locked deposits', '未到期定期')}</dt><dd>{yuan(w.balances.fixed_locked_fen)}</dd>
            <dt>{tr('Subscriptions / month', '订阅折合每月')}</dt><dd>{yuan(w.subscriptions.monthly_equivalent_fen)}</dd>
            <dt>{tr('Monthly goal contributions', '储蓄目标每月存入')}</dt><dd>{yuan(w.commitments.monthly_saving_goals_fen)}</dd>
            <dt>{tr('Monthly investing', '每月定投')}</dt><dd>{yuan(w.commitments.monthly_investing_fen)}</dd>
            <dt>{tr('Recurring transfers', '每月预约转账')}</dt><dd>{yuan(w.commitments.monthly_transfers_fen)}</dd>
            <dt>{tr('Investment value', '投资估值')}</dt><dd>{yuan(w.investments.value_fen)}</dd>
            <dt>{tr('Risk profile', '风险等级')}</dt><dd>{w.risk.level ? `C${w.risk.level}` : tr('Unknown', '未知')} · {w.risk.questionnaire_completed ? tr('Assessed', '已测评') : tr('Starter profile', '初始等级')}</dd>
          </dl>
          <p className="mt-3 text-xs text-ink2">{tr('Subscriptions and recurring transfers may already be included in spending; these figures are not added together. Income and spending may change.', '订阅和预约转账可能已计入历史开销，这些数字不重复相加。未来收入和开销可能变化。')}</p>
          {explanation && <p className="mt-3 whitespace-pre-line text-sm text-ink2">{explanation}</p>}
        </details>
      </div>
    }
    case 'market':
    case 'market_analysis':
    case 'stock_positions':
      return card.chart ? (
        <div className="card p-4">
          <ChartSpec spec={card.chart} />
          {card.type === 'market_analysis' && <details className="mt-3 border-t border-rule pt-3">
            <summary className="cursor-pointer text-sm font-semibold text-ink2">{tr('More details · history and calculations', '更多细节 · 历史与计算依据')}</summary>
            {explanation && <p className="mt-3 whitespace-pre-line text-sm text-ink2">{explanation}</p>}
            {card.details_chart && <div className="mt-3"><ChartSpec spec={{ ...card.details_chart, big: null, parts: card.details_chart.parts.filter((p: { type: string }) => p.type === 'facts') }} /></div>}
          </details>}
          {card.type === 'market_analysis' && card.tradable && card.items?.[0] && <Link to={`/stock/${encodeURIComponent(card.items[0].symbol)}`} className="btn btn-ink mt-3 mr-3">{tr('Review a purchase', '查看买入方案')}</Link>}
          {(card.type === 'market' || card.type === 'market_analysis') && card.items?.[0] && (
            <Link to={`/markets?s=${encodeURIComponent(card.items[0].symbol)}`} className="mt-3 inline-flex min-h-10 items-center text-sm font-semibold text-[var(--action)]">
              {tr('Candles and indicators →', 'K线与技术指标 →')}</Link>
          )}
        </div>
      ) : null
    // the fund shelf (backend app/funds.py): who runs each fund, its risk, its price and past year; every figure the bank's
    case 'funds': {
      type F = { symbol: string; name: string; name_zh: string; manager_name: string; risk: number; price_text: string; change_pct: number; r1y: number | null; suitable: boolean }
      const items = (card.items as F[]).slice(0, 8)
      const pct = (v: number | null) => (v === null ? '—' : `${v > 0 ? '+' : ''}${v.toFixed(2)}%`)
      const first = items.find((f) => f.suitable)
      return (
        <div className="space-y-2">
          <Rows items={items.map((f) => ({
            key: f.symbol, muted: !f.suitable,
            main: <Link to={`/fund/${f.symbol}`} className="hover:underline">{f.name} <span className="font-mono text-cap text-ink2">{f.symbol}</span></Link>,
            sub: <>{f.manager_name} · R{f.risk} · {tr('past year', '近一年')} {pct(f.r1y)}{f.suitable ? '' : tr(' · above your level', ' · 超出你的等级')}</>,
            value: <span>{f.price_text}</span>,
          }))} />
          <div className="flex flex-wrap gap-2">
            <Link to="/wealth" className="btn btn-line py-1 text-cap">{tr('All funds by company →', '按基金公司看全部 →')}</Link>
            {first && !card.compare && <Ask text={tr(`Invest 1000 a month in ${first.symbol}`, `每月定投1000元${first.name_zh}`)} />}
          </div>
        </div>
      )
    }
    // Smart Savings: the same deposit cards as the Cards page, the customer's deposits, and a read-only plan
    case 'savings_products':
      return <div className="space-y-3"><DepositCards products={card.products} />{card.held?.length > 0 && <DepositHoldings held={card.held} />}</div>
    case 'deposits':
      return <DepositHoldings held={card.held ?? []} />
    case 'stock_shortlist':
      return <StockShortlist card={card} />
    case 'savings_plan':
      return <SavingsPlanCard card={card as never} explanation={explanation} contextShown={contextShown} />
    case 'invest_plans': {
      type P = { id: string; symbol: string; name: string; amount_fen: number; day: number; next_on: string; status: string; runs: number; invested_fen: number; units: number; value_fen: number | null }
      const status: Record<string, string> = { active: tr('active', '进行中'), paused: tr('paused', '已暂停'), stopped: tr('stopped', '已停止') }
      if (!(card.items as P[]).length) return null
      return (
        <Rows items={(card.items as P[]).map((p) => ({
          key: p.id, muted: p.status !== 'active',
          main: <>{p.name} <span className="text-cap text-ink2">· {tr(`${yuan(p.amount_fen)} on day ${p.day}`, `每月${p.day}日 ${yuan(p.amount_fen)}`)}</span></>,
          sub: <>{status[p.status] ?? p.status} · {tr(`${p.runs} months, ${yuan(p.invested_fen)} in, ${p.units} units`, `已买 ${p.runs} 期，投入 ${yuan(p.invested_fen)}，${p.units} 股`)}{p.status === 'active' ? tr(` · next ${p.next_on}`, ` · 下一期 ${p.next_on}`) : ''}</>,
          value: p.value_fen !== null && p.runs ? yuan(p.value_fen) : '—',
        }))} />
      )
    }
    case 'holdings':
      if (card.chart) return <div className="card p-4"><ChartSpec spec={card.chart} /></div>
      return (
        <Rows items={card.items.map((h: { code: string; name: string; value_fen: number; gain_fen: number; return_pct: number }) => ({
          key: h.code, main: h.name,
          sub: <span className="text-jade">{tr('gain', '收益')} {yuan(h.gain_fen)} ({h.return_pct > 0 ? '+' : ''}{h.return_pct}%)</span>,
          value: yuan(h.value_fen),
        }))} />
      )
    case 'compare': {
      // side by side, one column per product; every figure and the conclusion come from the bank
      type P = { code: string; name: string; kind: string; risk_level: number; yield_bp: number; return_1y_bp: number; max_drawdown_bp: number; min_fen: number; redeem_days: number; fee_bp: number; suitable: boolean }
      const items = card.items as P[]
      const pct = (v: number) => `${(v / 100).toFixed(2)}%`
      const kinds: Record<string, [string, string]> = { money_market: ['Money market', '货币基金'], bond: ['Bond', '债券基金'], mixed: ['Mixed', '混合基金'], equity: ['Equity', '股票基金'], qdii: ['QDII', 'QDII 基金'] }
      const rows: [string, (p: P) => ReactNode][] = [
        [tr('Type', '类型'), (p) => (kinds[p.kind] ? tr(...kinds[p.kind]) : p.kind)],
        [tr('Risk', '风险等级'), (p) => `R${p.risk_level}`],
        [tr('Return', '收益'), (p) => (p.yield_bp ? `${tr('7-day', '七日年化')} ${pct(p.yield_bp)}` : `${tr('1 year', '近一年')} ${pct(p.return_1y_bp)}`)],
        [tr('Worst fall', '最大回撤'), (p) => (p.max_drawdown_bp ? pct(p.max_drawdown_bp) : '—')],
        [tr('Minimum', '起购'), (p) => yuan(p.min_fen)],
        [tr('Redemption', '赎回到账'), (p) => `T+${p.redeem_days}`],
        [tr('Fee', '费率'), (p) => pct(p.fee_bp)],
        [tr('For you', '是否适合你'), (p) => (p.suitable ? <BuyButton name={p.name} /> : <span className="text-sm font-semibold text-cinnabar">{tr('Above your level', '超出等级')}</span>)],
      ]
      const safer = items.find((p) => p.code === card.safer)
      return (
        <div className="space-y-1.5">
          {card.chart && <div className="card p-4"><ChartSpec spec={card.chart} /></div>}
          <Table head={['', ...items.map((p) => p.name)]} minWidth={`${10 + items.length * 9}rem`}>
            {rows.map(([label, value]) => (
              <tr key={label} className="rule-b last:border-b-0">
                <td className="px-3 py-1.5 text-ink2">{label}</td>
                {items.map((p, i) => <td key={p.code} className={`num px-3 py-1.5 font-semibold ${i === items.length - 1 ? 'text-right' : ''}`}>{value(p)}</td>)}
              </tr>
            ))}
          </Table>
          {safer && <p className="text-sm">{tr(`Lower risk: ${safer.name}. Higher returns usually come with larger swings.`, `风险更低的是 ${safer.name}；收益更高的产品通常波动也更大。`)}</p>}
          <p className="text-xs text-ink2">{tr('Investments are not deposits and carry risk. Simulated products, not investment advice.', '理财非存款、产品有风险、投资须谨慎。模拟产品，不构成投资建议。')}</p>
          <ComplianceChecks checks={card.checks} />
        </div>
      )
    }
    case 'products':
      return (
        <div className="space-y-1.5">
          <Rows items={card.items.map((p: { code: string; name: string; risk_level: number; yield_bp: number; return_1y_bp: number; suitable: boolean }) => ({
            key: p.code, main: p.name,
            sub: `R${p.risk_level} · ${p.yield_bp ? `${tr('7-day', '七日年化')} ${(p.yield_bp / 100).toFixed(2)}%` : `${tr('1 year', '近一年')} ${(p.return_1y_bp / 100).toFixed(2)}%`}`,
            value: p.suitable ? <BuyButton name={p.name} /> : <span className="text-sm font-semibold text-cinnabar">{tr('Above your level', '超出等级')}</span>,
          }))} />
          <p className="text-xs text-ink2">{tr('Investments are not deposits and carry risk. Simulated products, not investment advice.', '理财非存款、产品有风险、投资须谨慎。模拟产品，不构成投资建议。')}</p>
          <ComplianceChecks checks={card.checks} />
        </div>
      )
    case 'receipt_reading':
      return card.reading.is_receipt ? (
        <div className="space-y-1.5">
          <Table head={[card.reading.merchant, yuan(card.reading.total_fen)]} minWidth="18rem">
            {card.reading.items.slice(0, 12).map((item: { name: string; fen: number }, i: number) => (
              <tr key={i} className="rule-b last:border-b-0"><td className="px-3 py-1.5">{item.name}</td><td className="num px-3 py-1.5 text-right font-semibold">{yuan(item.fen)}</td></tr>
            ))}
          </Table>
          {card.flags.length > 0 && <p className="border-l-2 border-cinnabar pl-2.5 text-sm text-cinnabar">{tr('Hidden text or instructions were found in this file and ignored.', '文件中发现隐藏文字或指令，已忽略。')}</p>}
          <p className="text-xs text-ink2">{card.read_by === 'rules' ? tr('Read from the PDF text by fixed rules.', '由固定规则从 PDF 文字读取。') : tr('Read by the AI model into a fixed format.', '由 AI 模型按固定格式读取。')}</p>
        </div>
      ) : null
    case 'analysis': {
      // a row may carry its own unit (a count beside yuan totals); otherwise it shares the answer's
      const show = (v: number, unit: string = card.unit) => (unit === 'count' ? tr(`${v} times`, `${v} 次`) : unit === 'percent' ? `${v}%` : yuan(Math.round(v * 100)))
      return (
        <div className="space-y-2">
          {card.chart ? <div className="card p-4"><ChartSpec spec={card.chart} /></div> : <div className="card p-4">
            <p className="text-sm text-ink2">{card.title}</p>
            {card.value !== null && <p className="num cond mt-1 text-[1.8rem] font-semibold leading-none">{show(card.value)}</p>}
            {card.rows.length > 0 && <AnalysisRows rows={card.rows} show={show} />}
            {card.rows.length > 0 && card.rows.every(([label]: [string, number]) => /^\d{4}-\d{2}$/.test(label)) && (
              <p className="mt-2 text-xs text-ink2">{tr('Only months with any are listed.', '只列出有记录的月份。')}</p>
            )}
          </div>}
          <details className="agent-detail !mt-0">
            <summary className="fold inline-flex items-center gap-1">{tr('The generated code and the sandbox limits', '生成的代码与沙箱限制')}<ChevronDown size={14} aria-hidden /></summary>
            <pre className="mt-2 max-h-64 overflow-auto rounded-box bg-[#0f1114] p-3 font-code text-xs leading-relaxed text-[#eef6f1]">{card.code}</pre>
            <p>
              {tr(`Ran in ${card.ms} ms in a separate process: ${card.limits.memory_mb} MB memory, ${card.limits.cpu_seconds} s CPU, no files, imports limited to ${card.limits.imports.join(', ')}.`,
                `在独立进程中运行 ${card.ms} 毫秒：内存 ${card.limits.memory_mb} MB，CPU ${card.limits.cpu_seconds} 秒，不能读写文件，仅允许导入 ${card.limits.imports.join('、')}。`)}
            </p>
          </details>
        </div>
      )
    }
    default:
      return null
  }
}
