import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { ArrowDownRight, ArrowRight, ArrowUpRight, Check, History, LineChart, Lock, MessageSquareText, Newspaper, Scale, Sparkles, X } from 'lucide-react'
import { ApiError, api, errorText } from '../api/client'
import type { AiDeskView, Candles, DeskAgent, DeskAnalyst, DeskCase, DeskChain, DeskTeam, Lean } from '../api/types'
import { useLang } from '../i18n'
import { useChat } from '../lib/chat'
import { useModal } from '../lib/modal'
import { LoadError } from './bits'

type Tab = 'overview' | 'technical' | 'news' | 'debate' | 'record'
type Tone = (v: number) => string

/**
 * AI 研判: the desk's view of the stock on screen, in a panel that slides over the page (from the right on a computer,
 * from the bottom on a phone), so 行情 keeps its layout. It never plans or places an order; its one link to the assistant
 * is the 完整报告 button, which has the bank write the full report into a new chat and opens it there. The bank's code gathers and measures; a TradingAgents-style team on Qwen (two analysts, a bull and
 * a bear researcher, an overseer) reads it. A lean with its measured record, never "buy" or "sell".
 */
export function AiDesk({ data: c, onClose, tone }: { data: Candles; onClose: () => void; tone: Tone }) {
  const { tr, lang } = useLang()
  const qc = useQueryClient()
  const desk = useQuery({ queryKey: ['desk', c.symbol, lang], queryFn: () => api.marketDesk(c.symbol, lang), staleTime: 60_000,
    retry: (n, e) => !(e instanceof ApiError && e.status === 403) && n < 1 })
  // only for experienced investors (C4 and up, assessed within a year): the bank's rule, answered by the server
  const closed = desk.error instanceof ApiError && desk.error.status === 403 ? desk.error : null
  // while the team meets, follow it on the light route; when it finishes, read the desk again for the new record
  const meeting = desk.data?.agents.status === 'running'
  const team = useQuery({ queryKey: ['desk-team', c.symbol, lang], queryFn: () => api.marketDeskTeam(c.symbol, lang), enabled: meeting,
    refetchInterval: (q) => (q.state.data && q.state.data.status !== 'running' ? false : 2500) })
  const finished = meeting && team.data && team.data.status !== 'running'
  useEffect(() => { if (finished) void qc.invalidateQueries({ queryKey: ['desk', c.symbol, lang] }) }, [finished, qc, c.symbol, lang])
  const view = desk.data
  const crew: DeskTeam | undefined = meeting && team.data ? team.data : view?.agents

  // 完整报告: the bank writes the report into a new chat (no model call), then the assistant opens on it
  const navigate = useNavigate()
  const { openConversation } = useChat()
  const [sending, setSending] = useState(false)
  const [sendError, setSendError] = useState('')
  const stillMeeting = crew?.status === 'running'
  const fullReport = async () => {
    setSending(true); setSendError('')
    try {
      const { conversation_id } = await api.marketDeskReport(c.symbol, lang)
      void qc.invalidateQueries({ queryKey: ['conversations'] })
      await openConversation(conversation_id)
      onClose()
      navigate('/assistant')
    } catch (error) {
      setSendError(errorText(error, lang))
      setSending(false)
    }
  }

  const [tab, setTab] = useState<Tab>('overview')
  const panel = useRef<HTMLDivElement>(null)
  useModal(panel, onClose)
  const leanColor = (l: Lean) => (l === 'up' ? tone(1) : l === 'down' ? tone(-1) : 'var(--ink2)')
  const leanWord = (l: Lean) => (l === 'up' ? tr('Leaning higher', '偏强') : l === 'down' ? tr('Leaning lower', '偏弱') : tr('No clear lean', '方向不明'))
  const short = (l: Lean) => (l === 'up' ? tr('Higher', '偏强') : l === 'down' ? tr('Lower', '偏弱') : tr('Unclear', '不明'))
  const LeanIcon = ({ l, size = 16 }: { l: Lean; size?: number }) =>
    l === 'up' ? <ArrowUpRight size={size} /> : l === 'down' ? <ArrowDownRight size={size} /> : <ArrowRight size={size} />
  const chip = (l: Lean, text = leanWord(l)) => (
    <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold" style={{ color: leanColor(l), background: 'var(--field)' }}>
      <LeanIcon l={l} size={13} />{text}</span>
  )
  const stanceLean = (s: DeskAnalyst['stance']): Lean => (s === 'bullish' ? 'up' : s === 'bearish' ? 'down' : 'flat')
  const conf = (k: 'low' | 'medium' | 'high') => ({ low: tr('Low', '低'), medium: tr('Medium', '中'), high: tr('High', '高') }[k])
  const record = (hit: number | null, n: number, base: number | null) => hit === null
    ? tr(`Record just started (${n} scored)`, `记录刚开始（已评分 ${n} 次）`)
    : tr(`Right ${hit}% of ${n} calls · always “up”: ${base ?? '—'}%`, `${n} 次判断命中 ${hit}% · 一直猜涨 ${base ?? '—'}%`)
  const tabs: [Tab, string, typeof Sparkles][] = [
    ['overview', tr('Overview', '总览'), Sparkles], ['technical', tr('Technical', '技术面'), LineChart],
    ['news', tr('News', '消息面'), Newspaper], ['debate', tr('Debate', '多空辩论'), Scale], ['record', tr('Track record', '战绩'), History],
  ]

  const agentCard = (title: string, a: DeskAgent, report: DeskAnalyst | undefined, go: Tab) => (
    <button type="button" onClick={() => setTab(go)} className="ai-agent-card text-left">
      <span className="block text-xs font-semibold text-ink2">{title}</span>
      <span className="mt-1.5 flex items-center gap-2">
        {chip(report ? stanceLean(report.stance) : a.lean, short(report ? stanceLean(report.stance) : a.lean))}
        <span className="min-w-0 flex-1"><Score value={a.score} tone={tone} /></span>
      </span>
      <span className="mt-2 block text-[11px] leading-4 text-ink2">{record(a.hit_pct, a.forecasts, a.base_pct)} · {tr('weight', '权重')} {a.weight.toFixed(2)}</span>
    </button>
  )

  const report = (r: DeskAnalyst | undefined, who: string) => r ? (
    <section className="rounded-box border border-rule p-4">
      <p className="flex items-center justify-between gap-2"><span className="text-sm font-semibold">{who}</span>{chip(stanceLean(r.stance))}</p>
      <p className="mt-2 text-sm leading-6">{r.summary}</p>
      {!!r.points.length && <ul className="mt-2 space-y-1 text-sm text-ink2">{r.points.map((p) => <li key={p} className="flex gap-2"><span>·</span>{p}</li>)}</ul>}
    </section>
  ) : <TeamNote team={crew} />

  return createPortal(
    <div className="fade-in fixed inset-0 z-[60] flex items-end bg-black/40 sm:items-stretch sm:justify-end" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={panel} role="dialog" aria-modal="true" aria-label={tr(`AI view of ${c.name}`, `${c.name} · AI 研判`)} tabIndex={-1}
        className="ai-desk flex max-h-[90dvh] w-full flex-col overflow-hidden bg-card outline-none sm:max-h-none sm:w-[500px] sm:border-l sm:border-rule2">
        <header className="ai-desk-head px-5 pb-3 pt-4">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="flex items-center gap-1.5 text-xs font-semibold text-[#cbe6ac]"><Sparkles size={14} />{tr('AI view · agent team', 'AI 研判 · 智能体团队')}</p>
              <h2 className="mt-1 truncate text-lg font-semibold text-white">{c.name} <span className="num text-sm font-normal text-white/70">{c.symbol}</span></h2>
              <p className="num mt-0.5 text-sm text-white/80">{c.sign}{c.quote.price.toFixed(c.digits)}
                <span className="ml-2">{c.quote.change_pct > 0 ? '+' : ''}{c.quote.change_pct.toFixed(2)}%</span>
                <span className="ml-2 text-xs text-white/60">{view?.as_of ?? c.quote.at}</span></p>
            </div>
            <button type="button" onClick={onClose} aria-label={tr('Close', '关闭')} className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-white/10 text-white hover:bg-white/20"><X size={18} /></button>
          </div>
          <div className="-mx-1 mt-3 flex gap-1 overflow-x-auto px-1" role="tablist">
            {tabs.map(([key, label, Ico]) => (
              <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
                className={`ai-desk-tab ${tab === key ? 'is-on' : ''}`}><Ico size={14} />{label}</button>
            ))}
          </div>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
          {closed ? <Gate message={errorText(closed, lang)} onClose={onClose} /> : desk.isError ? <LoadError retry={() => void desk.refetch()} /> : !view ? (
            <div className="space-y-3" role="status" aria-label={tr('Loading', '加载中')}>
              <p className="text-sm text-ink2">{tr('Reading five years of prices and this week’s coverage…', '正在读取五年行情和本周报道…')}</p>
              {[0, 1, 2].map((i) => <div key={i} className="h-24 animate-pulse rounded-box bg-paper2" />)}
            </div>
          ) : <>
            {tab === 'overview' && <Overview view={view} crew={crew} chip={chip} leanColor={leanColor} leanWord={leanWord} conf={conf} tone={tone}
              agentCards={<div className="grid grid-cols-2 gap-3">
                {agentCard(tr('Technical analyst', '技术分析师'), view.technical, crew?.technical, 'technical')}
                {view.news ? agentCard(tr('News analyst', '新闻分析师'), view.news, crew?.news, 'news')
                  : <div className="ai-agent-card text-xs text-ink2">{tr('News analyst: too little coverage this week.', '新闻分析师：本周报道太少。')}</div>}
              </div>} />}

            {tab === 'technical' && (
              <div className="space-y-4 ai-tab-in">
                {report(crew?.technical, tr('Technical analyst · Qwen', '技术分析师 · Qwen'))}
                <section>
                  <h3 className="mb-1 text-sm font-semibold">{tr('What the indicators show, and what followed before', '指标现在的状态，以及历史上此后的走势')}</h3>
                  <p className="mb-2 text-xs text-ink2">{tr(`Counted by the bank's code over ${view.bars} sessions since ${view.since}.`, `由银行代码统计，自 ${view.since} 起共 ${view.bars} 个交易日。`)}</p>
                  <ul className="divide-y divide-[var(--rule)] rounded-box border border-rule">
                    {view.technical.signals.map((s) => {
                      const pct = s.cases ? Math.round(s.hits / s.cases * 100) : 0
                      return (
                        <li key={s.name} className="grid grid-cols-[4.8rem_minmax(0,1fr)_auto] items-start gap-3 px-3 py-2.5 text-sm">
                          <span className="num pt-0.5 font-semibold">{s.name}</span>
                          <span className="min-w-0">
                            <span className="block">{s.state}</span>
                            <span className="mt-0.5 block text-[11px] leading-4 text-ink2">
                              {s.lean === 'flat'
                                ? tr(`No edge in ${s.cases} past cases`, `历史 ${s.cases} 次，没有明显规律`)
                                : tr(`${s.hits} of ${s.cases} past cases went ${s.lean === 'up' ? 'higher' : 'lower'} within 5 sessions (${pct}%; an ordinary session: ${s.base_pct}%)`,
                                  `历史 ${s.cases} 次中 ${s.hits} 次在 5 个交易日内${s.lean === 'up' ? '上涨' : '下跌'}（${pct}%，普通交易日 ${s.base_pct}%）`)}
                            </span>
                          </span>
                          {chip(s.lean, s.lean === 'flat' ? tr('None', '中性') : short(s.lean))}
                        </li>
                      )
                    })}
                  </ul>
                </section>
              </div>
            )}

            {tab === 'news' && (
              <div className="space-y-4 ai-tab-in">
                {view.news ? <>
                  {report(crew?.news, tr('News analyst · Qwen', '新闻分析师 · Qwen'))}
                  <section>
                    <h3 className="mb-2 text-sm font-semibold">{tr('Who is saying what', '谁在说什么')}</h3>
                    <ul className="space-y-2.5">
                      {view.news.camps.map((k) => (
                        <li key={k.key} className="text-sm">
                          <span className="flex items-baseline justify-between gap-2">
                            <span className="font-semibold">{k.name}</span>
                            <span className="text-[11px] text-ink2">{tr(`${k.articles} items`, `${k.articles} 篇`)}</span>
                          </span>
                          <span className="my-1 block"><Score value={k.stance} tone={tone} /></span>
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
                            <span>{view.news?.camps.find((k) => k.key === a.camp)?.name}</span>
                            <span>{a.kind === 'fact' ? tr('Fact', '事实') : tr('Opinion', '观点')}</span>
                            <span>{a.age}</span>
                          </p>
                          <p className="mt-1 flex items-start justify-between gap-3 text-sm">
                            {a.url ? <a href={a.url} target="_blank" rel="noopener noreferrer nofollow" className="hover:underline">{a.headline}</a> : <span>{a.headline}</span>}
                            <span className="shrink-0" style={{ color: leanColor(a.stance) }}><LeanIcon l={a.stance} /></span>
                          </p>
                        </li>
                      ))}
                    </ul>
                    <p className="mt-2 text-[11px] text-ink2">{tr(`${view.news.count} headlines from ${view.news.sources.join(', ')} · camps by the bank's list · stance by ${view.news.labelled_by === 'model' ? 'Qwen' : 'word lists'}. Headlines are the outlets' own words.`,
                      `共 ${view.news.count} 条，来自 ${view.news.sources.join('、')} · 阵营按银行的名单划分 · 倾向由${view.news.labelled_by === 'model' ? ' Qwen ' : '词表'}判断。标题为各媒体原文。`)}</p>
                  </section>
                </> : <p className="text-sm text-ink2">{tr('Too little coverage this week to read.', '本周报道太少，无法判断。')}</p>}
              </div>
            )}

            {tab === 'debate' && (
              <div className="space-y-4 ai-tab-in">
                <p className="text-xs leading-5 text-ink2">{tr('As in TradingAgents: two researchers argue opposite cases from the analysts’ reports, then the overseer weighs them.',
                  '参照 TradingAgents：两位研究员根据分析师报告分别论证多空两方，再由总控权衡。')}</p>
                {crew?.bull && crew?.bear ? <>
                  <CaseCard side="bull" c={crew.bull} title={tr('Bull researcher', '多方研究员')} color={tone(1)} />
                  <CaseCard side="bear" c={crew.bear} title={tr('Bear researcher', '空方研究员')} color={tone(-1)} />
                  {crew.overseer && <section className="rounded-box bg-[var(--field)] p-4 text-sm">
                    <p className="font-semibold">{crew.overseer.sided_with === 'neither' ? tr('The overseer sided with neither', '总控没有站在任何一方')
                      : crew.overseer.sided_with === 'bull' ? tr('The overseer sided with the bull', '总控站在多方一边') : tr('The overseer sided with the bear', '总控站在空方一边')}</p>
                    <p className="mt-1 leading-6">{crew.overseer.rationale}</p>
                  </section>}
                </> : <TeamNote team={crew} />}
              </div>
            )}

            {tab === 'record' && (
              <div className="space-y-4 ai-tab-in">
                <div className="grid grid-cols-3 gap-2">
                  <RecordBox title={tr('AI team, live', 'AI 团队实盘')} chain={view.record.ai} />
                  <RecordBox title={tr('Bank code, live', '银行量化实盘')} chain={view.record.live} />
                  <section className="rounded-box border border-rule p-3">
                    <p className="text-[11px] font-semibold text-ink2">{tr('Backtest', '回测')}</p>
                    <p className="num mt-1 text-2xl font-semibold">{view.record.hit_pct ?? '—'}{view.record.hit_pct !== null && '%'}</p>
                    <p className="text-[11px] leading-4 text-ink2">{tr(`${view.record.forecasts} calls since ${view.record.since ?? '—'} · always “up” ${view.record.base_pct ?? '—'}%`,
                      `自 ${view.record.since ?? '—'} 起 ${view.record.forecasts} 次 · 一直猜涨 ${view.record.base_pct ?? '—'}%`)}</p>
                  </section>
                </div>
                <ul className="divide-y divide-[var(--rule)] rounded-box border border-rule">
                  {view.record.recent.map((f) => (
                    <li key={f.kind + f.day} className="grid grid-cols-[5.6rem_minmax(0,1fr)_auto] items-center gap-3 px-3 py-2.5 text-sm">
                      <span><span className="num block text-ink2">{f.day}</span>
                        <span className="text-[10px] text-ink2">{f.kind === 'ai' ? tr('AI team', 'AI 团队') : f.kind === 'live' ? tr('Bank code', '量化') : tr('Backtest', '回测')}</span></span>
                      <span>{chip(f.lean)} <span className="num ml-1 text-xs text-ink2">{tr(`${f.prob_pct}% up`, `上涨概率 ${f.prob_pct}%`)}</span></span>
                      <span className="flex items-center gap-2">
                        <span className="num text-xs font-semibold" style={{ color: tone(f.outcome_pct ?? 0) }}>
                          {f.outcome_pct === null ? tr('waiting', '待揭晓') : `${f.outcome_pct > 0 ? '+' : ''}${f.outcome_pct.toFixed(2)}%`}</span>
                        {f.right === null ? null : f.right
                          ? <span className="grid h-5 w-5 place-items-center rounded-full bg-[var(--accent-wash)] text-jade" aria-label={tr('right', '对')}><Check size={12} /></span>
                          : <span className="grid h-5 w-5 place-items-center rounded-full bg-[var(--field)] text-ink2" aria-label={tr('wrong', '错')}><X size={12} /></span>}
                      </span>
                    </li>
                  ))}
                </ul>
                <p className="text-xs leading-5 text-ink2">{tr('Each live call is written to a hash chain when it is made and scored by code 5 sessions later, so none can be changed or picked after the fact. The backtest replays the bank’s code on past data it had not seen at the time.',
                  '每条实盘判断在作出时写入哈希链，5 个交易日后由代码自动评分，事后无法修改或挑选。回测用银行代码在当时未见过的历史数据上逐日重演。')}
                  {' '}{view.record.ai.chain_ok && view.record.live.chain_ok ? tr('Chains intact.', '哈希链完整。') : tr('A chain does not verify.', '哈希链校验未通过。')}</p>
              </div>
            )}
          </>}
        </div>

        <footer className="border-t border-rule px-5 py-3 text-[11px] leading-4 text-ink2">
          {view && !closed && <>
            <button type="button" className="desk-report-button" onClick={() => void fullReport()} disabled={sending || stillMeeting}>
              <MessageSquareText size={17} />
              {sending ? tr('Writing the report…', '正在生成报告…') : stillMeeting ? tr('Full report after the team meets…', '团队讨论完即可看完整报告…') : tr('Full report', '完整报告')}
            </button>
            {sendError && <p className="mb-2 text-xs text-cinnabar" role="alert">{sendError}</p>}
          </>}
          {crew?.models ? tr(`Written by Qwen (${crew.models.overseer}) from data the bank's code gathered; checked by the bank's compliance rules. `,
            `由 Qwen（${crew.models.overseer}）根据银行代码整理的数据撰写，并经银行合规规则检查。`) : ''}
          {tr('A view from past data, not investment advice; the decision is yours. Orders go only through the Buy button, with your PIN and an SMS code.',
            '这是根据历史数据得出的判断，不构成投资建议，决定在你。下单只能通过页面上的“买入”，并经交易密码和短信验证码确认。')}
        </footer>
      </div>
    </div>,
    document.body,
  )
}

function Overview({ view, crew, chip, leanColor, leanWord, conf, tone, agentCards }: {
  view: AiDeskView; crew: DeskTeam | undefined; chip: (l: Lean, t?: string) => JSX.Element; leanColor: (l: Lean) => string
  leanWord: (l: Lean) => string; conf: (k: 'low' | 'medium' | 'high') => string; tone: Tone; agentCards: JSX.Element
}) {
  const { tr } = useLang()
  const o = view.overseer
  const verdict = crew?.status === 'done' ? crew.overseer : undefined
  return (
    <div className="space-y-4 ai-tab-in">
      {verdict ? (
        <section className="rounded-box border border-rule p-4">
          <p className="text-xs font-semibold text-ink2">{tr(`Overseer · next ${view.horizon_days} sessions · Qwen`, `总控 · 未来 ${view.horizon_days} 个交易日 · Qwen`)}</p>
          <p className="mt-1 flex items-center gap-2 text-2xl font-semibold" style={{ color: leanColor(verdict.lean) }}>{leanWord(verdict.lean)}</p>
          <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink2">
            <span>{tr('Confidence', '把握度')}：<b className="text-ink">{conf(verdict.confidence)}</b></span>
            <span>{verdict.sided_with === 'bull' ? tr('Sided with the bull', '站在多方一边') : verdict.sided_with === 'bear' ? tr('Sided with the bear', '站在空方一边') : tr('Sided with neither', '未站队')}</span>
          </p>
          <p className="mt-3 text-sm leading-6">{verdict.rationale}</p>
        </section>
      ) : <TeamNote team={crew} />}

      {/* the bank's own number, beside the team's view: what history says, with how often it was right */}
      <section className="rounded-box border border-rule p-4">
        <p className="flex items-center justify-between gap-2 text-xs font-semibold text-ink2">
          <span>{tr('Bank’s quantitative baseline', '银行量化基准')}</span>{chip(o.lean)}</p>
        <ProbBar up={o.prob_up_pct} tone={tone} />
        <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink2">
          <span>{tr('Confidence', '把握度')}：<b className="text-ink">{conf(o.confidence)}</b></span>
          <span>{o.agree === null ? tr('Only one agent has a view', '只有一方给出方向') : o.agree ? tr('Technicals and news agree', '技术面与消息面一致') : tr('Technicals and news disagree', '技术面与消息面不一致')}</span>
        </p>
        <p className="mt-2 text-xs leading-5 text-ink2">{o.summary}</p>
      </section>

      {agentCards}

      <section>
        <h3 className="mb-2 text-sm font-semibold">{tr('What would change this view', '什么情况会改变这个判断')}</h3>
        <ul className="space-y-1.5 text-sm">{(verdict?.watch.length ? verdict.watch : o.change_view).map((t) => <li key={t} className="flex gap-2"><span className="text-ink2">·</span>{t}</li>)}</ul>
      </section>
      <section>
        <h3 className="mb-2 text-sm font-semibold">{tr('Where this can be wrong', '可能出错的地方')}</h3>
        <ul className="space-y-1.5 text-sm text-ink2">{[...(verdict?.risks ?? []), ...o.risks].map((t) => <li key={t} className="flex gap-2"><span>·</span>{t}</li>)}</ul>
      </section>
    </div>
  )
}

/** Below C4, or without a current risk assessment: what the desk is for, and where to see or redo the assessment. */
function Gate({ message, onClose }: { message: string; onClose: () => void }) {
  const { tr } = useLang()
  const navigate = useNavigate()
  return (
    <section className="ai-tab-in flex flex-col items-center px-2 py-8 text-center">
      <span className="grid h-14 w-14 place-items-center rounded-full bg-[var(--field)] text-ink2"><Lock size={24} /></span>
      <h3 className="mt-4 text-lg font-semibold">{tr('For experienced investors', '面向有经验的投资者')}</h3>
      <p className="mt-2 text-sm leading-6">{message}</p>
      <p className="mt-3 text-xs leading-5 text-ink2">{tr('The AI view needs a risk assessment from the last 12 months at Growth (C4) or Aggressive (C5): the same level a single share needs (R4). The bank’s rules decide this, not the AI.',
        'AI 研判需要一年内的风险测评结果为成长型（C4）或进取型（C5），与购买单只股票（R4）的要求相同。由银行规则判断，不由 AI 判断。')}</p>
      <button type="button" className="btn btn-ink mt-5 px-5" onClick={() => { onClose(); navigate('/wealth') }}>{tr('See my risk assessment', '查看我的风险测评')}</button>
    </section>
  )
}

/** Where the team is: meeting (with its stage), not set up, or failed. */
function TeamNote({ team }: { team: DeskTeam | undefined }) {
  const { tr } = useLang()
  if (!team || !team.available) {
    return <p className="rounded-box bg-[var(--field)] px-4 py-3 text-sm leading-6">{tr('The AI agent team is off on this server (no Qwen model is set up). What follows is the bank’s code alone.',
      'AI 智能体团队在这台服务器上未启用（未配置 Qwen）。下面只显示银行代码计算的部分。')}</p>
  }
  if (team.status === 'failed') {
    return <p className="rounded-box bg-[var(--field)] px-4 py-3 text-sm leading-6">{tr(`The team couldn't finish this time (${team.error}). Close and open the panel to try again.`,
      `这次讨论没有完成（${team.error}）。关闭后重新打开即可重试。`)}</p>
  }
  const stages: [string, string, string][] = [['analysts', 'Analysts read the data', '分析师读取数据'], ['debate', 'Bull and bear argue', '多空研究员辩论'], ['overseer', 'The overseer weighs it', '总控权衡']]
  const at = stages.findIndex(([k]) => k === team.stage)
  return (
    <section className="rounded-box border border-rule p-4" role="status">
      <p className="flex items-center gap-2 text-sm font-semibold"><span className="typing-dots"><i /><i /><i /></span>{tr('The agent team is meeting…', '智能体团队讨论中…')}</p>
      <ol className="mt-3 space-y-1.5 text-sm">
        {stages.map(([k, en, cn], i) => (
          <li key={k} className={`flex items-center gap-2 ${i > at ? 'text-ink2' : ''}`}>
            {i < at ? <Check size={14} className="text-jade" /> : <span className={`h-1.5 w-1.5 rounded-full ${i === at ? 'bg-[var(--action)]' : 'bg-[var(--rule2,#999)]'}`} />}
            {tr(en, cn)}
          </li>
        ))}
      </ol>
      <p className="mt-2 text-xs text-ink2">{tr('About 15 seconds; the result is kept for the day.', '约 15 秒；结果当天内保留。')}</p>
    </section>
  )
}

function CaseCard({ c, title, color }: { side: 'bull' | 'bear'; c: DeskCase; title: string; color: string }) {
  return (
    <section className="rounded-box border border-rule p-4" style={{ borderLeft: `3px solid ${color}` }}>
      <p className="text-sm font-semibold" style={{ color }}>{title}</p>
      <p className="mt-2 text-sm leading-6">{c.argument}</p>
      {!!c.points.length && <ul className="mt-2 space-y-1 text-sm text-ink2">{c.points.map((p) => <li key={p} className="flex gap-2"><span>·</span>{p}</li>)}</ul>}
    </section>
  )
}

function RecordBox({ title, chain }: { title: string; chain: DeskChain }) {
  const { tr } = useLang()
  return (
    <section className="rounded-box border border-rule p-3">
      <p className="text-[11px] font-semibold text-ink2">{title}</p>
      <p className="num mt-1 text-2xl font-semibold">{chain.hit_pct ?? '—'}{chain.hit_pct !== null && '%'}</p>
      <p className="text-[11px] leading-4 text-ink2">{tr(`${chain.forecasts} calls, ${chain.scored} scored`, `${chain.forecasts} 次，已评分 ${chain.scored}`)}</p>
    </section>
  )
}

/** Down share on the left, up share on the right, in the market's colours. */
export function ProbBar({ up, tone }: { up: number; tone: Tone }) {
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
export function Score({ value, tone }: { value: number; tone: Tone }) {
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
