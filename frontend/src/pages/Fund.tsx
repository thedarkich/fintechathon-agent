import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import type { Candles, FundProfile } from '../api/types'
import { useLang } from '../i18n'
import { ActionButton } from '../components/ActionButton'
import { Badge, EMPTY, LoadError } from '../components/bits'
import { ErrorBoundary } from '../components/ErrorBoundary'
import { PriceChart, volumeText } from '../components/PriceChart'
import { useChat } from '../lib/chat'
import { MyFunds, Plans, RiskTag, moveTone, pctText } from './Wealth'

function fmt(v: number | null | undefined, digits: number) {
  return v === null || v === undefined ? '—' : v.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })
}

/** One fund's own page: like 行情, but only this fund. Its candles and indicators, everything about it (what it follows,
 * who runs it, today's trading, its size, its year), where it can be bought, what the customer holds of it and the
 * funds beside it. Every figure is the source's or worked out by the bank; buying goes through the assistant's card. */
export default function FundPage() {
  const { symbol = '' } = useParams()
  const code = symbol.toUpperCase()
  const { tr, lang } = useLang()
  const zh = lang === 'zh'
  const { send, pending } = useChat()
  const ask = (text: string) => void send(text)
  // 买入 or 定投 on the fund list opens this page with that choice made (?mode=buy|plan)
  const [params, setParams] = useSearchParams()
  const mode: 'buy' | 'plan' = params.get('mode') === 'plan' ? 'plan' : 'buy'
  const setMode = (m: 'buy' | 'plan') => setParams({ mode: m }, { replace: true })
  const profile = useQuery({ queryKey: ['fund', code, lang], queryFn: () => api.fund(code, lang), refetchInterval: 30_000 })
  const candles = useQuery({ queryKey: ['market', 'candles', code, lang], queryFn: () => api.marketCandles(code, lang), refetchInterval: 60_000 })
  const shelf = useQuery({ queryKey: ['funds', lang], queryFn: () => api.funds(lang), refetchInterval: 30_000 })
  const p: FundProfile | undefined = profile.data
  const c: Candles | undefined = candles.data
  const digits = p ? (p.price < 10 ? 3 : 2) : 3
  const px = (v: number | null | undefined) => (v === null || v === undefined ? '—' : `¥${fmt(v, digits)}`)
  const money = (wan: number | null) => {
    if (wan === null) return '—'
    if (zh) return wan >= 10_000 ? `${(wan / 10_000).toFixed(2)} 亿元` : `${wan.toFixed(0)} 万元`
    const y = wan * 10_000
    return y >= 1e9 ? `¥${(y / 1e9).toFixed(2)} bn` : `¥${(y / 1e6).toFixed(1)} m`
  }
  const size = (yi: number | null) => (yi === null ? '—' : zh ? `${yi.toLocaleString('zh-CN', { maximumFractionDigits: 1 })} 亿元` : `¥${(yi / 10).toFixed(1)} bn`)
  const where = () => document.getElementById('fund-where')?.scrollIntoView({ behavior: 'smooth', block: 'start' })

  if (profile.isError) {
    return <main tabIndex={-1} className="page-content scope-wealth invest-page"><LoadError retry={() => void profile.refetch()} /></main>
  }
  const held = (shelf.data?.held ?? []).filter((h) => h.symbol === code)
  const plans = shelf.data ? { ...shelf.data.plans, items: shelf.data.plans.items.filter((i) => i.symbol === code) } : null
  const related = p ? (shelf.data?.items ?? []).filter((f) => f.symbol !== code && (f.manager === p.manager || f.group === p.group)) : []

  return (
    <main tabIndex={-1} className="page-content scope-wealth invest-page">
      <nav aria-label={tr('Breadcrumb', '位置')} className="mb-3 flex flex-wrap items-center gap-1.5 text-sm text-ink2">
        <Link to="/wealth" className="hover:underline">{tr('Invest', '理财')}</Link><span aria-hidden>›</span>
        <Link to="/wealth?tab=funds" className="hover:underline">{tr('Funds', '基金')}</Link><span aria-hidden>›</span>
        <span className="text-ink">{p?.name ?? code}</span>
      </nav>

      {!p ? <div className="h-72 animate-pulse rounded-box bg-paper2" /> : <>
        {/* the fund: name, who runs it, what it follows, its price now, and what can be done */}
        <section className="inv-panel">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="min-w-0">
              <h1 className="flex flex-wrap items-center gap-2 text-2xl font-bold">
                {p.name}<span className="num text-base font-medium text-ink2">{p.symbol}</span>
                {c && <Badge tone="grey">{c.exchange}</Badge>}<Badge tone="grey">ETF</Badge><Badge tone="grey">{p.group_name}</Badge>
              </h1>
              <p className="mt-1 text-sm text-ink2">{tr(`Run by ${p.manager_name} · follows ${p.tracks}`, `${p.manager_name}管理 · 跟踪${p.tracks}`)}</p>
              <p className="mt-3 flex flex-wrap items-baseline gap-x-3">
                <span className="num text-[2.3rem] font-bold leading-none">{p.price_text}</span>
                <span className={`num text-lg font-semibold ${moveTone(p.change_pct, lang)}`}>
                  {c ? `${c.quote.change > 0 ? '+' : ''}${fmt(c.quote.change, digits)} ` : ''}({pctText(p.change_pct)})</span>
              </p>
              <p className="mt-2 flex flex-wrap items-center gap-2 text-xs text-ink2">
                <span className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 font-semibold ${p.open ? 'bg-[var(--accent-wash)] text-jade' : 'bg-[var(--field)]'}`}>
                  {p.open ? tr('Market open', '交易中') : tr('Market closed · last price', '休市 · 最近价格')}</span>
                <span>{p.at}</span><span>{p.source}</span>
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <RiskTag level={p.risk} />
              {c?.limit_pct ? <Badge tone="grey">{tr(`Daily limit ±${c.limit_pct}%`, `涨跌幅限制 ±${c.limit_pct}%`)}</Badge> : null}
              {(p.can_buy ?? p.suitable) ? <>
                <button type="button" className="btn btn-ink px-5" onClick={() => { setMode('buy'); where() }}>{tr('Buy', '买入')}</button>
                <button type="button" className="btn btn-line px-5" onClick={() => { setMode('plan'); where() }}>{tr('Monthly', '定投')}</button>
              </> : <span className="inv-locked">{tr('Above your risk level', '超出你的风险等级')}</span>}

            </div>
          </div>
          <div className="product-secondary-actions">
              <button type="button" className="btn btn-line px-4" disabled={!!pending} onClick={() => ask(tr(`Should I buy ${p.symbol}?`, `${p.name_zh}现在能买吗`))}>{tr('Does it fit me?', '适合我买吗')}</button>
              <ActionButton className="btn btn-line px-4" action="market_watch" args={{ symbol: p.symbol }} title={tr('Price alerts · ', '行情提醒 · ') + p.name}
                description={tr('Enable alerts on sharp price moves for this fund.', '开启此基金大涨大跌提醒。')}>{tr('Alert me on sharp moves', '大涨大跌提醒我')}</ActionButton>
          </div>
        </section>

        <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(0,1fr)_380px]">
          {/* where it can be bought, beside the chart: the bank or the partner broker, once or every month */}
          <aside id="fund-where" className="min-w-0 scroll-mt-28 xl:order-2">
            <div className="inv-panel xl:sticky xl:top-[calc(var(--header-h)+16px)]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-lg font-bold">{mode === 'buy' ? tr('Where to buy', '在哪里买') : tr('Where to invest monthly', '在哪里定投')}</h2>
                <div className="inv-tabs !inline-flex !shadow-none !bg-[var(--field)]" role="group" aria-label={tr('Buy once or monthly', '买入或定投')}>
                  <button type="button" aria-pressed={mode === 'buy'} onClick={() => setMode('buy')}>{tr('Buy once', '买入')}</button>
                  <button type="button" aria-pressed={mode === 'plan'} onClick={() => setMode('plan')}>{tr('Monthly', '定投')}</button>
                </div>
              </div>
              {!(p.can_buy ?? p.suitable) ? <p className="inv-warn mt-4">{tr(`This fund is R${p.risk}, above your risk level, so it can't be bought.`, `这只基金风险等级 R${p.risk}，高于你的风险等级，不能购买。`)}</p> : (
                <div className="mt-4 space-y-3">
                  {(p.channels ?? []).map((ch) => (
                    <div key={ch.code} className="rounded-[14px] border border-[var(--inv-rule)] p-4">
                      <p className="font-semibold">{ch.name}</p>
                      <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
                        <div><dt className="inv-label">{tr('Price', '价格')}</dt><dd className="num font-semibold">{ch.price} <span className="text-xs font-normal text-ink2">{ch.price_note}</span></dd></div>
                        <div><dt className="inv-label">{tr('Minimum', '起购')}</dt><dd>{ch.min}</dd></div>
                        <div><dt className="inv-label">{tr('Fees', '费用')}</dt><dd>{ch.fee}<span className="block text-xs text-ink2">{ch.sell}</span></dd></div>
                        <div><dt className="inv-label">{mode === 'buy' ? tr('How it settles', '成交与确认') : tr('Each month', '定投方式')}</dt><dd className="text-ink2">{mode === 'buy' ? ch.settle : ch.plan}</dd></div>
                      </dl>
                      <ActionButton className="btn btn-ink mt-3 min-h-11 w-full text-sm"
                        title={p.name + ' · ' + ch.name}
                        description={ch.fee + ' · ' + ch.sell + '\n' + (mode === 'plan' ? ch.plan : ch.settle)}
                        action={mode === 'plan' ? 'invest_plan_create' : 'fund_buy'} args={{ symbol: p.symbol, channel: ch.code }}
                        fields={mode === 'plan' ? [
                          { name: 'amount_yuan', label: tr('Monthly amount (CNY)', '每月金额（元）'), type: 'number', min: ch.min_fen / 100, step: 0.01 },
                          { name: 'day', label: tr('Day of each month (1–31)', '每月扣款日（1–31）'), type: 'number', min: 1, max: 31, step: 1 },
                          { name: 'first_now', label: tr('Also make the first purchase now', '现在同时进行首笔买入'), type: 'checkbox', value: false },
                        ] : ch.code === 'bank' ? [
                          { name: 'amount_yuan', label: tr('Amount (CNY)', '金额（元）'), type: 'number', min: ch.min_fen / 100, step: 0.01 },
                        ] : [
                          { name: 'units', label: tr('Units (whole lots of ' + p.lot + ')', '份额（' + p.lot + '份的整数倍）'), type: 'number', min: p.lot, step: p.lot, value: p.lot },
                        ]}>
                        {mode === 'buy' ? tr('Buy through this institution', '通过此机构买入') : tr('Set up monthly plan', '设置定投')}
                      </ActionButton>
                    </div>
                  ))}
                </div>
              )}
              <p className="mt-3 text-xs leading-relaxed text-ink2">{shelf.data?.bank_note} {tr('Enter your amount and review the order here. Nothing is bought until you confirm.', '填写金额后在此核对订单，确认前不会买入。')}</p>
            </div>
          </aside>
          <div className="min-w-0 space-y-4 xl:order-1">
          {/* its candles and indicators, the same chart as 行情 */}
          <section className="card p-5 max-sm:p-4">
            {candles.isError ? <LoadError retry={() => void candles.refetch()} /> : !c ? <div className="h-[460px] animate-pulse rounded-box bg-paper2" />
              : c.bars.length >= 2 ? <ErrorBoundary resetKey={c.symbol} zh={zh}><PriceChart key={c.symbol} data={c} /></ErrorBoundary>
                : <p className={EMPTY}>{tr('The price history is still loading.', '历史行情还在读取中。')}</p>}
          </section>

          <div className="grid gap-4 2xl:grid-cols-2">
            {/* everything about it, as the source and the bank's own working give it */}
            <section className="card p-5 max-sm:p-4">
              <h2 className="mb-3 text-sm font-semibold">{tr('Fund profile and today', '基金档案与今日行情')}</h2>
              <dl className="grid grid-cols-2 gap-x-6 gap-y-2.5 text-sm max-sm:grid-cols-1">
                {([
                  [tr('Follows', '跟踪标的'), p.tracks], [tr('Fund company', '基金管理人'), p.manager_name],
                  [tr('Kind', '类型'), p.group_name], [tr('Trading unit', '交易单位'), tr(`${p.lot} units a lot`, `1手=${p.lot}份`)],
                  [tr('Size on the exchange', '场内规模'), size(p.size_yi)], [tr('One lot now', '一手约'), p.lot_fen ? `¥${(p.lot_fen / 100).toLocaleString('en-US', { minimumFractionDigits: 2 })}` : '—'],
                  [tr('Open', '今开'), px(p.day_open)], [tr('Previous close', '昨收'), px(p.prev_close)],
                  [tr('Day high', '最高'), px(p.day_high)], [tr('Day low', '最低'), px(p.day_low)],
                  [tr('Turnover', '成交额'), money(p.turnover_wan)], [tr('Volume', '成交量'), c ? volumeText(c.stats.volume, zh) : '—'],
                  [tr('Turnover rate', '换手率'), p.turnover_rate === null ? '—' : `${p.turnover_rate.toFixed(2)}%`], [tr('Day range', '振幅'), p.amplitude === null ? '—' : `${p.amplitude.toFixed(2)}%`],
                  [tr('Limit up', '涨停价'), px(p.limit_up)], [tr('Limit down', '跌停价'), px(p.limit_down)],
                  [tr('52-week high', '52周最高'), px(p.high_52w)], [tr('52-week low', '52周最低'), px(p.low_52w)],
                  [tr('1 month', '近1月'), pctText(p.r1m)], [tr('3 months', '近3月'), pctText(p.r3m)],
                  [tr('1 year', '近1年'), pctText(p.r1y)], [tr('Largest fall in a year', '近一年最大回撤'), p.max_dd_1y === null ? '—' : `−${p.max_dd_1y.toFixed(2)}%`],
                  [p.beta_index_name ? tr(`Beta (vs ${p.beta_index_name[1]}, 1y)`, `贝塔 β（相对${p.beta_index_name[0]}，近一年）`) : tr('Beta (1y)', '贝塔 β（近一年）'),
                    p.beta === null || p.beta === undefined ? '—' : p.beta.toFixed(2)],
                ] as [string, string][]).map(([k, v]) => (
                  <div key={k} className="flex items-baseline justify-between gap-3 border-b border-[var(--rule)] pb-2">
                    <dt className="text-ink2">{k}</dt><dd className="num text-right font-semibold">{v}</dd>
                  </div>
                ))}
              </dl>
              <p className="mt-3 text-xs text-ink2">{tr('Past changes are from closing prices, dividends not added back; past performance doesn’t predict the future. Size is the market value of the units on issue, as the source gives it.',
                '近期涨跌按收盘价计算，未含分红；过往表现不代表未来。场内规模为数据源给出的场内份额市值。')}</p>
            </section>

            {/* what the indicators show now: facts about past prices, never a signal */}
            <section className="card p-5 max-sm:p-4">
              <h2 className="mb-3 text-sm font-semibold">{tr('Technical indicators (daily)', '技术指标（日线）')}</h2>
              {!c?.notes.length ? <p className={EMPTY}>{tr('Not enough history yet.', '历史数据还不够。')}</p> : (
                <ul className="space-y-2.5 text-sm">
                  {c.notes.map((n) => (
                    <li key={n.name} className="grid grid-cols-[6.5rem_minmax(0,1fr)_auto] items-baseline gap-3 border-b border-[var(--rule)] pb-2">
                      <span className="num font-semibold">{n.name}</span><span className="text-ink2">{n.note}</span>
                      <span className="num font-semibold">{fmt(n.value, n.name.startsWith('MA') ? digits : 2)}</span>
                    </li>
                  ))}
                </ul>
              )}
              <p className="mt-3 text-xs text-ink2">{tr('Indicators describe past prices only; they don’t predict prices and are not investment advice.', '技术指标只描述过去的价格，不预测未来走势，不构成投资建议。')}</p>
            </section>
          </div>
          </div>
        </div>

        {/* what the customer holds of it, and their monthly plan in it */}
        {(held.length > 0 || (plans?.items.length ?? 0) > 0) && (
          <section className="mt-8">
            <MyFunds items={held} busy={!!pending} ask={ask} />
            {plans && <Plans p={plans} busy={!!pending} ask={ask} />}
          </section>
        )}

        {/* the funds beside it: the same company's, and others that hold the same kind of thing */}
        {related.length > 0 && (
          <section className="mt-8">
            <h2 className="section-title mb-3">{tr(`Same company or same kind`, `同一基金公司 · 同类基金`)}</h2>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {related.map((f) => (
                <Link key={f.symbol} to={`/fund/${f.symbol}`} className="inv-panel !p-4 hover:bg-[var(--inv-wash)]">
                  <p className="font-semibold">{f.name} <span className="num text-sm font-normal text-ink2">{f.symbol}</span></p>
                  <p className="text-xs text-ink2">{f.manager_name} · {f.group_name} · R{f.risk}</p>
                  <p className="mt-2 flex items-baseline justify-between gap-2">
                    <span className="num font-semibold">{f.price_text} <span className={`text-xs ${moveTone(f.change_pct, lang)}`}>{pctText(f.change_pct)}</span></span>
                    <span className={`num text-xs ${moveTone(f.r1y ?? 0, lang)}`}>{tr('1y', '近1年')} {pctText(f.r1y)}</span>
                  </p>
                </Link>
              ))}
            </div>
          </section>
        )}
        <p className="mt-6 text-xs leading-5 text-ink2">{shelf.data?.warning} {tr('Prices from Tencent Securities, each checked against Yahoo Finance; the partner broker is simulated and the money is demo money.', '行情来自腾讯证券，逐一与雅虎财经核对；合作券商为模拟，资金为演示资金。')}</p>
      </>}
    </main>
  )
}
