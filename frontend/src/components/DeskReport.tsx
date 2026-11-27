import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ArrowDownRight, ArrowRight, ArrowUpRight, ChevronDown, LineChart, Newspaper, Scale, ScrollText, ShieldCheck, Sparkles } from 'lucide-react'
import type { AiDeskView, DeskAgent, DeskAnalyst, DeskCamp, DeskArticle, DeskCase, DeskChain, DeskSignal, DeskTeam, Lean } from '../api/types'
import { useLang } from '../i18n'
import { ProbBar, Score } from './AiDesk'

/** The card the bank writes into the chat for 完整报告 (backend app/desk/report.py): the desk's own figures. */
export interface DeskReportCard {
  type: 'desk_report'; symbol: string; name: string; as_of: string | null; horizon_days: number; sample: boolean
  bars: number; since: string | null
  baseline: AiDeskView['overseer']
  team: Pick<DeskTeam, 'available' | 'status' | 'technical' | 'news' | 'bull' | 'bear' | 'overseer' | 'models'>
  technical: DeskAgent & { signals: DeskSignal[] }
  news: (DeskAgent & { camps: DeskCamp[]; articles: DeskArticle[]; priced_in: string | null; sources: string[]; count: number; labelled_by: 'model' | 'rules' }) | null
  record: { hit_pct: number | null; forecasts: number; base_pct: number | null; since: string | null; live: DeskChain; ai: DeskChain }
  research: { text: string; sources: string[]; removed: number; day: string } | null
}

/**
 * The full AI view report in the assistant: the TradingAgents-style team (analysts, bull and bear, overseer) beside the
 * bank's own baseline, the indicators, the press, the record and, when there is one, the TradingAgents research note.
 * A view from past data with its record, never "buy" or "sell"; ordering stays on 行情 with the PIN and a code.
 */
export function DeskReport({ card }: { card: DeskReportCard }) {
  const { tr, lang } = useLang()
  const zh = lang === 'zh'
  const up = zh ? '#e5484d' : '#16a06c'
  const down = zh ? '#16a06c' : '#e5484d'
  const tone = (v: number) => (v > 0 ? up : v < 0 ? down : 'var(--ink2)')
  const leanColor = (l: Lean) => (l === 'up' ? up : l === 'down' ? down : 'var(--ink2)')
  const leanWord = (l: Lean) => (l === 'up' ? tr('Leaning higher', '偏强') : l === 'down' ? tr('Leaning lower', '偏弱') : tr('No clear lean', '方向不明'))
  const LeanIcon = ({ l }: { l: Lean }) => (l === 'up' ? <ArrowUpRight size={13} /> : l === 'down' ? <ArrowDownRight size={13} /> : <ArrowRight size={13} />)
  const chip = (l: Lean, text = leanWord(l)) => (
    <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold" style={{ color: leanColor(l), background: 'var(--field)' }}>
      <LeanIcon l={l} />{text}</span>
  )
  const stance = (s: DeskAnalyst['stance']): Lean => (s === 'bullish' ? 'up' : s === 'bearish' ? 'down' : 'flat')
  const conf = (k: 'low' | 'medium' | 'high') => ({ low: tr('low', '低'), medium: tr('medium', '中'), high: tr('high', '高') }[k])
  const record = (a: { hit_pct: number | null; forecasts: number; base_pct: number | null }) => a.hit_pct === null
    ? tr(`record just started (${a.forecasts} calls)`, `记录刚开始（${a.forecasts} 次）`)
    : tr(`right ${a.hit_pct}% of ${a.forecasts} calls · always “up” ${a.base_pct ?? '—'}%`, `${a.forecasts} 次命中 ${a.hit_pct}% · 一直猜涨 ${a.base_pct ?? '—'}%`)

  const team = card.team
  const verdict = team.status === 'done' ? team.overseer : undefined
  const b = card.baseline
  const teamNote = !team.available
    ? tr('The agent team is off on this server (no Qwen model is set up), so this report is the bank’s code alone.', '这台服务器没有启用智能体团队（未配置 Qwen），本报告只有银行代码计算的部分。')
    : team.status === 'running' ? tr('The agent team was still meeting when this report was made; open the AI view again once the team finishes to generate an updated report.', '生成本报告时智能体团队还在讨论；团队讨论完成后，可在行情页重新生成报告查看团队意见。')
      : team.status === 'failed' ? tr('The agent team couldn’t finish this time; the bank’s code is below.', '智能体团队这次没有讨论完；下面是银行代码计算的部分。')
        : tr('The agent team hasn’t met on this stock today.', '智能体团队今天还没有讨论这只股票。')

  return (
    <article className="desk-report card overflow-hidden !p-0">
      <header className="desk-report-head px-4 pb-3 pt-3.5">
        <p className="flex items-center gap-1.5 text-xs font-semibold text-[#cbe6ac]"><Sparkles size={14} />{tr('AI view · full report', 'AI 研判 · 完整报告')}</p>
        <h3 className="mt-1 text-lg font-semibold text-white">{card.name} <span className="num text-sm font-normal text-white/70">{card.symbol}</span></h3>
        <p className="mt-0.5 text-xs text-white/70">{tr(`Next ${card.horizon_days} sessions · data as of ${card.as_of ?? '—'}`, `未来 ${card.horizon_days} 个交易日 · 数据截至 ${card.as_of ?? '—'}`)}</p>
      </header>

      <div className="space-y-4 px-4 py-4">
        {/* 1. the overseer's verdict, or why there isn't one */}
        {verdict ? (
          <Section icon={<Scale size={15} />} title={tr('Overseer · Qwen', '总控 · Qwen')}>
            <p className="text-2xl font-semibold" style={{ color: leanColor(verdict.lean) }}>{leanWord(verdict.lean)}</p>
            <p className="mt-1 flex flex-wrap gap-x-4 text-xs text-ink2">
              <span>{tr('Confidence', '把握度')}：<b className="text-ink">{conf(verdict.confidence)}</b></span>
              <span>{verdict.sided_with === 'bull' ? tr('Sided with the bull', '站在多方一边') : verdict.sided_with === 'bear' ? tr('Sided with the bear', '站在空方一边') : tr('Sided with neither', '未站队')}</span>
            </p>
            <p className="mt-2 text-sm leading-6">{verdict.rationale}</p>
          </Section>
        ) : <p className="rounded-box bg-[var(--field)] px-3 py-2.5 text-sm leading-6">{teamNote}</p>}

        {/* 2. the bank's own number */}
        <Section icon={<ShieldCheck size={15} />} title={tr('Bank’s quantitative baseline', '银行量化基准')} aside={chip(b.lean)}>
          <ProbBar up={b.prob_up_pct} tone={tone} />
          <p className="mt-2 text-xs text-ink2">{tr('Confidence', '把握度')}：<b className="text-ink">{conf(b.confidence)}</b> · {b.agree === null
            ? tr('only one agent has a view', '只有一方给出方向') : b.agree ? tr('technicals and news agree', '技术面与消息面一致') : tr('technicals and news disagree', '技术面与消息面不一致')}</p>
          <p className="mt-1.5 text-xs leading-5 text-ink2">{b.summary}</p>
        </Section>

        {/* 3. the team, in TradingAgents' order: analysts, then the debate */}
        <Section icon={<Sparkles size={15} />} title={tr('Analysts and debate', '分析师与多空讨论')}>
          <div className="grid gap-2 sm:grid-cols-2">
            <AgentBox title={tr('Technical analyst', '技术分析师')} agent={card.technical} report={team.status === 'done' ? team.technical : undefined}
              chip={chip} stance={stance} tone={tone} record={`${record(card.technical)} · ${tr('weight', '权重')} ${card.technical.weight.toFixed(2)}`} />
            {card.news ? <AgentBox title={tr('News analyst', '新闻分析师')} agent={card.news} report={team.status === 'done' ? team.news : undefined}
              chip={chip} stance={stance} tone={tone} record={`${record(card.news)} · ${tr('weight', '权重')} ${card.news.weight.toFixed(2)}`} />
              : <p className="rounded-box border border-rule p-3 text-xs text-ink2">{tr('News analyst: too little coverage this week.', '新闻分析师：本周报道太少。')}</p>}
          </div>
          {team.status === 'done' && team.bull && team.bear && <div className="mt-2 space-y-2">
            <CaseBox title={tr('Bull researcher', '多方研究员')} c={team.bull} color={up} />
            <CaseBox title={tr('Bear researcher', '空方研究员')} c={team.bear} color={down} />
          </div>}
        </Section>

        {/* 4. what would change it, and where it can be wrong */}
        <div className="grid gap-3 sm:grid-cols-2">
          <Section title={tr('What would change this view', '什么情况会改变这个判断')}>
            <Bullets items={verdict?.watch.length ? verdict.watch : b.change_view} />
          </Section>
          <Section title={tr('Where this can be wrong', '可能出错的地方')}>
            <Bullets items={[...(verdict?.risks ?? []), ...b.risks]} muted />
          </Section>
        </div>

        {/* 5. the evidence, folded */}
        <Fold icon={<LineChart size={15} />} title={tr(`Indicators and what followed before (${card.technical.signals.length})`, `指标及历史上此后的走势（${card.technical.signals.length}）`)}>
          <p className="mb-2 text-xs text-ink2">{tr(`Counted by the bank's code over ${card.bars} sessions since ${card.since ?? '—'}.`, `由银行代码统计，自 ${card.since ?? '—'} 起共 ${card.bars} 个交易日。`)}</p>
          <ul className="divide-y divide-[var(--rule)] rounded-box border border-rule">
            {card.technical.signals.map((s) => (
              <li key={s.name} className="grid grid-cols-[4.2rem_minmax(0,1fr)_auto] items-start gap-2 px-3 py-2 text-sm">
                <span className="num font-semibold">{s.name}</span>
                <span className="min-w-0">{s.state}<span className="block text-[11px] leading-4 text-ink2">{s.lean === 'flat'
                  ? tr(`No edge in ${s.cases} past cases`, `历史 ${s.cases} 次，没有明显规律`)
                  : tr(`${s.hits} of ${s.cases} went ${s.lean === 'up' ? 'higher' : 'lower'} within 5 sessions (ordinary: ${s.base_pct}%)`,
                    `历史 ${s.cases} 次中 ${s.hits} 次在 5 个交易日内${s.lean === 'up' ? '上涨' : '下跌'}（普通交易日 ${s.base_pct}%）`)}</span></span>
                {chip(s.lean, s.lean === 'flat' ? tr('None', '中性') : s.lean === 'up' ? tr('Higher', '偏强') : tr('Lower', '偏弱'))}
              </li>
            ))}
          </ul>
        </Fold>

        {card.news && <Fold icon={<Newspaper size={15} />} title={tr(`Who is saying what (${card.news.count} headlines)`, `谁在说什么（${card.news.count} 条报道）`)}>
          <ul className="space-y-2">
            {card.news.camps.map((k) => (
              <li key={k.key} className="text-sm">
                <span className="flex items-baseline justify-between gap-2"><span className="font-semibold">{k.name}</span><span className="text-[11px] text-ink2">{tr(`${k.articles} items`, `${k.articles} 篇`)}</span></span>
                <span className="my-1 block"><Score value={k.stance} tone={tone} /></span>
                <span className="block text-[11px] text-ink2">{k.note}</span>
              </li>
            ))}
          </ul>
          {card.news.priced_in && <p className="mt-2 rounded-lg bg-[var(--field)] px-3 py-2 text-xs leading-5">{card.news.priced_in}</p>}
          <ul className="mt-2 divide-y divide-[var(--rule)] rounded-box border border-rule">
            {card.news.articles.map((a) => (
              <li key={a.headline} className="px-3 py-2 text-sm">
                <span className="block text-[11px] text-ink2"><b className="text-ink">{a.outlet}</b> · {a.kind === 'fact' ? tr('Fact', '事实') : tr('Opinion', '观点')} · {a.age}</span>
                {a.url ? <a href={a.url} target="_blank" rel="noopener noreferrer nofollow" className="hover:underline">{a.headline}</a> : a.headline}
              </li>
            ))}
          </ul>
          <p className="mt-2 text-[11px] text-ink2">{tr(`From ${card.news.sources.join(', ')} · stance by ${card.news.labelled_by === 'model' ? 'Qwen' : 'word lists'} · headlines are the outlets' own words.`,
            `来自 ${card.news.sources.join('、')} · 倾向由${card.news.labelled_by === 'model' ? ' Qwen ' : '词表'}判断 · 标题为各媒体原文。`)}</p>
        </Fold>}

        <Fold title={tr('Track record', '战绩')}>
          <div className="grid grid-cols-3 gap-2 text-center">
            <Stat label={tr('AI team, live', 'AI 团队实盘')} value={card.record.ai.hit_pct} note={tr(`${card.record.ai.scored} scored`, `已评分 ${card.record.ai.scored}`)} />
            <Stat label={tr('Bank code, live', '银行量化实盘')} value={card.record.live.hit_pct} note={tr(`${card.record.live.scored} scored`, `已评分 ${card.record.live.scored}`)} />
            <Stat label={tr('Backtest', '回测')} value={card.record.hit_pct} note={tr(`always “up” ${card.record.base_pct ?? '—'}%`, `一直猜涨 ${card.record.base_pct ?? '—'}%`)} />
          </div>
          <p className="mt-2 text-[11px] leading-4 text-ink2">{tr('Each live call is written to a hash chain when made and scored by code 5 sessions later.', '每条实盘判断在作出时写入哈希链，5 个交易日后由代码自动评分。')}
            {' '}{card.record.ai.chain_ok && card.record.live.chain_ok ? tr('Chains intact.', '哈希链完整。') : tr('A chain does not verify.', '哈希链校验未通过。')}</p>
        </Fold>

        {card.research && <Fold icon={<ScrollText size={15} />} title={tr(`TradingAgents research note · ${card.research.day}`, `TradingAgents 研究报告 · ${card.research.day}`)} open>
          <p className="whitespace-pre-wrap text-sm leading-6">{card.research.text}</p>
          {!!card.research.sources.length && <p className="mt-2 text-[11px] text-ink2">{tr('Sources', '来源')}：{card.research.sources.join(' · ')}</p>}
          <p className="mt-1 text-[11px] text-ink2">{tr(`AI-written research; the bank's compliance rules took out ${card.research.removed} sentence(s) that advised a trade, named a price target or promised a return.`,
            `AI 撰写的研究内容；银行合规规则删去了 ${card.research.removed} 句建议买卖、给出目标价或承诺收益的话。`)}</p>
        </Fold>}

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-rule pt-3">
          <p className="min-w-0 flex-1 text-[11px] leading-4 text-ink2">
            {team.models ? tr(`Team written by Qwen (${team.models.overseer}) from data the bank's code gathered, checked by the bank's compliance rules. `, `团队意见由 Qwen（${team.models.overseer}）根据银行代码整理的数据撰写，并经合规规则检查。`) : ''}
            {tr('A view from past data, not investment advice; the decision is yours.', '这是根据历史数据得出的判断，不构成投资建议，决定在你。')}</p>
          <Link to={`/markets?s=${encodeURIComponent(card.symbol)}`} className="btn btn-line shrink-0 py-1.5 text-sm">{tr('Back to the chart', '回到行情')}</Link>
        </div>
      </div>
    </article>
  )
}

function Section({ icon, title, aside, children }: { icon?: ReactNode; title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section>
      <p className="mb-1.5 flex items-center justify-between gap-2 text-xs font-semibold text-ink2"><span className="flex items-center gap-1.5">{icon}{title}</span>{aside}</p>
      {children}
    </section>
  )
}

function Fold({ icon, title, open, children }: { icon?: ReactNode; title: string; open?: boolean; children: ReactNode }) {
  return (
    <details className="desk-fold group rounded-box border border-rule" open={open}>
      <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-3 py-2.5 text-sm font-semibold">
        <span className="flex items-center gap-1.5">{icon}{title}</span><ChevronDown size={16} className="shrink-0 text-ink2 transition-transform group-open:rotate-180" />
      </summary>
      <div className="px-3 pb-3">{children}</div>
    </details>
  )
}

function Bullets({ items, muted }: { items: string[]; muted?: boolean }) {
  return <ul className={`space-y-1 text-sm ${muted ? 'text-ink2' : ''}`}>{items.map((t) => <li key={t} className="flex gap-2"><span className="text-ink2">·</span>{t}</li>)}</ul>
}

function AgentBox({ title, agent, report, chip, stance, tone, record }: {
  title: string; agent: DeskAgent; report: DeskAnalyst | undefined; chip: (l: Lean, t?: string) => JSX.Element
  stance: (s: DeskAnalyst['stance']) => Lean; tone: (v: number) => string; record: string
}) {
  const { tr } = useLang()
  return (
    <section className="rounded-box border border-rule p-3">
      <p className="flex items-center justify-between gap-2 text-xs font-semibold text-ink2">{title}{chip(report ? stance(report.stance) : agent.lean)}</p>
      <div className="mt-1.5"><span className="text-[11px] text-ink2">{tr('Quantitative baseline score', '量化基准得分')}</span><Score value={agent.score} tone={tone} /></div>
      {report && <p className="mt-2 text-sm leading-6">{report.summary}</p>}
      {!!report?.points.length && <ul className="mt-1 space-y-0.5 text-xs text-ink2">{report.points.map((p) => <li key={p} className="flex gap-1.5"><span>·</span>{p}</li>)}</ul>}
      <p className="mt-2 text-[11px] leading-4 text-ink2">{record}</p>
    </section>
  )
}

function CaseBox({ title, c, color }: { title: string; c: DeskCase; color: string }) {
  return (
    <section className="rounded-box border border-rule p-3" style={{ borderLeft: `3px solid ${color}` }}>
      <p className="text-sm font-semibold" style={{ color }}>{title}</p>
      <p className="mt-1 text-sm leading-6">{c.argument}</p>
      {!!c.points.length && <ul className="mt-1 space-y-0.5 text-xs text-ink2">{c.points.map((p) => <li key={p} className="flex gap-1.5"><span>·</span>{p}</li>)}</ul>}
    </section>
  )
}

function Stat({ label, value, note }: { label: string; value: number | null; note: string }) {
  return (
    <div className="rounded-box border border-rule p-2">
      <p className="text-[11px] font-semibold text-ink2">{label}</p>
      <p className="num mt-0.5 text-xl font-semibold">{value ?? '—'}{value !== null && '%'}</p>
      <p className="text-[10px] text-ink2">{note}</p>
    </div>
  )
}
