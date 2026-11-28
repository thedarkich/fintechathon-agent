import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { Foxy } from './Foxy'
import { Menu } from 'lucide-react'
import { useLang } from '../i18n'
import { Icon, type IconName } from './Icon'
import { useSignOut, useWorkspaceLinks } from './SiteChrome'
import { ServicesMenu } from './ServicesMenu'
import { MOBILE_PRIMARY, workspaceSection } from '../lib/navigation'

const TABS: [string, IconName, string, string][] = [
  ['/home', 'home', 'Home', '首页'],
  ['/wealth', 'wallet', 'Invest', '理财'],
  ['/markets', 'trend', 'Markets', '行情'],
  ['/assistant', 'chat', 'Foxy', '小狐'],
]

export function TabBar() {
  const { tr } = useLang()
  const { pathname } = useLocation()
  const pages = useWorkspaceLinks()
  const { signOut, busy, error } = useSignOut()
  const [open, setOpen] = useState(false)
  const section = workspaceSection(pathname)
  useEffect(() => setOpen(false), [pathname])
  return <>
    <nav className="tabbar" aria-label={tr('Main navigation', '主导航')}>
      {TABS.map(([to, icon, en, zh]) => (
        <Link key={to} to={to} className={section === to ? 'is-active' : ''} aria-current={section === to ? 'page' : undefined}>
          <span aria-hidden="true">{to === '/assistant' ? <Foxy size={24} /> : <Icon name={icon} size={22} />}</span><span>{tr(en, zh)}</span>
        </Link>
      ))}
      <button type="button" onClick={() => setOpen(true)} className={!MOBILE_PRIMARY.includes(section) ? 'is-active' : ''} aria-expanded={open} aria-haspopup="dialog">
        <Menu size={22} aria-hidden /><span>{tr('More', '更多')}</span>
      </button>
    </nav>
    {open && <ServicesMenu pages={pages} onClose={() => setOpen(false)} signOut={signOut} busy={busy} error={error} />}
  </>
}
