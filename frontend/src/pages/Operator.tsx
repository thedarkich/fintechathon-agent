import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, AuthError, api, clearAdminToken, errorText, getAdminToken } from '../api/client'
import { useLang } from '../i18n'
import { Header } from '../components/Header'
import { OperatorGate, Panel } from '../components/bits'
import { Icon } from '../components/Icon'
import { SealMark } from '../components/Seal'
import { markColor, markFor, statusLabel } from '../components/PlanView'
import { clock } from '../lib/format'

/** Human takeover. Operators read, reply, cancel and lift locks; there is deliberately no approve button. */
export default function OperatorPage() {
  return (
    <div className="workspace">
      <Header />
      <OperatorGate><Operator /></OperatorGate>
    </div>
  )
}

function Operator() {
  const { tr, lang, t } = useLang()
  const qc = useQueryClient()
  const [rejected, setRejected] = useState(false)
  const queue = useQuery({ queryKey: ['operator'], queryFn: api.queue, refetchInterval: 5000, enabled: !rejected })
  const [selected, setSelected] = useState<string | null>(null)
  const detail = useQuery({ queryKey: ['operator', selected], queryFn: () => api.operatorDetail(selected!), enabled: !!selected && !rejected, refetchInterval: 4000 })
  const [reply, setReply] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  // an operator token the server no longer accepts (changed, or never right): forget it and offer to enter it again
  const refused = queue.error instanceof AuthError || (queue.error instanceof ApiError && queue.error.code === 'NOT_OPERATOR')
  useEffect(() => {
    if (refused && getAdminToken()) { clearAdminToken(); setRejected(true) }
  }, [refused])
  const act = async (task: () => Promise<unknown>) => {
    setError('')
    setBusy(true)
    try {
      await task()
      void qc.invalidateQueries({ queryKey: ['operator'] })
      return true
    } catch (err) {
      setError(errorText(err, lang))
      return false
    } finally {
      setBusy(false)
    }
  }
  const send = async (e: FormEvent) => {
    e.preventDefault()
    if (busy || !reply.trim() || !selected) return
    // the reply stays in the box if it didn't go through
    if (await act(() => api.operatorReply(selected, reply.trim()))) setReply('')
  }
  const reasonText = (reason: string | null, locked: boolean) => {
    if (reason === 'safety lock') return tr('Safety lock on', '安全锁开启')
    const why = !reason || reason === 'customer' ? tr('Asked for a person', '客户要求转人工') : `“${reason}”`
    return locked ? why + tr(', safety lock on', '，安全锁开启') : why
  }
  if (rejected) return (
    <main tabIndex={-1} className="page-content">
      <div className="mx-auto mt-10 max-w-md text-center" role="alert">
        <p className="cond text-2xl font-semibold">{tr('The operator token was not accepted.', '工作人员令牌未通过验证。')}</p>
        <p className="mt-2 text-sm text-ink2">{tr('It may have been changed on the server. It has been removed from this browser.', '服务器上的令牌可能已更换，已从此浏览器中移除。')}</p>
        <Link className="btn btn-ink mt-4 inline-block" to="/team-token?next=/operator">{tr('Enter the token again', '重新输入令牌')}</Link>
      </div>
    </main>
  )
  const items = queue.data?.items ?? []
  const d = detail.data
  return (
    <main tabIndex={-1} className="page-content ">
      <h1 className="cond text-[2.5rem] font-semibold leading-tight">{tr('Operator console', '客服工作台')}</h1>
      <p className="max-w-[44rem] text-ink2">{tr('Conversations a customer handed over, and customers under a safety lock. You can reply, cancel a waiting plan, hand the customer back to the assistant or lift a lock. You can never approve a step for a customer.', '客户转人工的会话，以及被安全锁限制的客户。你可以回复、取消等待中的计划、交还助手或解除安全锁，但不能替客户确认任何步骤。')}</p>
      <dl className="metric-grid mt-7">
        <div className="metric-card"><dt>{tr('Waiting', '待处理')}<Icon name="inbox" size={17} /></dt><dd>{queue.isLoading ? '—' : items.length}</dd></div>
        <div className="metric-card"><dt>{tr('Under a safety lock', '安全锁中')}<Icon name="lock" size={17} /></dt><dd className={items.some((i) => i.locked) ? 'text-cinnabar' : ''}>{items.filter((i) => i.locked).length}</dd></div>
        <div className="metric-card"><dt>{tr('Handed over', '转人工')}<Icon name="users" size={17} /></dt><dd>{items.filter((i) => i.reason !== 'safety lock').length}</dd></div>
        <div className="metric-card"><dt>{tr('Approve on behalf', '代为确认')}<Icon name="shield" size={17} /></dt><dd className="!text-[1.3rem]">{tr('Not possible', '不可能')}</dd></div>
      </dl>
      {queue.error && <p role="alert" className="mt-4 font-semibold text-cinnabar">{errorText(queue.error, lang)}</p>}
      <div className="mt-6 grid items-start gap-5 lg:grid-cols-[18rem_minmax(0,1fr)]">
        <Panel title={tr('Queue', '队列')}>
          {items.length === 0 ? <p className="px-4 py-4 text-ink2">{tr('No one is waiting.', '暂无待处理会话。')}</p> : (
            <ul className="divide-y divide-rule">
              {items.map((item) => (
                <li key={item.conversation_id}>
                  <button type="button" onClick={() => setSelected(item.conversation_id)} className={`w-full px-4 py-3 text-left ${selected === item.conversation_id ? 'bg-sheet shadow-[inset_3px_0_0_var(--ink)]' : 'hover:bg-sheet'}`}>
                    <p className="font-semibold">{item.user}</p>
                    <p className="text-xs text-ink2">{item.email}</p>
                    <p className={`mt-1 line-clamp-2 text-xs ${item.locked ? 'font-semibold text-cinnabar' : 'text-ink2'}`}>{reasonText(item.reason, item.locked)}</p>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Panel>
        {!d ? <p className="card px-4 py-10 text-center text-ink2">{tr('Choose a conversation on the left.', '从左侧选择一个会话。')}</p> : (
          <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_20rem]">
            <Panel title={d.user.name} note={d.user.email} right={<span className="flex flex-wrap gap-2">
              {d.locks.length > 0 && <button type="button" className="btn btn-line py-1.5" disabled={busy} onClick={() => { if (window.confirm(tr(`Lift the safety lock for ${d.user.name}?`, `为${d.user.name}解除安全锁？`))) void act(() => api.operatorUnlock(d.conversation_id)) }}>{tr('Lift safety lock', '解除安全锁')}</button>}
              {d.escalated && <button type="button" className="btn btn-line py-1.5" disabled={busy} onClick={() => void act(() => api.operatorRelease(d.conversation_id))}>{tr('Hand back to assistant', '交还助手')}</button>}
            </span>}>
              <ol className="max-h-[55dvh] space-y-2 overflow-y-auto p-4">
                {d.messages.map((m) => (
                  <li key={m.id} className="text-sm"><span className="font-semibold text-ink2">{m.role === 'user' ? tr('Customer', '客户') : m.role === 'operator' ? tr('Operator', '客服') : m.role === 'system' ? tr('System', '系统') : tr('Assistant', '助手')}: </span><span className="whitespace-pre-wrap">{m.text}</span></li>
                ))}
              </ol>
              <form onSubmit={send} className="flex gap-2 border-t border-rule p-3">
                <input className="field" value={reply} maxLength={2000} onChange={(e) => setReply(e.target.value)} placeholder={tr('Reply to the customer', '回复客户')} aria-label={tr('Reply', '回复')} />
                <button className="btn btn-ink shrink-0 py-1.5" disabled={busy || !reply.trim()}>{busy ? tr('Sending…', '发送中…') : tr('Send', '发送')}</button>
              </form>
              {error && <p role="alert" className="px-4 pb-3 text-sm text-cinnabar">{error}</p>}
            </Panel>
            <div className="space-y-5">
              <Panel title={tr('Plans', '计划')}>
                <ul className="divide-y divide-rule">
                  {d.plans.map((p) => {
                    const mark = markFor({ status: p.status, tier: p.tier, reason: p.steps.find((s) => s.error)?.error ?? null })
                    return (
                      <li key={p.id} className="flex items-start gap-2.5 px-4 py-2.5 text-sm">
                        <SealMark kind={mark} size={24} />
                        <div className="min-w-0 flex-1">
                          <p className="truncate font-semibold">{p.request}</p>
                          <p className="text-xs" style={{ color: markColor(mark) }}>{statusLabel(p.status, t)}</p>
                          {['awaiting_approval', 'awaiting_guardian', 'scheduled', 'clarifying'].includes(p.status) && <button type="button" className="mt-1 text-xs font-semibold text-cinnabar underline decoration-rule underline-offset-4" disabled={busy} onClick={() => { if (window.confirm(tr(`Cancel “${p.request}”? The customer will see it was cancelled.`, `取消“${p.request}”？客户会看到计划已被取消。`))) void act(() => api.operatorCancel(p.id)) }}>{tr('Cancel plan', '取消计划')}</button>}
                        </div>
                      </li>
                    )
                  })}
                </ul>
              </Panel>
              <Panel title={tr('Record', '记录')}>
                <ul className="max-h-80 divide-y divide-rule overflow-y-auto">
                  {d.audit.map((e) => <li key={e.seq} className="flex justify-between gap-2 px-4 py-1.5 text-xs"><span className="font-semibold">#{e.seq} {e.kind}</span><span className="font-mono text-ink2">{clock(e.at)}</span></li>)}
                </ul>
              </Panel>
            </div>
          </div>
        )}
      </div>
      <ModelPanel />
    </main>
  )
}

/** The AI model behind the assistant: swap a key that ran out, switch the model on or off, try one call. The key is
 * typed here and never shown again (only its last four characters). */
function ModelPanel() {
  const { tr } = useLang()
  const status = useQuery({ queryKey: ['operator', 'model'], queryFn: api.operatorModel })
  const [key, setKey] = useState('')
  const [model, setModel] = useState('')
  const [baseUrl, setBaseUrl] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const s = status.data
  if (!s) return null
  const run = async (task: () => Promise<string>) => {
    setBusy(true)
    setNote('')
    try { setNote(await task()) } catch (err) { setNote(errorText(err, 'zh')) } finally { setBusy(false) }
  }
  const save = (enabled?: boolean) => run(async () => {
    await api.operatorModelSave({ api_key: key, model, base_url: baseUrl, ...(enabled === undefined ? {} : { enabled }) })
    setKey('')
    await status.refetch()
    return tr('Saved and applied.', '已保存并生效。')
  })
  return (
    <section className="mt-8 max-w-[44rem]">
      <Panel title={tr('AI model', 'AI 模型')} note={tr('Applied at once; written to .env for the next start. The key is never shown again.', '保存后立即生效，并写入 .env 供下次启动使用。密钥保存后不再显示。')}>
        <div className="space-y-3 px-4 py-3 text-sm">
          <p data-testid="model-status">
            <span className={`font-semibold ${s.online ? 'text-[var(--jade)]' : 'text-cinnabar'}`}>{s.online ? tr('On', '已启用') : tr('Off: the built-in rules answer', '未启用：由内置规则回答')}</span>
            {' · '}{s.model || tr('no model', '未设置模型')}{s.host && ` · ${s.host}`}
            {' · '}{s.key_set ? tr(`key …${s.key_tail}`, `密钥尾号 ${s.key_tail}`) : tr('no key', '未设置密钥')}
            {' · '}{tr(`${s.hourly_cap} calls an hour at most`, `每小时最多 ${s.hourly_cap} 次调用`)}
          </p>
          <label className="block">{tr('New API key (leave empty to keep the current one)', '新的 API 密钥（留空则不变）')}
            <input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} className="field mt-1 w-full" />
          </label>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block">{tr('Model', '模型')}<input value={model} onChange={(e) => setModel(e.target.value)} placeholder={s.model} className="field mt-1 w-full" /></label>
            <label className="block">{tr('Address', '接口地址')}<input value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="https://…/v1" className="field mt-1 w-full" /></label>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn btn-ink" disabled={busy || (!key && !model && !baseUrl)} onClick={() => void save()}>{tr('Save', '保存')}</button>
            <button type="button" className="btn btn-line" disabled={busy} onClick={() => void save(!s.enabled)}>{s.enabled ? tr('Turn the model off', '停用模型') : tr('Turn the model on', '启用模型')}</button>
            <button type="button" className="btn btn-line" disabled={busy || !s.online} onClick={() => void run(async () => {
              const r = await api.operatorModelTest()
              return r.ok ? tr('The model answered.', '模型正常应答。') : tr(`No answer (${r.error}).`, `没有应答（${r.error}）。`)
            })}>{tr('Try one call', '测试一次调用')}</button>
          </div>
          {note && <p role="status" className="text-xs font-semibold">{note}</p>}
        </div>
      </Panel>
    </section>
  )
}
