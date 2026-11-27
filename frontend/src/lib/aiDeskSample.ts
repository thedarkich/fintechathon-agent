import type { AiDeskView, Candles, DeskArticle, DeskCamp, DeskSignal, Lean } from '../api/types'

/**
 * INTERFACE PREVIEW ONLY. Sample figures for the AI desk, so the layout can be judged before the backend exists.
 * The indicator states come from the real chart data; every lean, hit rate, news item and forecast here is made up and
 * the panel says so. Delete this file once /api/market/desk/{symbol} answers (the shape is AiDeskView).
 */

type Tr = (en: string, zh: string) => string

function hash(text: string): number {
  let h = 2166136261
  for (const ch of text) h = Math.imul(h ^ ch.charCodeAt(0), 16777619)
  return Math.abs(h)
}

const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v))
const leanOf = (score: number, band = 10): Lean => (score > band ? 'up' : score < -band ? 'down' : 'flat')
const sign = (l: Lean) => (l === 'up' ? 1 : l === 'down' ? -1 : 0)

function stats(symbol: string, name: string) {
  const h = hash(symbol + name)
  const cases = 8 + (h % 17)
  const base = 46 + (h % 9)
  const hits = Math.round(cases * (0.5 + ((h >> 5) % 19) / 100))
  return { cases, hits, base_pct: base }
}

function signals(c: Candles, tr: Tr): DeskSignal[] {
  const i = c.bars.length - 1
  const at = (k: string) => c.ind[k]?.[i] ?? null
  const close = c.bars[i]?.c ?? 0
  const note = (prefix: string) => c.notes.find((n) => n.name.startsWith(prefix))?.note
  const out: DeskSignal[] = []
  const add = (name: string, state: string | undefined, lean: Lean) => state && out.push({ name, state, lean, ...stats(c.symbol, name) })

  const ma20 = at('ma20')
  if (ma20 !== null) add('MA20', note('MA20'), close < ma20 ? 'down' : 'up')
  const dif = at('dif'), dea = at('dea')
  if (dif !== null && dea !== null) add('MACD', note('MACD'), dif < dea ? 'down' : 'up')
  const rsi = at('rsi')
  if (rsi !== null) add('RSI(14)', `RSI ${rsi.toFixed(1)} · ${note('RSI') ?? ''}`, rsi < 30 ? 'up' : rsi > 70 ? 'down' : 'flat')
  const k = at('k'), d = at('d')
  if (k !== null && d !== null) add('KDJ', note('KDJ'), k > d ? 'up' : 'down')
  const up = at('boll_up'), low = at('boll_low')
  if (up !== null && low !== null && up > low) {
    const pos = ((close - low) / (up - low)) * 100
    add('BOLL', note('BOLL'), pos < 20 ? 'up' : pos > 80 ? 'down' : 'flat')
  }
  const v = c.bars[i]?.v, vma = at('vol_ma5')
  if (v && vma) {
    const ratio = v / vma
    const fell = c.bars[i].c < (c.bars[i - 1]?.c ?? c.bars[i].c)
    add(tr('Volume', '成交量'), tr(`${ratio.toFixed(1)}× the 5-day average`, `为5日均量的 ${ratio.toFixed(1)} 倍`),
      ratio > 1.5 ? (fell ? 'down' : 'up') : 'flat')
  }
  return out
}

export function sampleDesk(c: Candles, tr: Tr): AiDeskView {
  const name = c.name
  const h = hash(c.symbol)
  const sig = signals(c, tr)
  const techRaw = sig.reduce((s, x) => s + sign(x.lean) * (x.hits / x.cases * 100 - x.base_pct), 0)
  const techScore = clamp(Math.round(techRaw * 3), -100, 100)
  const newsScore = ((h % 7) - 3) * 12 || 18
  const tech = { lean: leanOf(techScore), score: techScore, hit_pct: 57, forecasts: 180, base_pct: 51, weight: 0.62 }
  const news = { lean: leanOf(newsScore), score: newsScore, hit_pct: 53, forecasts: 64, base_pct: 51, weight: 0.38 }
  const combined = tech.weight * techScore + news.weight * newsScore
  const prob = clamp(Math.round(50 + combined * 0.15), 35, 65)
  const lean: Lean = prob >= 53 ? 'up' : prob <= 47 ? 'down' : 'flat'
  const gap = Math.abs(prob - 50)
  const i = c.bars.length - 1
  const ma20 = c.ind.ma20?.[i]
  const ma20Text = ma20 ? `${c.sign}${ma20.toFixed(c.digits)}` : 'MA20'
  const leanWord = (l: Lean) => (l === 'up' ? tr('leaning higher', '偏强') : l === 'down' ? tr('leaning lower', '偏弱') : tr('no clear lean', '方向不明'))

  const camps: DeskCamp[] = [
    { key: 'company', name: tr('Company & partners', '公司及合作方'), note: tr('Speaks for the company; tends to be upbeat', '与公司利益一致，通常偏乐观'), stance: 60, articles: 3 },
    { key: 'brokers', name: tr('Brokers’ research', '券商研报'), note: tr('May do banking business with the company', '可能与公司有投行业务往来'), stance: 35, articles: 4 },
    { key: 'press', name: tr('Independent press', '独立财经媒体'), note: tr('No direct stake in the price', '与股价无直接利益关系'), stance: newsScore, articles: 6 },
    { key: 'sceptics', name: tr('Short sellers & sceptics', '做空机构与质疑者'), note: tr('Often hold short positions; tend to be gloomy', '往往持有空头头寸，通常偏悲观'), stance: -55, articles: 2 },
    { key: 'official', name: tr('Regulators & state media', '监管与官方媒体'), note: tr('Policy and compliance angle', '关注政策与合规'), stance: -10, articles: 2 },
  ]
  const articles: DeskArticle[] = [
    { outlet: tr('Sample · company release', '示例 · 公司公告'), camp: 'company', stance: 'up', kind: 'fact', age: tr('2 h ago', '2小时前'),
      headline: tr(`${name} sets out its next product roadmap and says orders are strong`, `${name}发布新一代产品路线图，称订单需求强劲`) },
    { outlet: tr('Sample · broker A', '示例 · 券商 A'), camp: 'brokers', stance: 'up', kind: 'opinion', age: tr('5 h ago', '5小时前'),
      headline: tr(`Broker A keeps its “overweight” rating on ${name}`, `券商 A 维持${name}“增持”评级`) },
    { outlet: tr('Sample · financial daily B', '示例 · 财经媒体 B'), camp: 'press', stance: 'flat', kind: 'fact', age: tr('yesterday', '昨天'),
      headline: tr(`${name}’s quarterly revenue beats forecasts, but margin guidance is lowered`, `${name}季度营收超预期，但毛利率指引下调`) },
    { outlet: tr('Sample · financial weekly C', '示例 · 财经媒体 C'), camp: 'press', stance: 'down', kind: 'opinion', age: tr('yesterday', '昨天'),
      headline: tr(`Analysis: ${name} still trades above its sector’s valuation`, `分析：${name}估值仍高于行业平均水平`) },
    { outlet: tr('Sample · short seller D', '示例 · 做空机构 D'), camp: 'sceptics', stance: 'down', kind: 'opinion', age: tr('2 days ago', '2天前'),
      headline: tr(`Short seller D questions ${name}’s channel inventory`, `做空机构 D 质疑${name}渠道库存偏高`) },
    { outlet: tr('Sample · state media E', '示例 · 官方媒体 E'), camp: 'official', stance: 'down', kind: 'fact', age: tr('3 days ago', '3天前'),
      headline: tr('Regulator asks for comments on new rules for the sector', '监管部门就行业新规公开征求意见') },
  ]
  const three = c.bars.length > 4 ? (c.bars[i].c / c.bars[i - 3].c - 1) * 100 : 0
  const priced = Math.abs(three) >= 2
    ? tr(`In the 3 sessions before most of these stories the price had already ${three < 0 ? 'fallen' : 'risen'} ${Math.abs(three).toFixed(1)}%: some of the news may already be in the price.`,
      `这些报道集中出现前的 3 个交易日，股价已${three < 0 ? '下跌' : '上涨'} ${Math.abs(three).toFixed(1)}%，部分消息可能已反映在价格中。`)
    : null

  // past forecasts: the lean is sample, the outcome is the real move 5 sessions later
  const recent = Array.from({ length: 8 }, (_, n) => {
    const at = i - 5 - n * 5
    if (at < 0 || !c.bars[at + 5]) return null
    const l: Lean = (hash(c.symbol + n) % 3) === 0 ? 'up' : (hash(c.symbol + n) % 3) === 1 ? 'down' : 'flat'
    const moved = (c.bars[at + 5].c / c.bars[at].c - 1) * 100
    const right = l === 'flat' ? Math.abs(moved) < 1 : sign(l) * moved > 0
    return { day: c.bars[at].t, lean: l, prob_pct: 50 + sign(l) * (4 + (hash(c.symbol + n) % 8)), outcome_pct: Math.round(moved * 100) / 100, right }
  }).filter((x): x is NonNullable<typeof x> => !!x)

  return {
    symbol: c.symbol, name, horizon_days: 5, as_of: c.quote.at, sample: true,
    overseer: {
      lean, prob_up_pct: prob, confidence: gap < 4 ? 'low' : gap < 9 ? 'medium' : 'high', agree: tech.lean === news.lean,
      summary: tr(
        `Technicals are ${leanWord(tech.lean)}, the news is ${leanWord(news.lean)}. Weighted by how often each has been right on ${c.symbol}, the overall view for the next 5 sessions is ${leanWord(lean)}.`,
        `技术面${leanWord(tech.lean)}，消息面${leanWord(news.lean)}。按两者过去在${name}上的命中率加权，未来 5 个交易日整体${leanWord(lean)}。`),
      change_view: lean === 'down'
        ? [tr(`A close back above MA20 (${ma20Text})`, `收盘重新站上 MA20（${ma20Text}）`), tr('The independent press and brokers both turning positive', '独立媒体与券商的态度同时转向正面')]
        : [tr(`A close below MA20 (${ma20Text})`, `收盘跌破 MA20（${ma20Text}）`), tr('The independent press turning negative', '独立财经媒体的态度转向负面')],
      risks: [tr('Earnings or a major event inside the 5 sessions can break past patterns.', '5 个交易日内若有财报或重大事件，历史规律可能失效。'),
        tr('Technical signals are right less often in a strong one-way market.', '单边行情中，技术信号的命中率会下降。')],
    },
    technical: { ...tech, signals: sig },
    news: { ...news, camps, articles, priced_in: priced },
    record: { hit_pct: 55, forecasts: 120, base_pct: 51, recent },
  }
}
