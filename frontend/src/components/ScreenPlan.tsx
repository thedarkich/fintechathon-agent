import { useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api, errorText } from '../api/client'
import type { Plan, ScreenAction } from '../api/types'
import { useLang } from '../i18n'
import { useChat } from '../lib/chat'
import { ConfirmCard, usePlan } from './PlanView'

/**
 * A request made with a screen's own buttons. It becomes the same kind of plan as a chat request: the bank's
 * rules give it a level, and it waits on the same confirm card (PIN and code when the rules say so).
 */
export function useScreenPlan() {
  const { lang } = useLang()
  const qc = useQueryClient()
  const [planId, setPlanId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const starting = useRef(false)

  async function start(action: ScreenAction, args: Record<string, unknown>) {
    if (starting.current) return
    starting.current = true
    setBusy(true)
    setError('')
    try {
      const { plan } = await api.screenPlan(action, args, lang)
      qc.setQueryData(['plan', plan.id, lang], plan)
      setPlanId(plan.id)
    } catch (err) {
      setError(errorText(err, lang))
    } finally {
      starting.current = false
      setBusy(false)
    }
  }
  return { planId, busy, error, start, reset: () => { setPlanId(null); setError('') } }
}

const FINISHED = ['done', 'failed', 'cancelled', 'rolled_back', 'scheduled']

/** The confirm card for a screen's request, and once it is settled, a way back to the form. */
export function ScreenConfirm({ planId, again, onAgain, onEdit = onAgain }: { planId: string; again: string; onAgain: () => void; onEdit?: () => void }) {
  const { tr, lang } = useLang()
  const plan = usePlan(planId)
  const qc = useQueryClient()
  const [changing, setChanging] = useState(false)
  const [error, setError] = useState('')
  const changeLock = useRef(false)
  const status = plan.data?.status
  // going back to the form withdraws the request waiting here, so nothing is left half-confirmed
  const change = async () => {
    if (changeLock.current) return
    changeLock.current = true; setChanging(true); setError('')
    try {
      const result = await api.cancel(planId, false, lang)
      qc.setQueryData(['plan', planId, lang], result.plan)
      void qc.invalidateQueries({ queryKey: ['plans'] })
      onEdit()
    } catch (err) { setError(errorText(err, lang)) }
    finally { changeLock.current = false; setChanging(false) }
  }
  return (
    <div className="space-y-3">
      {plan.data?.status === 'clarifying' && plan.data.ask ? <ScreenQuestion key={plan.data.ask.field} plan={plan.data} /> : <ConfirmCard planId={planId} />}
      {status && FINISHED.includes(status) && (
        <button type="button" className="btn btn-line w-full py-2.5" onClick={status === 'done' || status === 'scheduled' ? onAgain : onEdit}>{status === 'done' ? again : tr('Back', '返回修改')}</button>
      )}
      {(status === 'awaiting_approval' || status === 'clarifying') && (
        <button type="button" className="w-full text-center text-sm font-semibold text-ink2 hover:text-ink" disabled={changing} onClick={() => void change()}>{tr('Change the details', '修改信息')}</button>
      )}
      {error && <p role="alert" className="text-sm text-cinnabar">{error}</p>}
    </div>
  )
}

/** Disclosures and missing details stay with the screen request, never in a separate chat. */
function ScreenQuestion({ plan }: { plan: Plan }) {
  const { lang, tr } = useLang()
  const { apply } = useChat()
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const lock = useRef(false)
  const ask = plan.ask!
  const answer = async (input: unknown) => {
    if (lock.current) return
    lock.current = true; setBusy(true); setError('')
    try { apply(await api.answer(plan.id, input, lang)) }
    catch (err) { setError(errorText(err, lang)) }
    finally { lock.current = false; setBusy(false) }
  }
  return <section className="space-y-4">
    <p className="whitespace-pre-line text-sm">{lang === 'zh' ? ask.zh : ask.en}</p>
    {ask.options?.length ? <div className="flex flex-wrap gap-2">{ask.options.map((option) =>
      <button key={String(option.value)} type="button" className="btn btn-line min-h-11 px-4 text-left" disabled={busy} onClick={() => void answer(option.value)}>{lang === 'zh' ? option.label_zh : option.label_en}</button>)}</div> :
      <form onSubmit={e => { e.preventDefault(); void answer(value) }} className="space-y-3">
        <label className="block text-sm">{tr('Your answer', '补充信息')}<input className="field mt-2 w-full" required value={value} onChange={e => setValue(e.target.value)} /></label>
        <button className="btn btn-ink px-4" disabled={busy || !value.trim()}>{tr('Continue', '继续')}</button>
      </form>}
    {error && <p role="alert" className="text-sm text-cinnabar">{error}</p>}
  </section>
}
