from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./auto160.db"
    secret_key: str = "dev-secret-key"
    access_token_expire_minutes: int = 60
    refresh_token_expire_minutes: int = 60 * 24 * 7
    bootstrap_admin_email: str = "admin@auto160.com"
    bootstrap_admin_login: str = "admin"
    bootstrap_admin_name: str = "Auto160 Admin"
    bootstrap_admin_password: str = "admin12345"
    # Limited staff account: contracts printer + AV Search.
    bootstrap_staff_login: str = "dir_max"
    bootstrap_staff_email: str = "dir_max@auto160.internal"
    bootstrap_staff_name: str = "Dir Max"
    bootstrap_staff_password: str = "77997799"
    # Internal desk portal admin (contracts + future ops). Not linked from the public site.
    bootstrap_desk_admin_login: str = "admin_roman1067"
    bootstrap_desk_admin_email: str = "admin_roman1067@auto160.internal"
    bootstrap_desk_admin_name: str = "admin_roman1067"
    bootstrap_desk_admin_password: str = "6888Volvo6333Peugeot"
    # Numeric path only; intended for bare IP host, not auto160.ru.
    desk_portal_path: str = "73948126"
    # Optional one-shot Supabase import for old SM contracts archive.
    supabase_contracts_url: str = ""
    supabase_contracts_anon_key: str = ""
    supabase_contracts_access_token: str = ""
    # Demo cards for empty local DB only. Keep false in production.
    seed_mock_listings: bool = False
    catalog_seed_csv_path: str = "app/data/catalog_u160_audi_bmw_mini.csv"
    avby_accounts_json_path: str = "data/avby_service_accounts.json"
    s3_endpoint_url: str = "http://minio:9000"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    s3_bucket: str = "auto160-media"
    s3_region: str = "us-east-1"
    s3_presign_expires_seconds: int = 3600
    # Optional separate Yandex bucket for Autoplius listing photos.
    autoplius_s3_endpoint_url: str = ""
    autoplius_s3_access_key: str = ""
    autoplius_s3_secret_key: str = ""
    autoplius_s3_bucket: str = "autoplius-media"
    autoplius_s3_region: str = "ru-central1"
    autoplius_scrape_dsn: str = "postgresql://scrape:scrape@10.129.0.33:5433/scrape"
    public_site_url: str = ""
    yandex_metrika_id: str = ""
    # Parser pushes the current BCA catalog here. Empty = deny all.
    bca_sync_api_key: str = ""
    # Internal Catalog API for colocated services (eu2.by). Empty = deny all.
    internal_catalog_api_key: str = ""
    # Comma-separated IPs/CIDRs; empty = skip app-level IP check (rely on nginx + key).
    internal_catalog_allowed_ips: str = ""
    # External Market Prices API (avg BYN by brand/model/year). Empty = deny all.
    market_prices_api_key: str = ""
    # Optional IP allowlist for market API; empty = any IP with valid key.
    market_prices_allowed_ips: str = ""
    # OpenAI-compatible embeddings (listing semantic search / future chat).
    openai_api_key: str = ""
    openai_base_url: str = ""
    # Optional HTTP(S) proxy for OpenAI/OpenRouter egress, e.g. http://user:pass@host:port
    openai_http_proxy: str = ""
    embedding_model: str = "text-embedding-3-small"
    # openai | local — local = deterministic hash vectors (no API key; for smoke/dev).
    embedding_provider: str = "openai"
    # Public chat (OpenRouter / OpenAI-compatible chat completions).
    chat_model: str = "openai/gpt-4o-mini"
    chat_enabled: bool = True
    chat_rate_limit_per_hour: int = 30
    chat_max_tool_rounds: int = 3
    # SMTP for email verification (empty host = sending disabled).
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "Auto160 <noreply@auto160.ru>"
    # STARTTLS (typical :587). For implicit SSL (:465, e.g. hoster.by) set smtp_use_ssl=true.
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    email_verify_token_hours: int = 24
    # Public contacts (shown on site / in privacy policy). Empty = hidden.
    company_email: str = ""
    company_phone: str = "+375 33 33 66 777"
    # Digits only, international without "+". Empty hides WhatsApp.
    whatsapp_phone: str = "375333366777"
    # New-lead alerts for managers. Empty token/chat = Telegram alerts off.
    telegram_bot_token: str = ""
    lead_telegram_chat_id: str = ""
    # Optional e-mail copy of every new lead (needs SMTP_* configured).
    lead_notify_email: str = ""
    # Secret for Telegram webhook header; empty = derived from the bot token.
    telegram_webhook_secret: str = ""
    # Working hours (Minsk/Moscow time, UTC+3) used for the on-site auto-reply text.
    work_hours_start: int = 9
    work_hours_end: int = 21
    reply_minutes: int = 30

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
