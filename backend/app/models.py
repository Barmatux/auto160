import enum
from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, Enum, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

try:
    from pgvector.sqlalchemy import Vector
except ImportError:  # pragma: no cover - local sqlite without pgvector
    Vector = None  # type: ignore[misc, assignment]


class UserRole(str, enum.Enum):
    guest = "guest"
    seller = "seller"
    staff = "staff"
    admin = "admin"


class ListingStatus(str, enum.Enum):
    draft = "draft"
    published = "published"
    archived = "archived"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), default=UserRole.seller, nullable=False)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    email_verify_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    email_verify_sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    listings: Mapped[list["CarListing"]] = relationship(back_populates="seller")

    @property
    def email_verified(self) -> bool:
        return self.email_verified_at is not None


class CarListing(Base):
    __tablename__ = "car_listings"
    __table_args__ = (UniqueConstraint("source", "external_id", name="uq_car_listings_source_external_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    seller_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(180))
    avby_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True, unique=True)
    brand: Mapped[str] = mapped_column(String(80), index=True)
    model: Mapped[str] = mapped_column(String(80), index=True)
    generation: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    year: Mapped[int] = mapped_column(Integer, index=True)
    mileage: Mapped[int] = mapped_column(Integer, default=0)
    price: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True, index=True)
    price_byn_missing: Mapped[bool] = mapped_column(default=False, index=True)
    city: Mapped[str] = mapped_column(String(80), index=True)
    body_type: Mapped[str | None] = mapped_column(String(60), nullable=True, index=True)
    drive_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    transmission_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    engine_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    engine_capacity_l: Mapped[float | None] = mapped_column(Numeric(4, 1), nullable=True)
    engine_power_hp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    vin_indicated: Mapped[bool | None] = mapped_column(nullable=True)
    vin: Mapped[str | None] = mapped_column(String(17), nullable=True, index=True)
    vin_fetched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Set when admin launches «Ручная проверка» for this listing (history feed).
    manual_vin_checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    seller_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    organization_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    cover_photo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    raw_photos: Mapped[list | None] = mapped_column(JSON, nullable=True)
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[ListingStatus] = mapped_column(Enum(ListingStatus), default=ListingStatus.draft, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    # av.by feed timestamps (renewedAt drives "новые объявления" sort on cars.av.by).
    avby_published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    avby_renewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    # Multi-source identity: "av.by" | "autoplius" | "auto24" | "mobile_de" (+ external_id).
    source: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    external_id: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    # EU (LT/EE) manual review when hp/engine liters are missing: pending | approved | rejected.
    eu_check_status: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    eu_check_reason: Mapped[str | None] = mapped_column(String(80), nullable=True)

    seller: Mapped[User] = relationship(back_populates="listings")
    catalog_item_id: Mapped[int | None] = mapped_column(ForeignKey("catalog_items.id"), nullable=True, index=True)
    catalog_item: Mapped["CatalogItem | None"] = relationship(foreign_keys=[catalog_item_id])
    embedding: Mapped["ListingEmbedding | None"] = relationship(
        back_populates="listing",
        uselist=False,
        cascade="all, delete-orphan",
    )


class ListingEmbedding(Base):
    """OpenAI-compatible embedding for a published car listing (pgvector)."""

    __tablename__ = "listing_embeddings"

    listing_id: Mapped[int] = mapped_column(
        ForeignKey("car_listings.id", ondelete="CASCADE"),
        primary_key=True,
    )
    # 1536 dims = text-embedding-3-small
    embedding: Mapped[list] = mapped_column(Vector(1536) if Vector is not None else JSON, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    model: Mapped[str] = mapped_column(String(80), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    listing: Mapped["CarListing"] = relationship(back_populates="embedding")


class RagChunk(Base):
    """Embedded guide/FAQ chunk for chat RAG."""

    __tablename__ = "rag_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    source_key: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    embedding: Mapped[list] = mapped_column(Vector(1536) if Vector is not None else JSON, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    model: Mapped[str] = mapped_column(String(80), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ChatLog(Base):
    """Public chat dialog log (no secrets)."""

    __tablename__ = "chat_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    client_ip: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    tool_calls: Mapped[dict | list | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class CatalogItem(Base):
    __tablename__ = "catalog_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    make: Mapped[str] = mapped_column(String(80), index=True)
    model: Mapped[str] = mapped_column(String(120), index=True)
    generation: Mapped[str | None] = mapped_column(String(120), nullable=True)
    year_from: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    year_to: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    min_price_rub: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True, index=True)
    body_type: Mapped[str | None] = mapped_column(String(60), nullable=True, index=True)
    export_country: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    steering_wheel: Mapped[str | None] = mapped_column(String(30), nullable=True)
    fuel_type: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    engine_power_hp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    engine_volume_l: Mapped[float | None] = mapped_column(Numeric(4, 1), nullable=True)
    # Exact displacement in cm³ (from av.by engineCapacity); preferred over liters*1000.
    engine_capacity_cc: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    drivetrain: Mapped[str | None] = mapped_column(String(30), nullable=True)
    transmission: Mapped[str | None] = mapped_column(String(30), nullable=True)
    source_site: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source_external_id: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    raw_specs: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    rating: Mapped[float | None] = mapped_column(Numeric(6, 2), nullable=True, index=True)
    hidden_from_catalog: Mapped[bool] = mapped_column(default=False, index=True)
    # Include generation in /admin/arbitrage EU→BY niche scoring.
    arbitrage_track: Mapped[bool] = mapped_column(default=False, index=True)
    # Include generation/model in customs calculator dropdowns.
    customs_calc: Mapped[bool] = mapped_column(default=False, index=True)
    has_7_seats: Mapped[bool] = mapped_column(default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    photos: Mapped[list["CatalogItemPhoto"]] = relationship(back_populates="catalog_item", cascade="all, delete-orphan")


class ListingAvgPrice(Base):
    """Market average BYN price by brand/model/year over a rolling window (not shown in UI yet)."""

    __tablename__ = "listing_avg_prices"
    __table_args__ = (
        UniqueConstraint(
            "brand",
            "model",
            "year",
            "window_days",
            name="uq_listing_avg_prices_brand_model_year_window",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    brand: Mapped[str] = mapped_column(String(80), index=True)
    model: Mapped[str] = mapped_column(String(120), index=True)
    year: Mapped[int] = mapped_column(Integer, index=True)
    avg_price_byn: Mapped[float] = mapped_column(Numeric(12, 2))
    min_price_byn: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    max_price_byn: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    sample_count: Mapped[int] = mapped_column(Integer, default=0)
    sample_count_raw: Mapped[int] = mapped_column(Integer, default=0)
    outliers_removed: Mapped[int] = mapped_column(Integer, default=0)
    window_days: Mapped[int] = mapped_column(Integer, default=120, index=True)
    window_start: Mapped[datetime] = mapped_column(DateTime)
    window_end: Mapped[datetime] = mapped_column(DateTime)
    computed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class AvbySyncRun(Base):
    __tablename__ = "avby_sync_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="running", index=True)
    trigger: Mapped[str] = mapped_column(String(30), default="manual", index=True)
    models_count: Mapped[int] = mapped_column(Integer, default=0)
    brands_count: Mapped[int] = mapped_column(Integer, default=0)
    created_count: Mapped[int] = mapped_column(Integer, default=0)
    updated_count: Mapped[int] = mapped_column(Integer, default=0)
    skipped_count: Mapped[int] = mapped_column(Integer, default=0)
    skipped_by_hp_count: Mapped[int] = mapped_column(Integer, default=0)
    failed_brands_count: Mapped[int] = mapped_column(Integer, default=0)
    pages_fetched_count: Mapped[int] = mapped_column(Integer, default=0)
    max_hp: Mapped[int] = mapped_column(Integer, default=160)
    dry_run: Mapped[bool] = mapped_column(default=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class ManualVinCheckLaunch(Base):
    """Which registered user launched «Ручная проверка» for a listing."""

    __tablename__ = "manual_vin_check_launches"
    __table_args__ = (
        UniqueConstraint("listing_id", "user_id", name="uq_manual_vin_check_launches_listing_user"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    listing_id: Mapped[int] = mapped_column(
        ForeignKey("car_listings.id", ondelete="CASCADE"),
        index=True,
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    launched_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    listing: Mapped["CarListing"] = relationship()
    user: Mapped["User"] = relationship()


class AvbySyncRunVinCheck(Base):
    __tablename__ = "avby_sync_run_vin_checks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    sync_run_id: Mapped[int] = mapped_column(ForeignKey("avby_sync_runs.id", ondelete="CASCADE"), index=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("car_listings.id", ondelete="CASCADE"), index=True)
    phase: Mapped[str] = mapped_column(String(20), index=True)
    vin_obtained: Mapped[bool] = mapped_column(default=False)
    vin: Mapped[str | None] = mapped_column(String(17), nullable=True)
    vin_indicated: Mapped[bool | None] = mapped_column(nullable=True)
    customs_checked: Mapped[bool] = mapped_column(default=False)
    customs_found: Mapped[bool | None] = mapped_column(nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class AvbyVinFetch(Base):
    """Successful VIN reveal attributed to a service account (for daily admin stats)."""

    __tablename__ = "avby_vin_fetches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("avby_service_accounts.id", ondelete="CASCADE"),
        index=True,
    )
    listing_id: Mapped[int | None] = mapped_column(
        ForeignKey("car_listings.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class AvbyServiceAccount(Base):
    __tablename__ = "avby_service_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), unique=True, index=True, nullable=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    mailtm_password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    avby_password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    api_key: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    auth_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    refresh_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    auth_token_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    email_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="pending", index=True)
    purpose: Mapped[str] = mapped_column(String(30), default="parser", index=True)
    daily_vin_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    vin_checks_today: Mapped[int] = mapped_column(Integer, default=0)
    vin_checks_day: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(default=False, index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    registered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class CatalogItemPhoto(Base):
    __tablename__ = "catalog_item_photos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    catalog_item_id: Mapped[int] = mapped_column(ForeignKey("catalog_items.id"), index=True)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    content_type: Mapped[str] = mapped_column(String(80))
    sort_order: Mapped[int] = mapped_column(Integer, default=0, index=True)
    is_cover: Mapped[bool] = mapped_column(default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    catalog_item: Mapped[CatalogItem] = relationship(back_populates="photos")


class CatalogGap(Base):
    """Queue of catalog holes reported by internal consumers (eu2.by match not_found)."""

    __tablename__ = "catalog_gaps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    source: Mapped[str] = mapped_column(String(40), default="eu2", index=True)
    external_ref: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    make: Mapped[str] = mapped_column(String(80), index=True)
    model: Mapped[str] = mapped_column(String(120), index=True)
    generation: Mapped[str | None] = mapped_column(String(120), nullable=True)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    body_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    fuel_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    engine_power_hp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    engine_volume_l: Mapped[float | None] = mapped_column(Numeric(4, 1), nullable=True)
    drivetrain: Mapped[str | None] = mapped_column(String(30), nullable=True)
    transmission: Mapped[str | None] = mapped_column(String(30), nullable=True)
    source_external_id: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resolved_catalog_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("catalog_items.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )


class SiteEvent(Base):
    __tablename__ = "site_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    event_type: Mapped[str] = mapped_column(String(40), index=True)
    method: Mapped[str] = mapped_column(String(10))
    path: Mapped[str] = mapped_column(String(500), index=True)
    query_string: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True)
    user_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    session_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(500), nullable=True)
    referrer: Mapped[str | None] = mapped_column(String(500), nullable=True)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class VinCustomsCheck(Base):
    __tablename__ = "vin_customs_checks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    vin: Mapped[str] = mapped_column(String(17), index=True)
    database: Mapped[str] = mapped_column(String(40), index=True)
    found: Mapped[bool] = mapped_column(default=False, index=True)
    release_date: Mapped[str | None] = mapped_column(String(64), nullable=True)
    raw_fields: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class MessageThreadStatus(str, enum.Enum):
    open = "open"
    closed = "closed"


class MessageSender(str, enum.Enum):
    visitor = "visitor"
    manager = "manager"


class MessageThread(Base):
    """Visitor↔manager conversation about a listing."""

    __tablename__ = "message_threads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("car_listings.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    guest_token: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    contact_name: Mapped[str] = mapped_column(String(120))
    contact_phone: Mapped[str] = mapped_column(String(40))
    contact_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[MessageThreadStatus] = mapped_column(
        Enum(MessageThreadStatus), default=MessageThreadStatus.open, nullable=False, index=True
    )
    visitor_last_read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    manager_last_read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_message_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    listing: Mapped["CarListing"] = relationship()
    messages: Mapped[list["Message"]] = relationship(
        back_populates="thread",
        cascade="all, delete-orphan",
        order_by="Message.created_at",
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    thread_id: Mapped[int] = mapped_column(ForeignKey("message_threads.id", ondelete="CASCADE"), index=True)
    sender: Mapped[MessageSender] = mapped_column(Enum(MessageSender), nullable=False, index=True)
    sender_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    thread: Mapped["MessageThread"] = relationship(back_populates="messages")


class FeaturedListing(Base):
    """Admin-curated BY listing for the public homepage rotation."""

    __tablename__ = "featured_listings"
    __table_args__ = (UniqueConstraint("listing_id", name="uq_featured_listings_listing_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("car_listings.id", ondelete="CASCADE"), index=True)
    sort_weight: Mapped[int] = mapped_column(Integer, default=0, index=True)
    is_active: Mapped[bool] = mapped_column(default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    listing: Mapped["CarListing"] = relationship()


class BlogPost(Base):
    __tablename__ = "blog_posts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    slug: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_published: Mapped[bool] = mapped_column(default=False, index=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    author: Mapped["User | None"] = relationship()


class AdminContract(Base):
    """Scandi Motors selection-service contracts (admin docs printer)."""

    __tablename__ = "admin_contracts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    contract_number: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    client_name: Mapped[str | None] = mapped_column(String(300), nullable=True, index=True)
    amount: Mapped[str | None] = mapped_column(String(40), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    source_key: Mapped[str | None] = mapped_column(String(80), unique=True, nullable=True, index=True)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    created_by: Mapped["User | None"] = relationship()


class SoldPartner(Base):
    """Payer / partner code used in the Excel sold-cars archive (А, М, R, IHR…)."""

    __tablename__ = "sold_partners"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class SoldCar(Base):
    """One sold car imported from «Архив проданных.xlsx» (admin-only desk portal)."""

    __tablename__ = "sold_cars"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    source_key: Mapped[str | None] = mapped_column(String(160), unique=True, nullable=True, index=True)
    sheet: Mapped[str | None] = mapped_column(String(120), nullable=True)
    title: Mapped[str] = mapped_column(String(300), index=True)
    sold_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    sold_price: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    cost_price: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    commission: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    profit: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    fx_rate: Mapped[float | None] = mapped_column(Numeric(10, 4), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Import diagnostics. needs_review stays True until an admin confirms the numbers.
    needs_review: Mapped[bool] = mapped_column(default=True, index=True)
    verified: Mapped[bool] = mapped_column(default=False)
    locked: Mapped[bool] = mapped_column(default=False)  # edited by hand → re-import will not overwrite
    flags: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    figures: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    sums: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    sheet_totals: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    raw_grid: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    expenses: Mapped[list["SoldCarExpense"]] = relationship(
        back_populates="car",
        cascade="all, delete-orphan",
        order_by="SoldCarExpense.row_no",
    )


class SoldCarExpense(Base):
    __tablename__ = "sold_car_expenses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    car_id: Mapped[int] = mapped_column(ForeignKey("sold_cars.id", ondelete="CASCADE"), index=True)
    row_no: Mapped[int] = mapped_column(Integer, default=0)
    item: Mapped[str] = mapped_column(String(300))
    amount: Mapped[float] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3))
    payer_code: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    car: Mapped["SoldCar"] = relationship(back_populates="expenses")


class SiteLead(Base):
    """Public contact lead from homepage modal or Belarus landing."""

    __tablename__ = "site_leads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    source: Mapped[str] = mapped_column(String(40), index=True)
    contact_name: Mapped[str] = mapped_column(String(120))
    contact: Mapped[str] = mapped_column(String(120))
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    listing_id: Mapped[int | None] = mapped_column(
        ForeignKey("car_listings.id", ondelete="SET NULL"), nullable=True, index=True
    )
    avby_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_read: Mapped[bool] = mapped_column(default=False, index=True)
    # Consent to personal-data processing (required) and optional marketing messages.
    consent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    consent_version: Mapped[str | None] = mapped_column(String(20), nullable=True)
    consent_marketing: Mapped[bool] = mapped_column(default=False)
    # Sales funnel: new → contacted → deposit → bought → delivered | lost.
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)
    deal_amount: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    deal_margin: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    deal_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    manager_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status_updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    listing: Mapped["CarListing | None"] = relationship()


class TelegramMessageLink(Base):
    """Maps a bot message to the lead / chat thread it announced (for Reply-to-answer)."""

    __tablename__ = "telegram_message_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    chat_id: Mapped[str] = mapped_column(String(40), index=True)
    tg_message_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(10))  # "lead" | "thread"
    ref_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class CustomsVehicleSpec(Base):
    """Legacy flat specs (kept for backward compatibility). Prefer CustomsDb* hierarchy."""

    __tablename__ = "customs_vehicle_specs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    make: Mapped[str] = mapped_column(String(80), index=True)
    model: Mapped[str] = mapped_column(String(120), index=True)
    generation: Mapped[str | None] = mapped_column(String(120), nullable=True)
    year_from: Mapped[int | None] = mapped_column(Integer, nullable=True)
    year_to: Mapped[int | None] = mapped_column(Integer, nullable=True)
    engine_cc: Mapped[int] = mapped_column(Integer)
    power_hp: Mapped[float] = mapped_column(Numeric(8, 2))
    engine_kind: Mapped[str] = mapped_column(String(20), default="ice")
    fuel_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(default=True, index=True)
    sort_weight: Mapped[int] = mapped_column(Integer, default=0, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class CustomsDbMake(Base):
    """Customs calculator DB: vehicle make."""

    __tablename__ = "customs_db_makes"
    __table_args__ = (UniqueConstraint("name", name="uq_customs_db_makes_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(80), index=True)
    sort_weight: Mapped[int] = mapped_column(Integer, default=0, index=True)
    is_active: Mapped[bool] = mapped_column(default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    models: Mapped[list["CustomsDbModel"]] = relationship(
        back_populates="make", cascade="all, delete-orphan"
    )


class CustomsDbModel(Base):
    """Customs calculator DB: model within a make."""

    __tablename__ = "customs_db_models"
    __table_args__ = (UniqueConstraint("make_id", "name", name="uq_customs_db_models_make_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    make_id: Mapped[int] = mapped_column(ForeignKey("customs_db_makes.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    sort_weight: Mapped[int] = mapped_column(Integer, default=0, index=True)
    is_active: Mapped[bool] = mapped_column(default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    make: Mapped["CustomsDbMake"] = relationship(back_populates="models")
    liters: Mapped[list["CustomsDbEngineLiter"]] = relationship(
        back_populates="model", cascade="all, delete-orphan"
    )


class CustomsDbEngineLiter(Base):
    """Customs calculator DB: nominal engine volume in liters (1 decimal)."""

    __tablename__ = "customs_db_engine_liters"
    __table_args__ = (
        UniqueConstraint("model_id", "liters", name="uq_customs_db_engine_liters_model_liters"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("customs_db_models.id", ondelete="CASCADE"), index=True)
    liters: Mapped[float] = mapped_column(Numeric(4, 1))
    sort_weight: Mapped[int] = mapped_column(Integer, default=0, index=True)
    is_active: Mapped[bool] = mapped_column(default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    model: Mapped["CustomsDbModel"] = relationship(back_populates="liters")
    displacements: Mapped[list["CustomsDbEngineCc"]] = relationship(
        back_populates="liter", cascade="all, delete-orphan"
    )


class CustomsDbEngineCc(Base):
    """Customs calculator DB: exact engine displacement in cm³ (fed into the calculator)."""

    __tablename__ = "customs_db_engine_cc"
    __table_args__ = (
        UniqueConstraint("liter_id", "engine_cc", name="uq_customs_db_engine_cc_liter_cc"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    liter_id: Mapped[int] = mapped_column(
        ForeignKey("customs_db_engine_liters.id", ondelete="CASCADE"), index=True
    )
    engine_cc: Mapped[int] = mapped_column(Integer)
    power_hp: Mapped[float | None] = mapped_column(Numeric(8, 2), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    sort_weight: Mapped[int] = mapped_column(Integer, default=0, index=True)
    is_active: Mapped[bool] = mapped_column(default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    liter: Mapped["CustomsDbEngineLiter"] = relationship(back_populates="displacements")


class AvbyPriceStatTarget(Base):
    """Catalog generation (rating=1) mapped to av.by ocenka IDs."""

    __tablename__ = "avby_price_stat_targets"
    __table_args__ = (UniqueConstraint("catalog_slug", name="uq_avby_price_stat_targets_slug"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    catalog_slug: Mapped[str] = mapped_column(String(200), index=True)
    make: Mapped[str] = mapped_column(String(80), index=True)
    model: Mapped[str] = mapped_column(String(120), index=True)
    generation: Mapped[str | None] = mapped_column(String(120), nullable=True)
    year_from: Mapped[int | None] = mapped_column(Integer, nullable=True)
    year_to: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    brand_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    model_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    generation_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    resolve_status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    resolve_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    year_stats: Mapped[list["AvbyPriceYearStat"]] = relationship(
        back_populates="target", cascade="all, delete-orphan"
    )


class AvbyPriceYearStat(Base):
    """Full av.by ocenka snapshot for one generation + year."""

    __tablename__ = "avby_price_year_stats"
    __table_args__ = (
        UniqueConstraint(
            "brand_id",
            "model_id",
            "generation_id",
            "year",
            name="uq_avby_price_year_stats_ids_year",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    target_id: Mapped[int] = mapped_column(
        ForeignKey("avby_price_stat_targets.id", ondelete="CASCADE"), index=True
    )
    brand_id: Mapped[int] = mapped_column(Integer, index=True)
    model_id: Mapped[int] = mapped_column(Integer, index=True)
    generation_id: Mapped[int] = mapped_column(Integer, index=True)
    year: Mapped[int] = mapped_column(Integer, index=True)
    make: Mapped[str | None] = mapped_column(String(80), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    generation_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    price_usd: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    price_byn: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    min_price_usd: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    max_price_usd: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    advert_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active_advert_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    activity_new_60d: Mapped[int | None] = mapped_column(Integer, nullable=True)
    activity_removed_60d: Mapped[int | None] = mapped_column(Integer, nullable=True)
    activity_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    activity_by_month: Mapped[list | None] = mapped_column(JSON, nullable=True)
    main_filter_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    active_filter_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    raw_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    active_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    fetch_status: Mapped[str] = mapped_column(String(20), default="ok", index=True)
    fetch_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    target: Mapped["AvbyPriceStatTarget"] = relationship(back_populates="year_stats")
    history_points: Mapped[list["AvbyPriceHistoryPoint"]] = relationship(
        back_populates="year_stat", cascade="all, delete-orphan"
    )
    sold_adverts: Mapped[list["AvbyPriceSoldAdvert"]] = relationship(
        back_populates="year_stat", cascade="all, delete-orphan"
    )
    config_stats: Mapped[list["AvbyPriceConfigStat"]] = relationship(
        back_populates="year_stat", cascade="all, delete-orphan"
    )


class AvbyPriceConfigStat(Base):
    """av.by ocenka snapshot for one year × engine/capacity/transmission/drive combo."""

    __tablename__ = "avby_price_config_stats"
    __table_args__ = (
        UniqueConstraint(
            "year_stat_id",
            "engine_type_id",
            "engine_capacity_id",
            "transmission_type_id",
            "drive_type_id",
            name="uq_avby_price_config_stats_combo",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    year_stat_id: Mapped[int] = mapped_column(
        ForeignKey("avby_price_year_stats.id", ondelete="CASCADE"), index=True
    )
    engine_type_id: Mapped[int] = mapped_column(Integer, index=True)
    engine_type_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    engine_capacity_id: Mapped[int] = mapped_column(Integer, index=True)
    engine_capacity_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    transmission_type_id: Mapped[int] = mapped_column(Integer, index=True)
    transmission_type_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    drive_type_id: Mapped[int] = mapped_column(Integer, index=True)
    drive_type_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    price_usd: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    price_byn: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    min_price_usd: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    max_price_usd: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    advert_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    fetch_status: Mapped[str] = mapped_column(String(20), default="ok", index=True)
    fetch_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    year_stat: Mapped["AvbyPriceYearStat"] = relationship(back_populates="config_stats")


class AvbyPriceHistoryPoint(Base):
    __tablename__ = "avby_price_history_points"
    __table_args__ = (
        UniqueConstraint(
            "year_stat_id",
            "year",
            "month",
            name="uq_avby_price_history_points_stat_ym",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    year_stat_id: Mapped[int] = mapped_column(
        ForeignKey("avby_price_year_stats.id", ondelete="CASCADE"), index=True
    )
    year: Mapped[int] = mapped_column(Integer, index=True)
    month: Mapped[int] = mapped_column(Integer)
    median_price_usd: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)

    year_stat: Mapped["AvbyPriceYearStat"] = relationship(back_populates="history_points")


class AvbyPriceSoldAdvert(Base):
    __tablename__ = "avby_price_sold_adverts"
    __table_args__ = (
        UniqueConstraint(
            "year_stat_id",
            "avby_id",
            name="uq_avby_price_sold_adverts_stat_avby",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    year_stat_id: Mapped[int] = mapped_column(
        ForeignKey("avby_price_year_stats.id", ondelete="CASCADE"), index=True
    )
    avby_id: Mapped[int] = mapped_column(Integer, index=True)
    price_usd: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    price_byn: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    days_on_sale: Mapped[int | None] = mapped_column(Integer, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    public_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    year_stat: Mapped["AvbyPriceYearStat"] = relationship(back_populates="sold_adverts")


class BcaAuction(Base):
    """One BCA Europe sale. Prices stay empty until a buyer session exists."""

    __tablename__ = "bca_auctions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sale_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(300), default="")
    country: Mapped[str] = mapped_column(String(8), default="", index=True)
    sale_type: Mapped[str] = mapped_column(String(160), default="")
    channel: Mapped[str] = mapped_column(String(40), default="")
    location: Mapped[str] = mapped_column(String(160), default="")
    starts_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    catalogue_url: Mapped[str] = mapped_column(Text, default="")
    section_url: Mapped[str] = mapped_column(Text, default="")
    lot_count: Mapped[int] = mapped_column(Integer, default=0)
    can_view_pricing: Mapped[bool] = mapped_column(default=False)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    lots: Mapped[list["BcaLot"]] = relationship(back_populates="auction", cascade="all, delete-orphan")
    documents: Mapped[list["BcaDocument"]] = relationship(back_populates="auction")


class BcaLot(Base):
    __tablename__ = "bca_lots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    auction_id: Mapped[int] = mapped_column(ForeignKey("bca_auctions.id", ondelete="CASCADE"), index=True)
    vehicle_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    lot_id: Mapped[str] = mapped_column(String(32), default="", index=True)
    lot_number: Mapped[str] = mapped_column(String(32), default="")
    lot_url: Mapped[str] = mapped_column(Text, default="")
    headline: Mapped[str] = mapped_column(Text, default="")
    make: Mapped[str] = mapped_column(String(80), default="", index=True)
    model: Mapped[str] = mapped_column(String(80), default="")
    derivative: Mapped[str] = mapped_column(String(160), default="")
    vin: Mapped[str] = mapped_column(String(32), default="", index=True)
    mileage_km: Mapped[int | None] = mapped_column(Integer, nullable=True)
    registration: Mapped[str] = mapped_column(String(32), default="")
    registration_date: Mapped[str] = mapped_column(String(40), default="")
    fuel_type: Mapped[str] = mapped_column(String(40), default="")
    power_kw: Mapped[int | None] = mapped_column(Integer, nullable=True)
    power_ps: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sale_location: Mapped[str] = mapped_column(String(160), default="")
    vehicle_location: Mapped[str] = mapped_column(String(160), default="")
    image_url: Mapped[str] = mapped_column(Text, default="")
    photo_s3_key: Mapped[str] = mapped_column(Text, default="")
    photo_urls: Mapped[list | None] = mapped_column(JSON, nullable=True)
    lot_detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    bid_now: Mapped[str] = mapped_column(String(80), default="")
    buy_now: Mapped[str] = mapped_column(String(80), default="")
    condition_report_url: Mapped[str] = mapped_column(Text, default="")
    mechanical_report_url: Mapped[str] = mapped_column(Text, default="")
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    auction: Mapped["BcaAuction"] = relationship(back_populates="lots")
    documents: Mapped[list["BcaDocument"]] = relationship(back_populates="lot")


class BcaDocument(Base):
    __tablename__ = "bca_documents"
    __table_args__ = (UniqueConstraint("kind", "source_url", name="uq_bca_documents_kind_url"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    auction_id: Mapped[int | None] = mapped_column(
        ForeignKey("bca_auctions.id", ondelete="CASCADE"), nullable=True, index=True
    )
    lot_pk: Mapped[int | None] = mapped_column(
        ForeignKey("bca_lots.id", ondelete="CASCADE"), nullable=True, index=True
    )
    kind: Mapped[str] = mapped_column(String(40))
    source_url: Mapped[str] = mapped_column(Text)
    content_type: Mapped[str] = mapped_column(String(120), default="")
    byte_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    storage_path: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), index=True)
    detail: Mapped[str] = mapped_column(Text, default="")
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    auction: Mapped["BcaAuction | None"] = relationship(back_populates="documents")
    lot: Mapped["BcaLot | None"] = relationship(back_populates="documents")
