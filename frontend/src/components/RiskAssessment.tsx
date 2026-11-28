import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, errorText } from '../api/client'
import { useLang } from '../i18n'
import { ScreenConfirm, useScreenPlan } from './ScreenPlan'
import { LoadError } from './bits'

/** The questions and score stay on the investment page; practice access never changes that score. */
export function RiskAssessment() {
  const { tr, lang } = useLang()
  const qc = useQueryClient()
  const data = useQuery({ queryKey: ['risk-assessment', lang], queryFn: () => api.riskAssessment(lang) })
  const flow = useScreenPlan()
  const [open, setOpen] = useState(false)
  const [answers, setAnswers] = useState<number[]>([0, 0, 0, 0, 0])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const d = data.data
  const score = answers.reduce((a, b) => a + b, 0)
  const complete = answers.every(a => a > 0)
  const band = d?.bands.find(b => b.min <= score && score <= b.max)
  const toggle = async () => {
    if (!d || busy) return
    setBusy(true); setError('')
    try { await api.investmentPractice(!d.practice); await qc.invalidateQueries() }
    catch (e) { setError(errorText(e, lang)) }
    finally { setBusy(false) }
  }
  return <section className="inv-panel min-w-0" aria-label={tr('Risk questions and practice trading', '风险测评与模拟交易')}>
    <h2 className="inv-label">{tr('Your risk profile', '你的风险承受能力')}</h2>
    {data.isError ? <LoadError retry={() => void data.refetch()} /> : !d ? <p>{tr('Loading…', '加载中…')}</p> : <>
      <p className="mt-2 text-2xl font-bold">{d.level ? `C${d.level}` : tr('Not assessed', '未测评')}
        <span className="ml-2 text-sm font-normal text-ink2">{d.source === 'starter' ? tr('Starter profile · no answers yet', '初始档案 · 尚未填写问卷') : tr(`${d.score}/20 · based on your answers`, `${d.score}/20 分 · 根据你的回答`)}</span>
      </p>
      <p className="mt-2 text-sm text-ink2">{tr('C is your capacity for risk. R is the product’s risk rating: in this prototype, a single stock is R4 and broad index funds are usually R3.', 'C 是你的风险承受能力，R 是产品风险等级。本原型中，单只股票为 R4，宽基指数基金通常为 R3。')}</p>
      <button className="btn btn-line mt-3" type="button" aria-expanded={open} onClick={() => { setOpen(!open); if (!open) setAnswers(d.answers.length === 5 ? d.answers : [0, 0, 0, 0, 0]) }}>{tr('Answer the 5 risk questions', '回答 5 道风险测评题')}</button>
      {open && <div className="mt-4 space-y-4">
        <p className="text-xs text-ink2">{tr('Prototype scoring: each answer is 1–4 points; the total gives C1–C5. This is an illustrative questionnaire, not a certified assessment.', '原型计分：每题 1–4 分，合计对应 C1–C5。这是演示问卷，不是经过认证的风险测评。')}</p>
        <p className="text-xs font-semibold">{d.bands.map(b => `C${b.level}: ${b.min}–${b.max}`).join(' · ')}</p>
        {flow.planId ? <ScreenConfirm planId={flow.planId} again={tr('Back to my profile', '返回风险档案')} onAgain={() => { flow.reset(); setOpen(false); void qc.invalidateQueries() }} /> : <form className="space-y-4" onSubmit={e => { e.preventDefault(); if (complete) void flow.start('risk_assessment', { answers }) }}>
          {d.questions.map((q, i) => <fieldset key={i} className="space-y-2">
            <legend className="text-sm font-semibold">{i + 1}. {q.question}</legend>
            <div className="grid grid-cols-2 gap-2">{q.choices.map((choice, j) => <label key={j} className={`flex items-center gap-2 rounded-box border p-2 text-sm ${answers[i] === j + 1 ? 'border-[var(--action)] bg-paper2' : 'border-rule'}`}>
              <input type="radio" name={`risk-${i}`} value={j + 1} checked={answers[i] === j + 1} onChange={() => setAnswers(a => a.map((v, k) => k === i ? j + 1 : v))} />{choice}
            </label>)}</div>
          </fieldset>)}
          {complete && <p className="font-semibold">{tr(`Your score: ${score}/20 → C${band?.level}`, `你的得分：${score}/20 → C${band?.level}`)}</p>}
          <button className="btn btn-ink" disabled={!complete || flow.busy}>{tr('Review my assessment', '核对测评结果')}</button>
          {flow.error && <p role="alert">{flow.error}</p>}
        </form>}
      </div>}
      <div className="mt-4 border-t border-rule pt-4">
        <p className="font-semibold">{tr('Practice trading · simulated money', '模拟交易 · 仅模拟资金')}</p>
        <p className="mt-1 text-xs text-ink2">{tr('Explore purchases across all offered risk levels, including Hong Kong shares. Your C score and risk warnings stay visible. Prices, balance, order sizes and verification are still checked.', '可练习购买所有在售风险等级的产品及港股。C 等级和风险提示保持真实；价格、余额、交易单位及身份验证仍会检查。')}</p>
        <button role="switch" aria-checked={d.practice} className="btn btn-line mt-3" disabled={busy} onClick={() => void toggle()}>{d.practice ? tr('Practice trading on · turn off', '模拟交易已开启 · 关闭') : tr('Enable practice trading', '开启模拟交易')}</button>
        {error && <p role="alert" className="mt-2 text-sm">{error}</p>}
      </div>
    </>}
  </section>
}
