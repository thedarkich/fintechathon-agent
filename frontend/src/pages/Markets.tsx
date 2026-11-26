import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import type { MarketRow } from '../api/types'
import { useLang } from '../i18n'
import { Badge, EMPTY, LIST, LoadError, PageHead, Section } from '../components/bits'
import { ChartSpec } from '../components/ChartSpec'
import { useChat } from '../lib/chat'
import { yuan } from '../lib/format'

type Period = '5d' | '1m' | '3m' | '1y'
const MARKETS: [string, string, string][] = [['us', 'US', '美股'], ['hk', 'Hong Kong', '港股'], ['cn', 'Shanghai · Shenzhen', 'A股']]

/** A month of closes as a small line: every height worked out by the bank (0 = the month's low, 100 = its high). */
function Spark({ points, up }: { points: number[]; up: boolean }) {
  if (points.length < 2) return <span className="inline-block h-8 w-24" aria-hidden />
  const d = points.map((y, i) => `${(i / (points.length - 1)) * 96 + 2},${30 - (y / 100) * 26}`).join(' ')
  return (
    <svg viewBox="0 0 100 32" className="h-8 w-24 shrink-0" aria-hidden>
      <polyline points={d} fill="none" stroke={up ? 'var(--jade, #1a7f4f)' : 'var(--cinnabar, #c62828)'} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  )
}

function Move({ pct }: { pct: number }) {
  return <span className={`num text-sm font-semibold ${pct > 0 ? 'text-jade' : pct < 0 ? 'text-cinnabar' : 'text-ink2'}`}>{pct > 0 ? '+' : ''}{pct.toFixed(2)}%</span>
}

/** 行情 · 合作券商: real prices for shares, funds and indices, the customer's shares, and buying or selling through the
 * assistant's card (PIN and SMS code). The partner broker is simulated; the prices are real; the money is demo money. */
export default function Markets() {
  const { tr, lang } = useLang()
  const { send, pending } = useChat()
  const [symbol, setSymbol] = useState('NVDA')
  const [period, setPeriod] = useState<Period>('1m')
  const list = useQuery({ queryKey: ['market', 'watchlist', lang], queryFn: () => api.marketWatchlist(lang), refetchInterval: 30_000 })
  const chart = useQuery({ queryKey: ['market', 'chart', symbol, period, lang], queryFn: () => api.marketChart(symbol, period, lang), refetchInterval: 60_000 })
  const held = useQuery({ queryKey: ['market', 'positions', lang], queryFn: () => api.marketPositions(lang), refetchInterval: 60_000 })
  const ask = (text: string) => void send(text)
  const items = list.data?.items ?? []
  const chosen = items.find((i) => i.symbol === symbol)

  const buy = (row: MarketRow) => ask(row.market === 'cn'
    ? tr(`Buy 100 shares of ${row.name}`, `买100股${row.name}`)
    : tr(`Buy 1 share of ${row.name}`, `买1股${row.name}`))

  return (
    <main tabIndex={-1} className="page-content scope-wealth">
      <PageHead title={tr('Markets · partner broker', '行情 · 合作券商')}
        right={<button type="button" className="btn btn-line px-5" disabled={!!pending} onClick={() => ask(tr('How is the US market today', '美股今天怎么样'))}>{tr('Ask the assistant', '问助手')}</button>} />
      <p className="-mt-3 mb-6 max-w-3xl text-sm text-ink2">
        {tr('Shares and funds bought here go through our partner broker: the money moves by bank-broker transfer, on one card with your PIN and an SMS code.',
          '在这里买卖股票和场内基金，通过合作券商成交：资金经银证转账划转，一张卡片确认，需交易密码和短信验证码。')}
      </p>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
        <section className="card p-5 max-sm:p-4" aria-live="polite">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1.5" role="group" aria-label={tr('Period', '时间范围')}>
              {(['5d', '1m', '3m', '1y'] as Period[]).map((p) => (
                <button key={p} type="button" aria-pressed={period === p}
                  className={`rounded-full px-3 py-1 text-xs font-semibold ${period === p ? 'bg-[var(--action)] text-white' : 'bg-[var(--field)] text-ink2'}`}
                  onClick={() => setPeriod(p)}>{{ '5d': tr('1W', '一周'), '1m': tr('1M', '一个月'), '3m': tr('3M', '三个月'), '1y': tr('1Y', '一年') }[p]}</button>
              ))}
            </div>
            {chosen && (chosen.tradable
              ? <button type="button" className="btn btn-ink px-4 text-sm" disabled={!!pending} onClick={() => buy(chosen)}>{tr('Buy', '买入')}</button>
              : <Badge tone="grey">{chosen.kind === 'index' ? tr('Index: buy a fund that tracks it', '指数：可买跟踪它的基金') : tr('Stock Connect needed', '需开通港股通')}</Badge>)}
          </div>
          {chart.data?.chart ? <ChartSpec spec={chart.data.chart} />
            : chart.isError ? <p className={EMPTY}>{tr('No prices for this one right now.', '暂时没有这只的行情。')}</p>
            : <div className="h-64 animate-pulse rounded-box bg-paper2" />}
        </section>

        <Section title={tr('Your shares', '我的股票')}>
          {held.data?.chart && <div className="card mb-3 p-5 max-sm:p-4"><ChartSpec spec={held.data.chart} /></div>}
          {!held.data?.items.length ? <p className={EMPTY}>{tr('None yet. Pick one in the list and press Buy, or tell the assistant “buy 1 share of SPY”.', '还没有持仓。在列表里选一只点“买入”，或者对助手说“买1股SPY”。')}</p> : (
            <ul className={LIST}>
              {held.data.items.map((p) => (
                <li key={p.symbol} className="flex items-center gap-3 px-4 py-3">
                  <div className="min-w-0 flex-1">
                    <p className="font-semibold">{p.name} <span className="text-xs text-ink2">{p.symbol}</span></p>
                    <p className="num text-xs text-ink2">{tr(`${p.shares} shares · cost ${yuan(p.cost_fen)}`, `${p.shares} 股 · 成本 ${yuan(p.cost_fen)}`)}</p>
                  </div>
                  <div className="text-right">
                    <p className="num font-semibold">{p.value_fen === null ? '—' : yuan(p.value_fen)}</p>
                    {p.gain_fen !== null && <p className={`num text-xs font-semibold ${p.gain_fen >= 0 ? 'text-jade' : 'text-cinnabar'}`}>{p.gain_fen >= 0 ? '+' : ''}{yuan(p.gain_fen)}</p>}
                  </div>
                  <button type="button" className="btn btn-line px-3 text-sm" disabled={!!pending} onClick={() => ask(tr(`Sell my ${p.name} shares`, `卖掉${p.name}`))}>{tr('Sell', '卖出')}</button>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>

      {list.isError ? <LoadError retry={() => void list.refetch()} /> : !list.data ? <div className="mt-8 h-64 animate-pulse rounded-box bg-paper2" /> :
        !items.length ? <p className={`${EMPTY} mt-8`}>{tr('Market prices are not available on this server.', '这台服务器暂时没有行情数据。')}</p> :
        MARKETS.map(([key, en, zh]) => (
          <Section key={key} title={tr(en, zh)} className="mt-8">
            <ul className={LIST}>
              {items.filter((i) => i.market === key).map((row) => (
                <li key={row.symbol}>
                  <button type="button" onClick={() => { setSymbol(row.symbol); window.scrollTo({ top: 0, behavior: 'smooth' }) }}
                    aria-pressed={row.symbol === symbol}
                    className={`flex w-full items-center gap-3 px-4 py-3 text-left ${row.symbol === symbol ? 'bg-[var(--accent-wash)]' : ''}`}>
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-semibold">{row.name} {row.kind !== 'index' && <span className="text-xs font-normal text-ink2">{row.symbol}</span>}</p>
                      <p className="truncate text-xs text-ink2">{[row.cap && tr(`cap ${row.cap}`, `市值 ${row.cap}`), row.open ? tr('open', '交易中') : tr('closed', '休市'),
                        row.kind === 'stock' && `R${row.risk}`, row.kind === 'etf' && `${tr('fund', '基金')} R${row.risk}`].filter(Boolean).join(' · ')}</p>
                    </div>
                    <Spark points={row.spark} up={(row.spark[row.spark.length - 1] ?? 0) >= (row.spark[0] ?? 0)} />
                    <div className="w-24 text-right">
                      <p className="num font-semibold">{row.price}</p>
                      <Move pct={row.change_pct} />
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          </Section>
        ))}

      <p className="mt-6 text-xs text-ink2">
        {tr('Prices from Tencent Securities, each checked against Yahoo Finance; orders go ahead only on a checked price. The stock market carries risk. Demo: the partner broker is simulated, the prices are real, the money is demo money. For real, mainland residents reach US shares through approved channels such as QDII funds.',
          '行情来自腾讯证券，逐一与雅虎财经核对，只按核对过的价格成交。股市有风险，入市需谨慎。演示：合作券商为模拟，行情为真实数据，资金为演示资金；真实环境中，内地居民投资美股需通过合规跨境渠道（如 QDII 基金）。')}
      </p>
    </main>
  )
}
