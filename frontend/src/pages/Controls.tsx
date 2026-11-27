import { useState, type FormEvent } from 'react'
import { Link, Navigate, useSearchParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Lock, Snowflake, SlidersHorizontal, ShieldAlert, ChevronRight, Plus } from 'lucide-react'
import { api, errorText } from '../api/client'
import type { BankCard } from '../api/types'
import { ActionButton } from '../components/ActionButton'
import { useLang } from '../i18n'
import { Badge, EMPTY, LIST, LoadError, Notice, PageHead, PageTabs, Section, useTab } from '../components/bits'
import { usePhone } from '../components/Verify'
import { useAuth } from '../lib/auth'
import { useOverview } from '../lib/bank'
import { useChat } from '../lib/chat'
import { yuan } from '../lib/format'
import { createPasskey, passkeysSupported } from '../lib/passkey'

type Status = { tone: 'ok' | 'err' | 'wait'; text: string } | null

/** Card 04, card management: the cards and their switches, and the safety lock and passkeys. */
export default function Controls() {
  const [params] = useSearchParams()
  // subscriptions have their own page now; an older link still lands there
  if (params.get('tab') === 'subscriptions') return <Navigate to="/subscriptions" replace />
  if (params.get('tab') === 'savings') return <Navigate to="/wealth?tab=savings" replace />
  return <CardsPage />
}

function CardsPage() {
  const { tr, lang } = useLang()
  const overview = useOverview()
  const { pending } = useChat()
  const [tab, setTab] = useTab(['cards', 'security'] as const, 'cards')
  const [status, setStatus] = useState<Status>(null)
  const [params, setParams] = useSearchParams()
  const selected = overview.data?.cards.find((card) => card.id === params.get('card')) ?? overview.data?.cards[0]
  const chooseCard = (id: string) => { const next = new URLSearchParams(params); next.set('card', id); setParams(next, { replace: true }) }
  const d = overview.data
  const locked = (d?.locks ?? []).length > 0

  return (
    <main tabIndex={-1} className="page-content scope-cards">
      <PageHead title={tr('Cards', '卡片')} description={tr('Choose a card to manage payments, limits and protection.', '选择银行卡，管理支付方式、限额与安全。')}
        right={tab === 'cards' ? <ActionButton className="btn btn-line px-4" title={tr('New virtual card', '申请虚拟卡')} action="card_apply" args={{ kind: 'virtual' }}
          description={tr('Online payments only. Set a daily limit up to ¥2,000.', '仅用于网上支付，日限额最高为2,000元。')}
          fields={[{ name: 'purpose', label: tr('Card label (optional)', '用途（可选）'), optional: true }, { name: 'daily_limit_yuan', label: tr('Daily limit (CNY)', '日限额（元）'), type: 'number', min: 0.01, max: 2000, step: 0.01, value: 2000 }]}><Plus size={16} aria-hidden />{tr('New virtual card', '申请虚拟卡')}</ActionButton> : undefined} />
      <PageTabs label={tr('Cards', '卡片')} value={tab} onChange={setTab}
        options={[['cards', tr('Cards', '银行卡')], ['security', locked ? tr('Security (locked)', '安全（已锁定）') : tr('Security', '安全')]] as const} />
      {!d ? (overview.isError ? <LoadError retry={() => void overview.refetch()} /> : <div className="h-64 animate-pulse rounded-box bg-paper2" />) : <>
        {tab === 'cards' && <>
          {!d.cards.length ? <p className={EMPTY}>{tr('No cards yet. Apply for a virtual card to get started.', '暂无银行卡，可以先申请一张虚拟卡。')}</p> : <div className="card-manager">
            <aside className="card-picker" aria-label={tr('Choose a card', '选择银行卡')}>
              <h2>{tr('Your cards', '我的银行卡')} <span className="text-ink2">{d.cards.length}</span></h2>
              <div className="card-picker-list">
                {d.cards.map((card) => <button key={card.id} type="button" className="card-choice" aria-pressed={selected?.id === card.id}
                  onClick={() => chooseCard(card.id)} aria-controls="selected-card">
                  <CardFace card={card} />
                  <span className="min-w-0 flex-1 text-left"><strong className="block">{card.name}</strong><span className="block text-sm text-ink2">•••• {card.last4}</span></span>
                  <ChevronRight size={18} aria-hidden className="shrink-0 text-ink2" />
                </button>)}
              </div>
              <p className="mt-4 text-xs leading-5 text-ink2">{tr('Review and confirm changes here. Your settings stay as shown until you confirm.', '在此核对并确认修改，确认前保持当前设置。')}</p>
              <Link className="mt-4 inline-flex min-h-11 items-center text-sm font-semibold text-jade hover:underline" to="/wealth?tab=savings">{tr('Looking for deposits? Go to Savings', '查看存款？前往储蓄')}</Link>
            </aside>
            {selected && <CardTile key={selected.id} card={selected} busy={!!pending} />}
          </div>}
        </>}

        {tab === 'security' && <div className="grid items-start gap-8 lg:grid-cols-2">
          <LockPanel />
          <PasskeyPanel setStatus={setStatus} />
          <AssistantLimitsPanel />
        </div>}
      </>}

      {status && (
        <div role="status" className="fixed inset-x-0 bottom-[var(--tabbar-h)] z-40 px-4 pb-4">
          <div className={`card mx-auto flex max-w-xl items-center gap-3 px-4 py-3 ${status.tone === 'err' ? 'text-cinnabar' : ''}`}>
            <span className="min-w-0 flex-1 text-body">{status.text}</span>
            {status.tone !== 'wait' && <button type="button" className="grid h-10 w-10 place-items-center text-ink2" onClick={() => setStatus(null)} aria-label={lang === 'zh' ? '关闭' : 'Dismiss'}>✕</button>}
          </div>
        </div>
      )}
    </main>
  )
}

/** The card itself, small: green for the debit card, dark for the virtual one, grey with a lock when it can't be used. */
function CardFace({ card: c }: { card: BankCard }) {
  const { tr } = useLang()
  const off = c.status === 'frozen' || c.status === 'lost'
  const face = off ? 'linear-gradient(135deg, #8a929c, #6b737d)' : c.kind === 'virtual' ? 'linear-gradient(125deg, #292b49, #435161 72%, #476d67)' : 'var(--hero)'
  return (
    <div className="payment-card-face relative flex h-[76px] w-[120px] shrink-0 flex-col justify-between overflow-hidden rounded-box p-2.5 text-white shadow-[0_6px_16px_var(--shadow)]" style={{ background: face }} aria-hidden>
      <span className="flex items-center justify-between text-[0.62rem] font-semibold opacity-90">{tr('Central Union', '中联银行')}<span>{c.kind === 'virtual' ? tr('Virtual', '虚拟') : tr('Debit', '借记')}</span></span>
      {c.kind === 'debit' && <span className="h-3.5 w-5 rounded-[3px] bg-[#e9d18c]" />}
      <span className="font-mono text-xs tracking-wider">•••• {c.last4}</span>
      {off && <span className="absolute inset-0 grid place-items-center bg-black/25"><Lock size={20} /></span>}
    </div>
  )
}

function CardTile({ card: c, busy }: { card: BankCard; busy: boolean }) {
  const { tr } = useLang()
  const lost = c.status === 'lost'
  const available = c.status === 'active' || c.status === 'frozen'
  const switches = [
    ['online', c.online, tr('Online payments', '网上支付'), tr('Shopping on websites and in apps', '在网站和应用中付款'), tr('online payments', '网上支付')],
    ['overseas', c.overseas, tr('Overseas payments', '境外支付'), tr('Payments outside the mainland', '在中国内地以外地区付款'), tr('overseas payments', '境外支付')],
    ['atm', c.atm, tr('ATM withdrawals', 'ATM 取现'), tr('Withdraw cash from an ATM', '使用自动柜员机提取现金'), tr('ATM withdrawals', 'ATM 取现')],
    ['contactless', c.contactless, tr('Contactless payments', '闪付'), tr('Tap the card to pay', '感应银行卡付款'), tr('contactless', '闪付')],
  ] as const
  const state = { active: tr('Active', '正常'), frozen: tr('Frozen', '已冻结'), lost: tr('Reported lost', '已挂失'), pending: tr('On its way', '寄送中') }[c.status]
  return (
    <section id="selected-card" aria-label={tr('Selected card', '当前银行卡')} className="card card-detail">
      <header className="card-detail-heading">
        <div><p className="text-sm text-ink2">{tr('Managing card', '正在管理')}</p><h2 className="mt-1 text-xl font-semibold">{c.name} <span className="num font-normal text-ink2">•••• {c.last4}</span></h2>
          <p className="mt-1 text-sm text-ink2">{tr('Expires ', '有效期 ')}{c.expires}</p></div>
        <Badge tone={c.status === 'active' ? 'green' : c.status === 'frozen' || lost ? 'red' : 'grey'}>{state}</Badge>
      </header>
      {available && <>
        <div className="card-quick-actions">
          <div><p className="text-sm font-semibold">{c.status === 'frozen' ? tr('Card frozen', '银行卡已冻结') : tr('Temporarily stop this card', '临时停用此卡')}</p>
            <p className="mt-1 text-xs text-ink2">{tr('Use freeze if the card is misplaced; you can unfreeze it later.', '暂时找不到卡时可先冻结，之后可以解冻。')}</p></div>
          <ActionButton className="btn btn-line px-4" disabled={busy} action={c.status === 'active' ? 'card_freeze' : 'card_unfreeze'} args={{ card: c.last4 }}
            title={c.name + ' · ' + (c.status === 'active' ? tr('Freeze card', '冻结银行卡') : tr('Unfreeze card', '解冻银行卡'))}
            description={tr('Review the selected card before confirming this change.', '请核对所选银行卡后再确认操作。')}>
            <Snowflake size={16} aria-hidden />{c.status === 'active' ? tr('Freeze card', '冻结银行卡') : tr('Unfreeze card', '解冻银行卡')}</ActionButton>
        </div>
        <div className="card-limit-row">
          <div><p className="text-sm text-ink2">{tr('Daily spending limit', '每日支付限额')}</p><p className="num mt-1 text-2xl font-semibold">{yuan(c.daily_limit_fen)}</p></div>
          <ActionButton disabled={busy} action="card_limit" args={{ card: c.last4 }} title={c.name + ' · ' + tr('Change limit', '调整限额')}
            fields={[{ name: 'daily_limit_yuan', label: tr('Daily limit (CNY)', '日限额（元）'), type: 'number', min: 0.01, step: 0.01, value: c.daily_limit_fen / 100 }]}><SlidersHorizontal size={16} aria-hidden />{tr('Change limit', '调整限额')}</ActionButton>
        </div>
        <section aria-label={tr('Payment settings', '支付设置')}>
          <h3 className="mb-1 text-base font-semibold">{tr('Payment settings', '支付设置')}</h3>
          {c.status === 'frozen' && <p className="mb-2 text-xs text-ink2">{tr('Saved settings are shown below. The card remains frozen until you unfreeze it.', '以下为已保存设置，解冻前银行卡仍处于冻结状态。')}</p>}
          <div className="card-settings">
            {switches.map(([key, on, label, description]) => <div key={key} className="card-setting-row">
              <div className="min-w-0"><p className="font-medium">{label} <span className={'card-setting-state ' + (on ? 'is-on' : '')}>{on ? tr('On', '已开') : tr('Off', '已关')}</span></p><p className="mt-1 text-xs text-ink2">{description}</p></div>
              <ActionButton className="btn btn-line px-4 text-sm" disabled={busy} action="card_restrict" args={{ card: c.last4, [key]: !on }}
                ariaLabel={(on ? tr('Turn off ', '关闭') : tr('Turn on ', '开启')) + label} title={c.name + ' · ' + label} description={on ? tr('Turn off this payment method?', '关闭此支付方式？') : tr('Turn on this payment method? Strong verification is required.', '开启此支付方式需要强验证。')}>
                {on ? tr('Turn off', '关闭') : tr('Turn on', '开启')}</ActionButton>
            </div>)}
          </div>
        </section>
        <div className="card-loss-area">
          <div><h3 className="flex items-center gap-2 text-sm font-semibold"><ShieldAlert size={17} aria-hidden />{tr('Lost or stolen?', '银行卡丢失或被盗？')}</h3>
            <p className="mt-1 text-xs text-ink2">{tr('Report a card that is permanently missing and choose whether to replace it.', '确认卡片丢失时可申请挂失，并选择是否补办。')}</p></div>
          <ActionButton className="btn btn-line px-4 text-sm text-cinnabar" disabled={busy} action="card_report_lost" args={{ card: c.last4 }}
            title={c.name + ' · ' + tr('Report lost', '挂失')}
            description={tr('Reporting lost permanently disables this card. If it is only misplaced, use Freeze instead.', '挂失将永久停用此卡。如只是暂时找不到，请使用冻结。')}
            fields={[{ name: 'reissue', label: tr('Request a replacement card', '申请补办新卡'), type: 'checkbox', value: true }]}>
            {tr('Report lost', '挂失')}</ActionButton>
        </div>
      </>}
      {!available && <p className="mt-6 rounded-xl bg-paper2 p-4 text-sm text-ink2">{lost ? tr('This card has been reported lost. Payment controls are unavailable.', '此卡已挂失，无法调整支付设置。') : tr('This card is on its way. Controls will be available when it is active.', '此卡正在寄送中，启用后可管理支付设置。')}</p>}
    </section>
  )
}

/** What Foxy may pay for the customer, by the customer's own limits, on top of the bank's rules. A change is a request
 * through the chat like any other: tightening is a tap, loosening needs the PIN and a code. */
function AssistantLimitsPanel() {
  const { tr } = useLang()
  const limits = useQuery({ queryKey: ['assistant-limits'], queryFn: api.assistantLimits })
  const l = limits.data
  return (
    <Section title={tr('What Foxy may pay', '小狐的付款权限')}>
      <div className="card space-y-3 p-4 text-sm" data-testid="assistant-limits">
        <p className="text-ink2">{tr('Your own limits on what I may pay for you, on top of the bank’s rules. Tightening takes a tap; loosening needs your PIN and a code.', '你给小狐设的限制，在银行规则之上再加一层。收紧点一下确认即可；放宽要交易密码和验证码。')}</p>
        {l && (
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
            <dt className="text-ink2">{tr('Most a day', '每天最多')}</dt>
            <dd className="font-semibold">{l.daily_fen === null ? tr('No cap of yours (the bank’s rules only)', '未设（只按银行规则）') : yuan(l.daily_fen)}</dd>
            <dt className="text-ink2">{tr('New payees', '新收款人')}</dt>
            <dd className="font-semibold">{l.known_payees_only ? tr('Only payees saved at least a day', '只付给保存满一天的收款人') : tr('Allowed, by the bank’s rules', '允许（按银行规则）')}</dd>
          </dl>
        )}
        <div className="flex flex-wrap gap-2">
          <ActionButton action="assistant_limits" title={tr('Set Foxy’s daily cap', '设置小狐每日限额')} disabled={!l}
            fields={[{ name: 'daily_yuan', label: tr('Daily cap (CNY)', '每日上限（元）'), type: 'number', min: 0.01, max: 50000, step: 0.01, value: l?.daily_fen ? l.daily_fen / 100 : '' }]}>{tr('Set the cap', '设上限')}</ActionButton>
          {l?.daily_fen != null && <ActionButton action="assistant_limits" args={{ daily_yuan: 0 }} title={tr('Remove my cap', '取消上限')}
            description={tr('The bank’s limits still apply. Removing your cap requires strong verification.', '银行限额仍然生效，取消个人上限需要强验证。')}>{tr('Remove my cap', '取消上限')}</ActionButton>}
          <ActionButton action="assistant_limits" args={{ known_payees_only: !l?.known_payees_only }} disabled={!l}
            title={l?.known_payees_only ? tr('Allow new payees again', '重新允许新收款人') : tr('Only payees I’ve saved', '只付给保存过的收款人')}
            description={tr('Review the change to Foxy’s payment permissions.', '核对小狐付款权限的变更。')}>
            {l?.known_payees_only ? tr('Allow new payees again', '重新允许新收款人') : tr('Only payees I’ve saved', '只付给保存过的收款人')}
          </ActionButton>
        </div>
      </div>
    </Section>
  )
}

function LockPanel() {
  const { tr, lang } = useLang()
  const { user } = useAuth()
  const overview = useOverview()
  const qc = useQueryClient()
  const [pin, setPin] = useState('')
  const [code, setCode] = useState('')
  const [challenge, setChallenge] = useState<string | null>(null)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const phone = usePhone(!!challenge)
  const locks = overview.data?.locks ?? []
  const sendCode = async () => {
    if (busy) return
    setMessage(''); setBusy(true)
    try { setChallenge((await api.unlockSms()).challenge_id) } catch (err) { setMessage(errorText(err, lang)) } finally { setBusy(false) }
  }
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (busy || !challenge) return
    setBusy(true)
    try {
      await api.unlock(pin, challenge, code, lang)
      setMessage(tr('Unlocked.', '已解除。')); setPin(''); setCode(''); setChallenge(null)
      void qc.invalidateQueries()
    } catch (err) { setMessage(errorText(err, lang)) } finally { setBusy(false) }
  }
  return (
    <Section id="security" title={tr('Safety lock', '安全锁')}
      aside={<Badge tone={locks.length ? 'red' : 'green'}>{locks.length ? tr('On', '已开启') : tr('Off', '未开启')}</Badge>}>
      <div className="card space-y-3 p-5 max-sm:p-4">
        {locks.length === 0 ? <p className="text-sm text-ink2">{tr('Turns on by itself after repeated failed checks or attempts to get around the rules.', '多次验证失败或试图绕过规则时会自动开启。')}</p> : (
          <>
            {locks.map((l, i) => <Notice key={`${l.scope}-${l.reason}-${i}`} tone="alert">{l.text}</Notice>)}
            {locks.some((l) => l.scope !== 'red') && (
              <form onSubmit={submit} className="grid gap-2">
                <input className="field num tracking-[0.4em]" type="password" inputMode="numeric" maxLength={6} placeholder={tr('Transaction PIN', '交易密码')} value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))} aria-label={tr('Transaction PIN', '交易密码')} />
                {user?.demo_pin && (
                  <p className="flex items-center justify-between gap-2 text-xs text-ink2">
                    {tr(`Demo account: the PIN is ${user.demo_pin}`, `演示账户：交易密码是 ${user.demo_pin}`)}
                    <button type="button" className="min-h-10 px-2 font-semibold text-[var(--action)]" onClick={() => setPin(user.demo_pin ?? '')}>{tr('Fill it in', '填入')}</button>
                  </p>
                )}
                {!challenge ? <button type="button" className="btn btn-line" disabled={busy} onClick={() => void sendCode()}>{busy ? tr('Sending…', '发送中…') : tr('Send a code to my phone', '发送验证码到我的手机')}</button> : <>
                  <input className="field num tracking-[0.4em]" inputMode="numeric" maxLength={6} placeholder={tr('SMS code', '短信验证码')} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} aria-label={tr('SMS code', '短信验证码')} />
                  {phone.data?.items[0] && <p className="tile px-3 py-2 text-xs">{lang === 'zh' ? phone.data.items[0].text : phone.data.items[0].text_en}</p>}
                  <button className="btn btn-ink" disabled={busy || pin.length !== 6 || code.length !== 6}>{busy ? tr('Checking…', '验证中…') : tr('Verify and unlock', '验证并解除')}</button>
                </>}
              </form>
            )}
            {locks.every((l) => l.scope === 'red') && <p className="text-sm text-ink2">{tr('Clears by itself after 30 minutes, or bank staff can lift it.', '30 分钟后自动解除，或由银行工作人员解除。')}</p>}
          </>
        )}
        {message && <p role="status" className="text-sm text-ink2">{message}</p>}
      </div>
    </Section>
  )
}

function PasskeyPanel({ setStatus }: { setStatus: (s: Status) => void }) {
  const { tr, lang } = useLang()
  const qc = useQueryClient()
  const keys = useQuery({ queryKey: ['passkeys'], queryFn: api.passkeys })
  const [adding, setAdding] = useState(false)
  async function add() {
    if (adding) return
    setAdding(true)
    setStatus({ tone: 'wait', text: tr('Follow your device’s prompt…', '请按设备提示操作…') })
    try {
      const credential = await createPasskey(await api.passkeyRegisterOptions())
      await api.passkeyRegister(credential, navigator.platform || 'device')
      setStatus({ tone: 'ok', text: tr('Passkey added. You can use it instead of an SMS code.', '通行密钥已添加，之后可以代替短信验证码。') })
      void qc.invalidateQueries({ queryKey: ['passkeys'] })
      void qc.invalidateQueries({ queryKey: ['overview'] })
    } catch (err) {
      setStatus({ tone: 'err', text: err instanceof DOMException ? tr('Passkey setup was cancelled.', '已取消添加通行密钥。') : errorText(err, lang) })
    } finally {
      setAdding(false)
    }
  }
  return (
    <Section title={tr('Passkeys', '通行密钥')}
      aside={<button type="button" className="btn btn-line px-4 text-sm" disabled={adding || !passkeysSupported()} onClick={() => void add()}>{adding ? tr('Adding…', '添加中…') : tr('Add passkey', '添加通行密钥')}</button>}>
      {keys.isError && !keys.data ? <LoadError retry={() => void keys.refetch()} /> : keys.data?.items.length
        ? <ul className={LIST}>{keys.data.items.map((k) => <li key={k.id} className="flex justify-between px-4 py-3 text-sm"><span>{k.label || tr('Device', '设备')}</span><span className="font-mono text-xs text-ink2">{k.created_at.slice(0, 10)}</span></li>)}</ul>
        : <p className={EMPTY}>{passkeysSupported() ? tr('Use face or fingerprint unlock instead of an SMS code.', '用面容或指纹代替短信验证码。') : tr('Needs HTTPS and a supported browser.', '需要 HTTPS 和支持的浏览器。')}</p>}
    </Section>
  )
}
