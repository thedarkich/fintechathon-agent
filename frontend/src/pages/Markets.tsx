import { ActionButton } from '../components/ActionButton'
import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { MoreHorizontal, Sparkles } from 'lucide-react'
import { api } from '../api/client'
import type { Candles, MarketRow } from '../api/types'
import { useLang } from '../i18n'
import { AiDesk } from '../components/AiDesk'
import { Badge, EMPTY, LoadError, PageHead } from '../components/bits'
import { ChartSpec } from '../components/ChartSpec'
import { ErrorBoundary } from '../components/ErrorBoundary'
import { PriceChart, volumeText } from '../components/PriceChart'
import { useChat } from '../lib/chat'
import { yuan } from '../lib/format'

const MARKETS: ['us' | 'hk' | 'cn', string, string][] = [['us', 'US', '美股'], ['hk', 'Hong Kong', '港股'], ['cn', 'A-shares', 'A股']]
const INDICES = ['SPX', 'IXIC', 'DJI', 'HSI', 'SSE', 'CSI300']

/** A month of closes as a small line: every height worked out by the bank (0 = the month's low, 100 = its high). */
function Spark({ points, color }: { points: number[]; color: string }) {
  if (points.length < 2) return <span className="inline-block h-7 w-20" aria-hidden />
  const d = points.map((y, i) => `${(i / (points.length - 1)) * 96 + 2},${26 - (y / 100) * 22}`).join(' ')
  return <svg viewBox="0 0 100 28" className="h-7 w-20 shrink-0" aria-hidden><polyline points={d} fill="none" stroke={color} strokeWidth="1.8" strokeLinejoin="round" /></svg>
}

function fmt(v: number | null | undefined, digits: number) {
  return v === null || v === undefined ? '—' : v.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })
}

/** 行情 · 合作券商: real prices with a full chart (candles, averages, volume, MACD, RSI, KDJ), the key figures, what the
 * indicators show, the watchlist and the customer's shares. Buying and selling go through the assistant's card. */
export default function Markets() {
  const { tr, lang } = useLang()
  const zh = lang === 'zh'
  const up = zh ? '#e5484d' : '#16a06c'
  const down = zh ? '#16a06c' : '#e5484d'
  const tone = (v: number) => (v > 0 ? up : v < 0 ? down : 'var(--ink2)')
  const { send, pending } = useChat()
  const [params, setParams] = useSearchParams()
  const symbol = (params.get('s') || 'NVDA').toUpperCase()
  const choose = (s: string) => { const next = new URLSearchParams(params); next.set('s', s); next.delete('region'); setParams(next, { replace: true }); window.scrollTo({ top: 0, behavior: 'smooth' }) }
  // the ⋯ menu for the less-used actions: closes on a pick, a click elsewhere or Escape
  const [desk, setDesk] = useState(false)
  const [tickerPaused, setTickerPaused] = useState(false)
  const more = useRef<HTMLDetailsElement>(null)
  const closeMore = () => more.current?.removeAttribute('open')
  useEffect(() => {
    const away = (e: Event) => { if (more.current && !more.current.contains(e.target as Node)) closeMore() }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') closeMore() }
    document.addEventListener('mousedown', away)
    document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', away); document.removeEventListener('keydown', esc) }
  }, [])
  const list = useQuery({ queryKey: ['market', 'watchlist', lang], queryFn: () => api.marketWatchlist(lang), refetchInterval: 30_000 })
  const candles = useQuery({ queryKey: ['market', 'candles', symbol, lang], queryFn: () => api.marketCandles(symbol, lang), refetchInterval: 60_000 })
  const held = useQuery({ queryKey: ['market', 'positions', lang], queryFn: () => api.marketPositions(lang), refetchInterval: 60_000 })
  const ask = (text: string) => void send(text)
  const items = list.data?.items ?? []
  const search = params.get('q') ?? ''

  const c: Candles | undefined = candles.data
  const region = params.get('region')
  const tab = region === 'us' || region === 'hk' || region === 'cn' ? region : c?.market ?? 'us'
  const setTab = (region: string) => { const next = new URLSearchParams(params); next.set('region', region); setParams(next, { replace: true }) }
  const visible = items.filter((i) => i.market === tab && (!search.trim() || (i.name + ' ' + i.symbol).toLocaleLowerCase().includes(search.trim().toLocaleLowerCase())))
  const mine = held.data?.items.find((p) => p.symbol === symbol)

  const row = (r: MarketRow) => (
    <li key={r.symbol}>
      <button type="button" onClick={() => choose(r.symbol)} aria-pressed={r.symbol === symbol}
        className={`grid w-full grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-3 px-3 py-2.5 text-left transition hover:bg-[var(--field)] ${r.symbol === symbol ? 'bg-[var(--accent-wash)]' : ''}`}>
        <span className="min-w-0">
          <span className="block truncate text-sm font-semibold">{r.name}</span>
          <span className="block truncate text-[11px] text-ink2">{r.kind === 'index' ? tr('Index', '指数') : r.symbol}{r.cap ? ` · ${r.cap}` : ''}</span>
        </span>
        <Spark points={r.spark} color={(r.spark[r.spark.length - 1] ?? 0) >= (r.spark[0] ?? 0) ? up : down} />
        <span className="w-[5.5rem] text-right">
          <span className="num block text-sm font-semibold">{r.price}</span>
          <span className="num block text-xs font-semibold" style={{ color: tone(r.change_pct) }}>{r.change_pct > 0 ? '+' : ''}{r.change_pct.toFixed(2)}%</span>
        </span>
      </button>
    </li>
  )

  return (
    <main tabIndex={-1} className="page-content scope-wealth markets-page">
      <PageHead title={tr('Markets', '行情')} description={tr('Explore prices and research. Open a product to review a purchase.', '浏览价格与研究，进入产品详情后预览购买。')}
        right={<Link to="/wealth" className="btn btn-line px-5">{tr('My investments', '我的投资')}</Link>} />
      <label className="market-picker mb-4">
        <span>{tr('Viewing', '当前查看')}</span>
        <select name="instrument" value={symbol} onChange={(event) => choose(event.target.value)}>
          {!items.some((item) => item.symbol === symbol) && <option value={symbol}>{c?.name ?? symbol}</option>}
          {MARKETS.map(([region, en, cn]) => <optgroup key={region} label={tr(en, cn)}>{items.filter((item) => item.market === region).map((item) => <option key={item.symbol} value={item.symbol}>{item.name} · {item.symbol}</option>)}</optgroup>)}
        </select>
      </label>
      <div className="mb-2 flex items-center justify-between gap-3">
        <span className="text-sm font-semibold text-ink2">{tr('Market overview', '市场概览')}</span>
        <button type="button" className="btn btn-line min-h-11 px-3 text-sm" aria-pressed={tickerPaused} onClick={() => setTickerPaused(!tickerPaused)}>{tickerPaused ? tr('Resume prices', '继续滚动') : tr('Pause prices', '暂停滚动')}</button>
      </div>
      {/* every index, share and fund, moving past like a trading floor's ticker; it stops while the pointer or the
          keyboard is on it, and stands still for anyone who asked for less motion */}
      {(() => {
        const board = [...INDICES.map((s) => items.find((i) => i.symbol === s)).filter((i): i is MarketRow => !!i),
          ...items.filter((i) => !INDICES.includes(i.symbol))]
        if (!board.length) return null
        return (
          <div className="ticker -mx-1 mb-5" aria-label={tr('All prices', '全部行情')}>
            <div className="ticker-track" style={{ animationPlayState: tickerPaused ? 'paused' : undefined, animationDuration: `${board.length * 3.2}s` }}>
              {[...board, ...board].map((i, k) => (
                <button key={`${i.symbol}-${k}`} type="button" onClick={() => choose(i.symbol)} aria-hidden={k >= board.length || undefined}
                  tabIndex={k >= board.length ? -1 : 0}
                  className={`card shrink-0 px-3.5 py-2 text-left ${i.symbol === symbol ? 'ring-2 ring-[var(--action)]' : ''}`}>
                  <span className="block max-w-[11rem] truncate text-[11px] text-ink2">{i.name}{i.kind !== 'index' ? ` · ${i.symbol}` : ''}</span>
                  <span className="num block text-sm font-semibold">{i.price}</span>
                  <span className="num block text-xs font-semibold" style={{ color: tone(i.change_pct) }}>{i.change_pct > 0 ? '+' : ''}{i.change_pct.toFixed(2)}%</span>
                </button>
              ))}
            </div>
          </div>
        )
      })()}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0 space-y-6">
          {/* the instrument: name, where it trades, price, move, state, and what can be done */}
          <section className="card p-5 max-sm:p-4">
            {list.data?.live === false && !c ? <p role="status" className={`${EMPTY} py-12`}>{tr('Market data is disabled on this server. Open a preview with market data enabled to view prices and charts.', '这台服务器未开启行情数据，请使用已开启行情数据的预览查看价格与图表。')}</p> : candles.isError ? <LoadError retry={() => void candles.refetch()} /> : !c ? <div className="h-[520px] animate-pulse rounded-box bg-paper2" /> : <>
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0">
                  <h1 className="flex flex-wrap items-center gap-2 text-xl font-semibold">
                    {c.name}
                    {c.kind !== 'index' && <span className="num text-sm font-normal text-ink2">{c.symbol}</span>}
                    <Badge tone="grey">{c.exchange}</Badge>
                    {c.kind === 'etf' && <Badge tone="grey">ETF</Badge>}
                    {c.kind !== 'index' && <Badge tone={c.risk >= 4 ? 'amber' : 'grey'}>R{c.risk}</Badge>}
                  </h1>
                  <p className="mt-2 flex flex-wrap items-baseline gap-x-3">
                    <span className="num text-[2.1rem] font-semibold leading-none">{c.sign}{fmt(c.quote.price, c.digits)}</span>
                    <span className="num text-base font-semibold" style={{ color: tone(c.quote.change) }}>
                      {c.quote.change > 0 ? '+' : ''}{fmt(c.quote.change, c.digits)} ({c.quote.change_pct > 0 ? '+' : ''}{c.quote.change_pct.toFixed(2)}%)</span>
                  </p>
                  <p className="mt-2 flex flex-wrap items-center gap-2 text-xs text-ink2">
                    <span className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 font-semibold ${c.quote.open ? 'bg-[var(--accent-wash)] text-jade' : 'bg-[var(--field)]'}`}>
                      <span className={`h-1.5 w-1.5 rounded-full ${c.quote.open ? 'bg-[var(--jade,#1a7f4f)]' : 'bg-[var(--ink2,#6b7280)]'}`} />
                      {c.quote.open ? tr('Market open', '交易中') : tr('Market closed · last close', '休市 · 最近收盘价')}</span>
                    <span>{c.quote.at}</span>
                    <span>{c.quote.checked ? tr('✓ checked with Yahoo Finance', '✓ 已与雅虎财经核对') : tr('not yet confirmed by a second source', '第二数据源未核对')}</span>
                  </p>
                </div>
                <div className="market-product-actions">


                  {c.tradable
                    ? <Link className="btn btn-ink px-5" to={c.fund ? "/fund/" + c.symbol + "?mode=buy" : "/stock/" + c.symbol}>{tr('Buy', '买入')}</Link>
                    : <Badge tone="grey">{c.kind === 'index' ? tr('An index: buy a fund that tracks it', '指数：可买跟踪它的基金') : tr('Needs Stock Connect', '需开通港股通')}</Badge>}
                  {c.kind !== 'index' && (
                    <button type="button" className="btn btn-line px-4" onClick={() => setDesk(true)} aria-haspopup="dialog">
                      <Sparkles size={16} />{tr('AI view', 'AI 研判')}</button>
                  )}
                  {mine && <ActionButton className="btn btn-line px-5" action="stock_sell" args={{ symbol: c.symbol }} title={tr('Sell · ', '卖出 · ') + c.name}
                    fields={[{ name: 'shares', label: tr('Shares', '股数'), type: 'number', min: c.lot, step: c.lot, max: mine.shares }]}>{tr('Sell', '卖出')}</ActionButton>}
                  <details ref={more} className="relative">
                    <summary className="fold btn btn-line cursor-pointer px-3" aria-label={tr('More actions', '更多操作')} title={tr('More actions', '更多操作')}>
                      <MoreHorizontal size={18} /></summary>
                    <div className="absolute right-0 z-20 mt-2 w-56 rounded-xl border border-rule2 bg-card p-1 shadow-lg">
                      {c.fund && <Link to={`/fund/${c.symbol}`} className="ai-menu-item" onClick={closeMore}>{tr('Fund details', '基金详情')}</Link>}
                      <button type="button" className="ai-menu-item" disabled={!!pending} onClick={() => { closeMore(); ask(tr(`Should I buy ${c.symbol}?`, `${c.name}现在能买吗`)) }}>{tr('Does it fit me?', '适合我买吗')}</button>
                      <ActionButton className="ai-menu-item" action="market_watch" args={{ symbol: c.symbol }} title={tr('Price alerts · ', '行情提醒 · ') + c.name}
                        description={tr('Enable alerts on sharp price moves for this instrument.', '开启此证券大涨大跌提醒。')}>{tr('Alert me on sharp moves', '大涨大跌提醒我')}</ActionButton>
                    </div>
                  </details>

                  <span className="market-action-meta">{c.limit_pct ? <Badge tone="grey">{tr(`Daily limit ±${c.limit_pct}%`, `涨跌幅限制 ±${c.limit_pct}%`)}</Badge> : null}
                  {c.lot > 1 && c.tradable ? <Badge tone="grey">{tr(`Lot ${c.lot}`, `1手=${c.lot}股`)}</Badge> : null}</span>
                </div>
              </div>
              <div className="mt-5">
                {c.bars.length >= 2
                  ? <ErrorBoundary resetKey={c.symbol} zh={zh}><PriceChart key={c.symbol} data={c} /></ErrorBoundary>
                  : <p className={EMPTY}>{tr('The price history is still loading.', '历史行情还在读取中。')}</p>}
              </div>
            </>}
          </section>

          {c && (
            <div className="grid gap-6 lg:grid-cols-2">
              {/* the key figures, worked out by the bank from the same bars */}
              <section className="card p-5 max-sm:p-4">
                <h2 className="mb-3 text-sm font-semibold">{tr('Key figures', '关键数据')}</h2>
                <dl className="grid grid-cols-2 gap-x-6 gap-y-2.5 text-sm">
                  {([
                    [tr('Open', '今开'), fmt(c.stats.open, c.digits)], [tr('Previous close', '昨收'), fmt(c.stats.prev_close, c.digits)],
                    [tr('Day high', '最高'), fmt(c.stats.high, c.digits)], [tr('Day low', '最低'), fmt(c.stats.low, c.digits)],
                    [tr('52-week high', '52周最高'), fmt(c.stats.high_52w, c.digits)], [tr('52-week low', '52周最低'), fmt(c.stats.low_52w, c.digits)],
                    [tr('Volume', '成交量'), volumeText(c.stats.volume, zh)], [tr('20-day avg. volume', '20日均量'), volumeText(c.stats.avg_volume, zh)],
                    [tr('1-year change', '近一年涨跌'), c.stats.change_1y === null ? '—' : `${c.stats.change_1y > 0 ? '+' : ''}${c.stats.change_1y.toFixed(2)}%`],
                    [tr('Market cap', '总市值'), c.stats.market_cap ?? '—'],
                  ] as [string, string][]).map(([k, v]) => (
                    <div key={k} className="flex items-baseline justify-between gap-3 border-b border-[var(--rule)] pb-2">
                      <dt className="text-ink2">{k}</dt><dd className="num font-semibold">{v}</dd>
                    </div>
                  ))}
                </dl>
              </section>

              {/* what the indicators show now: facts about past prices, never a signal */}
              <section className="card p-5 max-sm:p-4">
                <h2 className="mb-3 text-sm font-semibold">{tr('Technical indicators (daily)', '技术指标（日线）')}</h2>
                {!c.notes.length ? <p className={EMPTY}>{tr('Not enough history yet.', '历史数据还不够。')}</p> : (
                  <ul className="space-y-2.5 text-sm">
                    {c.notes.map((n) => (
                      <li key={n.name} className="grid grid-cols-[6.5rem_minmax(0,1fr)_auto] items-baseline gap-3 border-b border-[var(--rule)] pb-2">
                        <span className="num font-semibold">{n.name}</span>
                        <span className="text-ink2">{n.note}</span>
                        <span className="num font-semibold">{fmt(n.value, n.name.startsWith('MA') ? c.digits : 2)}</span>
                      </li>
                    ))}
                  </ul>
                )}
                <p className="mt-3 text-xs text-ink2">{tr('Indicators describe past prices only; they don’t predict prices and are not investment advice.',
                  '技术指标只描述过去的价格，不预测未来走势，不构成投资建议。')}</p>
              </section>
            </div>
          )}
        </div>

        <aside className="min-w-0 space-y-6">
          <section className="card overflow-hidden">
            <div className="p-4 border-b border-[var(--rule)]">
              <label htmlFor="market-search" className="block text-sm font-semibold">{tr('Find a stock or fund', '搜索股票或基金')}</label>
              <input id="market-search" name="market-search" type="search" autoComplete="off" value={search} onChange={(event) => { const next = new URLSearchParams(params); if (event.target.value) next.set('q', event.target.value); else next.delete('q'); setParams(next, { replace: true }) }}
                placeholder={tr('Name or symbol…', '名称或代码…')} className="mt-2 min-h-11 w-full rounded-xl border border-rule2 bg-card px-3 text-base" />
            </div>
            <div className="flex border-b border-[var(--rule)]" role="group" aria-label={tr('Market region', '市场地区')}>
              {MARKETS.map(([key, en, cn]) => (
                <button key={key} type="button" aria-pressed={tab === key} onClick={() => setTab(key)}
                  className={`flex-1 px-3 py-2.5 text-sm font-semibold ${tab === key ? 'border-b-2 border-[var(--action)] text-ink' : 'text-ink2'}`}>{tr(en, cn)}</button>
              ))}
            </div>
            {list.isError ? <div className="p-4"><LoadError retry={() => void list.refetch()} /></div> : !list.data ? <div className="h-96 animate-pulse bg-paper2" /> :
              !items.length ? <p className={`${EMPTY} p-4`}>{tr('Market prices are not available on this server.', '这台服务器暂时没有行情数据。')}</p> :
              !visible.length ? <p className="p-4 text-sm text-ink2">{tr('No matches in this market. Try another region or search.', '此市场没有匹配结果，请切换地区或更换搜索词。')}</p> :
              <ul className="divide-y divide-[var(--rule)]">{visible.map(row)}</ul>}
          </section>

          <section className="card p-4">
            <h2 className="mb-3 text-sm font-semibold">{tr('Your shares · partner broker', '我的股票 · 合作券商')}</h2>
            {held.data?.chart && <ChartSpec spec={held.data.chart} />}
            {!held.data?.items.length ? <p className="text-sm text-ink2">{tr('None yet. Pick one and press Buy, or tell the assistant “buy 1 share of SPY”.', '还没有持仓。选一只点“买入”，或者对助手说“买1股SPY”。')}</p> : (
              <ul className="mt-3 divide-y divide-[var(--rule)]">
                {held.data.items.map((p) => (
                  <li key={p.symbol} className="flex items-center gap-3 py-2.5">
                    <button type="button" className="min-w-0 flex-1 text-left" onClick={() => choose(p.symbol)}>
                      <span className="block truncate text-sm font-semibold">{p.name}</span>
                      <span className="num block text-xs text-ink2">{tr(`${p.shares} shares · cost ${yuan(p.cost_fen)}`, `${p.shares} 股 · 成本 ${yuan(p.cost_fen)}`)}</span>
                    </button>
                    <span className="text-right">
                      <span className="num block text-sm font-semibold">{p.value_fen === null ? '—' : yuan(p.value_fen)}</span>
                      {p.gain_fen !== null && <span className="num block text-xs font-semibold" style={{ color: tone(p.gain_fen) }}>{p.gain_fen > 0 ? '+' : ''}{yuan(p.gain_fen)}</span>}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <p className="text-xs leading-5 text-ink2">
            {tr('Prices from Tencent Securities, each checked against Yahoo Finance; orders go ahead only on a checked price. Money moves by bank-broker transfer on one card with your PIN and an SMS code. The stock market carries risk. Demo: the partner broker is simulated, the prices are real, the money is demo money; for real, mainland residents reach US shares through approved channels such as QDII funds.',
              '行情来自腾讯证券，逐一与雅虎财经核对，只按核对过的价格成交；资金经银证转账划转，一张卡片确认，需交易密码和短信验证码。股市有风险，入市需谨慎。演示：合作券商为模拟，行情为真实数据，资金为演示资金；真实环境中，内地居民投资美股需通过合规跨境渠道（如 QDII 基金）。')}
          </p>
        </aside>
      </div>
      {desk && c && <AiDesk data={c} onClose={() => setDesk(false)} tone={tone} />}
    </main>
  )
}
