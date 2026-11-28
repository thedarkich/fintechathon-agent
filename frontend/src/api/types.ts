// Shapes returned by the bank backend (backend/app/api). Amounts are integer fen.

export type Tier = 'green' | 'yellow' | 'red'
export type PlanStatus = 'clarifying' | 'awaiting_approval' | 'awaiting_guardian' | 'running' | 'scheduled' | 'done' | 'failed' | 'cancelled' | 'rolled_back'
export type StepStatus = 'new' | 'pending' | 'waiting' | 'running' | 'done' | 'failed' | 'skipped' | 'cancelled' | 'compensated'

export interface User {
  id: string
  name: string
  email: string
  phone: string
  operator: boolean
  has_pin: boolean
  demo?: boolean
  demo_pin?: string | null
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Card = { type: string; [key: string]: any }

export interface Message {
  id: string
  at: string
  role: 'user' | 'assistant' | 'operator' | 'system'
  text: string
  lang: string
  plan_id: string | null
  cards: Card[]
}

/** Who a phone number belongs to, before a transfer by phone number. */
export type Directory =
  | { kind: 'self' | 'none' }
  | { kind: 'payee'; payee: { id: string; name: string; note: string | null; bank: string; account_tail: string } }
  | { kind: 'directory'; name: string; bank: string; same_bank: boolean }

export type ScreenAction = 'risk_assessment' | 'transfer' | 'phone_transfer' | 'book_table'
  | 'stock_buy' | 'stock_sell' | 'fund_buy' | 'fund_sell' | 'invest_plan_create' | 'invest_plan_change' | 'wealth_subscribe' | 'wealth_redeem' | 'gold_buy' | 'gold_sell' | 'deposit_open' | 'deposit_topup' | 'deposit_withdraw' | 'card_apply' | 'card_freeze' | 'card_unfreeze' | 'card_restrict' | 'card_limit' | 'card_report_lost' | 'market_watch' | 'assistant_limits'

export type PlaceSource = 'amap' | 'qq' | 'osm'

/** A real place from the map services (the backend's app/places.py), nearest first. */
export interface Place {
  rank: number
  id: string
  name: string
  name_local: string
  address: string
  category: string
  phone: string
  rating: number | null
  cost_yuan: number | null
  hours: string
  sources: PlaceSource[]
  distance_m: number | null
  map_url: string
  /** the bank's own addresses for the place's photos (Amap's, fetched through the bank) */
  photos: string[]
}

/** The rules' verdict on one place's reviews (app/trust.py, via GET /api/places/trust). */
export interface PlaceTrust {
  id: string; rank: number; name: string
  status: 'ok' | 'no_data' | 'unusable_data'
  trust_score: number | null; recommend: boolean | null
  flagged_share: number | null; low_rating?: boolean; rating?: number | null
  reason_zh: string | null; reason_en: string | null
  summary_zh: string | null; summary_en: string | null
  samples: { real: TrustSample[]; fake: TrustSample[] }
}

/** One review shown as evidence: kept, or intercepted with the reason the rules gave. */
export interface TrustSample {
  excerpt: string; stars: number | null; user: string | null; days_ago: number | null
  visited: boolean; photos: number; why: string | null
}

export interface PlacesResult {
  search_id: string
  items: Place[]
  sources: Record<PlaceSource, 'ok' | 'failed' | 'off'>
  located: 'device' | 'named' | 'fallback'
  label: string | null
  near_missed: boolean
  /** how far the search looked: 3 km, or 8 km when nearer found little */
  radius_m: number
}

/** One past chat in the assistant's history list. */
export interface ConversationItem {
  id: string
  title: string
  updated_at: string
  messages: number
  escalated: boolean
  /** where the chat began: the bank app or the WeChat Mini Program (both show the same chats) */
  via?: 'app' | 'miniprogram' | 'market_alert'
}

/** A chart the bank worked out (backend/app/charts.py); drawn by components/ChartSpec. */
export type ChartPart =
  | { type: 'columns'; title?: string | null; note?: string | null; points: { h: number; on: boolean }[]; from: string; to: string; peak: string }
  | { type: 'bars'; title?: string | null; note?: string | null; rows: { label: string; show: string; w: number; hint?: string | null; color: string; delta?: string | null; tone?: string | null }[] }
  | { type: 'split'; title?: string | null; note?: string | null; parts: { label: string; show: string; w: number; hint: string; color: string }[] }
  | { type: 'progress'; title?: string | null; note?: string | null; w: number; left: string; right: string }
  | { type: 'line'; title?: string | null; note?: string | null; points: { y: number }[]; up: boolean; color?: 'red' | 'green'; from: string; to: string; low: string; high: string }
  | { type: 'facts'; title?: string | null; note?: string | null; rows: { mark: string; text: string; hint?: string | null; color?: string | null }[] }
export interface ChartSpec {
  title?: string | null
  big?: { label: string; value: string; change?: string | null; tone?: string | null; sub?: string | null } | null
  parts: ChartPart[]
  note?: string | null
  aria: string
}

export interface PlanStep {
  id: string
  action: string
  status: StepStatus
  removed?: boolean // taken off the card by the customer before confirming
  tier: Tier | null
  rule: string | null
  rule_text: string | null
  signals: string[]
  text: string
  /** the facts to check before saying yes (payee, account, amount, arrival…); empty for actions shown by text */
  details: { label: string; value: string }[]
  signal_codes: string[]
  after: string[]
  run_at: string | null
  /** before the yes: a salary split or a savings plan as a chart */
  chart?: ChartSpec | null
  error: string | null
  error_code: string | null
  irreversible: boolean
  fen: number | null
  /** what a risky payment is for, chosen by the customer on the slip; asked when purpose_needed */
  purpose?: string | null
  purpose_needed?: boolean
  purpose_options?: { value: string; label: string }[] | null
  /** a partner-shop order's kind of shop, and the real shop the customer chose instead, if any */
  shop_kind?: 'florist' | 'bakery' | 'gift' | 'restaurant' | null
  shop_place?: { id: string; name: string; address: string; phone: string; map_url: string } | null
  /** a table booked from a screen, once done: its code and the place */
  booking?: Card | null
}

export interface Plan {
  id: string
  status: PlanStatus
  tier: Tier
  source: string
  model?: string | null // the AI model that planned it, when one did
  planned_ms?: number | null // how long planning took
  flags: string[]
  approval_hash: string | null
  cooling_until?: string | null // a scam-like payment can be confirmed only after this
  checks?: { code: string; ok: boolean; zh: string; en: string }[] // 合规检查 run by the bank's rules
  scope?: { label: string; value: string }[] | null // what a yes to this card authorises: amount, who, when, how often
  guardian?: GuardianHold | null // 亲情守护 · 大额确认: a large payment held for a family guardian's yes
  ask: { field: string; zh: string; en: string; options: any[] } | null // eslint-disable-line @typescript-eslint/no-explicit-any
  steps: PlanStep[]
  created_at: string
  request: string
}

export interface PlanRow {
  id: string
  status: PlanStatus
  tier: Tier
  request: string
  created_at: string
  source: string
  flags: string[]
  steps: number
  actions: string[]
  fen: number | null
  reason: string | null
  outcome: 'returned' | 'cancelled' | 'waiting' | null  // what the bank did with a finished plan's transfer
  via?: string | null  // where it was asked: the conversation's kind (miniprogram, wechat, wecom, wechat_ai, screens…)
  guardian?: GuardianHold | null  // waiting for a family guardian's yes: who and until when
}

/** A large payment the customer verified, held until a family guardian they chose says yes (亲情守护 · 大额确认). */
export interface GuardianHold {
  id: string; status: 'pending' | 'approved' | 'rejected' | 'expired' | 'cancelled'; who: string
  expires_at: string; until: string; fen: number; decided_by: string | null; minutes: number; remaining_seconds?: number
}

export interface ChatResult {
  conversation_id: string
  escalated: boolean
  messages: Message[]
  plan: Plan | null
}

export interface PlanResult {
  plan: Plan
  messages: Message[]
}

export interface BankCard {
  id: string
  kind: 'debit' | 'virtual'
  name: string
  last4: string
  status: 'active' | 'frozen' | 'lost' | 'pending'
  daily_limit_fen: number
  online: boolean
  overseas: boolean
  atm: boolean
  contactless: boolean
  expires: string
}

export interface Lock { scope: string; reason: string; text: string; since?: string; expires_at: string | null }

export interface Overview {
  now: string
  name: string
  accounts: { id: string; kind: 'checking' | 'savings' | 'reserve'; name: string; number: string; fen: number; release_on: string | null }[]
  cash_fen: number
  /** bank products and partner-broker shares together */
  invest_fen: number
  products_fen: number
  shares_fen: number
  month_spend_fen: number
  month_income_fen: number
  cards: BankCard[]
  unread: number
  locks: Lock[]
  has_passkey: boolean
}

export interface Txn { id: string; at: string; merchant: string; fen: number; category: string; channel: string; status: string; kind: string; memo?: string | null }

/** A transactions search as the assistant ran it (a card's query), or one calendar day: fetched a page at a time. */
export interface TxnQuery {
  start: string; end: string; category?: string | null; merchant?: string | null; payee_id?: string | null
  direction?: string | null; min_fen?: number | null; max_fen?: number | null; limit?: number | null; note?: string | null
}

export interface Report {
  period: 'month' | 'year'
  start: string
  end: string
  complete: boolean
  spend_fen: number
  income_fen: number
  net_fen: number
  count: number
  previous_spend_fen: number
  categories: { category: string; fen: number; share: number }[]
  top_merchants: { merchant: string; fen: number; category?: string }[]
  largest: { id: string; at: string; merchant: string; fen: number; category: string }[]
  series: { label: string; fen: number }[]
}

export interface Anomaly {
  txn_id: string | null
  at: string
  merchant: string | null
  fen: number
  code: string
  reason_en: string
  reason_zh: string
  status: string
  card_id: string | null
  card_last4?: string | null
  category?: string
  average_fen?: number
  incoming?: boolean // money in (a stranger's tiny test payment)
  memo?: string | null // its note, someone else's words: shown as text only
}

export interface Subscription {
  id: string
  merchant: string
  fen: number
  cycle: 'monthly' | 'yearly'
  status: 'active' | 'cancelled'
  next_charge_on: string
  category: string
  new: boolean
  remind_days_before: number | null
  charges: number
}

export interface Subscriptions {
  items: Subscription[]
  overlaps: { group: string; ids: string[]; merchants: string[]; monthly_fen: number }[]
  monthly_fen: number
}

export interface Payee {
  id: string
  name: string
  name_en: string
  note: string | null
  note_en: string | null
  bank: string
  bank_en: string
  account_tail: string
  phone: string
  relationship: string | null
  birthday: string | null
  created_at: string
}

export type TransferStatus = 'accepted' | 'clearing' | 'arrived' | 'returned' | 'cancelled'

/** A transfer as the simulated bank processes it (backend bank/transfers.py). */
export interface Transfer {
  id: string
  payee_id: string
  payee: string
  bank: string
  account_tail: string
  fen: number
  memo: string | null
  route: 'internal' | 'ibps'
  route_label: string
  arrival: 'instant' | 'standard' | 'next_day'
  arrival_label: string
  arrival_reason: string | null
  status: TransferStatus
  status_label: string
  reason: string | null
  created_at: string
  arrive_at: string
  finished_at: string | null
  cancellable: boolean
  plan_id: string | null
  events: { at: string; status: TransferStatus; text: string }[]
}

/** A text the payee's phone received from their bank (the other half of the two-phone demo). */
export interface PayeeSms {
  id: string
  at: string
  payee: string
  payee_en: string
  text: string
  text_en: string
}

export interface Scheduled {
  transfers: { id: string; payee: string; payee_en: string; fen: number; run_at: string; repeat: string; status: string }[]
  collections: { id: string; title: string; total_fen: number; status: string; participants: { name: string; name_en: string; share_fen: number; status: string }[] }[]
}

export interface Product {
  code: string
  name: string
  kind: string
  risk_level: number
  yield_bp: number
  return_1y_bp: number
  max_drawdown_bp: number
  min_fen: number
  redeem_days: number
  fee_bp: number
  description: string
  can_buy?: boolean
  suitable: boolean
  lock_days?: number | null
}

export interface Holding { code: string; name: string; principal_fen: number; value_fen: number; gain_fen: number; return_pct: number; since: string; risk_level: number; kind?: string; matures_on?: string | null }

/** one row of the 行情 page: real prices, worked out and worded by the bank (app/api/markets.py) */
export interface MarketRow {
  symbol: string; name: string; kind: 'stock' | 'etf' | 'index'; market: 'us' | 'hk' | 'cn'; price: string; change_pct: number
  cap: string | null; open: boolean; checked: boolean; at: string; tradable: boolean; risk: number; spark: number[]; limit_pct?: number | null
}
/** one instrument for the full chart (backend app/api/markets.py): daily bars and every indicator, lined up */
export interface Candles {
  fund?: boolean
  symbol: string; name: string; kind: 'stock' | 'etf' | 'index'; market: 'us' | 'hk' | 'cn'; exchange: string
  currency: string; sign: string; digits: number; tradable: boolean; risk: number; lot: number; limit_pct?: number | null
  quote: { price: number; change: number; change_pct: number; open: boolean; checked: boolean; at: string }
  bars: { t: string; o: number; h: number; l: number; c: number; v: number }[]
  ind: Record<string, (number | null)[]>
  stats: { open: number | null; high: number | null; low: number | null; prev_close: number; volume: number | null; avg_volume: number | null
    high_52w: number | null; low_52w: number | null; change_1y: number | null; market_cap: string | null
    beta: number | null; beta_corr: number | null; beta_index: string | null; beta_text: string | null }
  notes: { name: string; value: number | null; note: string }[]
}
export interface StockHolding { symbol: string; name: string; shares: number; cost_fen: number; value_fen: number | null; gain_fen: number | null }

/** Everything invested: the bank's own products and the shares at the partner broker, one total split by risk level. */
export interface PortfolioHolding {
  channel: 'product' | 'fund' | 'broker' | 'gold'
  code: string
  name: string
  level: number | null
  value_fen: number | null
}
export interface Portfolio {
  holdings: PortfolioHolding[]
  value_fen: number
  gain_fen: number
  products: { value_fen: number; gain_fen: number; count: number }
  funds?: { value_fen: number; gain_fen: number; count: number }
  shares: { value_fen: number; gain_fen: number; count: number; unpriced: number }
  gold: { value_fen: number; gain_fen: number; grams: number; count: number }
  by_risk: { level: number; value_fen: number; pct: number }[]
  profile_level: number | null
  above_profile_fen: number
}

/** Gold: the reference price, each institution's prices, and what the customer holds (app/api/markets.py /gold). */
export interface GoldOffer {
  code: 'bank' | 'jeweller' | 'etf'; name: string; kind: 'account' | 'bar' | 'etf'; buy: number; sell: number; spread_pct: number
  min_g: number | null; step_g: number | null; lot?: number; physical: string; note: string; change_pct?: number
}
export interface GoldHeld { provider: string; name: string; name_en: string; grams: number; cost_fen: number; value_fen: number | null; gain_fen: number | null; sell: number | null; kind: string; since: string }
export interface GoldView {
  quote: { usd_oz: number; cny_g: number; change_pct: number; open: boolean; checked: boolean; fx: number; time: string } | null
  offers: GoldOffer[]
  held: { items: GoldHeld[]; grams: number; value_fen: number; gain_fen: number }
  chart: ChartSpec | null
  risk?: number
}

/** One listed fund on the shelf (backend app/funds.py): its company, what it holds, its real price and past changes. */
export interface Fund {
  symbol: string; name: string; name_zh: string; manager: string; manager_name: string; group: string; group_name: string
  risk: number; price: number; price_text: string; change_pct: number; open: boolean; checked: boolean; at: string
  lot: number; lot_fen: number | null; suitable: boolean; can_buy?: boolean
  r1m: number | null; r3m: number | null; r1y: number | null; max_dd_1y: number | null; days: number
  beta: number | null; beta_corr: number | null; beta_index: string | null; beta_index_name: [string, string] | null
  channels?: FundChannel[]
}
/** One fund in full (backend app/funds.py profile): today's trading, its size, its year, its chart and channels. */
export interface FundProfile extends Fund {
  tracks: string; prev_close: number; day_open: number | null; day_high: number | null; day_low: number | null
  volume_lots: number | null; turnover_wan: number | null; turnover_rate: number | null; amplitude: number | null
  limit_up: number | null; limit_down: number | null; size_yi: number | null; check_price: number | null
  high_52w: number | null; low_52w: number | null; source: string; chart: ChartSpec | null
}
/** One way to buy a fund: the bank (场外, by amount) or the partner broker (场内, whole lots). */
export interface FundChannel { code: 'bank' | 'broker'; name: string; price: string; price_note: string; min: string; min_fen: number; fee: string; fee_bp: number; sell: string; settle: string; plan: string }
/** A fund held, through one channel. */
export interface HeldFund { symbol: string; name: string; manager: string; risk: number | null; channel: 'bank' | 'broker'; units: number; cost_fen: number; value_fen: number | null; gain_fen: number | null }
/** A 定投 plan (backend app/agent/actions/funds.py). */
export interface InvestPlanRow {
  id: string; symbol: string; name: string; manager: string; risk: number | null; amount_fen: number; day: number; next_on: string
  status: 'active' | 'paused' | 'stopped'; runs: number; skipped: number; invested_fen: number; units: number; channel?: 'bank' | 'broker'; channel_name?: string
  value_fen: number | null; gain_fen: number | null; last_on: string | null; last_note: string | null; created_at: string
}
export interface InvestPlans { items: InvestPlanRow[]; monthly_fen: number; invested_fen: number; value_fen: number }
export interface FundShelf {
  items: Fund[]; managers: { code: string; name: string; count: number }[]; groups: { code: string; name: string }[]
  level: number | null; plans: InvestPlans; note: string; warning: string; held?: HeldFund[]; bank_note?: string
}

/** Smart Savings (backend actions/savings.py): a deposit product and what the customer holds. */
export interface DepositProduct { code: 'FD01' | 'FL01'; version: string; kind: 'fixed' | 'flexible'; name: string; rate: string; term: string; access: string; interest: string; example: string }
export interface DepositHolding { id: string; kind: 'fixed' | 'flexible'; product: string; name: string; balance_fen: number; status: string; opened_on: string; matures_on: string | null; interest_fen: number; rate: string }

export interface Wealth {
  portfolio: Portfolio
  holdings: { items: Holding[]; value_fen: number; gain_fen: number }
  products: { items: Product[]; level: number | null }
  profile: { level: number; assessed_at: string } | null
}

export interface Note { conversation_id?: string | null; id: string; at: string; kind: string; read: boolean; title: string; body: string; suggestion: string | null }

/** hidden: the code was wiped because it was used or expired (spent), or it was asked for on another device */
export interface Sms { id: string; at: string; text: string; text_en: string; hidden?: 'spent' | 'other_device' | null }

export interface AuditEntry { seq: number; kind: string; plan_id: string | null; data: Record<string, unknown>; at: string; hash: string; prev_hash: string }
/** What the codes in the audit log mean, [zh, en], by kind of code (rule, signal, flag, lock, purpose, route, arrival, status, return). */
export type AuditLabels = Record<string, Record<string, [string, string]>>

export interface UploadResult {
  id: string
  kind: string
  read_by: 'model' | 'rules'
  reading: { is_receipt: boolean; merchant: string; date: string | null; total_fen: number | null; items: { name: string; fen: number }[] }
  flags: string[]
  preview: string | null
}

export interface QueueItem { conversation_id: string; user: string; email: string; reason: string | null; locked: boolean }

export interface OperatorDetail {
  conversation_id: string
  escalated: boolean
  user: { name: string; email: string }
  messages: Message[]
  plans: Plan[]
  locks: { scope: string; reason: string; since: string }[]
  audit: { seq: number; kind: string; plan_id: string | null; at: string; data: Record<string, unknown> }[]
}

/** The WeChat assistant (simulated): whether a chat account is linked, and what the chat shows. */
export interface WechatLink {
  linked: boolean
  openid?: string
  linked_at?: string
}

/** The real WeCom assistant: whether the bank's bot is connected, and whether a WeCom account is linked. */
export interface WecomLink {
  bot: 'off' | 'connecting' | 'online' | 'reconnecting' | 'auth_failed' | 'replaced' | 'stopped'
  linked: boolean
  userid?: string
  linked_at?: string
}

export type WechatReply =
  | { kind: 'text'; text: string }
  | { kind: 'link'; text: string; url: string }
  | { kind: 'confirm'; plan_id: string; tier: 'yellow' | 'red'; lines: string[]; text: string; needs: string; url: string }

/** The AI desk on 行情 (app/api/desk.py): the bank's code gathers and measures (indicator states with their history,
 * a walk-forward record, headlines sorted into camps), and a TradingAgents-style team on Qwen reads it: two analysts, a
 * bull and a bear researcher, and an overseer. A lean with its measured record, never a buy or sell instruction. */
export type Lean = 'up' | 'down' | 'flat'
export interface DeskSignal { name: string; state: string; lean: Lean; cases: number; hits: number; base_pct: number }
export interface DeskCamp { key: string; name: string; note: string; stance: number; articles: number }
export interface DeskArticle { outlet: string; camp: string; headline: string; stance: Lean; kind: 'fact' | 'opinion'; age: string; url: string }
export interface DeskAgent { lean: Lean; score: number; hit_pct: number | null; forecasts: number; base_pct: number | null; weight: number }
export interface DeskForecast { day: string; lean: Lean; prob_pct: number; outcome_pct: number | null; right: boolean | null; kind: 'ai' | 'live' | 'backtest' }
export interface DeskChain { forecasts: number; scored: number; hits: number; hit_pct: number | null; chain_ok: boolean }
export interface DeskAnalyst { stance: 'bullish' | 'bearish' | 'neutral'; summary: string; points: string[] }
export interface DeskCase { argument: string; points: string[] }
export interface DeskTeam {
  started_at?: string; finished_at?: string | null
  available: boolean; status: 'running' | 'done' | 'failed' | null; stage?: 'analysts' | 'debate' | 'overseer' | 'done'; error?: string | null
  technical?: DeskAnalyst; news?: DeskAnalyst; bull?: DeskCase; bear?: DeskCase
  overseer?: { lean: Lean; confidence: 'low' | 'medium' | 'high'; rationale: string; sided_with: 'bull' | 'bear' | 'neither'; watch: string[]; risks: string[] }
  models?: { analysts: string; researchers: string; overseer: string }
}
export interface AiDeskView {
  symbol: string; name: string; horizon_days: number; as_of: string; sample: boolean; bars: number; since: string | null
  overseer: { lean: Lean; prob_up_pct: number; confidence: 'low' | 'medium' | 'high'; agree: boolean | null; summary: string; change_view: string[]; risks: string[] }
  technical: DeskAgent & { prob_up: number; signals: DeskSignal[] }
  news: (DeskAgent & { camps: DeskCamp[]; articles: DeskArticle[]; priced_in: string | null; sources: string[]; labelled_by: 'model' | 'rules'; count: number }) | null
  record: { hit_pct: number | null; forecasts: number; base_pct: number | null; since: string | null; recent: DeskForecast[]; live: DeskChain; ai: DeskChain }
  agents: DeskTeam
}
