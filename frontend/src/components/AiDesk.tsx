import { useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { ArrowDownRight, ArrowRight, ArrowUpRight, Check, History, LineChart, Newspaper, Sparkles, X } from 'lucide-react'
import type { AiDeskView, Candles, DeskAgent, Lean } from '../api/types'
import { useLang } from '../i18n'
import { sampleDesk } from '../lib/aiDeskSample'
import { useModal } from '../lib/modal'

type Tab = 'overview' | 'technical' | 'news' | 'record'

/**
 * AI 研判: the three agents' view of the stock on screen, in a panel that slides over the page (from the right on a
 * computer, from the bottom on a phone), so 行情 keeps its layout. It has nothing to do with the assistant's chat:
 * it reads its own data and never plans or places an order. A forecast is a probability with its measured hit rate,
 * never "buy" or "sell"; buying stays the page's own Buy button with the PIN and an SMS code.
 */
export function AiDesk({ data: c, onClose, tone }: { data: Candles; onClose: () => void; tone: (v: number) => string }) {
  const { tr } = useLang()
  const view: AiDeskView = useMemo(() => sampleDesk(c, tr), [c, tr])
  const [tab, setTab] = useState<Tab>('overview')
  const panel = useRef<HTMLDivElement>(null)
  useModal(panel, onClose)
  const o = view.overseer
  const leanColor = (l: Lean) => (l === 'up' ? tone(1) : l === 'down' ? tone(-1) : 'var(--ink2)')
  const leanWord = (l: Lean) => (l === 'up' ? tr('Leaning higher', '偏强') : l === 'down' ? tr('Leaning lower', '偏弱') : tr('No clear lean', '方向不明'))
  const LeanIcon = ({ l, size = 16 }: { l: Lean; size?: number }) =>
    l === 'up' ? <ArrowUpRight size={size} /> : l === 'down' ? <ArrowDownRight size={size} /> : <ArrowRight size={size} />
  const chip = (l: Lean, text = leanWord(l)) => (
    <span className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold" style={{ color: leanColor(l), background: 'var(--field)' }}>
      <LeanIcon l={l} size={13} />{text}</span>
  )
  const conf = { low: tr('Low', '低'), medium: tr('Medium', '中'), high: tr('High', '高') }[o.confidence]
  const tabs: [Tab, string, typeof Sparkles][] = [
    ['overview', tr('Overview', '总览'), Sparkles], ['technical', tr('Technical', '技术面'), LineChart],
    ['news', tr('News', '消息面'), Newspaper], ['record', tr('Track record', '战绩'), History],
  ]

  const agentCard = (title: string, a: DeskAgent, go: Tab) => (
    <button type="button" onClick={() => setTab(go)} className="ai-agent-card text-left">
      <span className="block text-xs font-semibold text-ink2">{title}</span>
      <span className="mt-1.5 flex items-center gap-2">
        {chip(a.lean, a.lean === 'up' ? tr('Higher', '偏强') : a.lean === 'down' ? tr('Lower', '偏弱') : tr('Unclear', '不明'))}
        <span className="min-w-0 flex-1"><Score value={a.score} tone={tone} /></span>
      </span>
      <span className="mt-2 block text-[11px] leading-4 text-ink2">
        {tr(`Right ${a.hit_pct}% of ${a.forecasts} forecasts (an always-up guess: ${a.base_pct}%) · weight ${a.weight.toFixed(2)}`,
          `历史 ${a.forecasts} 次预测命中 ${a.hit_pct}%（一直猜涨为 ${a.base_pct}%）· 权重 ${a.weight.toFixed(2)}`)}
      </span>
    </button>
  )

  // drawn on <body>: the page's own entry animation would otherwise hold the panel inside the page, under the header
  return createPortal(
    <div className="fade-in fixed inset-0 z-[60] flex items-end bg-black/40 sm:items-stretch sm:justify-end" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={panel} role="dialog" aria-modal="true" aria-label={tr(`AI view of ${c.name}`, `${c.name} · AI 研判`)} tabIndex={-1}
        className="ai-desk flex max-h-[90dvh] w-full flex-col overflow-hidden bg-card outline-none sm:max-h-none sm:w-[480px] sm:border-l sm:border-rule2">
        {/* who and what: the stock, the price, when the agents last looked, and that this is a preview */}
        <header className="ai-desk-head px-5 pb-3 pt-4">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="flex items-center gap-1.5 text-xs font-semibold text-[#cbe6ac]"><Sparkles size={14} />{tr('AI view · 3 agents', 'AI 研判 · 三个智能体')}</p>
              <h2 className="mt-1 truncate text-lg font-semibold text-white">{c.name} <span className="num text-sm font-normal text-white/70">{c.symbol}</span></h2>
              <p className="num mt-0.5 text-sm text-white/80">{c.sign}{c.quote.price.toFixed(c.digits)}
                <span className="ml-2">{c.quote.change_pct > 0 ? '+' : ''}{c.quote.change_pct.toFixed(2)}%</span>
                <span className="ml-2 text-xs text-white/60">{view.as_of}</span></p>
            </div>
            <button type="button" onClick={onClose} aria-label={tr('Close', '关闭')} className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-white/10 text-white hover:bg-white/20"><X size={18} /></button>
          </div>
          {view.sample && (
            <p className="mt-3 rounded-lg bg-[#f5c451]/15 px-3 py-1.5 text-[11px] leading-4 text-[#f8dc8f]">
              {tr('Interface preview: indicator states are real; leans, hit rates, news and forecasts are sample figures until the backend is connected.',
                '界面演示：指标状态为真实数据；方向判断、命中率、新闻与历史预测均为示例数字，后端接入后由银行代码计算。')}
            </p>
          )}
          <div className="-mx-1 mt-3 flex gap-1 overflow-x-auto px-1" role="tablist">
            {tabs.map(([key, label, Ico]) => (
              <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
                className={`ai-desk-tab ${tab === key ? 'is-on' : ''}`}><Ico size={14} />{label}</button>
            ))}
          </div>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
          {tab === 'overview' && (
            <div className="space-y-4 ai-tab-in">
              {/* the overseer's view: a probability for the next 5 sessions, not an instruction */}
              <section className="rounded-box border border-rule p-4">
                <p className="text-xs font-semibold text-ink2">{tr(`Overseer · next ${view.horizon_days} sessions`, `总控 · 未来 ${view.horizon_days} 个交易日`)}</p>
                <p className="mt-1 flex items-center gap-2 text-2xl font-semibold" style={{ color: leanColor(o.lean) }}>
                  <LeanIcon l={o.lean} size={24} />{leanWord(o.lean)}</p>
                <ProbBar up={o.prob_up_pct} tone={tone} />
                <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink2">
                  <span>{tr('Confidence', '把握度')}：<b className="text-ink">{conf}</b></span>
                  <span>{o.agree ? tr('Both agents agree', '两个智能体意见一致') : tr('The agents disagree', '两个智能体意见不一致')}</span>
                </p>
                <p className="mt-3 text-sm leading-6">{o.summary}</p>
              </section>

              <div className="grid grid-cols-2 gap-3">
                {agentCard(tr('Technical agent', '技术面智能体'), view.technical, 'technical')}
                {agentCard(tr('News agent', '消息面智能体'), view.news, 'news')}
              </div>

              <section>
                <h3 className="mb-2 text-sm font-semibold">{tr('What would change this view', '什么情况会改变这个判断')}</h3>
                <ul className="space-y-1.5 text-sm">{o.change_view.map((t) => <li key={t} className="flex gap-2"><span className="text-ink2">·</span>{t}</li>)}</ul>
              </section>
              <section>
                <h3 className="mb-2 text-sm font-semibold">{tr('Where this can be wrong', '可能出错的地方')}</h3>
                <ul className="space-y-1.5 text-sm text-ink2">{o.risks.map((t) => <li key={t} className="flex gap-2"><span>·</span>{t}</li>)}</ul>
              </section>
            </div>
          )}

          {tab === 'technical' && (
            <div className="space-y-4 ai-tab-in">
              <AgentHead title={tr('Technical agent', '技术面智能体')} a={view.technical} chip={chip} tone={tone}
                how={tr('Reads the daily indicators, and for each one counts what followed the same state in this stock’s own history.',
                  '读取日线指标，并统计这只股票历史上出现同样状态后，5 个交易日内的实际走势。')} />
              <ul className="divide-y divide-[var(--rule)] rounded-box border border-rule">
                {view.technical.signals.map((s) => {
                  const pct = Math.round(s.hits / s.cases * 100)
                  return (
                    <li key={s.name} className="grid grid-cols-[4.5rem_minmax(0,1fr)_auto] items-start gap-3 px-3 py-2.5 text-sm">
                      <span className="num pt-0.5 font-semibold">{s.name}</span>
                      <span className="min-w-0">
                        <span className="block">{s.state}</span>
                        <span className="mt-0.5 block text-[11px] leading-4 text-ink2">
                          {s.lean === 'flat'
                            ? tr(`No lean from this one (${s.cases} past cases)`, `本项不给方向（历史 ${s.cases} 次）`)
                            : tr(`${s.hits} of ${s.cases} past cases went ${s.lean === 'up' ? 'higher' : 'lower'} within 5 sessions (${pct}%; an ordinary day: ${s.base_pct}%)`,
                              `历史 ${s.cases} 次中 ${s.hits} 次在 5 个交易日内${s.lean === 'up' ? '上涨' : '下跌'}（${pct}%，普通交易日为 ${s.base_pct}%）`)}
                        </span>
                      </span>
                      {chip(s.lean, s.lean === 'up' ? tr('Higher', '偏强') : s.lean === 'down' ? tr('Lower', '偏弱') : tr('None', '中性'))}
                    </li>
                  )
                })}
              </ul>
            </div>
          )}

          {tab === 'news' && (
            <div className="space-y-4 ai-tab-in">
              <AgentHead title={tr('News agent', '消息面智能体')} a={view.news} chip={chip} tone={tone}
                how={tr('Reads coverage from different camps, notes whose side each source is on, and weighs facts above opinions.',
                  '阅读不同阵营的报道，标出每个来源站在谁的一边，事实比观点权重更高。')} />
              <section>
                <h3 className="mb-2 text-sm font-semibold">{tr('Who is saying what', '谁在说什么')}</h3>
                <ul className="space-y-2.5">
                  {view.news.camps.map((k) => (
                    <li key={k.key} className="text-sm">
                      <span className="flex items-baseline justify-between gap-2">
                        <span className="font-semibold">{k.name}</span>
                        <span className="text-[11px] text-ink2">{tr(`${k.articles} items`, `${k.articles} 篇`)}</span>
                      </span>
                      <Stance value={k.stance} tone={tone} />
                      <span className="block text-[11px] text-ink2">{k.note}</span>
                    </li>
                  ))}
                </ul>
              </section>
              {view.news.priced_in && <p className="rounded-lg bg-[var(--field)] px-3 py-2 text-xs leading-5">{view.news.priced_in}</p>}
              <section>
                <h3 className="mb-2 text-sm font-semibold">{tr('Latest coverage', '最新报道')}</h3>
                <ul className="divide-y divide-[var(--rule)] rounded-box border border-rule">
                  {view.news.articles.map((a) => (
                    <li key={a.headline} className="px-3 py-2.5">
                      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-ink2">
                        <span className="font-semibold text-ink">{a.outlet}</span>
                        <span>{view.news.camps.find((k) => k.key === a.camp)?.name}</span>
                        <span>{a.kind === 'fact' ? tr('Fact', '事实') : tr('Opinion', '观点')}</span>
                        <span>{a.age}</span>
                      </p>
                      <p className="mt-1 flex items-start justify-between gap-3 text-sm">
                        <span>{a.headline}</span>
                        <span className="shrink-0" style={{ color: leanColor(a.stance) }}><LeanIcon l={a.stance} /></span>
                      </p>
                    </li>
                  ))}
                </ul>
              </section>
            </div>
          )}

          {tab === 'record' && (
            <div className="space-y-4 ai-tab-in">
              <section className="rounded-box border border-rule p-4">
                <p className="text-xs font-semibold text-ink2">{tr('Overseer’s record on this stock', '总控在这只股票上的战绩')}</p>
                <p className="num mt-1 text-3xl font-semibold">{view.record.hit_pct}%</p>
                <p className="mt-1 text-xs text-ink2">{tr(`right in ${view.record.forecasts} forecasts · always guessing “up” would be ${view.record.base_pct}%`,
                  `${view.record.forecasts} 次预测的命中率 · 一直猜“涨”为 ${view.record.base_pct}%`)}</p>
              </section>
              <ul className="divide-y divide-[var(--rule)] rounded-box border border-rule">
                {view.record.recent.map((f) => (
                  <li key={f.day} className="grid grid-cols-[6rem_minmax(0,1fr)_auto] items-center gap-3 px-3 py-2.5 text-sm">
                    <span className="num text-ink2">{f.day}</span>
                    <span>{chip(f.lean)} <span className="num ml-1 text-xs text-ink2">{tr(`${f.prob_pct}% up`, `上涨概率 ${f.prob_pct}%`)}</span></span>
                    <span className="flex items-center gap-2">
                      <span className="num text-xs font-semibold" style={{ color: tone(f.outcome_pct ?? 0) }}>
                        {f.outcome_pct === null ? '—' : `${f.outcome_pct > 0 ? '+' : ''}${f.outcome_pct.toFixed(2)}%`}</span>
                      {f.right === null ? null : f.right
                        ? <span className="grid h-5 w-5 place-items-center rounded-full bg-[var(--accent-wash)] text-jade" aria-label={tr('right', '对')}><Check size={12} /></span>
                        : <span className="grid h-5 w-5 place-items-center rounded-full bg-[var(--field)] text-ink2" aria-label={tr('wrong', '错')}><X size={12} /></span>}
                    </span>
                  </li>
                ))}
              </ul>
              <p className="text-xs leading-5 text-ink2">{tr('Each forecast is written to the hash-chained audit log when it is made and scored automatically 5 sessions later, so none can be picked after the fact.',
                '每条预测在发出时写入哈希链审计日志，5 个交易日后自动评分，事后无法挑选或修改。')}</p>
            </div>
          )}
        </div>

        <footer className="border-t border-rule px-5 py-3 text-[11px] leading-4 text-ink2">
          {tr('A probability from past data, not investment advice; the decision is yours. Orders go only through the Buy button, with your PIN and an SMS code.',
            '这是根据历史数据得出的概率，不构成投资建议，决定在你。下单只能通过页面上的“买入”，并经交易密码和短信验证码确认。')}
        </footer>
      </div>
    </div>,
    document.body,
  )
}

/** Down share on the left, up share on the right, in the market's colours. */
function ProbBar({ up, tone }: { up: number; tone: (v: number) => string }) {
  const { tr } = useLang()
  return (
    <div className="mt-3">
      <div className="flex h-2.5 overflow-hidden rounded-full bg-[var(--field)]">
        <span style={{ width: `${100 - up}%`, background: tone(-1) }} className="ai-bar" />
        <span style={{ width: `${up}%`, background: tone(1) }} className="ai-bar" />
      </div>
      <p className="num mt-1.5 flex justify-between text-xs font-semibold">
        <span style={{ color: tone(-1) }}>{tr(`Lower ${100 - up}%`, `下跌概率 ${100 - up}%`)}</span>
        <span style={{ color: tone(1) }}>{tr(`Higher ${up}%`, `上涨概率 ${up}%`)}</span>
      </p>
    </div>
  )
}

/** A score from −100 to +100, drawn from the middle. */
function Score({ value, tone }: { value: number; tone: (v: number) => string }) {
  const w = Math.min(Math.abs(value), 100) / 2
  return (
    <span className="flex items-center gap-2">
      <span className="relative h-1.5 flex-1 rounded-full bg-[var(--field)]">
        <span className="absolute inset-y-0 left-1/2 w-px bg-[var(--rule2,#999)]" />
        <span className="absolute inset-y-0 rounded-full" style={{ background: tone(value), width: `${w}%`, left: value >= 0 ? '50%' : `${50 - w}%` }} />
      </span>
      <span className="num w-9 text-right text-xs font-semibold" style={{ color: tone(value) }}>{value > 0 ? '+' : ''}{value}</span>
    </span>
  )
}

function Stance({ value, tone }: { value: number; tone: (v: number) => string }) {
  return <span className="my-1 block"><Score value={value} tone={tone} /></span>
}

function AgentHead({ title, a, chip, tone, how }: { title: string; a: DeskAgent; chip: (l: Lean) => JSX.Element; tone: (v: number) => string; how: string }) {
  const { tr } = useLang()
  return (
    <section className="rounded-box border border-rule p-4">
      <p className="flex items-center justify-between gap-2"><span className="text-sm font-semibold">{title}</span>{chip(a.lean)}</p>
      <p className="mt-2"><Score value={a.score} tone={tone} /></p>
      <p className="mt-2 text-xs leading-5 text-ink2">{how}</p>
      <p className="mt-1 text-xs text-ink2">{tr(`Right ${a.hit_pct}% of ${a.forecasts} forecasts; always guessing “up”: ${a.base_pct}%.`,
        `历史 ${a.forecasts} 次预测命中 ${a.hit_pct}%；一直猜“涨”为 ${a.base_pct}%。`)}</p>
    </section>
  )
}
