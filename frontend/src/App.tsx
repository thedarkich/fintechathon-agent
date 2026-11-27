import { lazy, Suspense, type ReactNode } from 'react'
import { ErrorBoundary } from './components/ErrorBoundary'
import { HashRouter, Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { DemoDock } from './components/DemoDock'
import { ServerBanner } from './components/ServerBanner'
import { Header } from './components/Header'
import { SiteFooter } from './components/SiteChrome'
import { TabBar } from './components/TabBar'
import { SignedInGate } from './components/bits'
import { isServerProblem, markServer } from './lib/net'
import { AuthProvider } from './lib/auth'
import { ChatProvider } from './lib/chat'
import { LangProvider, useLang } from './i18n'
import LandingPage from './pages/Landing'
import { FoxyMascot } from './components/FoxyMascot'
import { FoxySplashHost } from './components/FoxySplash'

/** After a redeploy, an open tab asks for chunks that no longer exist: reload once to pick up the new build. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function page<P extends Record<string, any>>(load: () => Promise<{ default: React.ComponentType<P> }>) {
  return lazy(() => load().catch((error) => {
    try {
      if (!sessionStorage.getItem('ba_reloaded')) {
        sessionStorage.setItem('ba_reloaded', '1')
        window.location.reload()
        return new Promise<never>(() => undefined)
      }
    } catch { /* storage blocked */ }
    throw error
  }).then((module) => {
    try { sessionStorage.removeItem('ba_reloaded') } catch { /* storage blocked */ }
    return module
  }))
}

const AuthPage = page(() => import('./pages/Auth'))
const TeamAccess = page(() => import('./pages/TeamAccess'))
const Assistant = page(() => import('./pages/Assistant'))
const Home = page(() => import('./pages/Home'))
const Send = page(() => import('./pages/Send'))
const Subscriptions = page(() => import('./pages/Subscriptions'))
const How = page(() => import('./pages/How'))
const Bills = page(() => import('./pages/Bills'))
const Wealth = page(() => import('./pages/Wealth'))
const Markets = page(() => import('./pages/Markets'))
const FundPage = page(() => import('./pages/Fund'))
const StockPage = page(() => import('./pages/Stock'))
const Controls = page(() => import('./pages/Controls'))
const Ledger = page(() => import('./pages/Ledger'))
const Operator = page(() => import('./pages/Operator'))
const Wechat = page(() => import('./pages/Wechat'))
const Places = page(() => import('./pages/Places'))
const Confirm = page(() => import('./pages/Confirm'))
const FoxyLab = page(() => import('./pages/FoxyLab'))
const Register = () => <AuthPage register />

const queryClient = new QueryClient({
  queryCache: new QueryCache({
    onError: (err) => isServerProblem(err) && markServer(false),
    onSuccess: () => markServer(true),
  }),
  defaultOptions: {
    queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 1000 },
  },
})

/** While a page's code loads: Foxy with the ribbon circling its head. */
function Loading() {
  const { tr } = useLang()
  return <div className="fx-loader" role="status"><FoxyMascot variant="orbit" size={64} /><span>{tr('Loading…', '加载中…')}</span></div>
}

/** Accounts' tabs moved to Transfers: an older link opens the same tab there. */
function AccountsMoved() {
  const tab = new URLSearchParams(useLocation().search).get('tab')
  return <Navigate to={tab && tab !== 'accounts' ? `/send?tab=${tab}` : '/send'} replace />
}

/** A page that fails to draw shows a retry under the header; another page starts fresh. */
function PageBoundary({ children }: { children: ReactNode }) {
  const { pathname } = useLocation()
  const { lang } = useLang()
  return <ErrorBoundary resetKey={pathname} zh={lang === 'zh'} scope="page">{children}</ErrorBoundary>
}

/** Every workspace page shares one header and one conversation, so asking from any page continues the same thread. */
function Workspace() {
  return (
    <div className="workspace">
      <SignedInGate>
        <ChatProvider>
          <Header extra={<DemoDock />} />
          <PageBoundary><Suspense fallback={<Loading />}><Outlet /></Suspense></PageBoundary>
          <TabBar />
        </ChatProvider>
      </SignedInGate>
      <SiteFooter />
    </div>
  )
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <LangProvider>
        <ServerBanner />
        <FoxySplashHost />
        {/* hash routes: the server never needs an SPA fallback, and links survive WeChat's in-app browser */}
        <HashRouter>
          <AuthProvider>
            <Suspense fallback={<Loading />}>
              <Routes>
                <Route path="/" element={<LandingPage />} />
                <Route path="/login" element={<AuthPage />} />
                <Route path="/signup" element={<Register />} />
                <Route path="/team-token" element={<TeamAccess />} />
                <Route path="/how" element={<How />} />
                <Route path="/foxy" element={<FoxyLab />} />
                <Route element={<Workspace />}>
                  <Route path="/home" element={<Home />} />
                  <Route path="/send" element={<Send />} />
                  <Route path="/payments" element={<Navigate to="/home" replace />} />
                  <Route path="/qr" element={<Navigate to="/home" replace />} />
                  <Route path="/assistant" element={<Assistant />} />
                  <Route path="/accounts" element={<AccountsMoved />} />
                  <Route path="/transfers" element={<Navigate to="/send?tab=transfers" replace />} />
                  <Route path="/subscriptions" element={<Subscriptions />} />
                  <Route path="/bills" element={<Bills />} />
                  <Route path="/wealth" element={<Wealth />} />
                  <Route path="/markets" element={<Markets />} />
                  <Route path="/fund/:symbol" element={<FundPage />} />
                  <Route path="/stock/:symbol" element={<StockPage />} />
                  <Route path="/controls" element={<Controls />} />
                  <Route path="/ledger" element={<Ledger />} />
                  <Route path="/wechat" element={<Wechat />} />
                  <Route path="/places" element={<Places />} />
                  <Route path="/confirm/:planId" element={<Confirm />} />
                </Route>
                <Route path="/operator" element={<Operator />} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </Suspense>
          </AuthProvider>
        </HashRouter>
      </LangProvider>
    </QueryClientProvider>
  )
}
