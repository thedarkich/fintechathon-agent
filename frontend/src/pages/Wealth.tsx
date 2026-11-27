import { useEffect, useState, type ReactNode } from "react"
import { createPortal } from 'react-dom'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import type { Fund, FundProfile, FundShelf, GoldOffer, HeldFund, Holding, InvestPlans, Portfolio, Product } from '../api/types'
import { useLang } from '../i18n'
import { LoadError, PageHead } from '../components/bits'
import { ChartSpec } from '../components/ChartSpec'
import { useChat } from '../lib/chat'
import { yuan } from '../lib/format'

const LEVEL: Record<number, [string, string]> = { 1: ['保守型 C1', 'Conservative C1'], 2: ['稳健型 C2', 'Cautious C2'], 3: ['平衡型 C3', 'Balanced C3'], 4: ['成长型 C4', 'Growth C4'], 5: ['进取型 C5', 'Aggressive C5'] }
const KIND: Record<string, [string, string]> = { money_market: ['货币基金', 'Money market'], bond: ['债券基金', 'Bond fund'], mixed: ['混合基金', 'Mixed fund'], equity: ['股票基金', 'Equity fund'], qdii: ['QDII 基金', 'QDII fund'], closed: ['封闭式理财', 'Closed-end'], deposit: ['定期存款', 'Fixed deposit'] }
const RISK_NAME: Record<number, [string, string]> = { 1: ['低风险', 'Low'], 2: ['中低风险', 'Low-medium'], 3: ['中风险', 'Medium'], 4: ['中高风险', 'Medium-high'], 5: ['高风险', 'High'] }
const risk = (level: number) => `var(--risk-${level})`

/** R1–R5 as a small chip with the level's colour, the same five colours everywhere on the page. */
function RiskTag({ level }: { level: number }) {
  const { tr } = useLang()
  return (
    <span className="risk-tag" title={tr(RISK_NAME[level][1], RISK_NAME[level][0])}>
      <i aria-hidden style={{ background: risk(level) }} />R{level}
      <span className="sr-only">{tr(` ${RISK_NAME[level][1]} risk`, ` ${RISK_NAME[level][0]}`)}</span>
    </span>
  )
}

const signed = (fen: number) => `${fen > 0 ? '+' : fen < 0 ? '−' : ''}${yuan(Math.abs(fen))}`
const tone = (fen: number) => (fen < 0 ? 'text-cinnabar' : fen > 0 ? 'text-jade' : 'text-ink2')
const pctOf = (gain: number, value: number) => (value - gain ? (gain / (value - gain)) * 100 : 0)
const signedPct = (p: number) => `${p > 0 ? '+' : p < 0 ? '−' : ''}${Math.abs(p).toFixed(2)}%`

function Figure({ label, value, sub, to }: { label: string; value: ReactNode; sub?: ReactNode; to?: string }) {
  const body = <>
    <span className="flex items-center gap-1"><span className="inv-label min-w-0">{label}</span>{to && <span aria-hidden className="ml-auto text-ink2">→</span>}</span>
    <span className="num mt-1 block text-lg font-semibold">{value}</span>
    {sub && <span className="num mt-0.5 block text-xs">{sub}</span>}
  </>
  return to ? <Link to={to} className="inv-figure hover:bg-[var(--inv-wash)]">{body}</Link> : <div className="inv-figure">{body}</div>
}

/** Everything invested, in one panel: the bank's own products and the shares at the partner broker. They stay two
 * accounts (a bank in China may not trade shares itself), so the panel shows one total, where each part sits, and
 * how the whole is split by risk level. */
function Summary({ p }: { p: Portfolio }) {
  const { tr } = useLang()
  const higher = p.by_risk.filter((r) => r.level >= 4).reduce((sum, r) => sum + r.value_fen, 0)
  const split = p.by_risk.map((r) => `R${r.level} ${r.pct}%`).join(tr(', ', '，'))
  return (
    <section aria-labelledby="inv-total" className="inv-panel min-w-0 lg:col-span-2">
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div className="min-w-0">
          <h2 id="inv-total" className="inv-label">{tr('Total invested · at the latest prices', '投资总市值 · 按最新价格')}</h2>
          <p className="num mt-1 text-[34px] font-bold leading-tight tracking-tight max-sm:text-[28px]">{yuan(p.value_fen)}</p>
        </div>
        <dl className="flex gap-6 text-right">
          <div><dt className="inv-label">{tr('Total gain', '累计收益')}</dt><dd className={`num mt-1 text-lg font-semibold ${tone(p.gain_fen)}`}>{signed(p.gain_fen)}</dd></div>
          <div><dt className="inv-label">{tr('Return', '收益率')}</dt><dd className={`num mt-1 text-lg font-semibold ${tone(p.gain_fen)}`}>{signedPct(pctOf(p.gain_fen, p.value_fen))}</dd></div>
        </dl>
      </div>

      <div className="inv-figures mt-5">
        <Figure to="/wealth?tab=bank" label={tr(`Through the bank · ${p.products.count + (p.funds?.count ?? 0)}`, `银行渠道 · ${p.products.count + (p.funds?.count ?? 0)} 只`)}
          value={yuan(p.products.value_fen + (p.funds?.value_fen ?? 0))}
          sub={<span className={tone(p.products.gain_fen + (p.funds?.gain_fen ?? 0))}>{signed(p.products.gain_fen + (p.funds?.gain_fen ?? 0))}</span>} />
        <Figure to="/wealth?tab=funds" label={tr(`Partner broker · ${p.shares.count}`, `合作券商 · ${p.shares.count} 只`)} value={yuan(p.shares.value_fen)}
          sub={p.shares.count ? <span className={tone(p.shares.gain_fen)}>{signed(p.shares.gain_fen)}</span> : <span className="text-ink2">{tr('Shares and ETFs, real prices', '股票与场内基金 · 真实行情')}</span>} />
        <Figure to="/wealth?tab=gold" label={tr(`Gold · ${p.gold.grams} g`, `黄金 · ${p.gold.grams} 克`)} value={yuan(p.gold.value_fen)}
          sub={p.gold.count ? <span className={tone(p.gold.gain_fen)}>{signed(p.gold.gain_fen)}</span> : <span className="text-ink2">{tr('At the buy-back price', '按回购价计')}</span>} />
        <Figure label={tr('Medium-high risk and above', '中高风险及以上')} value={p.value_fen ? `${((higher / p.value_fen) * 100).toFixed(1)}%` : '—'}
          sub={<span className="text-ink2">{tr('R4–R5 of the total', 'R4–R5 占总市值')}</span>} />
      </div>

      {p.value_fen > 0 && <div className="mt-5">
        <div className="inv-label mb-2">{tr('By risk level', '风险等级分布')}</div>
        <div className="flex h-2.5 gap-0.5 overflow-hidden rounded-full" role="img" aria-label={tr(`By risk level: ${split}`, `按风险等级：${split}`)}>
          {p.by_risk.map((r) => <span key={r.level} style={{ width: `${(r.value_fen / p.value_fen) * 100}%`, background: risk(r.level) }} />)}
        </div>
        <ul className="mt-2 text-sm" aria-hidden>
          {p.by_risk.map((r) => (
            <li key={r.level} className="flex items-center gap-2 whitespace-nowrap border-b border-[var(--inv-rule)] py-1.5 last:border-0">
              <i className="h-2.5 w-2.5 shrink-0 rounded-[3px]" style={{ background: risk(r.level) }} />
              <span className="min-w-0 flex-1 text-ink2"><b className="font-semibold text-ink">R{r.level}</b> {tr(RISK_NAME[r.level][1], RISK_NAME[r.level][0])}</span>
              <span className="num">{yuan(r.value_fen)}</span><span className="num w-14 text-right text-ink2">{r.pct}%</span>
            </li>
          ))}
        </ul>
      </div>}
      {p.above_profile_fen > 0 && p.profile_level && (
        <p className="inv-warn mt-4">{tr(`${yuan(p.above_profile_fen)} is riskier than your profile (C${p.profile_level}).`, `其中 ${yuan(p.above_profile_fen)} 的风险等级高于你的测评（C${p.profile_level}）。`)}</p>
      )}
      {p.shares.unpriced > 0 && <p className="mt-2 text-xs text-ink2">{tr(`${p.shares.unpriced} holding(s) have no price right now and aren't counted.`, `${p.shares.unpriced} 只暂无行情，未计入。`)}</p>}
    </section>
  )
}

/** The customer's risk profile as the bank's suitability rule reads it: which of R1–R5 they may buy. */
function Suitability({ profile, onRedo, busy }: { profile: { level: number; assessed_at: string } | null; onRedo: () => void; busy: boolean }) {
  const { tr, lang } = useLang()
  const level = profile?.level ?? 0
  const assessed = profile?.assessed_at.slice(0, 10)
  const until = assessed ? `${Number(assessed.slice(0, 4)) + 1}${assessed.slice(4)}` : null
  return (
    <section aria-labelledby="inv-fit" className="inv-panel flex min-w-0 flex-col">
      <div className="flex items-start justify-between gap-3">
        <h2 id="inv-fit" className="inv-label">{tr('Risk profile', '风险承受能力')}</h2>
        <button type="button" className="text-sm font-semibold text-[var(--inv)] underline-offset-4 hover:underline" disabled={busy} onClick={onRedo}>{tr('Redo the questionnaire', '重新测评')}</button>
      </div>
      <p className="mt-1 text-[26px] font-bold leading-tight">{profile ? LEVEL[level][lang === 'zh' ? 0 : 1] : tr('Not assessed', '未测评')}</p>
      {assessed && <p className="num mt-1 text-xs text-ink2">{tr(`Assessed ${assessed} · valid until ${until}`, `${assessed} 测评 · 有效期至 ${until}`)}</p>}
      <ol className="mt-5 grid grid-cols-5 gap-1" aria-label={tr(`You may buy up to R${level}`, `可购买 R${level} 及以下`)}>
        {[1, 2, 3, 4, 5].map((r) => (
          <li key={r} className="text-center">
            <span className={`block h-2 rounded-full ${r <= level ? '' : 'opacity-25'}`} style={{ background: risk(r) }} />
            <span className={`mt-1.5 block text-xs font-semibold ${r <= level ? 'text-ink' : 'text-ink-off'}`}>R{r}</span>
          </li>
        ))}
      </ol>
      <p className="mt-3 text-sm leading-relaxed text-ink2">
        {level ? tr(`You may buy products up to R${level}. A single share is R4, an index fund R3; anything above is refused.`,
          `可购买 R${level} 及以下的产品。单只股票为 R4，指数基金为 R3；超出等级的，银行会拒绝。`)
          : tr('Take the questionnaire before buying.', '购买前请先完成风险测评。')}
      </p>
      <p className="mt-auto pt-4 text-xs text-ink2">{tr('Matched by the bank’s rules, not by the AI.', '由银行规则匹配，不由 AI 判断。')}</p>
    </section>
  )
}

/** A row of a table on wide screens; on a phone the same cells stack, each with its own label. */
function Cell({ label, children, className = '', lg = false }: { label: string; children: ReactNode; className?: string; lg?: boolean }) {
  return <div className={`min-w-0 ${className}`}><span className={`inv-label ${lg ? 'lg:hidden' : 'md:hidden'}`}>{label}</span>{children}</div>
}

function Holdings({ items, products, busy, ask }: { items: Holding[]; products: Product[]; busy: boolean; ask: (t: string) => void }) {
  const { tr, lang } = useLang()
  const term = (h: Holding) => {
    if (h.matures_on) {
      const days = Math.ceil((new Date(h.matures_on).getTime() - Date.now()) / 86_400_000)
      return tr(`matures ${h.matures_on}${days > 0 ? ` · ${days} days` : ''}`, `${h.matures_on} 到期${days > 0 ? ` · 剩 ${days} 天` : ''}`)
    }
    const p = products.find((x) => x.code === h.code)
    return p ? tr(`redeem T+${p.redeem_days}`, `T+${p.redeem_days} 赎回到账`) : '—'
  }
  const cols = 'md:grid-cols-[minmax(0,2.2fr)_64px_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1.1fr)_minmax(0,1.3fr)_88px]'
  return (
    <section id="holdings" aria-labelledby="inv-holdings" className="scroll-mt-6">
      <h2 id="inv-holdings" className="section-title mb-3">{tr('Bank products you hold', '理财持仓')}</h2>
      {!items.length ? <p className="inv-table px-4 py-4 text-sm text-ink2">{tr('No holdings.', '没有持仓。')}</p> : (
        <div className="inv-table">
          <div className={`inv-thead hidden md:grid ${cols}`}>
            <span>{tr('Product', '产品')}</span><span>{tr('Risk', '风险')}</span><span className="text-right">{tr('Principal', '本金')}</span>
            <span className="text-right">{tr('Value', '市值')}</span><span className="text-right">{tr('Gain', '累计收益')}</span><span>{tr('Term', '期限')}</span><span />
          </div>
          {items.map((h) => (
            <div key={h.code} className={`inv-row grid grid-cols-2 gap-x-4 gap-y-2 ${cols}`}>
              <div className="col-span-2 min-w-0 md:col-span-1">
                <p className="font-semibold">{h.name}</p>
                <p className="num text-xs text-ink2">{h.kind ? (KIND[h.kind] ?? [h.kind, h.kind])[lang === 'zh' ? 0 : 1] : ''} · {tr(`since ${h.since}`, `${h.since} 起`)}</p>
              </div>
              <Cell label={tr('Risk', '风险')}><RiskTag level={h.risk_level} /></Cell>
              <Cell label={tr('Principal', '本金')} className="md:text-right"><p className="num">{yuan(h.principal_fen)}</p></Cell>
              <Cell label={tr('Value', '市值')} className="md:text-right"><p className="num font-semibold">{yuan(h.value_fen)}</p></Cell>
              <Cell label={tr('Gain', '累计收益')} className="md:text-right">
                <p className={`num font-semibold ${tone(h.gain_fen)}`}>{signed(h.gain_fen)}</p>
                <p className={`num text-xs ${tone(h.gain_fen)}`}>{signedPct(h.return_pct)}</p>
              </Cell>
              <Cell label={tr('Term', '期限')}><p className="text-sm text-ink2">{term(h)}</p></Cell>
              <div className="col-span-2 flex md:col-span-1 md:justify-end">
                <button type="button" className="btn btn-line min-h-9 px-4 text-sm" disabled={busy} onClick={() => ask(tr(`Redeem 1000 from ${h.name}`, `赎回${h.name}1000元`))}>{tr('Redeem', '赎回')}</button>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  )
}

function Shelf({ items, busy, ask }: { items: Product[]; busy: boolean; ask: (t: string) => void }) {
  const { tr, lang } = useLang()
  const pct = (bp: number) => `${(bp / 100).toFixed(2)}%`
  // products ticked for a side-by-side comparison
  const [picked, setPicked] = useState<string[]>([])
  const pick = (name: string) => setPicked((all) => all.includes(name) ? all.filter((n) => n !== name) : [...all, name].slice(-4))
  const measure = (p: Product): [string, string] => p.kind === 'deposit' ? [pct(p.yield_bp), tr('a year · deposit insurance', '年利率 · 存款保险保障')]
    : p.kind === 'closed' ? [pct(p.yield_bp), tr('benchmark, not a promise', '业绩比较基准，非承诺')]
    : p.yield_bp ? [pct(p.yield_bp), tr('7-day annualised', '七日年化')] : [pct(p.return_1y_bp), tr('past year', '近一年')]
  const liquidity = (p: Product) => p.lock_days ? tr(`locked ${Math.round(p.lock_days / 365)} year`, `封闭 ${Math.round(p.lock_days / 365)} 年`)
    : p.redeem_days === 0 ? tr('any day', '随时赎回') : tr(`T+${p.redeem_days}`, `T+${p.redeem_days} 到账`)
  const cols = 'md:grid-cols-[28px_minmax(0,2.2fr)_64px_minmax(0,1.3fr)_minmax(0,0.9fr)_minmax(0,1fr)_minmax(0,0.9fr)_112px]'
  return (
    <section aria-labelledby="inv-shelf" className="mt-8">
      <div className="mb-3 flex min-h-10 flex-wrap items-center justify-between gap-2">
        <h2 id="inv-shelf" className="section-title">{tr('Products', '产品')}</h2>
        <button type="button" className="btn btn-line px-4 text-sm" disabled={busy || picked.length < 2}
          onClick={() => { ask(tr(`Compare ${picked.join(' and ')}`, `对比${picked.join('和')}`)); setPicked([]) }}>
          {picked.length < 2 ? tr('Tick two to compare', '勾选两个来对比') : tr(`Compare ${picked.length}`, `对比所选（${picked.length}）`)}</button>
      </div>
      <div className="inv-table">
        <div className={`inv-thead hidden md:grid ${cols}`}>
          <span /><span>{tr('Product', '产品')}</span><span>{tr('Risk', '风险')}</span><span className="text-right">{tr('Return', '收益指标')}</span>
          <span className="text-right">{tr('Max drawdown', '最大回撤')}</span><span>{tr('Liquidity', '流动性')}</span><span className="text-right">{tr('From', '起购')}</span><span />
        </div>
        {items.map((p) => {
          const [value, what] = measure(p)
          return (
            <div key={p.code} className={`inv-row grid grid-cols-2 gap-x-4 gap-y-2 ${cols} ${p.suitable ? '' : 'inv-row-off'}`}>
              <div className="col-span-2 flex min-w-0 items-start gap-3 md:contents">
                <input type="checkbox" className="mt-1 h-4 w-4 shrink-0 accent-[var(--inv)]" checked={picked.includes(p.name)} onChange={() => pick(p.name)}
                  aria-label={tr(`Compare ${p.name}`, `对比 ${p.name}`)} />
                <div className="min-w-0">
                  <p className="font-semibold">{p.name}</p>
                  <p className="text-xs text-ink2">{(KIND[p.kind] ?? [p.kind, p.kind])[lang === 'zh' ? 0 : 1]}</p>
                </div>
              </div>
              <Cell label={tr('Risk', '风险')}><RiskTag level={p.risk_level} /></Cell>
              <Cell label={tr('Return', '收益指标')} className="md:text-right"><p className="num font-semibold">{value}</p><p className="text-xs text-ink2">{what}</p></Cell>
              <Cell label={tr('Max drawdown', '最大回撤')} className="md:text-right"><p className="num">{p.max_drawdown_bp ? `−${pct(p.max_drawdown_bp)}` : '—'}</p></Cell>
              <Cell label={tr('Liquidity', '流动性')}><p className="text-sm">{liquidity(p)}</p></Cell>
              <Cell label={tr('From', '起购')} className="md:text-right"><p className="num text-sm">{yuan(p.min_fen)}</p></Cell>
              <div className="col-span-2 flex md:col-span-1 md:justify-end">
                {p.suitable
                  ? <button type="button" className="btn btn-ink min-h-9 px-4 text-sm" disabled={busy} onClick={() => ask(tr(`Buy 5000 of ${p.name}`, `申购${p.name}5000元`))}>{tr('Buy', '申购')}</button>
                  : <span className="inv-locked">{tr('Above your level', '超出你的等级')}</span>}
              </div>
            </div>
          )
        })}
      </div>
      <p className="mt-3 text-xs leading-relaxed text-ink2">{tr('Investments are not deposits and carry risk; past returns and benchmarks do not promise future returns. Simulated products, not investment advice.',
        '理财非存款、产品有风险、投资须谨慎；过往业绩及业绩比较基准不代表未来收益。模拟产品，不构成投资建议。')}</p>
    </section>
  )
}

/** A market price's colour: in Chinese a rise is red and a fall green (涨红跌绿), in English the other way round. */
function moveTone(pct: number, lang: string) {
  if (!pct) return 'text-ink2'
  return (pct > 0) === (lang === 'zh') ? 'text-cinnabar' : 'text-jade'
}

/** Gold, bought from the institution the customer chooses: the real price, every institution's own buying and
 * buy-back price side by side, and what the customer holds with each. */
function Gold({ busy, ask }: { busy: boolean; ask: (t: string) => void }) {
  const { tr, lang } = useLang()
  const g = useQuery({ queryKey: ['gold', lang], queryFn: () => api.gold(lang), refetchInterval: 30_000 })
  const d = g.data
  if (!d?.quote) return null
  const q = d.quote
  const line = d.chart ? { ...d.chart, big: null, note: null, parts: d.chart.parts.filter((x) => x.type === 'line') } : null
  const buyAsk = (o: GoldOffer) => o.code === 'etf' ? tr('Buy 100 units of the gold ETF', '买100股黄金ETF')
    : o.code === 'bank' ? tr('Buy 10 g of gold in the gold account', '在中联积存金买10克黄金') : tr('Buy a 10 g gold bar', '买10克金条')
  const cols = 'md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_64px_minmax(0,0.8fr)_minmax(0,1.6fr)_88px]'
  return (
    <section aria-labelledby="inv-gold">
      <div className="mb-3 flex min-h-10 flex-wrap items-end justify-between gap-2">
        <h2 id="inv-gold" className="section-title">{tr('Gold', '黄金')}</h2>
        <span className="text-sm text-ink2">{tr('Choose who you buy from: each quotes its own price', '选择在哪家买：各家报价不同')}</span>
      </div>
      <div className="grid gap-4 max-sm:gap-3">
        <div className="inv-panel grid min-w-0 gap-x-8 gap-y-3 md:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
          <div className="min-w-0">
          <span className="inv-label">{tr('Reference price · yuan a gram', '参考金价 · 元/克')}</span>
          <div className="mt-1 flex flex-wrap items-baseline gap-x-3">
            <span className="num text-[30px] font-bold leading-tight">¥{q.cny_g.toFixed(2)}</span>
            <span className={`num text-base font-semibold ${moveTone(q.change_pct, lang)}`}>{q.change_pct > 0 ? '+' : ''}{q.change_pct.toFixed(2)}%</span>
          </div>
          <p className="num mt-1 text-xs text-ink2">{tr(`London $${q.usd_oz.toFixed(2)}/oz · rate ${q.fx.toFixed(4)} · ${q.open ? 'trading' : 'closed, last price'}`,
            `伦敦金 $${q.usd_oz.toFixed(2)}/盎司 · 汇率 ${q.fx.toFixed(4)} · ${q.open ? '交易中' : '休市 · 最近价格'}`)}</p>
          <p className="mt-3 text-xs leading-relaxed text-ink2">{tr(`Tencent · London spot${q.checked ? ', checked against COMEX gold' : ''} · ${q.time}`, `腾讯财经 · 伦敦金现货${q.checked ? ' · 已与 COMEX 黄金核对' : ''} · ${q.time}`)}</p>
          </div>
          {line && line.parts.length > 0 && <div className="min-w-0"><ChartSpec spec={line} /></div>}
        </div>
        <div className="inv-table min-w-0">
          <div className={`inv-thead hidden md:grid ${cols}`}>
            <span>{tr('Institution', '机构')}</span><span className="text-right">{tr('Buy', '买入价')}</span><span className="text-right">{tr('Buy-back', '回购价')}</span>
            <span className="text-right">{tr('Spread', '点差')}</span><span className="text-right">{tr('From', '起购')}</span><span>{tr('Physical gold', '实物')}</span><span />
          </div>
          {d.offers.map((o) => {
            const unit = o.kind === 'etf' ? tr('/unit', '/份') : tr('/g', '/克')
            const digits = o.kind === 'etf' ? 3 : 2
            return (
              <div key={o.code} className={`inv-row grid grid-cols-2 gap-x-4 gap-y-2 ${cols}`}>
                <div className="col-span-2 min-w-0 md:col-span-1">
                  <p className="font-semibold">{o.name}</p>
                  <p className="text-xs text-ink2">{o.note}</p>
                </div>
                <Cell label={tr('Buy', '买入价')} className="md:text-right"><p className="num font-semibold">¥{o.buy.toFixed(digits)}<span className="text-xs font-normal text-ink2">{unit}</span></p></Cell>
                <Cell label={tr('Buy-back', '回购价')} className="md:text-right"><p className="num">{o.kind === 'etf' ? tr('market price', '按市价卖出') : `¥${o.sell.toFixed(digits)}`}</p></Cell>
                <Cell label={tr('Spread', '点差')} className="md:text-right"><p className="num text-sm">{o.spread_pct.toFixed(2)}%</p></Cell>
                <Cell label={tr('From', '起购')} className="md:text-right"><p className="num text-sm">{o.kind === 'etf' ? tr(`${o.lot} units`, `${o.lot} 份`) : o.kind === 'bar' ? tr(`${o.min_g} g bar`, `${o.min_g} 克/根`) : tr(`${o.min_g} g`, `${o.min_g} 克`)}</p></Cell>
                <Cell label={tr('Physical gold', '实物')}><p className="text-sm text-ink2">{o.physical}</p></Cell>
                <div className="col-span-2 flex md:col-span-1 md:justify-end">
                  <button type="button" className="btn btn-ink min-h-9 px-4 text-sm" disabled={busy} onClick={() => ask(buyAsk(o))}>{tr('Buy', '买入')}</button>
                </div>
              </div>
            )
          })}
        </div>
      </div>
      {d.held.items.length > 0 && (
        <div className="inv-table mt-4">
          {d.held.items.map((h) => (
            <div key={h.provider} className="inv-row grid grid-cols-2 items-center gap-x-4 gap-y-2 md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)_88px]">
              <div className="col-span-2 min-w-0 md:col-span-1">
                <p className="font-semibold">{lang === 'zh' ? h.name : h.name_en}</p>
                <p className="num text-xs text-ink2">{tr(`since ${h.since}`, `${h.since} 起`)}</p>
              </div>
              <Cell label={tr('Held', '持有')}><p className="num font-semibold">{tr(`${h.grams} g`, `${h.grams} 克`)}</p></Cell>
              <Cell label={tr('Value at buy-back', '按回购价')} className="md:text-right"><p className="num">{h.value_fen != null ? yuan(h.value_fen) : '—'}</p></Cell>
              <Cell label={tr('Gain', '累计收益')} className="md:text-right"><p className={`num font-semibold ${tone(h.gain_fen ?? 0)}`}>{h.gain_fen != null ? signed(h.gain_fen) : '—'}</p></Cell>
              <div className="col-span-2 flex md:col-span-1 md:justify-end">
                <button type="button" className="btn btn-line min-h-9 px-4 text-sm" disabled={busy} onClick={() => ask(tr(`Sell my ${h.name_en} gold`, `卖出${h.name}的黄金${h.grams}克`))}>{tr('Sell', '卖出')}</button>
              </div>
            </div>
          ))}
        </div>
      )}
      <p className="mt-3 text-xs leading-relaxed text-ink2">{tr('The gold price moves and you can lose money; gold is not a deposit and has no deposit insurance. The price is real; the partner jeweller and the money are the demo’s.',
        '黄金价格会波动，可能亏损；黄金不是存款，不受存款保险保障。金价为真实数据，合作金店与资金为演示。')}</p>
    </section>
  )
}

const pctText = (v: number | null) => (v === null ? '—' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(2)}%`)

/** What a monthly plan asks for: ¥1,000, or enough for one lot of a fund that costs more (a bond ETF is ¥14,000 a lot). */
const monthly = (f: Fund) => Math.max(1000, Math.ceil(((f.lot_fen ?? 0) + 500) / 100_000) * 1000)

/** 定投: the customer's monthly plans, what each has bought and what that is worth now. */
function Plans({ p, busy, ask }: { p: InvestPlans; busy: boolean; ask: (t: string) => void }) {
  const { tr } = useLang()
  if (!p.items.length) return null
  const cols = 'md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1.1fr)_minmax(0,1.1fr)_max-content]'
  const status = { active: tr('Active', '进行中'), paused: tr('Paused', '已暂停'), stopped: tr('Stopped', '已停止') }
  const date = (iso: string) => tr(iso.slice(5).replace('-', '/'), `${Number(iso.slice(5, 7))}月${Number(iso.slice(8, 10))}日`)
  return (
    <section aria-labelledby="inv-plans" className="mt-8 first:mt-0">
      <div className="mb-3 flex min-h-10 flex-wrap items-end justify-between gap-2">
        <h2 id="inv-plans" className="section-title">{tr('Regular investments', '我的定投')}</h2>
        <span className="num text-sm text-ink2">{tr(`${yuan(p.monthly_fen)} a month · ${yuan(p.invested_fen)} in so far`, `每月共 ${yuan(p.monthly_fen)} · 累计投入 ${yuan(p.invested_fen)}`)}</span>
      </div>
      <div className="inv-table">
        <div className={`inv-thead hidden md:grid ${cols}`}>
          <span>{tr('Fund', '基金')}</span><span className="text-right">{tr('Each month', '每期')}</span><span>{tr('Next', '下一期')}</span>
          <span className="text-right">{tr('Bought', '已投')}</span><span className="text-right">{tr('Worth now', '现值')}</span><span />
        </div>
        {p.items.map((i) => (
          <div key={i.id} className={`inv-row grid grid-cols-2 gap-x-4 gap-y-2 ${cols} ${i.status === 'active' ? '' : 'inv-row-off'}`}>
            <div className="col-span-2 min-w-0 md:col-span-1">
              <p className="font-semibold">{i.name}</p>
              <p className="text-xs text-ink2">{i.symbol} · {i.manager}{i.risk ? ` · R${i.risk}` : ''}{i.channel_name ? ` · ${i.channel_name}` : ''}</p>
            </div>
            <Cell label={tr('Each month', '每期')} className="md:text-right"><p className="num font-semibold">{yuan(i.amount_fen)}</p><p className="text-xs text-ink2">{tr(`day ${i.day}`, `每月 ${i.day} 日`)}</p></Cell>
            <Cell label={tr('Next', '下一期')}><p className="num text-sm">{i.status === 'active' ? date(i.next_on) : status[i.status]}</p>
              {i.last_note && i.last_note !== 'bought' && <p className="text-xs text-[var(--amber-ink)]">{tr('last month skipped', '上一期未扣款')}</p>}</Cell>
            <Cell label={tr('Bought', '已投')} className="md:text-right"><p className="num">{yuan(i.invested_fen)}</p><p className="num text-xs text-ink2">{tr(`${i.runs} months · ${Number(i.units.toFixed(2))} units`, `${i.runs} 期 · ${Number(i.units.toFixed(2))} 份`)}</p></Cell>
            <Cell label={tr('Worth now', '现值')} className="md:text-right">
              <p className="num font-semibold">{i.value_fen !== null && i.runs ? yuan(i.value_fen) : '—'}</p>
              {i.gain_fen !== null && <p className={`num text-xs ${tone(i.gain_fen)}`}>{signed(i.gain_fen)}</p>}
            </Cell>
            <div className="col-span-2 flex gap-2 md:col-span-1 md:justify-end">
              {i.status === 'active'
                ? <button type="button" className="btn btn-line min-h-9 px-3 text-sm" disabled={busy} onClick={() => ask(tr(`Pause the regular investment in ${i.symbol}`, `暂停${i.name}的定投`))}>{tr('Pause', '暂停')}</button>
                : <button type="button" className="btn btn-ink min-h-9 px-3 text-sm" disabled={busy} onClick={() => ask(tr(`Resume the regular investment in ${i.symbol}`, `恢复${i.name}的定投`))}>{tr('Resume', '恢复')}</button>}
              <button type="button" className="btn btn-line min-h-9 px-3 text-sm" disabled={busy} onClick={() => ask(tr(`Stop the regular investment in ${i.symbol}`, `停止${i.name}的定投`))}>{tr('Stop', '停止')}</button>
            </div>
          </div>
        ))}
      </div>
      <p className="mt-3 text-xs leading-relaxed text-ink2">{tr('Before each purchase the bank checks your risk level and a confirmed price again, buys whole lots for up to the amount and tells you; a month it can’t buy is skipped and told.',
        '每期扣款前，银行会再查一次你的风险等级和经核对的价格，按整手买入、不超过每期金额，并通知你；买不了的那个月会跳过并告诉你。')}</p>
    </section>
  )
}

/** The fund shelf: listed funds from many fund companies, filtered by company or by what they hold. Every figure is the
 * bank's, from real prices; buying and 定投 both go through the assistant's card. */
function Funds({ d, busy, ask }: { d: FundShelf; busy: boolean; ask: (t: string) => void }) {
  const { tr, lang } = useLang()
  const [manager, setManager] = useState<string | null>(null)
  const [group, setGroup] = useState<string | null>(null)
  const [fits, setFits] = useState(false)
  const [pick, setPick] = useState<{ f: Fund; mode: 'buy' | 'plan' } | null>(null)
  const rows = d.items.filter((f) => (!manager || f.manager === manager) && (!group || f.group === group) && (!fits || f.suitable))
  const cols = 'lg:grid-cols-[minmax(0,2.1fr)_minmax(0,0.9fr)_56px_minmax(0,1fr)_minmax(0,0.8fr)_minmax(0,0.9fr)_minmax(0,0.9fr)_max-content]'
  const chip = (on: boolean, label: string, click: () => void, n?: number) => (
    <button type="button" className="inv-chip" aria-pressed={on} onClick={click}>{label}{n !== undefined && <span className="n">{n}</span>}</button>
  )
  return (
    <section aria-labelledby="inv-funds" className="mt-8 first:mt-0">
      <div className="mb-3 flex min-h-10 flex-wrap items-end justify-between gap-2">
        <h2 id="inv-funds" className="section-title">{tr('Funds · by fund company', '基金 · 按基金公司')}</h2>
        <span className="text-sm text-ink2">{tr(`${d.items.length} listed funds from ${d.managers.length} companies · real prices`, `${d.managers.length} 家基金公司 · ${d.items.length} 只场内基金 · 真实行情`)}</span>
      </div>
      <div className="mb-2 flex flex-wrap gap-2" role="group" aria-label={tr('Fund company', '基金公司')}>
        {chip(!manager, tr('All companies', '全部公司'), () => setManager(null))}
        {d.managers.map((m) => <span key={m.code}>{chip(manager === m.code, m.name, () => setManager(manager === m.code ? null : m.code), m.count)}</span>)}
      </div>
      <div className="mb-3 flex flex-wrap items-center gap-2" role="group" aria-label={tr('Kind', '类型')}>
        {chip(!group, tr('All kinds', '全部类型'), () => setGroup(null))}
        {d.groups.map((g) => <span key={g.code}>{chip(group === g.code, g.name, () => setGroup(group === g.code ? null : g.code))}</span>)}
        <label className="ml-auto inline-flex min-h-9 items-center gap-2 text-sm">
          <input type="checkbox" className="h-4 w-4 accent-[var(--inv)]" checked={fits} onChange={() => setFits(!fits)} />
          {tr(`Only what fits ${d.level ? `C${d.level}` : 'me'}`, `只看适合我的${d.level ? `（C${d.level}）` : ''}`)}
        </label>
      </div>
      <div className="inv-table">
        <div className={`inv-thead hidden lg:grid ${cols}`}>
          <span>{tr('Fund', '基金')}</span><span>{tr('Kind', '类型')}</span><span>{tr('Risk', '风险')}</span>
          <span className="text-right">{tr('Price', '最新价')}</span><span className="text-right">{tr('3 months', '近3月')}</span>
          <span className="text-right">{tr('1 year', '近1年')}</span><span className="text-right">{tr('One lot', '一手约')}</span><span />
        </div>
        {!rows.length && <p className="px-5 py-4 text-sm text-ink2">{tr('No fund matches.', '没有符合条件的基金。')}</p>}
        {rows.map((f) => (
          <div key={f.symbol} className={`inv-row grid grid-cols-2 gap-x-4 gap-y-2 ${cols} ${f.suitable ? '' : 'inv-row-off'}`}>
            <div className="col-span-2 min-w-0 lg:col-span-1">
              <button type="button" className="text-left font-semibold hover:underline" onClick={() => setPick({ f, mode: 'buy' })}>{f.name}</button>
              <p className="text-xs text-ink2">{f.symbol} · {f.manager_name}</p>
            </div>
            <Cell lg label={tr('Kind', '类型')}><p className="text-sm">{f.group_name}</p></Cell>
            <Cell lg label={tr('Risk', '风险')}><RiskTag level={f.risk} /></Cell>
            <Cell lg label={tr('Price', '最新价')} className="lg:text-right">
              <p className="num font-semibold">{f.price_text}</p>
              <p className={`num text-xs ${moveTone(f.change_pct, lang)}`}>{pctText(f.change_pct)}</p>
            </Cell>
            <Cell lg label={tr('3 months', '近3月')} className="lg:text-right"><p className={`num ${moveTone(f.r3m ?? 0, lang)}`}>{pctText(f.r3m)}</p></Cell>
            <Cell lg label={tr('1 year', '近1年')} className="lg:text-right">
              <p className={`num ${moveTone(f.r1y ?? 0, lang)}`}>{pctText(f.r1y)}</p>
              {f.max_dd_1y !== null && <p className="num text-xs text-ink2">{tr(`max fall −${f.max_dd_1y.toFixed(1)}%`, `最大回撤 −${f.max_dd_1y.toFixed(1)}%`)}</p>}
            </Cell>
            <Cell lg label={tr('One lot', '一手约')} className="lg:text-right"><p className="num text-sm">{f.lot_fen ? yuan(f.lot_fen) : '—'}</p><p className="text-xs text-ink2">{tr(`${f.lot} units`, `${f.lot} 股`)}</p></Cell>
            <div className="col-span-2 flex gap-2 lg:col-span-1 lg:justify-end">
              {f.suitable ? <>
                <button type="button" className="btn btn-line min-h-9 whitespace-nowrap px-3 text-sm" disabled={busy} onClick={() => setPick({ f, mode: 'buy' })}>{tr('Buy', '买入')}</button>
                <button type="button" className="btn btn-ink min-h-9 whitespace-nowrap px-3 text-sm" disabled={busy} onClick={() => setPick({ f, mode: 'plan' })}>{tr('Monthly', '定投')}</button>
              </> : <span className="inv-locked">{tr('Above your level', '超出你的等级')}</span>}
            </div>
          </div>
        ))}
      </div>
      <p className="mt-3 text-xs leading-relaxed text-ink2">{d.note} {d.warning} {tr('The partner broker is simulated; the prices are real.', '合作券商为模拟，行情为真实数据。')}</p>
      {pick && <ChannelPicker f={pick.f} mode={pick.mode} note={d.bank_note ?? ''} busy={busy} close={() => setPick(null)}
        ask={(t) => { setPick(null); ask(t) }} />}
    </section>
  )
}

/** Where to buy one fund: the bank (场外, by amount) or the partner broker (场内, whole lots), side by side like the gold
 * institutions, each with its price, minimum, fees and how it settles. Choosing one asks the assistant, whose card the
 * customer confirms. */
function ChannelPicker({ f, mode, note, busy, close, ask }: { f: Fund; mode: 'buy' | 'plan'; note: string; busy: boolean; close: () => void; ask: (t: string) => void }) {
  const { tr } = useLang()
  useEffect(() => {
    const away = (e: KeyboardEvent) => { if (e.key === 'Escape') close() }
    window.addEventListener('keydown', away)
    return () => window.removeEventListener('keydown', away)
  }, [close])
  const go = (code: 'bank' | 'broker') => {
    if (mode === 'buy') ask(code === 'bank' ? tr(`Buy 1000 of ${f.symbol} through the bank`, `在银行代销买1000元${f.name_zh}`)
      : tr(`Buy ${f.lot} shares of ${f.symbol}`, `在券商买${f.lot}股${f.name_zh}`))
    else ask(code === 'bank' ? tr(`Invest 1000 a month in ${f.symbol} through the bank`, `每月定投1000元${f.name_zh}，银行代销`)
      : tr(`Invest ${monthly(f)} a month in ${f.symbol} through the broker`, `每月定投${monthly(f)}元${f.name_zh}，场内券商`))
  }
  const cols = 'md:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)_minmax(0,1.2fr)_minmax(0,1.3fr)_minmax(0,1.3fr)_max-content]'
  return createPortal(
    <div className="invest-page scope-wealth fixed inset-0 z-50 grid place-items-center bg-black/45 p-4" onClick={close}>
      <div role="dialog" aria-modal="true" aria-labelledby="channel-title" className="inv-panel max-h-[90dvh] w-full max-w-4xl overflow-y-auto" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="inv-label">{mode === 'buy' ? tr('Buy · choose where', '买入 · 选择在哪里买') : tr('Monthly investment · choose where', '定投 · 选择在哪里买')}</p>
            <h2 id="channel-title" className="mt-1 text-xl font-bold">{f.name} <span className="text-base font-medium text-ink2">{f.symbol} · {f.manager_name}</span></h2>
          </div>
          <button type="button" className="btn btn-line min-h-9 px-3 text-sm" onClick={close} autoFocus>{tr('Close', '关闭')}</button>
        </div>
        <FundFacts symbol={f.symbol} />
        <h3 className="inv-label mt-5">{mode === 'buy' ? tr('Where to buy', '在哪里买') : tr('Where to invest monthly', '在哪里定投')}</h3>
        <div className="inv-table mt-2">
          <div className={`inv-thead hidden md:grid ${cols}`}>
            <span>{tr('Where', '渠道')}</span><span className="text-right">{tr('Price', '价格')}</span><span>{tr('Minimum', '起购')}</span>
            <span>{tr('Fees', '费用')}</span><span>{mode === 'buy' ? tr('How it settles', '成交与确认') : tr('Each month', '定投方式')}</span><span />
          </div>
          {(f.channels ?? []).map((c) => (
            <div key={c.code} className={`inv-row grid grid-cols-2 gap-x-4 gap-y-2 ${cols}`}>
              <div className="col-span-2 min-w-0 md:col-span-1"><p className="font-semibold">{c.name}</p></div>
              <Cell label={tr('Price', '价格')} className="md:text-right"><p className="num font-semibold">{c.price}</p><p className="text-xs text-ink2">{c.price_note}</p></Cell>
              <Cell label={tr('Minimum', '起购')}><p className="text-sm">{c.min}</p></Cell>
              <Cell label={tr('Fees', '费用')}><p className="text-sm">{c.fee}</p><p className="text-xs text-ink2">{c.sell}</p></Cell>
              <Cell label={mode === 'buy' ? tr('How it settles', '成交与确认') : tr('Each month', '定投方式')}><p className="text-sm text-ink2">{mode === 'buy' ? c.settle : c.plan}</p></Cell>
              <div className="col-span-2 flex md:col-span-1 md:justify-end">
                <button type="button" className="btn btn-ink min-h-9 whitespace-nowrap px-4 text-sm" disabled={busy} onClick={() => go(c.code)}>{mode === 'buy' ? tr('Buy here', '在这里买') : tr('Invest here', '在这里定投')}</button>
              </div>
            </div>
          ))}
        </div>
        <p className="mt-3 text-xs leading-relaxed text-ink2">{note} {tr('The assistant then shows the order card; nothing is bought until you confirm it.', '选好后助手会给出订单卡片，确认前不会买入。')}</p>
      </div>
    </div>,
    document.body,
  )
}

/** One fund in full: what it follows, today's trading, its size on the exchange, its year and its three-month line.
 * Every figure is the source's or worked out by the bank from the real closes. */
function FundFacts({ symbol }: { symbol: string }) {
  const { tr, lang } = useLang()
  const zh = lang === 'zh'
  const q = useQuery({ queryKey: ['fund', symbol, lang], queryFn: () => api.fund(symbol, lang), refetchInterval: 30_000 })
  const p: FundProfile | undefined = q.data
  if (!p) return <div className="mt-4 h-40 animate-pulse rounded-box bg-paper2" />
  const px = (v: number | null) => (v === null ? '—' : `¥${v.toFixed(p.price < 10 ? 3 : 2)}`)
  const money = (wan: number | null) => {
    if (wan === null) return '—'
    if (zh) return wan >= 10_000 ? `${(wan / 10_000).toFixed(2)} 亿` : `${wan.toFixed(0)} 万`
    const y = wan * 10_000
    return y >= 1e9 ? `¥${(y / 1e9).toFixed(2)} bn` : `¥${(y / 1e6).toFixed(1)} m`
  }
  const size = (yi: number | null) => (yi === null ? '—' : zh ? `${yi.toLocaleString('zh-CN', { maximumFractionDigits: 1 })} 亿` : `¥${(yi / 10).toFixed(1)} bn`)
  const lots = (l: number | null) => (l === null ? '—' : zh ? `${(l / 10_000).toFixed(1)} 万手` : `${((l * 100) / 1e6).toFixed(1)}m units`)
  const line = p.chart ? { ...p.chart, big: null, note: null, parts: p.chart.parts.filter((x) => x.type === 'line') } : null
  const facts: [string, string, string?][] = [
    [tr('Open · previous close', '今开 · 昨收'), `${px(p.day_open)} · ${px(p.prev_close)}`],
    [tr('Day high · low', '最高 · 最低'), `${px(p.day_high)} · ${px(p.day_low)}`],
    [tr('Turnover · volume', '成交额 · 成交量'), money(p.turnover_wan), lots(p.volume_lots)],
    [tr('Turnover rate · range', '换手率 · 振幅'), `${p.turnover_rate === null ? '—' : p.turnover_rate.toFixed(2) + '%'} · ${p.amplitude === null ? '—' : p.amplitude.toFixed(2) + '%'}`],
    [tr('Size on the exchange', '场内规模'), size(p.size_yi), tr('units on issue × price', '场内份额 × 价格')],
    [tr('52-week range', '52周区间'), `${px(p.low_52w)} – ${px(p.high_52w)}`],
    [tr('1 month · 3 months · 1 year', '近1月 · 近3月 · 近1年'), `${pctText(p.r1m)} · ${pctText(p.r3m)} · ${pctText(p.r1y)}`, tr('closing prices, dividends not added', '按收盘价，未含分红')],
    [tr("Largest fall in a year · today's limits", '近一年最大回撤 · 涨跌停'), `${p.max_dd_1y === null ? '—' : '−' + p.max_dd_1y.toFixed(1) + '%'}`, `${px(p.limit_down)} – ${px(p.limit_up)}`],
  ]
  return (
    <div className="mt-4">
      <div className="grid gap-x-8 gap-y-3 md:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
        <div className="min-w-0">
          <div className="flex flex-wrap items-baseline gap-x-3">
            <span className="num text-[30px] font-bold leading-tight">{p.price_text}</span>
            <span className={`num text-base font-semibold ${moveTone(p.change_pct, lang)}`}>{pctText(p.change_pct)}</span>
          </div>
          <p className="mt-1 text-xs text-ink2">{p.at} · {p.open ? tr('trading', '交易中') : tr('closed, last price', '休市 · 最近价格')}</p>
          <dl className="mt-3 space-y-1.5 text-sm">
            <div className="flex gap-2"><dt className="w-20 shrink-0 text-ink2">{tr('Follows', '跟踪')}</dt><dd className="min-w-0">{p.tracks}</dd></div>
            <div className="flex gap-2"><dt className="w-20 shrink-0 text-ink2">{tr('Run by', '基金管理人')}</dt><dd className="min-w-0">{p.manager_name}</dd></div>
            <div className="flex gap-2"><dt className="w-20 shrink-0 text-ink2">{tr('Kind · risk', '类型 · 风险')}</dt><dd className="flex min-w-0 items-center gap-2">{p.group_name} · <RiskTag level={p.risk} /></dd></div>
          </dl>
          <p className="mt-3 text-xs text-ink2">{p.source}</p>
        </div>
        {line && line.parts.length > 0 && <div className="min-w-0"><ChartSpec spec={line} /></div>}
      </div>
      <div className="mt-4 grid grid-cols-2 gap-px overflow-hidden rounded-[14px] border border-[var(--inv-rule)] bg-[var(--inv-rule)] md:grid-cols-4">
        {facts.map(([label, value, sub]) => (
          <div key={label} className="min-w-0 bg-[var(--card)] px-3.5 py-2.5">
            <span className="inv-label">{label}</span>
            <span className="num mt-1 block text-sm font-semibold">{value}</span>
            {sub && <span className="num block text-xs text-ink2">{sub}</span>}
          </div>
        ))}
      </div>
      <Link to={`/markets?s=${p.symbol}`} className="mt-3 inline-flex min-h-9 items-center text-sm font-semibold text-[var(--inv)]">{tr('Candles and indicators →', 'K线与技术指标 →')}</Link>
    </div>
  )
}

/** The funds the customer holds, through each channel, with a way to sell. */
function MyFunds({ items, busy, ask }: { items: HeldFund[]; busy: boolean; ask: (t: string) => void }) {
  const { tr } = useLang()
  if (!items.length) return null
  const cols = 'md:grid-cols-[minmax(0,2fr)_minmax(0,1.2fr)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)_max-content]'
  const units = (u: number) => (Number.isInteger(u) ? u.toLocaleString() : u.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }))
  return (
    <section aria-labelledby="inv-myfunds">
      <h2 id="inv-myfunds" className="section-title mb-3">{tr('Funds you hold', '我持有的基金')}</h2>
      <div className="inv-table">
        <div className={`inv-thead hidden md:grid ${cols}`}>
          <span>{tr('Fund', '基金')}</span><span>{tr('Where', '渠道')}</span><span className="text-right">{tr('Units', '份额')}</span>
          <span className="text-right">{tr('Value', '市值')}</span><span className="text-right">{tr('Gain', '累计收益')}</span><span />
        </div>
        {items.map((h) => (
          <div key={`${h.symbol}-${h.channel}`} className={`inv-row grid grid-cols-2 gap-x-4 gap-y-2 ${cols}`}>
            <div className="col-span-2 min-w-0 md:col-span-1">
              <p className="font-semibold">{h.name}</p>
              <p className="text-xs text-ink2">{h.symbol} · {h.manager}{h.risk ? ` · R${h.risk}` : ''}</p>
            </div>
            <Cell label={tr('Where', '渠道')}><p className="text-sm">{h.channel === 'bank' ? tr('Bank · off-exchange', '银行代销 · 场外') : tr('Partner broker · on the exchange', '合作券商 · 场内')}</p></Cell>
            <Cell label={tr('Units', '份额')} className="md:text-right"><p className="num">{units(h.units)}</p></Cell>
            <Cell label={tr('Value', '市值')} className="md:text-right"><p className="num font-semibold">{h.value_fen !== null ? yuan(h.value_fen) : '—'}</p></Cell>
            <Cell label={tr('Gain', '累计收益')} className="md:text-right"><p className={`num font-semibold ${tone(h.gain_fen ?? 0)}`}>{h.gain_fen !== null ? signed(h.gain_fen) : '—'}</p></Cell>
            <div className="col-span-2 flex md:col-span-1 md:justify-end">
              <button type="button" className="btn btn-line min-h-9 whitespace-nowrap px-4 text-sm" disabled={busy}
                onClick={() => ask(h.channel === 'bank' ? tr(`Sell my ${h.symbol} through the bank`, `赎回银行代销的${h.name}`) : tr(`Sell my ${h.symbol} through the broker`, `卖掉${h.name}，场内券商`))}>
                {h.channel === 'bank' ? tr('Sell', '赎回') : tr('Sell', '卖出')}</button>
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}

type Tab = 'overview' | 'funds' | 'gold' | 'bank'

/** Card 03, wealth operations: everything invested, the customer's risk profile, what they hold and what they may buy. */
export default function Wealth() {
  const { tr, lang } = useLang()
  const { send, pending } = useChat()
  const wealth = useQuery({ queryKey: ['wealth', lang], queryFn: () => api.wealth(lang) })
  const shelf = useQuery({ queryKey: ['funds', lang], queryFn: () => api.funds(lang), refetchInterval: 30_000 })
  const d = wealth.data
  const ask = (text: string) => void send(text)
  const [params, setParams] = useSearchParams()
  const tabs: [Tab, string][] = [['overview', tr('Overview', '总览')], ['funds', tr('Funds', '基金')], ['gold', tr('Gold', '黄金')], ['bank', tr('Bank products', '银行理财')]]
  const tab = (tabs.find(([k]) => k === params.get('tab'))?.[0] ?? 'overview') as Tab
  const choose = (k: Tab) => setParams(k === 'overview' ? {} : { tab: k }, { replace: true })
  return (
    <main tabIndex={-1} className="page-content scope-wealth invest-page">
      <PageHead title={tr('Invest', '理财')}
        right={<div className="flex flex-wrap gap-2">
          <Link to="/markets" className="btn btn-line px-5">{tr('Markets', '行情')}</Link>
          <button type="button" className="btn btn-ink px-5" disabled={!!pending} onClick={() => ask(tr('Recommend a low-risk product', '推荐一个稳健的理财'))}>{tr('Get a suggestion', '让助手推荐')}</button>
        </div>} />
      <div role="tablist" aria-label={tr('Invest sections', '理财分类')} className="inv-tabs mb-5">
        {tabs.map(([k, label]) => (
          <button key={k} type="button" role="tab" id={`inv-tab-${k}`} aria-selected={tab === k} aria-controls="inv-tabpanel" onClick={() => choose(k)}>{label}</button>
        ))}
      </div>
      <div id="inv-tabpanel" role="tabpanel" aria-labelledby={`inv-tab-${tab}`}>
      {!d ? (wealth.isError ? <LoadError retry={() => void wealth.refetch()} /> : <div className="h-64 animate-pulse rounded-box bg-paper2" />) : <>
        {tab === 'overview' && <div className="grid gap-4 max-sm:gap-3 lg:grid-cols-3">
          <Summary p={d.portfolio} />
          <Suitability profile={d.profile} busy={!!pending} onRedo={() => ask(tr('Redo my risk assessment', '重新做风险测评'))} />
        </div>}
        {tab === 'funds' && (shelf.data ? <>
          <MyFunds items={shelf.data.held ?? []} busy={!!pending} ask={ask} />
          <Plans p={shelf.data.plans} busy={!!pending} ask={ask} />
          <Funds d={shelf.data} busy={!!pending} ask={ask} />
        </> : shelf.isError ? <LoadError retry={() => void shelf.refetch()} /> : <div className="h-64 animate-pulse rounded-box bg-paper2" />)}
        {tab === 'gold' && <Gold busy={!!pending} ask={ask} />}
        {tab === 'bank' && <>
          <Holdings items={d.holdings.items} products={d.products.items} busy={!!pending} ask={ask} />
          <Shelf items={d.products.items} busy={!!pending} ask={ask} />
        </>}
      </>}
      </div>
    </main>
  )
}
