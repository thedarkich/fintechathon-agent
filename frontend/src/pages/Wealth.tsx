import { ActionButton } from '../components/ActionButton'
import { useState, type ReactNode } from "react"
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import type { Fund, FundShelf, HeldFund, Holding, InvestPlans, Portfolio, Product } from '../api/types'
import { useLang } from '../i18n'
import { LoadError, PageHead } from '../components/bits'
import { SavingsSection } from '../components/Savings'
import { ChartSpec } from '../components/ChartSpec'
import { useChat } from '../lib/chat'
import { yuan } from '../lib/format'

const LEVEL: Record<number, [string, string]> = { 1: ['保守型 C1', 'Conservative C1'], 2: ['稳健型 C2', 'Cautious C2'], 3: ['平衡型 C3', 'Balanced C3'], 4: ['成长型 C4', 'Growth C4'], 5: ['进取型 C5', 'Aggressive C5'] }
const KIND: Record<string, [string, string]> = { money_market: ['货币基金', 'Money market'], bond: ['债券基金', 'Bond fund'], mixed: ['混合基金', 'Mixed fund'], equity: ['股票基金', 'Equity fund'], qdii: ['QDII 基金', 'QDII fund'], closed: ['封闭式理财', 'Closed-end'], deposit: ['定期存款', 'Fixed deposit'] }
const RISK_NAME: Record<number, [string, string]> = { 1: ['低风险', 'Low'], 2: ['中低风险', 'Low-medium'], 3: ['中风险', 'Medium'], 4: ['中高风险', 'Medium-high'], 5: ['高风险', 'High'] }
const risk = (level: number) => `var(--risk-${level})`

/** R1–R5 as a small chip with the level's colour, the same five colours everywhere on the page. */
export function RiskTag({ level }: { level: number }) {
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
export function Cell({ label, children, className = '', lg = false }: { label: string; children: ReactNode; className?: string; lg?: boolean }) {
  return <div className={`min-w-0 ${className}`}><span className={`inv-label ${lg ? 'lg:hidden' : 'md:hidden'}`}>{label}</span>{children}</div>
}

function Holdings({ items, products, busy }: { items: Holding[]; products: Product[]; busy: boolean; ask: (t: string) => void }) {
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
                <ActionButton action="wealth_redeem" args={{ product: h.code }} title={tr('Redeem · ', '赎回 · ') + h.name} disabled={busy}
                  className="btn btn-line min-h-9 px-4 text-sm" fields={[{ name: 'amount_yuan', label: tr('Amount (CNY)', '金额（元）'), type: 'number', min: 0.01, max: h.value_fen / 100, step: 0.01 }]}>{tr('Redeem', '赎回')}</ActionButton>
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
                  ? <ActionButton action="wealth_subscribe" args={{ product: p.code }} title={tr('Buy · ', '申购 · ') + p.name} disabled={busy}
                    description={p.description} className="btn btn-ink min-h-9 px-4 text-sm"
                    fields={[{ name: 'amount_yuan', label: tr('Amount (CNY)', '金额（元）'), type: 'number', min: p.min_fen / 100, step: 0.01 }]}>{tr('Buy', '申购')}</ActionButton>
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
export function moveTone(pct: number, lang: string) {
  if (!pct) return 'text-ink2'
  return (pct > 0) === (lang === 'zh') ? 'text-cinnabar' : 'text-jade'
}

/** Gold, bought from the institution the customer chooses: the real price, every institution's own buying and
 * buy-back price side by side, and what the customer holds with each. */
function Gold({ busy }: { busy: boolean; ask: (t: string) => void }) {
  const { tr, lang } = useLang()
  const g = useQuery({ queryKey: ['gold', lang], queryFn: () => api.gold(lang), refetchInterval: 30_000 })
  const d = g.data
  if (!d?.quote) return null
  const q = d.quote
  const line = d.chart ? { ...d.chart, big: null, note: null, parts: d.chart.parts.filter((x) => x.type === 'line') } : null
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
                  {o.code === 'etf' ? <Link className="btn btn-ink min-h-9 px-4 text-sm" to="/fund/518880?mode=buy">{tr('Buy', '买入')}</Link> :
                  <ActionButton action="gold_buy" args={{ provider: o.code }} title={o.name} disabled={busy} description={o.note}
                    className="btn btn-ink min-h-9 px-4 text-sm" fields={[{ name: 'grams', label: tr('Weight (grams)', '克数'), type: 'number', min: o.min_g ?? 1, step: o.step_g ?? 0.01 }]}>{tr('Buy', '买入')}</ActionButton>}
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
                <ActionButton action="gold_sell" args={{ provider: h.provider }} title={tr('Sell · ', '卖出 · ') + h.name} disabled={busy}
                  className="btn btn-line min-h-9 px-4 text-sm" fields={[{ name: 'grams', label: tr('Weight (grams)', '克数'), type: 'number', min: 0.01, max: h.grams, step: 0.01 }]}>{tr('Sell', '卖出')}</ActionButton>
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

export const pctText = (v: number | null) => (v === null ? '—' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(2)}%`)

/** What a monthly plan asks for: ¥1,000, or enough for one lot of a fund that costs more (a bond ETF is ¥14,000 a lot). */
export const monthly = (f: Fund) => Math.max(1000, Math.ceil(((f.lot_fen ?? 0) + 500) / 100_000) * 1000)

/** 定投: the customer's monthly plans, what each has bought and what that is worth now. */
export function Plans({ p, busy }: { p: InvestPlans; busy: boolean; ask: (t: string) => void }) {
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
              <Link to={`/fund/${i.symbol}`} className="font-semibold hover:underline">{i.name}</Link>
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
                ? <ActionButton action="invest_plan_change" args={{ symbol: i.symbol, mode: 'pause' }} title={tr('Pause monthly plan · ', '暂停定投 · ') + i.name} disabled={busy}
                  className="btn btn-line min-h-9 px-3 text-sm" description={tr('Monthly amount: ', '每期金额：') + yuan(i.amount_fen)}>{tr('Pause', '暂停')}</ActionButton>
                : <ActionButton action="invest_plan_change" args={{ symbol: i.symbol, mode: 'resume' }} title={tr('Resume monthly plan · ', '恢复定投 · ') + i.name} disabled={busy}
                  className="btn btn-line min-h-9 px-3 text-sm" description={tr('Monthly amount: ', '每期金额：') + yuan(i.amount_fen)}>{tr('Resume', '恢复')}</ActionButton>}
              <ActionButton action="invest_plan_change" args={{ symbol: i.symbol, mode: 'stop' }} title={tr('Stop monthly plan · ', '停止定投 · ') + i.name} disabled={busy}
                  className="btn btn-line min-h-9 px-3 text-sm" description={tr('Monthly amount: ', '每期金额：') + yuan(i.amount_fen)}>{tr('Stop', '停止')}</ActionButton>
            </div>
          </div>
        ))}
      </div>
      <p className="mt-3 text-xs leading-relaxed text-ink2">{tr('Before each purchase the bank rechecks your risk level and the price. Bank plans buy by amount; broker plans buy whole lots within your budget. If a purchase cannot go ahead, it is skipped and you are notified.',
        '每期扣款前，银行会重新检查风险等级和价格。银行渠道按金额申购，券商渠道在预算内按整手买入；无法购买时会跳过并通知你。')}</p>
    </section>
  )
}

/** The fund shelf: listed funds from many fund companies, filtered by company or by what they hold. Every figure is the
 * bank's, from real prices; buying and 定投 both go through the assistant's card. */
function Funds({ d }: { d: FundShelf }) {
  const { tr, lang } = useLang()
  const [params, setParams] = useSearchParams()
  const manager = params.get('manager') ?? ''
  const group = params.get('kind') ?? ''
  const search = params.get('q') ?? ''
  const fits = params.get('fits') === '1'
  const filter = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value); else next.delete(key)
    setParams(next, { replace: true })
  }
  const clear = () => { const next = new URLSearchParams(params); ['manager', 'kind', 'q', 'fits'].forEach((key) => next.delete(key)); setParams(next, { replace: true }) }
  const rows = d.items.filter((f) => (!manager || f.manager === manager) && (!group || f.group === group) && (!fits || f.suitable)
    && (!search.trim() || [f.name, f.name_zh, f.symbol, f.manager_name].some((value) => value.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()))))
  const cols = 'lg:grid-cols-[minmax(0,2.1fr)_minmax(0,0.9fr)_56px_minmax(0,1fr)_minmax(0,0.8fr)_minmax(0,0.9fr)_minmax(0,0.9fr)_max-content]'
  return (
    <section aria-labelledby="inv-funds" className="mt-8 first:mt-0">
      <div className="mb-3 flex min-h-10 flex-wrap items-end justify-between gap-2">
        <h2 id="inv-funds" className="section-title">{tr('Explore funds', '浏览基金')}</h2>
        <span className="text-sm text-ink2">{tr(`${d.items.length} listed funds from ${d.managers.length} companies · real prices`, `${d.managers.length} 家基金公司 · ${d.items.length} 只场内基金 · 真实行情`)}</span>
      </div>
      <div className="fund-toolbar">
        <label>{tr('Find a fund', '搜索基金')}<input name="fund-search" type="search" autoComplete="off" value={search} onChange={(event) => filter('q', event.target.value)} placeholder={tr('Name, code or company…', '基金名称、代码或公司…')} /></label>
        <label>{tr('Fund company', '基金公司')}<select name="fund-manager" value={manager} onChange={(event) => filter('manager', event.target.value)}>
          <option value="">{tr('All companies', '全部公司')}</option>{d.managers.map((m) => <option key={m.code} value={m.code}>{m.name} ({m.count})</option>)}
        </select></label>
        <label>{tr('Fund type', '基金类型')}<select name="fund-kind" value={group} onChange={(event) => filter('kind', event.target.value)}>
          <option value="">{tr('All types', '全部类型')}</option>{d.groups.map((g) => <option key={g.code} value={g.code}>{g.name}</option>)}
        </select></label>
      </div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-ink2" role="status">{tr(rows.length + (rows.length === 1 ? ' fund' : ' funds'), rows.length + ' 只基金')}</p>
        <label className="inline-flex min-h-11 items-center gap-2 text-sm">
          <input type="checkbox" className="h-4 w-4 accent-[var(--inv)]" checked={fits} onChange={() => filter('fits', fits ? '' : '1')} />
          {tr('Only suitable for me', '只看适合我的')}
        </label>
        {(manager || group || search || fits) && <button type="button" className="btn btn-line px-4 min-h-11 text-sm" onClick={clear}>{tr('Clear filters', '清除筛选')}</button>}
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
              <Link to={`/fund/${f.symbol}`} className="font-semibold hover:underline">{f.name}</Link>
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
              {f.beta !== null && f.beta !== undefined && <p className="num text-xs text-ink2" title={tr('How far it moved with its market index over the past year', '近一年跟着大盘涨跌的幅度')}>β {f.beta.toFixed(2)}</p>}
            </Cell>
            <Cell lg label={tr('One lot', '一手约')} className="lg:text-right"><p className="num text-sm">{f.lot_fen ? yuan(f.lot_fen) : '—'}</p><p className="text-xs text-ink2">{tr(`${f.lot} units`, `${f.lot} 股`)}</p></Cell>
            <div className="col-span-2 flex gap-2 lg:col-span-1 lg:justify-end">
              {f.suitable ? <>
                <Link to={`/fund/${f.symbol}?mode=buy`} className="btn btn-ink min-h-11 whitespace-nowrap px-3 text-sm">{tr('Buy', '买入')}</Link>
                <Link to={`/fund/${f.symbol}?mode=plan`} className="btn btn-line min-h-11 whitespace-nowrap px-3 text-sm">{tr('Monthly', '定投')}</Link>
              </> : <span className="inv-locked">{tr('Above your level', '超出你的等级')}</span>}
            </div>
          </div>
        ))}
      </div>
      <p className="mt-3 text-xs leading-relaxed text-ink2">{d.note} {d.warning} {tr('The partner broker is simulated; the prices are real.', '合作券商为模拟，行情为真实数据。')}</p>
    </section>
  )
}

/** What choosing a channel asks the assistant: buy once or every month, through the bank (by amount) or the broker
 * (whole lots). The assistant's card is what the customer confirms. */
export function channelAsk(f: Fund, mode: 'buy' | 'plan', code: 'bank' | 'broker', tr: (en: string, zh: string) => string) {
  if (mode === 'buy') return code === 'bank' ? tr(`Buy 1000 of ${f.symbol} through the bank`, `在银行代销买1000元${f.name_zh}`)
    : tr(`Buy ${f.lot} shares of ${f.symbol}`, `在券商买${f.lot}股${f.name_zh}`)
  return code === 'bank' ? tr(`Invest 1000 a month in ${f.symbol} through the bank`, `每月定投1000元${f.name_zh}，银行代销`)
    : tr(`Invest ${monthly(f)} a month in ${f.symbol} through the broker`, `每月定投${monthly(f)}元${f.name_zh}，场内券商`)
}

/** The funds the customer holds, through each channel, with a way to sell. */
export function MyFunds({ items, busy }: { items: HeldFund[]; busy: boolean; ask: (t: string) => void }) {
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
              <Link to={`/fund/${h.symbol}`} className="font-semibold hover:underline">{h.name}</Link>
              <p className="text-xs text-ink2">{h.symbol} · {h.manager}{h.risk ? ` · R${h.risk}` : ''}</p>
            </div>
            <Cell label={tr('Where', '渠道')}><p className="text-sm">{h.channel === 'bank' ? tr('Bank · off-exchange', '银行代销 · 场外') : tr('Partner broker · on the exchange', '合作券商 · 场内')}</p></Cell>
            <Cell label={tr('Units', '份额')} className="md:text-right"><p className="num">{units(h.units)}</p></Cell>
            <Cell label={tr('Value', '市值')} className="md:text-right"><p className="num font-semibold">{h.value_fen !== null ? yuan(h.value_fen) : '—'}</p></Cell>
            <Cell label={tr('Gain', '累计收益')} className="md:text-right"><p className={`num font-semibold ${tone(h.gain_fen ?? 0)}`}>{h.gain_fen !== null ? signed(h.gain_fen) : '—'}</p></Cell>
            <div className="col-span-2 flex md:col-span-1 md:justify-end">
              <ActionButton action="fund_sell" args={{ symbol: h.symbol, channel: h.channel }} title={tr('Sell · ', '卖出 · ') + h.name}
                description={tr('Sell the entire holding through the selected institution.', '通过所选机构卖出全部持仓。')} disabled={busy} className="btn btn-line min-h-9 px-3 text-sm">{tr('Sell', '卖出')}</ActionButton>
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}

type Tab = 'overview' | 'funds' | 'gold' | 'bank' | 'savings'

/** Card 03, wealth operations: everything invested, the customer's risk profile, what they hold and what they may buy. */
export default function Wealth() {
  const { tr, lang } = useLang()
  const { send, pending } = useChat()
  const wealth = useQuery({ queryKey: ['wealth', lang], queryFn: () => api.wealth(lang) })
  const shelf = useQuery({ queryKey: ['funds', lang], queryFn: () => api.funds(lang), refetchInterval: 30_000 })
  const d = wealth.data
  const ask = (text: string) => void send(text)
  const [params, setParams] = useSearchParams()
  const tabs: [Tab, string][] = [['overview', tr('Overview', '总览')], ['savings', tr('Savings', '储蓄')], ['funds', tr('Funds', '基金')], ['gold', tr('Gold', '黄金')], ['bank', tr('Bank products', '银行理财')]]
  const tab = (tabs.find(([k]) => k === params.get('tab'))?.[0] ?? 'overview') as Tab
  const choose = (k: Tab) => {
    const next = new URLSearchParams(params)
    if (k === 'overview') next.delete('tab'); else next.set('tab', k)
    setParams(next)
  }
  const fundView = ['holdings', 'plans'].includes(params.get('view') ?? '') ? params.get('view')! : 'explore'
  const fundViews = [['explore', tr('Explore funds', '浏览基金')], ['holdings', tr('My holdings', '我的持仓')], ['plans', tr('Monthly plans', '定投计划')]]
  const fundUrl = (view: string) => { const next = new URLSearchParams(params); next.set('tab', 'funds'); next.set('view', view); return '/wealth?' + next.toString() }

  return (
    <main tabIndex={-1} className="page-content scope-wealth invest-page">
      <PageHead title={tr('Invest', '理财')} description={tr('Manage savings and investments. Use Markets for prices and research.', '管理储蓄与投资；行情页面提供价格、图表和研究。')}
        right={<div className="flex flex-wrap gap-2">
          {tab === 'overview' ? <Link to="/wealth?tab=funds" className="btn btn-ink px-5">{tr('Explore funds', '浏览基金')}</Link>
            : <Link to="/markets" className="btn btn-line px-5">{tr('Market research', '行情研究')}</Link>}
          <button type="button" className="btn btn-line px-5" disabled={!!pending} onClick={() => ask(tr('Recommend a low-risk product', '推荐一个稳健的理财'))}>{tr('Get a suggestion', '让助手推荐')}</button>
        </div>} />
      <div role="tablist" aria-label={tr('Invest sections', '理财分类')} className="inv-tabs mb-5">
        {tabs.map(([k, label]) => (
          <button key={k} type="button" role="tab" id={`inv-tab-${k}`} aria-selected={tab === k} aria-controls="inv-tabpanel" tabIndex={tab === k ? 0 : -1} onKeyDown={(event) => {
            const keys = ['ArrowLeft', 'ArrowRight', 'Home', 'End']
            if (!keys.includes(event.key)) return
            event.preventDefault()
            const index = tabs.findIndex(([key]) => key === k)
            const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length
            choose(tabs[next][0]); document.getElementById('inv-tab-' + tabs[next][0])?.focus()
          }} onClick={() => choose(k)}>{label}</button>
        ))}
      </div>
      <div id="inv-tabpanel" role="tabpanel" aria-labelledby={`inv-tab-${tab}`}>
      {!d ? (wealth.isError ? <LoadError retry={() => void wealth.refetch()} /> : <div className="h-64 animate-pulse rounded-box bg-paper2" />) : <>
        {tab === 'overview' && <div className="grid gap-4 max-sm:gap-3 lg:grid-cols-3">
          <Summary p={d.portfolio} />
          <Suitability profile={d.profile} busy={!!pending} onRedo={() => ask(tr('Redo my risk assessment', '重新做风险测评'))} />
        </div>}
        {tab === 'funds' && (shelf.data ? <>
          <nav className="fund-views" aria-label={tr('Fund views', '基金视图')}>
            {fundViews.map(([key, label]) => <Link key={key} to={fundUrl(key)} aria-current={fundView === key ? 'page' : undefined}>{label}</Link>)}
          </nav>
          {fundView === 'explore' && <Funds d={shelf.data} />}
          {fundView === 'holdings' && ((shelf.data.held ?? []).length ? <MyFunds items={shelf.data.held ?? []} busy={!!pending} ask={ask} />
            : <div className="inv-panel"><h2 className="font-semibold">{tr('No fund holdings yet', '暂未持有基金')}</h2><p className="mt-2 text-sm text-ink2">{tr('Explore funds to see their details and purchase options.', '浏览基金，查看详情和购买渠道。')}</p><Link to={fundUrl('explore')} className="btn btn-ink mt-4 px-5">{tr('Explore funds', '浏览基金')}</Link></div>)}
          {fundView === 'plans' && (shelf.data.plans.items.length ? <Plans p={shelf.data.plans} busy={!!pending} ask={ask} />
            : <div className="inv-panel"><h2 className="font-semibold">{tr('No monthly plans yet', '暂无定投计划')}</h2><p className="mt-2 text-sm text-ink2">{tr('Choose a fund, then select Monthly to review a plan.', '选择基金后点击“定投”，预览定投计划。')}</p><Link to={fundUrl('explore')} className="btn btn-ink mt-4 px-5">{tr('Choose a fund', '选择基金')}</Link></div>)}
        </> : shelf.isError ? <LoadError retry={() => void shelf.refetch()} /> : <div className="h-64 animate-pulse rounded-box bg-paper2" />)}
        {tab === 'savings' && <SavingsSection />}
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
