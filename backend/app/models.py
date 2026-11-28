"""Private persistence models. Public responses must use explicit projections.

Amounts are integer fen. Bank-side times (transactions, schedules, orders) follow the customer's
demo clock in UTC+8; audit times are real UTC.
"""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import JSON, Column, UniqueConstraint
from sqlmodel import Field, SQLModel


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def new_id() -> str:
    return str(uuid4())


def json_list():
    return Field(default_factory=list, sa_column=Column(JSON, nullable=False))


def json_dict():
    return Field(default_factory=dict, sa_column=Column(JSON, nullable=False))


def json_optional():
    return Field(default=None, sa_column=Column(JSON))


# --- accounts and service plumbing -------------------------------------------------------------


class UserAccount(SQLModel, table=True):
    """A bank customer of the simulated bank. Credentials are stored only as scrypt hashes."""

    id: str = Field(default_factory=new_id, primary_key=True)
    email: str = Field(unique=True, index=True)
    name: str
    password_hash: str
    pin_hash: str | None = None
    phone: str = ""
    operator: bool = False
    demo: bool | None = None  # a one-click demo account: no email, PIN shown on screen
    practice_investing: bool | None = None  # explicit simulator-only access; does not change C/R ratings
    created_at: str = Field(default_factory=now_iso)


class UserSession(SQLModel, table=True):
    """Only the SHA-256 of the session cookie is stored."""

    token_hash: str = Field(primary_key=True)
    user_id: str = Field(index=True)
    expires_at: int = Field(index=True)
    created_at: str = Field(default_factory=now_iso)


class RateBucket(SQLModel, table=True):
    key: str = Field(primary_key=True)
    count: int = 0
    expires_at: int = Field(index=True)


class ModelCallReservation(SQLModel, table=True):
    id: str = Field(primary_key=True)
    reserved_at: float = Field(index=True)


class DemoClock(SQLModel, table=True):
    user_id: str = Field(primary_key=True)
    offset_seconds: int = 0


# --- the simulated bank ------------------------------------------------------------------------


class BankAccount(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    kind: str  # checking | savings | reserve
    name: str
    name_en: str
    number: str
    balance_fen: int = 0
    purpose: str | None = None
    release_on: str | None = None  # reserves: the date the money returns to checking
    status: str = "open"  # open | closed
    created_at: str


class Txn(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    account_id: str = Field(index=True)
    at: str = Field(index=True)
    amount_fen: int  # positive = money in, negative = money out
    kind: str  # card | transfer_out | transfer_in | salary | direct_debit | order | internal | wealth | refund
    counterparty: str
    counterparty_account: str | None = None
    category: str
    channel: str = "mobile"  # pos | online | mobile | atm | overseas | auto
    card_id: str | None = None
    memo: str | None = None  # outside text: never shown to the model
    city: str | None = None
    country: str = "CN"
    status: str = "posted"  # posted | reversed
    plan_id: str | None = None
    payee_id: str | None = None


class Payee(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    name: str
    name_en: str = ""
    aliases: list = json_list()
    phone: str
    bank: str
    account_no: str
    relationship: str | None = None
    birthday: str | None = None  # MM-DD
    note: str | None = None
    created_at: str
    last_paid_at: str | None = None


class Card(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    kind: str  # debit | virtual
    name: str
    name_en: str
    last4: str
    account_id: str
    status: str = "active"  # active | frozen | lost | pending
    daily_limit_fen: int
    online_enabled: bool = True
    overseas_enabled: bool = False
    atm_enabled: bool = True
    contactless_enabled: bool = True
    expires: str
    created_at: str


class Subscription(SQLModel, table=True):
    """A recurring charge found in the customer's transactions (see bank.analysis.detect_recurring)."""

    __table_args__ = (UniqueConstraint("user_id", "key"),)
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    key: str  # normalized merchant + amount
    merchant: str
    category: str
    amount_fen: int
    cycle: str  # monthly | yearly
    first_seen: str
    last_charged: str
    next_charge_on: str
    charges: int
    status: str = "active"  # active | cancelled | ended (no longer charging)
    remind_days_before: int | None = None
    cancelled_at: str | None = None
    card_id: str | None = None


class ScheduledTransfer(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    payee_id: str
    amount_fen: int
    memo: str | None = None
    run_at: str = Field(index=True)
    repeat: str = "none"  # none | monthly
    status: str = "scheduled"  # scheduled | waiting_approval | done | cancelled | failed
    plan_id: str | None = None
    step_id: str | None = None
    created_at: str
    last_run_at: str | None = None
    detail: str | None = None


class SavingsPlan(SQLModel, table=True):
    """A savings goal ('明年6月去日本，存2万'): a named reserve the bank tops up from the current account once a month,
    the day after payday, until the target or the date is reached. Code works out the monthly amount; the customer
    confirms the whole plan once. Releasing the reserve ends the plan."""

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    reserve_id: str
    name: str
    target_fen: int
    monthly_fen: int
    by: str  # YYYY-MM-DD: the last day the plan saves
    next_on: str  # YYYY-MM-DD: the next top-up
    status: str = "active"  # active | done | cancelled
    plan_id: str | None = None
    created_at: str = Field(default_factory=now_iso)


class Transfer(SQLModel, table=True):
    """A transfer as the bank processes it (bank/transfers.py): accepted, then clearing, then arrived,
    returned by the payee's bank, or cancelled by the customer while a delayed transfer waits."""

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    payee_id: str
    payee_name: str
    payee_name_en: str
    bank: str
    account_tail: str
    source_id: str
    amount_fen: int
    memo: str | None = None
    route: str  # internal (same bank) | ibps (超级网银, interbank real time)
    arrival: str = "instant"  # instant | standard (2 hours) | next_day
    arrival_reason: str | None = None  # the risk signal that made the rules choose a later arrival
    status: str = "accepted"  # accepted | clearing | arrived | returned | cancelled
    reason: str | None = None  # why the payee's bank returned it
    debit_txn_id: str | None = None
    created_at: str = Field(index=True)
    arrive_at: str
    finished_at: str | None = None
    events: list = json_list()
    plan_id: str | None = None
    scheduled_id: str | None = None
    # the plan step's own order number at the bank: sending the same request again finds this transfer instead of
    # making a second one, and an answer that never came back is looked up by it
    request_id: str | None = Field(default=None, index=True)


class DemoFault(SQLModel, table=True):
    """A fault the demo tools arm for the customer's next transfer from the assistant: the request never reaches the
    bank (lost_request), or the bank makes the transfer and its answer is lost (lost_answer)."""

    user_id: str = Field(primary_key=True)
    kind: str
    created_at: str = Field(default_factory=now_iso)


class PayeeMessage(SQLModel, table=True):
    """What the payee's phone receives from their bank: the other half of the two-phone demo."""

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)  # the sender, who owns this simulation
    payee_id: str
    at: str
    text: str
    text_en: str


class Collection(SQLModel, table=True):
    """A split-bill (AA) collection request sent to payees. No money leaves the account."""

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    title: str
    total_fen: int
    participants: list = json_list()  # [{payee_id, name, share_fen, status}]
    status: str = "open"  # open | closed | cancelled
    created_at: str
    plan_id: str | None = None


class WealthProduct(SQLModel, table=True):
    code: str = Field(primary_key=True)
    name: str
    name_en: str
    kind: str  # money_market | bond | mixed | equity | qdii
    risk_level: int  # 1 (R1, lowest) .. 5 (R5)
    annual_yield_bp: int  # recent annualized yield, basis points (simulated)
    return_1y_bp: int
    max_drawdown_bp: int
    min_fen: int
    redeem_days: int
    fee_bp: int
    # a fixed term: the money stays in for this many days (a 1-year deposit, a closed-end product); None = any time
    lock_days: int | None = None
    description: str
    description_en: str


class Holding(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("user_id", "product_code"),)
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    product_code: str
    principal_fen: int
    value_fen: int
    since: str
    updated_at: str
    matures_on: str | None = None  # a fixed-term product: the day the money can come out (the latest purchase's term)


class RiskProfile(SQLModel, table=True):
    user_id: str = Field(primary_key=True)
    level: int  # 1 (C1, conservative) .. 5 (C5, aggressive)
    assessed_at: str
    answers: list = json_list()


class Order(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    merchant: str
    item: str
    item_name: str
    amount_fen: int
    deliver_on: str
    recipient: str | None = None
    shop_name: str | None = None  # a real shop the customer chose (app/places.py); None for the partner shop
    status: str = "scheduled"  # scheduled | waiting_approval | paid | cancelled | failed
    pay_from: str
    pay_at: str
    plan_id: str | None = None
    step_id: str | None = None
    created_at: str
    paid_at: str | None = None


class PlaceSeen(SQLModel, table=True):
    """A real place a search showed the customer (app/places.py), in the order shown, so a booking can point at it
    ('the first one') by what was on the screen. The details are the map services' data, never the model's."""

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    search_id: str = Field(index=True)
    rank: int
    place_id: str
    data: dict = json_dict()
    seen_at: str = Field(default_factory=now_iso)
    # the assistant's step that asked for the search, and when: what 'the latest list' means, whenever its card loads
    ref: str | None = Field(default=None, index=True)
    asked_at: str | None = None


class Reservation(SQLModel, table=True):
    """A table booked at a real place. A demonstration: nothing is sent to the restaurant."""

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    code: str
    place_id: str
    name: str
    address: str = ""
    phone: str = ""
    lat: float
    lon: float
    sources: list = json_list()
    at: str  # YYYY-MM-DDTHH:MM, China time
    party: int
    status: str = "booked"  # booked | cancelled
    plan_id: str | None = None
    created_at: str


class Upload(SQLModel, table=True):
    """A receipt photo or PDF. Only the code-checked reading is kept with it, never raw model text."""

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    created_at: str = Field(default_factory=now_iso)
    kind: str  # pdf | image
    preview_path: str | None = None
    read_by: str  # model | rules
    reading: dict = json_dict()
    flags: list = json_list()


# --- the agent ---------------------------------------------------------------------------------


class Conversation(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    created_at: str = Field(default_factory=now_iso)
    escalated: bool = False
    escalated_reason: str | None = None
    hidden: bool | None = None  # removed from the customer's chat list; its messages and audit trail are kept
    kind: str | None = None  # None = a chat with the assistant; "screens" = requests made with the app's own buttons; "wechat" = the chat channel; "wecom" = the WeCom bot


class Message(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    conversation_id: str = Field(index=True)
    user_id: str = Field(index=True)
    at: str = Field(default_factory=now_iso, index=True)
    role: str  # user | assistant | operator | system
    text: str
    lang: str = "zh"
    plan_id: str | None = None
    cards: list = json_list()
    summary: str | None = None  # code-written context for the planner


class Plan(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    conversation_id: str = Field(index=True)
    created_at: str = Field(default_factory=now_iso)
    updated_at: str = Field(default_factory=now_iso)
    status: str = Field(default="clarifying", index=True)
    request: str
    lang: str = "zh"
    source: str = "offline"  # ai | rules | offline | offline_fallback | followup | screen | operator
    # where the request was typed: "app", "miniprogram", "wechat", "wecom". A chat is shared by the bank app and the
    # Mini Program, so its conversation no longer says; None (older plans, the app's buttons): the conversation's kind
    via: str | None = None
    planned_ms: int | None = None  # how long planning took, shown under the reply
    model: str | None = None
    steps: list = json_list()
    ask: dict | None = json_optional()
    checks: list | None = json_optional()  # the compliance checks shown on the card (agent/compliance.py)
    flags: list = json_list()
    approval_hash: str | None = None
    tier: str = "green"
    approved_at: str | None = None
    verified_at: str | None = None


class Challenge(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    plan_id: str | None = None
    purpose: str  # plan | unlock | passkey_register
    kind: str  # sms | passkey
    code_hash: str | None = None
    payload: dict = json_dict()
    expires_at: int
    attempts: int = 0
    used: bool = False
    created_at: str = Field(default_factory=now_iso)


class Passkey(SQLModel, table=True):
    id: str = Field(primary_key=True)  # base64url credential ID
    user_id: str = Field(index=True)
    public_key: str
    sign_count: int = 0
    label: str = ""
    created_at: str = Field(default_factory=now_iso)


class ChannelLink(SQLModel, table=True):
    """A chat app account linked to the customer's bank account: the simulated WeChat assistant, or a real WeCom user
    of the bank's WeCom bot. The channel never holds the app's session, so it can ask and plan but has no way to
    approve anything."""

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    channel: str = "wechat"  # wechat (simulated) | wecom
    openid: str  # the chat app's id for this person: simulated for wechat, the WeCom userid for wecom
    # sha256 of the channel's credential; the credential itself is never stored. WeCom has none per person (the bot's
    # long connection is the credential), so its links hold the hash of a random value nobody ever sees.
    token_hash: str = Field(index=True)
    created_at: str = Field(default_factory=now_iso)
    revoked_at: str | None = None


class Guardian(SQLModel, table=True):
    """A family member who watches over a customer's account from their own WeChat Mini Program (亲情守护). Told at
    once about scam scripts, risky payments and safety locks, and able to protect (freeze the cards, pause the
    assistant, stop a delayed transfer). Invited by the customer with the transaction PIN; the customer can end it any
    time. Only the token's hash is kept.

    Two more permissions exist only when the customer turns them on in the bank app, each with their PIN, and each can
    be turned off there at any time: seeing the customer's bills (transactions and spending, read-only, masked), and
    confirming the customer's large payments (a red-tier payment the customer has already verified waits for this
    guardian's yes). A guardian can never grant either to themselves, and never starts or changes a payment."""

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)  # the customer watched over
    label: str  # who they are to the customer: 儿子, 女儿, 配偶, 家人
    ward_label: str = "家人"  # what they call the customer: 妈妈, 爸爸
    openid: str
    token_hash: str = Field(index=True)
    created_at: str = Field(default_factory=now_iso)
    revoked_at: str | None = None
    sees_bills_at: str | None = None  # when the customer let them see the bills; None = not allowed
    confirms_large_at: str | None = None  # when the customer asked them to confirm large payments; None = off


class GuardianRequest(SQLModel, table=True):
    """A large payment the customer has approved and verified, held until a guardian they chose says yes (亲情守护 ·
    大额确认). The bank decides when one is needed (guardian.needs_confirmation, from the plan's tiers); the guardian
    only answers. Expires after guardian.CONFIRM_MINUTES and is then cancelled, as is a no."""

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    plan_id: str = Field(index=True)
    asked: list = json_list()  # the guardians (ids) who may answer: those with the permission when it was asked
    fen: int = 0  # the payments held, in total
    status: str = "pending"  # pending | approved | rejected | expired | cancelled (by the customer or the bank)
    created_at: str = Field(default_factory=now_iso)
    expires_at: str  # bank clock (the customer's demo clock), ISO
    decided_by: str | None = None  # the guardian's label (儿子)
    decided_by_id: str | None = None
    decided_at: str | None = None


class GuardianAlert(SQLModel, table=True):
    """Something a guardian is told about at once. The text is the bank's own, with {who} standing for what the
    guardian calls the customer."""

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    kind: str  # scam | risky_payment | delayed_transfer | lock | photo_scam | confirm_request | consent | daily_activity | payment_note
    at: str = Field(default_factory=now_iso)
    title: str
    title_en: str
    body: str
    body_en: str
    plan_id: str | None = None
    transfer_id: str | None = None
    request_id: str | None = None  # a large payment waiting for a guardian's yes (GuardianRequest)
    guardian_id: str | None = None  # meant for one guardian only (a permission the customer gave or took back)
    key: str | None = None  # told once: the day's many-payments alert per guardian and day
    handled: str | None = None  # what a guardian did about it: freeze | pause | cancel | approve | reject
    handled_by: str | None = None
    handled_at: str | None = None


class SmsMessage(SQLModel, table=True):
    """The simulated phone. Real SMS delivery is out of scope for the demo bank."""

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    at: str = Field(default_factory=now_iso)
    text: str
    text_en: str
    # a verification code's message: its challenge (to wipe the code once it is spent) and the device that asked for it
    # (a hash of its X-Device-Id), the only one that sees the code in full
    challenge_id: str | None = None
    device: str | None = None


class Notification(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("user_id", "key"),)
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    key: str
    at: str
    kind: str  # renewal | birthday | anomaly | schedule | lock | info
    title: str
    title_en: str
    body: str
    body_en: str
    suggestion: str | None = None
    suggestion_en: str | None = None
    conversation_id: str | None = None  # dedicated Foxy thread for a triggered market alert
    read: bool = False


class AssistantLimit(SQLModel, table=True):
    """What the customer lets the assistant pay for them (agent/actions/limits.py): tighter than the bank's rules, never
    looser. One row per customer; none means only the bank's rules apply."""

    user_id: str = Field(primary_key=True)
    daily_fen: int | None = None
    known_payees_only: bool = False
    updated_at: str = Field(default_factory=now_iso)


class SafetyLock(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    scope: str  # red | agent | payments
    reason: str
    at: str = Field(default_factory=now_iso)
    expires_at: str | None = None
    cleared_at: str | None = None
    cleared_by: str | None = None


class AuditEntry(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("user_id", "seq"),)
    id: int | None = Field(default=None, primary_key=True)
    user_id: str = Field(index=True)
    seq: int
    kind: str = Field(index=True)
    plan_id: str | None = Field(default=None, index=True)
    data: dict = json_dict()
    at: str = Field(default_factory=now_iso, index=True)
    prev_hash: str
    hash: str


# --- real market prices and the partner broker (app/market.py, app/agent/actions/stocks.py) ----------------------


class MarketQuote(SQLModel, table=True):
    """The latest real price of one share, fund, index or exchange rate, read in the background; the same for everyone."""

    symbol: str = Field(primary_key=True)  # NVDA, 00700, 600519, SPX; USDCNY and HKDCNY for the rates
    price: float
    prev_close: float
    change_pct: float
    market_cap: float | None = None  # in 亿 (100 million) of the listing's currency, as the source gives it
    full_code: str | None = None  # the source's own code with its exchange (NVDA.OQ), for the history
    at: str | None = None  # the source's time for the price, UTC
    fetched_at: int  # when it was read (epoch seconds)
    checked: bool | None = None  # a second source agreed within 1% (None: not checked since the price moved)
    checked_at: int | None = None
    check_price: float | None = None
    # the day's trading, as the source gives it for China-listed shares and funds (None elsewhere)
    day_open: float | None = None
    day_high: float | None = None
    day_low: float | None = None
    volume_lots: float | None = None  # in lots (手) of 100
    turnover_wan: float | None = None  # in 万 (10,000) yuan
    turnover_rate: float | None = None  # % of the units on issue that changed hands
    amplitude: float | None = None  # % between the day's high and low, against the previous close
    limit_up: float | None = None
    limit_down: float | None = None


class MarketSeries(SQLModel, table=True):
    """About a year of daily closes for one instrument, oldest first: [["2026-11-25", 149.3], ...]."""

    symbol: str = Field(primary_key=True)
    points: list = json_list()
    fetched_at: int


class StockPosition(SQLModel, table=True):
    """Shares a customer holds at the partner broker, bought through the bank app (demo money)."""

    __table_args__ = (UniqueConstraint("user_id", "symbol"),)
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    symbol: str
    shares: int
    cost_fen: int  # what the shares held now cost, commission included
    opened_at: str
    updated_at: str | None = None


class StockTrade(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    symbol: str
    side: str  # buy | sell
    shares: int
    price: float  # per share, in the listing's currency
    currency: str
    fx: float  # yuan per unit of that currency at the time
    amount_fen: int
    fee_fen: int
    at: str
    plan_id: str | None = None


class GoldHolding(SQLModel, table=True):
    """Gold a customer holds with one institution (app/gold.py PROVIDERS), bought through the bank app (demo money)."""

    __table_args__ = (UniqueConstraint("user_id", "provider"),)
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    provider: str  # bank | jeweller
    grams: float
    cost_fen: int  # what the grams held now cost
    opened_at: str
    updated_at: str | None = None


class GoldTrade(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    provider: str
    side: str  # buy | sell
    grams: float
    price: float  # the institution's own price, yuan a gram
    reference: float  # the reference price at the time, yuan a gram
    amount_fen: int
    at: str
    plan_id: str | None = None


class MarketWatch(SQLModel, table=True):
    """A share, fund or index the customer asked to watch: sharp moves are told (app/market_alerts.py)."""

    __table_args__ = (UniqueConstraint("user_id", "symbol"),)
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    symbol: str
    created_at: str


class PriceAlert(SQLModel, table=True):
    """Tell the customer once when a price falls to or rises to the one they set."""

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    symbol: str
    direction: str  # below | above
    price: float
    created_at: str
    fired_at: str | None = None


class StockDisclosure(SQLModel, table=True):
    """The customer read and accepted the share-trading risk disclosure (once, before their first purchase)."""

    user_id: str = Field(primary_key=True)
    accepted_at: str
    plan_id: str | None = None


class InvestPlan(SQLModel, table=True):
    """定投: a fixed amount into one listed fund every month on the customer's day (app/agent/actions/funds.py). The
    customer confirms the plan once with PIN and code; on each day the scheduler checks the risk level and a checked
    price again, buys whole lots for up to the amount and says what it bought, or why it didn't."""

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    symbol: str
    amount_fen: int  # each month at most this much, commission included; what a whole lot doesn't use stays put
    day: int  # 1-28
    next_on: str  # YYYY-MM-DD
    status: str = "active"  # active | paused | stopped
    runs: int = 0
    skipped: int = 0
    invested_fen: int = 0
    units: float = 0  # whole units at the broker, fractional (2 decimals) through the bank
    last_on: str | None = None
    last_note: str | None = None  # the last month's outcome: bought | a reason code
    plan_id: str | None = None
    created_at: str = Field(default_factory=now_iso)
    channel: str | None = None  # bank (场外, by amount) | broker (场内, whole lots); None: broker (plans made before)


class FundHolding(SQLModel, table=True):
    """Units of a fund bought through the bank's own channel (场外 代销, by amount; actions/funds.py). The units are valued
    at the listed fund's latest checked close, as an estimate of the feeder fund's value (labelled in the app)."""

    __table_args__ = (UniqueConstraint("user_id", "symbol"),)
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    symbol: str  # the listed fund it follows (510300)
    units: float
    cost_fen: int  # what the units held now cost, fees included
    opened_at: str
    last_buy_at: str | None = None  # for the short-holding redemption fee
    updated_at: str | None = None


class FundOrder(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    symbol: str
    side: str  # buy | sell
    units: float
    price: float  # yuan a unit, the estimate used
    amount_fen: int  # paid in, or paid out before the fee
    fee_fen: int
    at: str
    plan_id: str | None = None


# --- Smart Savings: two simulated deposits (app/deposits.py, app/agent/actions/savings.py) ---


class DepositContract(SQLModel, table=True):
    """One FD01 fixed-deposit placement: its own principal, rate and dates, snapshotted at opening."""

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    product_code: str
    terms_version: str
    account_id: str  # the BankAccount (kind fixed) that holds the principal until maturity
    source_account_id: str
    principal_fen: int
    annual_bp: int  # the opening rate; repricing changes new contracts only
    interest_fen: int  # projected at opening: principal × rate, to the fen
    opened_on: str
    matures_on: str
    status: str = "open"  # open | matured
    paid_txn_id: str | None = None
    plan_id: str | None = None
    created_at: str = Field(default_factory=now_iso)


class FlexibleDeposit(SQLModel, table=True):
    """One named FL01 flexible-deposit account (its money is in the BankAccount of kind flexible)."""

    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    product_code: str
    terms_version: str
    account_id: str
    name: str
    opened_on: str
    closed_through: str | None = None  # the last business day closed (its closing balance recorded)
    status: str = "open"  # open | closed
    plan_id: str | None = None
    created_at: str = Field(default_factory=now_iso)


class DepositClose(SQLModel, table=True):
    """A flexible account's balance when a simulated business day closed (Asia/Shanghai)."""

    __table_args__ = (UniqueConstraint("account_id", "day"),)
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    account_id: str = Field(index=True)
    day: str
    balance_fen: int


class DepositPosting(SQLModel, table=True):
    """An interest or maturity posting, keyed by holding, business date and event: it can be written once only."""

    __table_args__ = (UniqueConstraint("holding_id", "business_date", "event"),)
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    holding_id: str
    business_date: str
    event: str  # interest | maturity
    amount_fen: int
    txn_id: str | None = None
    created_at: str = Field(default_factory=now_iso)


class DeskHistory(SQLModel, table=True):
    """About five years of daily bars for one instrument, for the AI desk's backtests (app/desk): read on demand, at
    most a few times a day, and kept apart from MarketSeries so the chart and the alerts keep their one year."""

    symbol: str = Field(primary_key=True)
    points: list = json_list()  # [day, close, open, high, low, volume], oldest first
    fetched_at: int


class DeskForecast(SQLModel, table=True):
    """One forecast of the AI desk's overseer: made once per instrument per session, the same for every customer,
    scored by code once the horizon has passed. Each row carries the hash of the one before it (per instrument), so a
    forecast can't be changed or dropped after the fact without the chain showing it."""

    __table_args__ = (UniqueConstraint("symbol", "day"),)
    id: str = Field(default_factory=new_id, primary_key=True)
    symbol: str = Field(index=True)
    day: str  # the session the forecast was made after (its last bar)
    made_at: str = Field(default_factory=now_iso)
    horizon: int = 5
    lean: str  # up | down | flat
    prob_up: float
    tech_score: int
    news_score: int | None = None
    close: float  # the close it was made at
    outcome_pct: float | None = None  # the move `horizon` sessions later, once known
    right: bool | None = None  # None for a flat lean or while waiting
    scored_at: str | None = None
    prev_hash: str = ""
    hash: str = ""


class DeskResearch(SQLModel, table=True):
    """A TradingAgents research note for one instrument, at most one a day: run in the background on Qwen, its text
    checked by the bank's compliance rules before anyone sees it (app/desk/research.py)."""

    __table_args__ = (UniqueConstraint("symbol", "day", "lang"),)
    id: str = Field(default_factory=new_id, primary_key=True)
    symbol: str = Field(index=True)
    day: str
    lang: str
    status: str = "running"  # running | done | failed
    text: str = ""
    sources: list = json_list()
    removed: list = json_list()  # sentences the compliance check took out
    error: str | None = None
    started_at: str = Field(default_factory=now_iso)
    finished_at: str | None = None


class DeskAgents(SQLModel, table=True):
    """The AI desk's agent team for one instrument, one session, one language (app/desk/agents.py): the technical and
    news analysts' reports, the bull and bear researchers' cases and the overseer's view, written by Qwen from data
    the bank's code gathered, checked by the compliance rules, kept for the day so each team meets once."""

    __table_args__ = (UniqueConstraint("symbol", "day", "lang"),)
    id: str = Field(default_factory=new_id, primary_key=True)
    symbol: str = Field(index=True)
    day: str  # the session the team read (its last bar)
    lang: str
    status: str = "running"  # running | done | failed
    stage: str = "analysts"  # analysts | debate | overseer | done
    payload: dict = json_dict()
    error: str | None = None
    started_at: str = Field(default_factory=now_iso)
    finished_at: str | None = None
