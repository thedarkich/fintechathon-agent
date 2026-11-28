"""Runtime configuration; never log or expose the complete settings object."""

from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        hide_input_in_errors=True,
    )

    # Any OpenAI-compatible provider. Disabled by default: the offline planner answers instead.
    llm_enabled: bool = False
    ai_base_url: str = ""
    ai_api_key: SecretStr = Field(default=SecretStr(""), repr=False)
    speech_api_key: SecretStr = Field(default=SecretStr(""), repr=False)
    speech_workspace: str = ""
    speech_key_file: Path | None = Path.home() / ".config" / "cub" / "foxy-speech.key"
    ai_model: str = ""
    # a quicker model from the same provider for plain requests (app/agent/router.py); empty: AI_MODEL plans everything
    ai_fast_model: str = ""
    ai_vision_model: str = ""
    llm_hourly_call_cap: int = Field(default=60, ge=1, le=5000)
    # where the operator's model page saves a changed key or model (None: apply until restart only)
    env_path: Path | None = ROOT / ".env"
    llm_max_output_tokens: int = Field(default=1200, ge=1, le=4096)
    llm_timeout_seconds: float = Field(default=45.0, ge=5, le=180)
    # Qwen reasoning is bounded in ModelGateway; final structured output is still validated.
    llm_thinking: bool = True
    llm_thinking_budget: int = Field(default=2048, ge=1, le=32768)

    admin_token: SecretStr = Field(default=SecretStr(""), repr=False)
    session_ttl_hours: int = Field(default=168, ge=1, le=720)
    ip_hash_salt: SecretStr = Field(default=SecretStr(""), repr=False)
    public_base_url: str = "http://localhost:8000"
    # Other host names the app answers to, comma-separated: the one-click start adds this computer's Wi-Fi address so a
    # phone on the same network can open it. Any other host is refused (DNS rebinding).
    extra_hosts: str = ""
    # Passkeys are bound to this host name; it must match the address people open.
    passkey_rp_id: str = "localhost"
    data_dir: Path = ROOT / "data"
    static_dir: Path = ROOT / "frontend" / "dist"

    # The demo panel can move a customer's clock and reset their bank.
    demo_tools_enabled: bool = True
    # The interactive API docs (/api/docs, /api/openapi.json): off unless asked for; a map of every route helps an
    # attacker more than a judge.
    api_docs_enabled: bool = False
    # 打开演示银行: a fresh throwaway account per click. Off, visitors sign in (for instance to an account a team shares)
    # or sign up; the demo tools above stay as they are.
    demo_accounts_enabled: bool = True
    # a one-click demo account's session lasts this long; after it, nobody can reach the account and it is removed
    demo_keep_hours: int = Field(default=48, ge=1, le=720)
    # the one-click demo customer's risk profile: 成长型 C4 may buy a single share (R4), so the whole share flow can be
    # shown; the suitability rule is the same for everyone, and a registered account starts at 平衡型 C3
    demo_risk_level: int = Field(default=4, ge=1, le=5)
    # real share prices for the partner broker (app/market.py), read in the background; off = no market data at all
    market_data_enabled: bool = True
    # The AI desk on 行情 (app/desk): its news agent reads Google News, Yahoo Finance and East Money headlines; off, it
    # reads none and the desk shows the technical agent only.
    desk_news_enabled: bool = True
    # TradingAgents (github.com/TauricResearch/TradingAgents) for the desk's research note, run on the same model as the
    # planner (AI_BASE_URL, AI_MODEL, AI_API_KEY). The command that starts it: 'tradingagents' on Linux or macOS,
    # 'wsl -e tradingagents' on Windows (it has no Windows build). Empty: no research note.
    tradingagents_cmd: str = ""
    # each research run is many paid model calls: at most this many runs an hour across the whole bank
    desk_research_per_hour: int = Field(default=6, ge=0, le=100)
    desk_research_seconds: int = Field(default=120, ge=30, le=900)
    # Set when the app runs behind the Caddy proxy (deploy/docker-compose.yml): the visitor's address is then the last
    # X-Forwarded-For entry, which the proxy itself appends. Never set it when the app can be reached directly.
    behind_proxy: bool = False
    scheduler_interval_seconds: int = Field(default=15, ge=1, le=300)
    # A payment that looks like a scam (a scam purpose or scam wording) can be confirmed only this many seconds after
    # the card last changed: time to read the warning, which a fast tap can't skip. 0 turns it off (the tests).
    cooling_off_seconds: int = Field(default=15, ge=0, le=300)
    sandbox_enabled: bool = True

    # Real places (app/places.py): Amap and Tencent Location Service each answer once their key is set (Tencent's
    # signing key too, when the key has signatures turned on); OpenStreetMap needs no key.
    amap_key: SecretStr = Field(default=SecretStr(""), repr=False)
    qqmap_key: SecretStr = Field(default=SecretStr(""), repr=False)
    qqmap_sk: SecretStr = Field(default=SecretStr(""), repr=False)
    places_osm: bool = True
    nominatim_url: str = "https://nominatim.openstreetmap.org"

    # The real WeCom (企业微信) assistant (app/channels/wecom.py): a 智能机器人 created in API mode with "use the long
    # connection". Set both to switch it on; the bank dials out, so it needs no public address.
    # The WeChat Mini Program (api/miniprogram.py): with both set, linking checks the WeChat sign-in (jscode2session)
    mp_appid: str = ""
    mp_secret: SecretStr = Field(default=SecretStr(""), repr=False)
    wecom_bot_id: str = ""
    wecom_bot_secret: SecretStr = Field(default=SecretStr(""), repr=False)
    wecom_ws_url: str = "wss://openws.work.weixin.qq.com"
    # The address a phone opens the bank app at, for the confirm links in the chat; empty = public_base_url
    # (the one-click start sets it to this computer's Wi-Fi address).
    wecom_app_url: str = ""
