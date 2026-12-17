"""Admin view of parsed BCA auction lots."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse

_ASP_DATE = re.compile(r"/Date\((-?\d+)\)/")

COUNTRY_LABELS = {
    "DE": "Германия",
    "DK": "Дания",
    "FR": "Франция",
    "EU": "Европа",
}


def country_label(code: str) -> str:
    value = (code or "").strip().upper()
    if not value:
        return "—"
    name = COUNTRY_LABELS.get(value)
    return f"{name} ({value})" if name else value


def fuel_label(value: str) -> str:
    text = (value or "").strip()
    low = text.lower()
    if low.startswith("bev") or "electric" in low:
        return "Электро"
    if "phev" in low or "plug" in low or low.startswith("hev"):
        return "Гибрид"
    if low.startswith("diesel"):
        return "Дизель"
    if low.startswith("petrol") or low.startswith("benz"):
        return "Бензин"
    return text[:40]


def _parse_sync_utc(value: str | int | float | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    if isinstance(value, (int, float)):
        seconds = float(value)
        if seconds > 10_000_000_000:
            seconds /= 1000.0
        return datetime.utcfromtimestamp(seconds)
    text = str(value).strip()
    if not text:
        return None
    asp = _ASP_DATE.search(text)
    if asp:
        return datetime.utcfromtimestamp(int(asp.group(1)) / 1000)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        aware = datetime.fromisoformat(text)
        if aware.tzinfo is None:
            return aware
        return aware.astimezone(timezone.utc).replace(tzinfo=None)
    except ValueError:
        return None


def _sale_time_from_item(item: dict, *keys: str) -> datetime | None:
    for key in keys:
        parsed = _parse_sync_utc(item.get(key))
        if parsed is not None:
            return parsed
    return None


def detail_spec_rows(lot_detail: dict | None) -> list[tuple[str, str]]:
    if not isinstance(lot_detail, dict):
        return []
    rows: list[tuple[str, str]] = []
    specs = lot_detail.get("specs") or {}
    if isinstance(specs, dict):
        for label, value in sorted(specs.items(), key=lambda item: str(item[0]).lower()):
            text = str(value or "").strip()
            if text:
                rows.append((str(label).strip(), text))
    for remark in lot_detail.get("remarks") or []:
        text = str(remark or "").strip()
        if text:
            rows.append(("Замечание", text))
    for item in lot_detail.get("equipment") or []:
        text = str(item or "").strip()
        if text:
            rows.append(("Опции", text))
    return rows[:80]


def merge_detail_specs(base: list[tuple[str, str]], lot_detail: dict | None) -> list[tuple[str, str]]:
    seen = {label.casefold() for label, value in base if value}
    merged = list(base)
    for label, value in detail_spec_rows(lot_detail):
        key = label.casefold()
        if key in seen:
            continue
        merged.append((label, value))
        seen.add(key)
    return merged


def format_auction_start(value: datetime | None) -> str:
    if value is None:
        return ""
    return value.strftime("%d.%m.%Y %H:%M UTC")


def corrected_mileage(value: int | None) -> int | None:
    """BCA sometimes sends kilometres with a trailing decimal zero."""
    if value is None:
        return None
    if value >= 10_000 and value % 10 == 0:
        return value // 10
    return value


def storage_key_from_media_url(url: str) -> str:
    if not url:
        return ""
    key = parse_qs(urlparse(url).query).get("key", [""])[0]
    return unquote(key)


def media_download_url(key: str) -> str:
    """Attachment URL for a file already stored in our bucket."""
    value = (key or "").strip()
    if not value or ".." in value or value.startswith("/"):
        return ""
    return f"/media/object?key={quote(value, safe='')}&download=1"


def _with_download(url: str) -> str:
    key = storage_key_from_media_url(url)
    return media_download_url(key) if key else ""


def canonical_peep_lot_url(url: str) -> str:
    """Rebuild PEEP links like BCA ViewLotUrl (page=1, encoded bq)."""
    value = (url or "").strip()
    if not value or "SourceSystem=PEEP" not in value:
        return value
    parsed = urlparse(value)
    if "bca-europe.com" not in parsed.netloc:
        return value
    query = parse_qs(parsed.query, keep_blank_values=True)
    pairs: list[tuple[str, str]] = [(key, values[-1] if values else "") for key, values in query.items()]
    if "page" not in query:
        rebuilt: list[tuple[str, str]] = []
        for key, val in pairs:
            rebuilt.append((key, val))
            if key == "awaitingAppraisal":
                rebuilt.append(("page", "1"))
        if not any(item[0] == "page" for item in rebuilt):
            rebuilt.append(("page", "1"))
        pairs = rebuilt
    return f"https://ee.bca-europe.com/Lot?" + urlencode(pairs)


def public_lot_url_ok(url: str) -> bool:
    """PEEP lot links need a positive numeric id; id=0 makes BCA respond with 500."""
    value = (url or "").strip()
    if not value or "bca-europe.com" not in value:
        return False
    if "BuyerGateway" in value or "SourceSystem=BuyerGateway" in value:
        return False
    parsed = urlparse(value)
    query = parse_qs(parsed.query)
    lot_id = (query.get("id") or [""])[0]
    if lot_id == "0" or (lot_id.isdigit() and int(lot_id) <= 0):
        return False
    if "SourceSystem=PEEP" in value:
        return bool((query.get("ItemId") or [""])[0]) and bool(lot_id.isdigit() and int(lot_id) > 0)
    return True


def _lot_query_pairs(url: str) -> list[tuple[str, str]]:
    parsed = urlparse(url.strip())
    query = parse_qs(parsed.query, keep_blank_values=True)
    return [(key, values[-1] if values else "") for key, values in query.items()]


def _peep_lot_url_if_valid(url: str, vehicle_id: str) -> str:
    """Reuse BCA's PEEP link when ItemId matches this vehicle."""
    value = (url or "").strip()
    if not value or "bca-europe.com" not in value:
        return ""
    query = parse_qs(urlparse(value).query, keep_blank_values=True)
    if (query.get("SourceSystem") or [""])[-1].upper() != "PEEP":
        return ""
    item = (query.get("ItemId") or [""])[-1].strip()
    lot_id = (query.get("id") or [""])[-1].strip()
    if item.lower() != (vehicle_id or "").strip().lower() or not (lot_id.isdigit() and int(lot_id) > 0):
        return ""
    return "https://ee.bca-europe.com/Lot?" + urlencode(_lot_query_pairs(value))


def _numeric_catalog_lot_id(*, vehicle_id: str, lot_id: str, view_lot_url: str) -> str:
    """BCA sometimes sends LotId=0; ViewLotUrl may disagree with LotId."""
    view = (view_lot_url or "").strip()
    vid = (vehicle_id or "").strip()
    if view and vid:
        query = parse_qs(urlparse(view).query, keep_blank_values=True)
        item = (query.get("ItemId") or [""])[-1].strip()
        alt = (query.get("id") or [""])[-1].strip()
        if item.lower() == vid.lower() and alt.isdigit() and int(alt) > 0:
            return alt
    lid = (lot_id or "").strip()
    if lid.isdigit() and int(lid) > 0:
        return lid
    if view and "bca-europe.com" in view:
        parsed = parse_qs(urlparse(view).query, keep_blank_values=True)
        alt = (parsed.get("id") or [""])[-1].strip()
        if alt.isdigit() and int(alt) > 0:
            return alt
    return ""


def _sale_id_for_peep_bq(sale_id: str, vehicle_id: str) -> str:
    sid = (sale_id or "").strip()
    vid = (vehicle_id or "").strip()
    if not sid or sid.lower() == vid.lower():
        return ""
    if len(sid) < 32 or "-" not in sid:
        return ""
    return sid


def build_public_lot_url(
    *,
    vehicle_id: str,
    lot_id: str = "",
    sale_id: str = "",
    registration: str = "",
    stored_url: str = "",
) -> str:
    """Public PEEP lot page (same rules as scrape-platform export)."""
    vid = (vehicle_id or "").strip()
    direct = _peep_lot_url_if_valid(stored_url, vid) if vid else ""
    if direct:
        return direct
    numeric_id = _numeric_catalog_lot_id(vehicle_id=vid, lot_id=lot_id, view_lot_url=stored_url)
    if not numeric_id or not vid:
        return ""
    pairs: list[tuple[str, str]] = [
        ("id", numeric_id),
        ("ItemId", vid),
        ("q", ""),
        ("sort", "LotNumber"),
        ("missingMileage", "True"),
        ("awaitingAppraisal", "True"),
        ("page", "1"),
        ("extraFiltersActive", "true"),
        ("saleHeader", "true"),
    ]
    sid = _sale_id_for_peep_bq(sale_id, vid)
    if sid:
        pairs.insert(3, ("bq", f"saleid_exact:{sid}"))
    reg = (registration or "").strip()
    if reg:
        pairs.append(("returnTo", reg))
    pairs.extend(
        [
            ("promoAppliedSets", ""),
            ("R", "15"),
            ("SR", "10"),
            ("SourceSystem", "PEEP"),
        ]
    )
    return "https://ee.bca-europe.com/Lot?" + urlencode(pairs)


def _catalog_lot_id_for_lot(lot) -> str:
    raw_detail = getattr(lot, "lot_detail", None)
    detail = raw_detail if isinstance(raw_detail, dict) else {}
    from_detail = str(detail.get("catalog_lot_id") or "").strip()
    stored = str(getattr(lot, "lot_id", "") or "").strip()
    return stored if stored.isdigit() and int(stored) > 0 else from_detail


BCA_CATALOG_SEARCH_URL = "https://ee.bca-europe.com/search"


def normalize_bca_search_registration(value: str) -> str:
    return re.sub(r"[\s\-\.]", "", (value or "").strip().upper())


def registration_looks_like_plate(value: str) -> bool:
    """Alphanumeric plate (e.g. BE 2CRG236), not BCA stock badges like 45521."""
    compact = normalize_bca_search_registration(value)
    if len(compact) < 5:
        return False
    return any(c.isalpha() for c in compact) and any(c.isdigit() for c in compact)


def registration_looks_like_bca_stock_number(value: str, *, vin: str = "") -> bool:
    """BCA sometimes puts stock/badge numbers in RegistrationNumber (searchable via q=)."""
    text = (value or "").strip()
    if not text.isdigit() or not 4 <= len(text) <= 7:
        return False
    vin_value = (vin or "").upper()
    if vin_value and text in vin_value:
        return True
    return len(text) <= 6


def pick_bca_catalog_search_query(
    *,
    registration: str = "",
    vin: str = "",
    auction_name: str = "",
) -> str:
    reg_raw = (registration or "").strip()
    vin_value = (vin or "").strip().upper()
    if registration_looks_like_plate(reg_raw):
        return normalize_bca_search_registration(reg_raw)
    if registration_looks_like_bca_stock_number(reg_raw, vin=vin_value):
        return reg_raw
    if len(vin_value) == 17:
        return vin_value
    if len(vin_value) >= 11:
        return vin_value
    compact = normalize_bca_search_registration(reg_raw)
    if compact:
        return compact
    name = (auction_name or "").strip()
    return name


def build_bca_catalog_search_url(
    *,
    registration: str = "",
    vin: str = "",
    auction_name: str = "",
) -> str:
    """Public BCA catalogue search when PEEP lot URL is unavailable."""
    query = pick_bca_catalog_search_query(
        registration=registration,
        vin=vin,
        auction_name=auction_name,
    )
    if not query:
        return ""
    return f"{BCA_CATALOG_SEARCH_URL}?q={quote(query)}"


def resolved_public_lot_url(lot, auction) -> str:
    """Stored lot_url when valid, otherwise rebuild from vehicle and catalogue ids."""
    raw_detail = getattr(lot, "lot_detail", None)
    detail = raw_detail if isinstance(raw_detail, dict) else {}
    view_url = str(detail.get("view_lot_url") or "").strip()
    stored_raw = (lot.lot_url or view_url or "").strip()
    stored = canonical_peep_lot_url(stored_raw) if stored_raw else ""
    if public_lot_url_ok(stored):
        return stored
    built = build_public_lot_url(
        vehicle_id=lot.vehicle_id,
        lot_id=_catalog_lot_id_for_lot(lot),
        sale_id=getattr(auction, "sale_id", "") or "",
        registration=lot.registration,
        stored_url=stored_raw,
    )
    built = canonical_peep_lot_url(built)
    return built if public_lot_url_ok(built) else ""


AUCTION_PHASE_UPCOMING = "upcoming"
AUCTION_PHASE_LIVE = "live"
_AUCTION_PHASES = frozenset({AUCTION_PHASE_UPCOMING, AUCTION_PHASE_LIVE})
AUCTION_PAGE_SIZE = 48


def normalize_auction_phase(value: str) -> str:
    phase = (value or "").strip().lower()
    return phase if phase in _AUCTION_PHASES else ""


def auction_filters_active(
    *,
    country: str = "",
    q: str = "",
    make: str = "",
    model: str = "",
    phase: str = "",
) -> bool:
    return bool(
        (country or "").strip()
        or (q or "").strip()
        or (make or "").strip()
        or (model or "").strip()
        or normalize_auction_phase(phase)
    )


def apply_auction_phase_filter(lots_query, phase: str, *, now: datetime | None = None):
    """Filter by parent sale timing (naive UTC datetimes).

    upcoming — starts_at is set and in the future.
    live — not ended (ends_at null or future) and not upcoming (start null or already started).
    """
    from sqlalchemy import and_, or_

    from app.models import BcaAuction

    phase = normalize_auction_phase(phase)
    if not phase:
        return lots_query
    moment = now or datetime.utcnow()
    if phase == AUCTION_PHASE_UPCOMING:
        return lots_query.filter(BcaAuction.starts_at > moment)
    live_open = and_(
        or_(BcaAuction.ends_at.is_(None), BcaAuction.ends_at > moment),
        or_(BcaAuction.starts_at.is_(None), BcaAuction.starts_at <= moment),
    )
    return lots_query.filter(live_open)


def auction_make_model_options(db, *, country: str = "") -> tuple[list[str], dict[str, list[str]]]:
    from app.models import BcaAuction, BcaLot

    country_code = (country or "").strip().upper()
    pairs_query = (
        db.query(BcaLot.make, BcaLot.model)
        .join(BcaAuction, BcaLot.auction_id == BcaAuction.id)
        .filter(BcaLot.make != "")
    )
    if country_code:
        pairs_query = pairs_query.filter(BcaAuction.country == country_code)
    pairs = pairs_query.distinct().all()
    model_map: dict[str, set[str]] = {}
    for make, model in pairs:
        key = (make or "").strip()
        if not key:
            continue
        model_map.setdefault(key, set())
        model_text = (model or "").strip()
        if model_text:
            model_map[key].add(model_text)
    makes = sorted(model_map.keys(), key=lambda item: item.casefold())
    models_by_make = {
        make: sorted(models, key=lambda item: item.casefold()) for make, models in model_map.items()
    }
    return makes, models_by_make


def auction_admin_view(
    db,
    *,
    country: str = "",
    q: str = "",
    make: str = "",
    model: str = "",
    phase: str = "",
    page: int = 1,
    per_page: int = AUCTION_PAGE_SIZE,
    now: datetime | None = None,
) -> dict:
    from sqlalchemy import func, or_

    from app.models import BcaAuction, BcaLot

    country_code = (country or "").strip().upper()
    query_text = (q or "").strip()
    make_filter = (make or "").strip()
    model_filter = (model or "").strip()
    phase_filter = normalize_auction_phase(phase)
    page = max(1, int(page or 1))
    per_page = max(1, min(int(per_page or AUCTION_PAGE_SIZE), 200))

    counts = (
        db.query(BcaAuction.country, func.count(BcaLot.id))
        .join(BcaLot, BcaLot.auction_id == BcaAuction.id)
        .group_by(BcaAuction.country)
        .order_by(BcaAuction.country)
        .all()
    )
    countries = [
        {"code": code or "", "label": country_label(code or ""), "count": count}
        for code, count in counts
    ]
    makes, models_by_make = auction_make_model_options(db, country=country_code)

    lots_query = db.query(BcaLot, BcaAuction).join(BcaAuction, BcaLot.auction_id == BcaAuction.id)
    if country_code:
        lots_query = lots_query.filter(BcaAuction.country == country_code)
    if make_filter:
        lots_query = lots_query.filter(func.lower(BcaLot.make) == make_filter.casefold())
    if model_filter:
        lots_query = lots_query.filter(func.lower(BcaLot.model) == model_filter.casefold())
    lots_query = apply_auction_phase_filter(lots_query, phase_filter, now=now)
    if query_text:
        like = f"%{query_text}%"
        lots_query = lots_query.filter(
            or_(
                BcaLot.headline.ilike(like),
                BcaAuction.name.ilike(like),
                BcaLot.vin.ilike(like),
                BcaLot.vehicle_location.ilike(like),
            )
        )
    filtered_total = lots_query.count()
    total_pages = max(1, (filtered_total + per_page - 1) // per_page)
    if page > total_pages and filtered_total:
        page = total_pages

    order = (BcaAuction.country, BcaAuction.name, BcaLot.headline, BcaLot.id)
    pairs = (
        lots_query.order_by(*order).offset((page - 1) * per_page).limit(per_page).all()
    )
    rows = [_lot_row(lot, auction) for lot, auction in pairs]
    auction_ids = {auction.id for _, auction in pairs}
    catalog_total = sum(item["count"] for item in countries)
    filters_active = auction_filters_active(
        country=country_code,
        q=query_text,
        make=make_filter,
        model=model_filter,
        phase=phase_filter,
    )
    return {
        "rows": rows,
        "total": filtered_total,
        "page": page,
        "per_page": per_page,
        "total_pages": total_pages,
        "auction_count": len(auction_ids),
        "countries": countries,
        "lot_total": catalog_total,
        "filters_active": filters_active,
        "makes": makes,
        "models_by_make": models_by_make,
        "models": models_by_make.get(make_filter, []) if make_filter else [],
        "make": make_filter,
        "model": model_filter if make_filter else "",
        "phase": phase_filter,
    }


def auction_lot_view(db, lot_id: int) -> dict | None:
    from app.models import BcaAuction, BcaLot

    pair = (
        db.query(BcaLot, BcaAuction)
        .join(BcaAuction, BcaLot.auction_id == BcaAuction.id)
        .filter(BcaLot.id == lot_id)
        .one_or_none()
    )
    if pair is None:
        return None
    lot, auction = pair
    row = _lot_row(lot, auction)
    row["registration"] = lot.registration or ""
    row["detail_scraped"] = bool(lot.lot_detail)
    base_specs = [
        item
        for item in (
            ("Год", row["year"] if row["year"] != "—" else ""),
            ("Пробег", _mileage_text(row["mileage"])),
            ("Топливо", row["fuel"] if row["fuel"] != "—" else ""),
            ("VIN", row["vin"]),
            ("Рег. номер", row["registration"]),
            ("Страна", row["country"] if row["country"] != "—" else ""),
            ("Аукцион", row["auction_name"] if row["auction_name"] != "—" else ""),
            ("Начало торгов", row.get("auction_starts_at") or ""),
            ("Окончание торгов", row.get("auction_ends_at") or ""),
            ("Номер лота", lot.lot_number or ""),
            ("Мощность", _power_text(lot.power_kw, lot.power_ps)),
            ("Комплектация", lot.derivative or ""),
            ("Где стоит", row["city"] if row["city"] != "—" else ""),
        )
        if item[1]
    ]
    row["specs"] = merge_detail_specs(base_specs, lot.lot_detail)
    return row


def _power_text(power_kw: int | None, power_ps: int | None) -> str:
    parts = []
    if power_ps:
        parts.append(f"{power_ps} л.с.")
    if power_kw:
        parts.append(f"{power_kw} kW")
    return " / ".join(parts)


def _mileage_text(value: int | None) -> str:
    if value is None:
        return ""
    return f"{value:,}".replace(",", " ") + " км"


def _lot_row(lot, auction) -> dict:
    download_url = _with_download(lot.condition_report_url or "")
    lot_url = resolved_public_lot_url(lot, auction)
    bca_search_url = ""
    bca_sale_search_url = ""
    if not lot_url:
        bca_search_url = build_bca_catalog_search_url(
            registration=lot.registration or "",
            vin=lot.vin or "",
            auction_name=auction.name or "",
        )
        sale_name = (auction.name or "").strip()
        if sale_name:
            bca_sale_search_url = f"{BCA_CATALOG_SEARCH_URL}?q={quote(sale_name)}"
    return {
        "id": lot.id,
        "headline": lot.headline or "—",
        "year": lot.registration_date if str(lot.registration_date or "").isdigit() else _year(lot.headline),
        "mileage": lot.mileage_km,
        "fuel": fuel_label(lot.fuel_type) or "—",
        "city": lot.vehicle_location or "—",
        "country": country_label(auction.country),
        "country_code": auction.country or "",
        "auction_name": auction.name or "—",
        "auction_starts_at": format_auction_start(auction.starts_at),
        "auction_ends_at": format_auction_start(auction.ends_at),
        "photo_url": lot.image_url or "",
        "photos": [url for url in (lot.photo_urls or []) if url] or ([lot.image_url] if lot.image_url else []),
        "lot_url": lot_url,
        "bca_search_url": bca_search_url,
        "bca_sale_search_url": bca_sale_search_url,
        "download_url": download_url,
        "vin": lot.vin or "",
    }


def _year(headline: str) -> str:
    tail = (headline or "").rsplit(",", 1)
    if len(tail) == 2 and tail[1].strip().isdigit() and len(tail[1].strip()) == 4:
        return tail[1].strip()
    return "—"


def _store_inspection_document(db, lot, auction, inspection: str) -> None:
    if not inspection or ".." in inspection or inspection.startswith("/"):
        return
    from app.models import BcaDocument

    document = (
        db.query(BcaDocument)
        .filter(BcaDocument.kind == "inspection", BcaDocument.source_url == inspection)
        .one_or_none()
    )
    if document is None:
        document = BcaDocument(kind="inspection", source_url=inspection, fetched_at=lot.last_seen_at)
        db.add(document)
    document.auction_id = auction.id
    document.lot_pk = lot.id
    document.content_type = "application/pdf"
    document.storage_path = inspection
    document.status = "stored"
    document.detail = ""


def _backfill_lot_urls_after_upsert(db) -> int:
    """Rebuild PEEP links from vehicle_id + catalog_lot_id after each sync batch."""
    from app.models import BcaAuction, BcaLot

    updated = 0
    for lot in db.query(BcaLot).all():
        auction = db.query(BcaAuction).filter(BcaAuction.id == lot.auction_id).one_or_none()
        if auction is None:
            continue
        resolved = resolved_public_lot_url(lot, auction)
        if resolved:
            if resolved != (lot.lot_url or ""):
                lot.lot_url = resolved[:500]
                updated += 1
        elif lot.lot_url:
            lot.lot_url = ""
            updated += 1
    return updated


def _backfill_auction_times_from_siblings(db) -> int:
    """Copy known sale windows onto same-name auctions that only differ by sale_id."""
    from app.models import BcaAuction

    auctions = db.query(BcaAuction).all()
    best: dict[tuple[str, str], BcaAuction] = {}
    for auction in auctions:
        name = (auction.name or "").strip()
        if not name:
            continue
        key = ((auction.country or "").upper(), name)
        if not auction.starts_at and not auction.ends_at:
            continue
        prev = best.get(key)
        if prev is None:
            best[key] = auction
            continue
        if auction.starts_at and not prev.starts_at:
            best[key] = auction
    updated = 0
    for auction in auctions:
        name = (auction.name or "").strip()
        if not name:
            continue
        ref = best.get(((auction.country or "").upper(), name))
        if ref is None or ref.id == auction.id:
            continue
        changed = False
        if auction.starts_at is None and ref.starts_at is not None:
            auction.starts_at = ref.starts_at
            changed = True
        if auction.ends_at is None and ref.ends_at is not None:
            auction.ends_at = ref.ends_at
            changed = True
        if changed:
            updated += 1
    return updated


def upsert_parsed_lots(db, items: list[dict]) -> int:
    from app.models import BcaAuction, BcaLot
    now = datetime.utcnow()
    auctions: dict[str, BcaAuction] = {}
    saved = 0
    for item in items:
        vehicle_id = str(item.get("vehicle_id") or "").strip()
        if not vehicle_id:
            continue
        sale_id = str(item.get("sale_id") or "").strip()
        if not sale_id:
            sale_id = f"{item.get('country') or ''}:{item.get('auction_name') or ''}"[:64]
        auction = auctions.get(sale_id)
        if auction is None:
            auction = db.query(BcaAuction).filter(BcaAuction.sale_id == sale_id).one_or_none()
            if auction is None:
                auction = BcaAuction(sale_id=sale_id[:64], first_seen_at=now)
                db.add(auction)
            auction.name = str(item.get("auction_name") or auction.name or "")[:300]
            auction.country = str(item.get("country") or "")[:8]
            auction.sale_type = str(item.get("sale_type") or auction.sale_type or "")[:160]
            auction.channel = str(item.get("sale_channel") or auction.channel or "")[:40]
            auction.location = str(item.get("sale_location") or auction.location or "")[:160]
            auction.last_seen_at = now
            db.flush()
            auctions[sale_id] = auction
        parsed_start = _sale_time_from_item(item, "sale_starts_at", "starts_at")
        if parsed_start is not None:
            auction.starts_at = parsed_start
        parsed_end = _sale_time_from_item(item, "sale_ends_at", "ends_at")
        if parsed_end is not None:
            auction.ends_at = parsed_end
        lot = db.query(BcaLot).filter(BcaLot.vehicle_id == vehicle_id).one_or_none()
        if lot is None:
            lot = BcaLot(vehicle_id=vehicle_id[:64], auction_id=auction.id, first_seen_at=now)
            db.add(lot)
        title = str(item.get("title") or "")
        lot.auction_id = auction.id
        lot.headline = title
        lot.make = (str(item.get("make") or "") or (title.split(" ", 1)[0] if title else ""))[:80]
        lot.model = str(item.get("model") or "")[:80]
        lot.derivative = str(item.get("derivative") or "")[:160]
        lot.lot_number = str(item.get("lot_number") or "")[:32]
        kw = item.get("power_kw")
        ps = item.get("power_ps")
        if isinstance(kw, int):
            lot.power_kw = kw
        if isinstance(ps, int):
            lot.power_ps = ps
        lot.sale_location = str(item.get("sale_location") or "")[:160]
        lot.bid_now = str(item.get("bid_now") or "")[:80]
        lot.buy_now = str(item.get("buy_now") or "")[:80]
        detail = item.get("lot_detail")
        detail_dict = dict(detail) if isinstance(detail, dict) else {}
        view_lot_url = str(item.get("view_lot_url") or "").strip()
        if view_lot_url:
            detail_dict["view_lot_url"] = view_lot_url
        if detail_dict:
            lot.lot_detail = detail_dict
        catalog_from_detail = str(detail_dict.get("catalog_lot_id") or "").strip()
        incoming_lot_id = str(item.get("lot_id") or catalog_from_detail or "").strip()
        raw_lot_url = str(item.get("url") or view_lot_url or "")
        if not public_lot_url_ok(canonical_peep_lot_url(raw_lot_url)):
            raw_lot_url = build_public_lot_url(
                vehicle_id=vehicle_id,
                lot_id=incoming_lot_id,
                sale_id=sale_id,
                registration=str(item.get("registration") or ""),
                stored_url=raw_lot_url,
            )
        peep_url = canonical_peep_lot_url(raw_lot_url)
        lot.lot_url = peep_url if public_lot_url_ok(peep_url) else ""
        if incoming_lot_id:
            lot.lot_id = incoming_lot_id[:32]
        lot.vin = str(item.get("vin") or "")[:32]
        lot.registration = str(item.get("registration") or "")[:32]
        lot.mileage_km = corrected_mileage(item.get("mileage_km"))
        lot.fuel_type = str(item.get("fuel") or "")[:40]
        lot.registration_date = str(item.get("year") or "")[:40]
        lot.vehicle_location = str(item.get("city") or "")[:160]
        gallery = [
            str(url)
            for url in (item.get("photo_urls") or [])
            if str(url).startswith("/media/object?key=")
        ]
        if gallery:
            lot.photo_urls = gallery[:12]
            lot.image_url = gallery[0]
        else:
            lot.image_url = str(item.get("photo_url") or "")
        lot.photo_s3_key = storage_key_from_media_url(lot.image_url)
        inspection = str(item.get("inspection_key") or "").strip()
        lot.condition_report_url = (
            f"/media/object?key={quote(inspection, safe='')}" if inspection else ""
        )
        lot.last_seen_at = now
        db.flush()
        _store_inspection_document(db, lot, auction, inspection)
        saved += 1
    db.flush()
    _backfill_auction_times_from_siblings(db)
    _backfill_lot_urls_after_upsert(db)
    for auction in auctions.values():
        auction.lot_count = db.query(BcaLot).filter(BcaLot.auction_id == auction.id).count()
    return saved


# A short or empty push must not wipe the public catalog.
REPLACE_MIN_LOTS = 50


def sync_parsed_lots(db, items: list[dict], *, replace: bool = False) -> dict:
    """Upsert the parser snapshot. A full snapshot also drops lots that left the catalog."""
    saved = upsert_parsed_lots(db, items)
    removed = 0
    if replace and saved >= REPLACE_MIN_LOTS:
        removed = _drop_lots_outside(db, items)
    return {"saved": saved, "removed": removed}


def _drop_lots_outside(db, items: list[dict]) -> int:
    from sqlalchemy import func

    from app.models import BcaAuction, BcaDocument, BcaLot

    keep = {str(item.get("vehicle_id") or "").strip() for item in items}
    keep.discard("")
    stale_ids = [
        row[0]
        for row in db.query(BcaLot.id).filter(BcaLot.vehicle_id.notin_(keep)).all()
    ]
    removed = 0
    if stale_ids:
        db.query(BcaDocument).filter(BcaDocument.lot_pk.in_(stale_ids)).delete(synchronize_session=False)
        removed = db.query(BcaLot).filter(BcaLot.id.in_(stale_ids)).delete(synchronize_session=False)
        db.flush()
    empty_ids = [
        row[0]
        for row in (
            db.query(BcaAuction.id)
            .outerjoin(BcaLot, BcaLot.auction_id == BcaAuction.id)
            .group_by(BcaAuction.id)
            .having(func.count(BcaLot.id) == 0)
            .all()
        )
    ]
    if empty_ids:
        db.query(BcaDocument).filter(BcaDocument.auction_id.in_(empty_ids)).delete(synchronize_session=False)
        db.query(BcaAuction).filter(BcaAuction.id.in_(empty_ids)).delete(synchronize_session=False)
        db.flush()
    for auction in db.query(BcaAuction).all():
        auction.lot_count = db.query(BcaLot).filter(BcaLot.auction_id == auction.id).count()
    return int(removed or 0)
