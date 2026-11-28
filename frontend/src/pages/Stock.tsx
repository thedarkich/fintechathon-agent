import { useEffect, useState } from 'react'
import { Link, Navigate, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Sparkles } from 'lucide-react'
import { api } from '../api/client'
import { useLang } from '../i18n'
import { AiDesk } from '../components/AiDesk'
import { Badge, EMPTY, LoadError } from '../components/bits'
import { ErrorBoundary } from '../components/ErrorBoundary'
import { PriceChart, volumeText } from '../components/PriceChart'
import { ScreenConfirm, useScreenPlan } from '../components/ScreenPlan'
import { yuan } from '../lib/format'

function fmt(value: number | null | undefined, digits = 2) {
  return value == null ? '—' : value.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })
}

export default function StockPage() {
  const { symbol = '' } = useParams()
  return <StockDetail key={symbol.toUpperCase()} symbol={symbol.toUpperCase()} />
}

/** A dedicated instrument page; purchase review and verification remain on this page. */
function StockDetail({ symbol }: { symbol: string }) {
  const { tr, lang } = useLang()
  const flow = useScreenPlan()
  const zh = lang === 'zh'
  const [desk, setDesk] = useState(false)
  const [lots, setLots] = useState('1')
  const candles = useQuery({ queryKey: ['market', 'candles', symbol, lang], queryFn: () => api.marketCandles(symbol, lang), refetchInterval: 60_000 })
  const overview = useQuery({ queryKey: ['overview', lang], queryFn: () => api.overview(lang), refetchInterval: 30_000 })
  const held = useQuery({ queryKey: ['market', 'positions', lang], queryFn: () => api.marketPositions(lang), refetchInterval: 60_000 })
  useEffect(() => { window.scrollTo({ top: 0 }) }, [symbol])
  const c = candles.data
  const mine = held.data?.items.find((p) => p.symbol === symbol)
  const checking = overview.data?.accounts.find((a) => a.kind === 'checking')
  const tone = (v: number) => v === 0 ? 'var(--ink2)' : (v > 0) === zh ? '#e5484d' : '#16a06c'
  const quantity = Number(lots) * (c?.lot ?? 1)
  const valid = /^[1-9]\d*$/.test(lots) && Number.isSafeInteger(quantity)
  const where = () => document.getElementById('stock-order')?.scrollIntoView({ behavior: 'smooth', block: 'start' })

  if (candles.isError) return <main tabIndex={-1} className="page-content scope-wealth invest-page"><LoadError retry={() => void candles.refetch()} /></main>
  if (c?.fund) return <Navigate to={'/fund/' + c.symbol + '?mode=buy'} replace />

  return (
    <main tabIndex={-1} className="page-content scope-wealth invest-page">
      <nav aria-label={tr('Breadcrumb', '位置')} className="mb-3 flex flex-wrap items-center gap-1.5 text-sm text-ink2">
        <Link to={'/markets?s=' + symbol} className="hover:underline">{tr('Markets', '行情')}</Link>
        <span aria-hidden>›</span><span className="text-ink">{c?.name ?? symbol}</span>
      </nav>
      {!c ? <div className="h-72 animate-pulse rounded-box bg-paper2" /> : <>
        <section className="inv-panel">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="min-w-0">
              <h1 className="flex flex-wrap items-center gap-2 text-2xl font-bold">
                {c.name}<span className="num text-base font-medium text-ink2">{c.symbol}</span>
                <Badge tone="grey">{c.exchange}</Badge>
                {c.kind !== 'index' && <Badge tone={c.risk >= 4 ? 'amber' : 'grey'}>R{c.risk}</Badge>}
                {c.kind === 'etf' && <Badge tone="grey">ETF</Badge>}
              </h1>
              <p className="mt-3 flex flex-wrap items-baseline gap-x-3">
                <span className="num text-[2.3rem] font-bold leading-none">{c.sign}{fmt(c.quote.price, c.digits)}</span>
                <span className="num text-lg font-semibold" style={{ color: tone(c.quote.change) }}>
                  {c.quote.change > 0 ? '+' : ''}{fmt(c.quote.change, c.digits)} ({c.quote.change_pct > 0 ? '+' : ''}{fmt(c.quote.change_pct)}%)
                </span>
              </p>
              <p className="mt-2 flex flex-wrap items-center gap-2 text-xs text-ink2">
                <Badge tone="grey">{c.quote.open ? tr('Market open', '交易中') : tr('Market closed · last close', '休市 · 最近收盘价')}</Badge>
                <span>{c.quote.at}</span>
                <span>{c.quote.checked ? tr('Checked with Yahoo Finance', '已与雅虎财经核对') : tr('Awaiting price verification', '等待行情核对')}</span>
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {c.kind !== 'index' && <button type="button" className="btn btn-line px-4" onClick={() => setDesk(true)} aria-haspopup="dialog"><Sparkles size={16} />{tr('AI view', 'AI 研判')}</button>}
              {c.tradable && <button type="button" className="btn btn-ink px-5" onClick={where}>{tr('Buy', '买入')}</button>}
            </div>
          </div>
        </section>

        <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(0,1fr)_380px]">
          <aside id="stock-order" className="min-w-0 scroll-mt-28 xl:order-2">
            <section className="inv-panel xl:sticky xl:top-[calc(var(--header-h)+16px)]">
              <h2 className="text-lg font-bold">{tr('Where to buy', '在哪里买')}</h2>
              <div className="mt-4 rounded-[14px] border border-[var(--inv-rule)] p-4">
                <p className="font-semibold">{tr('Partner broker', '合作券商')}</p>
                <p className="mt-1 text-xs text-ink2">{tr('Simulated broker · demo money', '模拟券商 · 演示资金')}</p>
                <dl className="mt-4 space-y-3 text-sm">
                  <div className="flex justify-between gap-3"><dt className="text-ink2">{tr('Price per share', '每股价格')}</dt><dd className="num font-semibold">{c.sign}{fmt(c.quote.price, c.digits)} {c.currency}</dd></div>
                  <div className="flex justify-between gap-3"><dt className="text-ink2">{tr('Trading unit', '交易单位')}</dt><dd>{c.lot} {tr(c.lot === 1 ? 'share / lot' : 'shares / lot', '股 / 手')}</dd></div>
                  {c.limit_pct && <div className="flex justify-between gap-3"><dt className="text-ink2">{tr('Daily limit', '涨跌幅限制')}</dt><dd>±{c.limit_pct}%</dd></div>}
                  <div className="flex justify-between gap-3"><dt className="text-ink2">{tr('Checking balance', '活期余额')}</dt><dd className="num">{checking ? yuan(checking.fen) : '—'}</dd></div>
                </dl>
                {overview.isError && <p className="mt-2 text-xs text-ink2">{tr('Balance unavailable; checked when you review.', '余额暂不可用，预览订单时会核对。')}</p>}
                {flow.planId ? <ScreenConfirm planId={flow.planId} again={tr('New order', '新的订单')} onAgain={flow.reset} /> : c.tradable ? <form className="mt-4" onSubmit={(event) => {
                  event.preventDefault()
                  if (valid && !flow.busy) void flow.start('stock_buy', { symbol: c.symbol, shares: quantity })
                }}>
                  <label htmlFor="stock-lots" className="block text-sm font-semibold">{tr(c.lot === 1 ? 'Number of shares' : 'Number of lots', c.lot === 1 ? '购买股数' : '购买手数')}</label>
                  <input id="stock-lots" name="quantity" inputMode="numeric" autoComplete="off" type="number" min="1" step="1" required value={lots} onChange={(event) => setLots(event.target.value)}
                    aria-describedby="stock-quantity" className="mt-2 w-full rounded-xl border border-rule2 bg-card px-3 py-2.5 text-ink" />
                  <p id="stock-quantity" className="mt-2 text-xs text-ink2">{valid ? quantity.toLocaleString() + tr(quantity === 1 ? ' share' : ' shares', ' 股') : tr('Enter a positive whole number of lots.', '请输入正整数手数。')}</p>
                  <div className="mt-4 rounded-xl bg-paper2 p-3">
                    <p className="text-xs text-ink2">{tr('Estimated share value', '股票金额估算')}</p>
                    <p className="num mt-1 text-xl font-bold">{valid ? c.sign + fmt(quantity * c.quote.price, c.digits) : '—'} <span className="text-xs font-normal">{c.currency}</span></p>
                    <p className="mt-1 text-xs text-ink2">{tr('Before fees and currency conversion. The order card shows the exact CNY total.', '未含手续费及汇率换算，订单卡片将显示准确人民币总额。')}</p>
                  </div>
                  <button type="submit" className="btn btn-ink mt-4 min-h-11 w-full" disabled={!valid || flow.busy}>{tr('Review purchase', '预览买入订单')}</button>
                </form> : <p className="inv-warn mt-4">{c.kind === 'index' ? tr('An index cannot be bought directly. Choose a tracking fund in Markets.', '指数不能直接买入，请在行情中选择跟踪基金。') : tr('Stock Connect is required for this instrument.', '购买此证券需开通港股通。')}</p>}
              </div>
              <p className="mt-3 text-xs leading-relaxed text-ink2">{tr('Review and confirm your order here. Price, suitability and balance are checked before purchase.', '在此核对并确认订单，买入前会检查价格、风险适配与余额。')}</p>
              {flow.error && <p role="alert" className="mt-3 text-sm text-cinnabar">{flow.error}</p>}
              {mine && <div className="mt-4 border-t border-rule2 pt-4 text-sm">
                <h3 className="font-semibold">{tr('Your holding', '我的持仓')}</h3>
                <p className="mt-2">{mine.shares} {tr('shares', '股')} · {tr('Value', '市值')} {mine.value_fen == null ? '—' : yuan(mine.value_fen)}</p>
              </div>}
            </section>
          </aside>

          <div className="min-w-0 space-y-4 xl:order-1">
            <section className="card p-5 max-sm:p-4">
              {c.bars.length >= 2 ? <ErrorBoundary resetKey={c.symbol} zh={zh}><PriceChart key={c.symbol} data={c} /></ErrorBoundary>
                : <p className={EMPTY}>{tr('Price history is still loading.', '历史行情还在读取中。')}</p>}
            </section>
            <section className="card p-5 max-sm:p-4">
              <h2 className="mb-3 text-sm font-semibold">{tr('Key figures', '关键数据')}</h2>
              <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm max-sm:grid-cols-1">
                {([
                  [tr('Open', '今开'), fmt(c.stats.open, c.digits)], [tr('Previous close', '昨收'), fmt(c.stats.prev_close, c.digits)],
                  [tr('Day high', '最高'), fmt(c.stats.high, c.digits)], [tr('Day low', '最低'), fmt(c.stats.low, c.digits)],
                  [tr('52-week high', '52周最高'), fmt(c.stats.high_52w, c.digits)], [tr('52-week low', '52周最低'), fmt(c.stats.low_52w, c.digits)],
                  [tr('Volume', '成交量'), volumeText(c.stats.volume, zh)], [tr('20-day avg. volume', '20日均量'), volumeText(c.stats.avg_volume, zh)],
                  [tr('1-year change', '近一年涨跌'), c.stats.change_1y == null ? '—' : fmt(c.stats.change_1y) + '%'],
                  [tr('Market cap', '总市值'), c.stats.market_cap ?? '—'],
                  ...(c.kind === 'index' ? [] : [[c.stats.beta_index ? tr(`Beta (vs ${c.stats.beta_index}, 1y)`, `贝塔 β（相对${c.stats.beta_index}，近一年）`) : tr('Beta (1y)', '贝塔 β（近一年）'),
                    c.stats.beta == null ? '—' : c.stats.beta.toFixed(2)]]),
                ] as [string, string][]).map(([label, value]) => <div key={label} className="flex justify-between gap-3 border-b border-rule2 pb-2"><dt className="text-ink2">{label}</dt><dd className="num text-right font-semibold">{value}</dd></div>)}
              </dl>
              {c.stats.beta_text && <p className="mt-3 text-xs text-ink2" data-testid="beta-text">{c.stats.beta_text}</p>}
            </section>
            <section className="card p-5 max-sm:p-4">
              <h2 className="mb-3 text-sm font-semibold">{tr('Technical indicators (daily)', '技术指标（日线）')}</h2>
              {!c.notes.length ? <p className={EMPTY}>{tr('Not enough history yet.', '历史数据还不够。')}</p> : <ul className="space-y-3 text-sm">{c.notes.map((n) => <li key={n.name} className="border-b border-rule2 pb-2">
                <div className="flex justify-between gap-3 font-semibold"><span>{n.name}</span><span className="num">{fmt(n.value, n.name.startsWith('MA') ? c.digits : 2)}</span></div><p className="mt-1 text-ink2">{n.note}</p>
              </li>)}</ul>}
              <p className="mt-3 text-xs text-ink2">{tr('Indicators describe past prices; they do not predict future returns.', '技术指标描述过去价格，不预测未来收益。')}</p>
            </section>
            <p className="text-xs text-ink2">{tr('Prices from Tencent Securities, checked against Yahoo Finance. Investments can lose value.', '行情来自腾讯证券，并与雅虎财经核对。投资有风险。')}</p>
          </div>
        </div>
        {desk && <AiDesk data={c} onClose={() => setDesk(false)} tone={tone} />}
      </>}
    </main>
  )
}
