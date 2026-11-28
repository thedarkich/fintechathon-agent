import { useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'
import { Link, useLocation } from 'react-router-dom'
import { X, ChevronRight } from 'lucide-react'
import { useLang } from '../i18n'
import { useModal } from '../lib/modal'
import { workspaceSection } from '../lib/navigation'

const GROUPS = [
  { en: 'Everyday banking', zh: '日常银行', routes: ['/home', '/send', '/bills', '/controls', '/subscriptions', '/ledger'] },
  { en: 'Save & invest', zh: '储蓄与投资', routes: ['/wealth', '/markets'] },
  { en: 'Help & channels', zh: '帮助与服务', routes: ['/assistant', '/wechat', '/operator', '/how'] },
]
const DESCRIPTIONS: Record<string, [string, string]> = {
  '/home': ['Balances and things to do', '余额与待办事项'],
  '/send': ['Move money between accounts or to someone', '账户间转账或转给他人'],
  '/bills': ['Understand spending and upcoming bills', '查看开支与待付账单'],
  '/controls': ['Manage cards and security controls', '管理卡片与安全设置'],
  '/subscriptions': ['Review recurring charges', '查看自动续费'],
  '/ledger': ['Transactions and action history', '交易与操作记录'],
  '/wealth': ['Savings, holdings, funds and gold', '储蓄、持仓、基金与黄金'],
  '/markets': ['Prices, charts and investment research', '行情、图表与投资研究'],
  '/assistant': ['Plan a goal and understand your finances', '规划目标，了解自己的财务'],
  '/wechat': ['Continue with the WeChat assistant', '使用微信助手'],
  '/operator': ['Staff workspace', '工作人员工作台'],
  '/how': ['Approvals and account protection', '确认流程与账户保护'],
}

/** One grouped service directory, shared by desktop and phone. */
export function ServicesMenu({ pages, onClose, signOut, busy, error }: {
  pages: [string, string][]; onClose: () => void; signOut: () => Promise<void>; busy: boolean; error: string
}) {
  const { tr } = useLang()
  const { pathname, search } = useLocation()
  const ref = useRef<HTMLDivElement>(null)
  useModal(ref, onClose, (el) => el.querySelector<HTMLButtonElement>('button')?.focus())
  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    const trap = (event: KeyboardEvent) => {
      if (event.key !== 'Tab') return
      const items = [...dialog.querySelectorAll<HTMLElement>('a[href], button:not(:disabled), [tabindex="0"]')].filter((el) => el.getClientRects().length > 0)
      const first = items[0], last = items[items.length - 1]
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus() }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus() }
    }
    dialog.addEventListener('keydown', trap)
    return () => dialog.removeEventListener('keydown', trap)
  }, [])
  // Close when navigation occurs, including query-only changes.
  const initial = useRef(pathname + search)
  useEffect(() => { if (initial.current !== pathname + search) onClose() }, [pathname, search, onClose])
  const all = [...pages, ['/how', tr('How it stays safe', '安全原理')]] as [string, string][]
  return createPortal(<div className="services-overlay">
    <div className="services-backdrop" onClick={onClose} aria-hidden />
    <div ref={ref} className="services-dialog" role="dialog" aria-modal="true" aria-labelledby="services-heading" tabIndex={-1}>
      <header className="services-heading">
        <div><h2 id="services-heading">{tr('All services', '全部服务')}</h2><p>{tr('Choose what you want to do.', '选择你想办理的业务。')}</p></div>
        <button className="services-close" type="button" onClick={onClose} aria-label={tr('Close services', '关闭全部服务')}><X size={20} aria-hidden /></button>
      </header>
      <div className="services-groups">
        {GROUPS.map((group) => <section key={group.en} aria-label={tr(group.en, group.zh)}>
          <h3>{tr(group.en, group.zh)}</h3>
          {group.routes.flatMap((route) => {
            const page = all.find(([to]) => to === route)
            if (!page) return []
            const description = DESCRIPTIONS[route]
            return [<Link key={route} to={route} onClick={onClose} aria-current={workspaceSection(pathname) === route ? 'page' : undefined}>
              <span><strong>{page[1]}</strong><small>{tr(description[0], description[1])}</small></span><ChevronRight size={16} aria-hidden />
            </Link>]
          })}
        </section>)}
      </div>
      <footer className="services-footer">
        <button type="button" className="btn btn-line px-5" disabled={busy} onClick={() => void signOut()}>{busy ? tr('Signing out…', '正在退出…') : tr('Sign out', '退出登录')}</button>
        {error && <p role="alert" className="text-sm text-cinnabar">{error}</p>}
      </footer>
    </div>
  </div>, document.body)
}
