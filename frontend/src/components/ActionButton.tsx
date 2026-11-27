import { useId, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useQueryClient } from '@tanstack/react-query'
import { api, errorText } from '../api/client'
import type { ScreenAction } from '../api/types'
import { useLang } from '../i18n'
import { useModal } from '../lib/modal'
import { ScreenConfirm, useScreenPlan } from './ScreenPlan'

export type ActionField = {
  name: string; label: string; type?: 'number' | 'text' | 'checkbox'
  value?: string | number | boolean; min?: number; max?: number; step?: number; optional?: boolean
}

/** Explicit screen actions use structured arguments and the bank's existing review/verification flow. */
export function ActionButton({ action, args = {}, fields = [], title, description, children, className, disabled, ariaLabel }: {
  action: ScreenAction; args?: Record<string, unknown>; fields?: ActionField[]; title: string
  description?: string; children: ReactNode; className?: string; disabled?: boolean; ariaLabel?: string
}) {
  const [request, setRequest] = useState<null | { action: ScreenAction; args: Record<string, unknown>; fields: ActionField[]; title: string; description?: string }>(null)
  return <>
    <button type="button" className={className ?? 'btn btn-line px-4'} disabled={disabled} aria-label={ariaLabel} aria-haspopup="dialog" onClick={() => setRequest({ action, args, fields, title, description })}>{children}</button>
    {request && <ActionDialog {...request} onClose={() => setRequest(null)} />}
  </>
}

function ActionDialog({ action, args, fields, title, description, onClose }: {
  action: ScreenAction; args: Record<string, unknown>; fields: ActionField[]; title: string; description?: string; onClose: () => void
}) {
  const { tr, lang } = useLang()
  const flow = useScreenPlan()
  const qc = useQueryClient()
  const id = useId()
  const ref = useRef<HTMLDivElement>(null)
  const [values, setValues] = useState<Record<string, string | number | boolean>>(() => Object.fromEntries(fields.map(f => [f.name, f.value ?? (f.type === 'checkbox' ? false : '')])))
  const [closing, setClosing] = useState(false)
  const [error, setError] = useState('')
  const close = async () => {
    if (flow.busy || closing) return
    setClosing(true); setError('')
    try {
      if (flow.planId) {
        const plan = await api.plan(flow.planId, lang)
        if (['clarifying', 'awaiting_approval'].includes(plan.status)) {
          const result = await api.cancel(plan.id, false, lang)
          qc.setQueryData(['plan', plan.id, lang], result.plan)
          void qc.invalidateQueries({ queryKey: ['plans'] })
        }
      }
      onClose()
    } catch (err) { setError(errorText(err, lang)); setClosing(false) }
  }
  useModal(ref, () => void close(), el => (el.querySelector('input') as HTMLElement | null ?? el).focus())
  const submit = (event: FormEvent) => {
    event.preventDefault()
    const input = { ...args }
    for (const field of fields) {
      const value = values[field.name]
      if (field.optional && value === '') continue
      input[field.name] = field.type === 'number' ? Number(value) : value
    }
    void flow.start(action, input)
  }
  return createPortal(<div className="fixed inset-0 z-50 flex justify-center bg-black/50 sm:items-center sm:p-6">
    <div ref={ref} role="dialog" aria-modal="true" aria-labelledby={id} tabIndex={-1}
      onKeyDown={event => {
        if (event.key !== 'Tab' || !ref.current?.contains(document.activeElement)) return
        const items = [...ref.current.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), select, a[href], [tabindex="0"]')].filter(el => el.getClientRects().length)
        const first = items[0], last = items[items.length - 1]
        if (!first) { event.preventDefault(); return }
        if (event.shiftKey && (document.activeElement === first || document.activeElement === ref.current)) { event.preventDefault(); last.focus() }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
      }}
      className="flex h-full w-full flex-col overflow-hidden bg-card outline-none sm:h-auto sm:max-h-[90dvh] sm:max-w-2xl sm:rounded-box">
      <header className="flex items-start justify-between gap-4 border-b border-rule p-5">
        <div><h2 id={id} className="text-lg font-semibold">{title}</h2><p className="mt-1 text-xs text-ink2">{tr('Details → Review → Confirm', '填写信息 → 核对 → 确认')}</p></div>
        <button type="button" className="btn btn-line min-h-11 px-3" disabled={flow.busy || closing} onClick={() => void close()} aria-label={tr('Close', '关闭')}>✕</button>
      </header>
      <div className="min-h-0 overflow-y-auto p-5">
        {flow.planId ? <ScreenConfirm planId={flow.planId} again={tr('Done', '完成')} onAgain={onClose} onEdit={flow.reset} /> :
          <form onSubmit={submit} className="space-y-4">
            {description && <p className="whitespace-pre-line text-sm text-ink2">{description}</p>}
            {fields.map(field => <label key={field.name} className={field.type === 'checkbox' ? 'flex items-center gap-3 text-sm' : 'block text-sm font-medium'}>
              {field.type !== 'checkbox' && <span className="mb-2 block">{field.label}</span>}
              <input className={field.type === 'checkbox' ? 'h-5 w-5' : 'field min-h-11 w-full'} type={field.type ?? 'text'}
                name={field.name} required={!field.optional && field.type !== 'checkbox'} min={field.min} max={field.max} step={field.step}
                inputMode={field.type === 'number' ? 'decimal' : undefined}
                {...(field.type === 'checkbox' ? { checked: !!values[field.name] } : { value: String(values[field.name]) })}
                onChange={e => setValues(v => ({ ...v, [field.name]: field.type === 'checkbox' ? e.target.checked : e.target.value }))} />
              {field.type === 'checkbox' && field.label}
            </label>)}
            <p className="text-xs text-ink2">{tr('Nothing changes until you review and confirm. Required security checks appear here.', '核对并确认前不会执行操作，所需安全验证将在此完成。')}</p>
            <button className="btn btn-ink min-h-11 w-full" disabled={flow.busy || closing}>{flow.busy ? tr('Preparing review…', '正在准备…') : tr('Review details', '核对信息')}</button>
          </form>}
        {(flow.error || error) && <p role="alert" className="mt-3 text-sm text-cinnabar">{flow.error || error}</p>}
      </div>
    </div>
  </div>, document.body)
}
