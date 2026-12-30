import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Config:
    bot_token: str
    super_admin_id: int
    support_url: str
    db_path: str
    database_url: str
    mono_token: str
    webhook_base_url: str
    webhook_host: str
    webhook_port: int
    ton_wallet: str
    tonapi_key: str
    ton_poll_interval: int
    supplier_mode: str
    supplier_api_url: str
    supplier_api_key: str


def load_config() -> Config:
    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token:
        raise ValueError("Не указан BOT_TOKEN в файле .env")

    super_admin_raw = os.getenv("SUPER_ADMIN_ID", "0").strip()
    super_admin_id = int(super_admin_raw) if super_admin_raw.isdigit() else 0

    return Config(
        bot_token=bot_token,
        super_admin_id=super_admin_id,
        support_url=os.getenv("SUPPORT_URL", "https://t.me/telegram").strip(),
        db_path=os.getenv("DB_PATH", "bot_store.db").strip(),
        database_url=os.getenv("DATABASE_URL", "").strip(),
        mono_token=os.getenv("MONO_TOKEN", "").strip(),
        webhook_base_url=(os.getenv("WEBHOOK_BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").strip().rstrip("/"),
        webhook_host=os.getenv("WEBHOOK_HOST", "0.0.0.0").strip(),
        webhook_port=int((os.getenv("PORT") or os.getenv("WEBHOOK_PORT") or "8080").strip()),
        ton_wallet=os.getenv("TON_WALLET", "").strip(),
        tonapi_key=os.getenv("TONAPI_KEY", "").strip(),
        ton_poll_interval=max(10, int(os.getenv("TON_POLL_INTERVAL", "15").strip())),
        supplier_mode=os.getenv("SUPPLIER_MODE", "local").strip().lower(),
        supplier_api_url=os.getenv("SUPPLIER_API_URL", "").strip().rstrip("/"),
        supplier_api_key=os.getenv("SUPPLIER_API_KEY", "").strip(),
    )
