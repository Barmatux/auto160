import re
import time
from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from jose import JWTError
from sqlalchemy import and_, case, desc, func, or_
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.analytics import EVENT_LABELS, build_analytics_summary, record_auth_event
from app.config import settings
from app.body_type_labels import (
    body_type_db_values_for_filter,
    body_type_filter_options,
    body_type_filter_options_native,
    exclude_hidden_body_type,
    is_hidden_body_type,
    normalize_body_type_label,
)
from app.brand_exclusions import exclude_excluded_brands, is_excluded_brand
from app.model_exclusions import exclude_excluded_models, is_excluded_model
from app.fuel_type_labels import (
    FUEL_GROUP_HYBRID,
    HYBRID_MARKERS,
    classify_fuel_type,
    fuel_type_db_values_for_filter,
    fuel_type_filter_options,
    fuel_type_filter_options_native,
    normalize_fuel_type_label,
    resolved_catalog_fuel_type,
)
from app.drive_type_labels import drive_type_sql_predicate, normalize_drive_display_label
from app.messengers import header_messenger_links, messenger_prefill_url
from app.myfin_rates import fetch_myfin_buy_rates
from app.site_theme import (
    SITE_THEME_COOKIE,
    SITE_THEME_LABELS,
    resolve_site_theme,
    site_theme_body_class,
    site_theme_logo_src,
    site_theme_uses_logo,
)
from app.listing_missing_byn import (
    count_listings_missing_byn_price,
    paginate_listings_missing_byn_price,
)
from app.listing_archive_scope import (
    ARCHIVE_REASON_LABELS,
    ARCHIVE_REASON_NON_CATALOG,
    ARCHIVE_REASON_OTHER,
    ARCHIVE_REASON_WRONG_GENERATION,
    archived_avby_listings_query,
    build_catalog_brand_model_index,
    build_catalog_generation_index,
    count_archived_by_scope,
    paginate_archived_listings,
)
from app.belarus_locations import (
    MINSK_CITY,
    apply_listings_location_filter,
    expand_location_filter_to_city_names,
    location_filter_checked_state,
    location_filter_display_label,
    location_filter_groups,
    parse_location_filter_values,
)
from app.europe_locations import (
    apply_europe_location_filter,
    europe_location_filter_checked_state,
    europe_location_filter_display_label,
    europe_location_filter_groups,
    parse_europe_location_filter_values,
)
from app.transmission_labels import (
    TRANSMISSION_FILTER_GROUPS,
    TRANSMISSION_SLUG_AUTO,
    apply_catalog_transmission_filter,
    classify_transmission_slug,
    multi_filter_selection_label,
    parse_transmission_filter_values,
    transmission_db_values_for_slugs,
    transmission_filter_checked_slugs,
    transmission_filter_display_label,
)
from app.export_country_labels import (
    EXPORT_COUNTRY_FILTER_OPTIONS,
    is_belarus_export_country,
)
from app.catalog_visibility import apply_visible_catalog_filter
from app.customs_vin import (
    CustomsVinError,
    lookup_customs_vin,
    normalize_vin,
    report_rows,
    vin_is_valid,
)
from app.avby_accounts import list_active_vin_accounts, serialize_account_public
from app.vin_account_stats import build_vin_fetch_daily_stats
from app.company import company_public_context
from app.db import get_db
from app.logging_setup import LOG_SERVICES, LOG_SERVICE_LABELS, format_log_time, log_dir, log_timezone, tail_log
from app.metrics import yandex_metrika_context
from app.listing_enrichment import (
    build_listing_customs_map,
    build_vin_check_page_stats,
    build_vin_check_vehicle_maps,
    build_vin_found_collection_stats_by_day,
    build_vin_found_collection_stats_by_account,
    build_vin_found_rows,
    format_vin_check_stats_summary,
    get_listing_customs_summary,
    count_rating_one_listings_with_vin,
    paginate_rating_one_listings_with_vin,
    listing_vin_check_was_launched,
    normalize_vin_check_sort,
    paginate_rating_one_listings,
    VinCheckListingFilters,
    VinFoundDateFilter,
    VinFoundImportFilter,
    VIN_CHECK_DEFAULT_YEAR_FROM,
    VIN_CHECK_SORT_LABELS,
    VIN_CHECK_SORT_MILEAGE,
    VIN_CHECK_SORT_NEWEST,
    VIN_CHECK_SORT_PRICE_ASC,
    VIN_CHECK_SORT_PRICE_DESC,
    VIN_CHECK_SORT_YEAR_ASC,
    VIN_CHECK_SORT_YEAR_DESC,
    VIN_FOUND_IMPORT_FILTER_LABELS,
)
from app.manual_vin_check import (
    build_manual_vin_check_account_labels,
    list_manual_vin_check_account_options,
    paginate_manual_vin_check_listings,
)
from app.customs_catalog import list_makes as list_customs_catalog_makes
from app.customs_db import public_make_names
from app.customs_vehicles import list_customs_vehicle_specs
from app.blog_posts import (
    get_blog_post,
    get_published_blog_post_by_slug,
    list_all_blog_posts,
    list_published_blog_posts,
)
from app.featured import (
    FEATURED_HOME_LIMIT,
    FEATURED_POOL_LIMIT,
    home_featured_listings,
    list_featured_rows,
    LEAD_CURRENCIES,
    LEAD_STATUSES,
    list_site_leads,
    site_lead_funnel,
)
from app.listing_catalog_link import (
    canonical_model_name as _canonical_model_name,
    fetch_listings_for_catalog_items,
    find_best_catalog_item as _match_catalog_item_for_listing,
    normalize_match_text,
    resolve_catalog_items_for_listings,
    score_listing_catalog_match,
)
from app.avby_price_analytics_admin import (
    RESOLVE_STATUS_LABELS,
    build_price_stats_summary,
    build_target_detail,
    list_makes,
    list_price_stat_targets,
    list_query_string,
)
from app.arbitrage_analytics import (
    chart_payload as arbitrage_chart_payload,
    coverage_hint as arbitrage_coverage_hint,
    get_niche_detail as get_arbitrage_niche_detail,
    list_arbitrage_makes,
    list_arbitrage_niches,
    parse_filters as parse_arbitrage_filters,
)
from app.models import (
    AvbyServiceAccount,
    AvbySyncRun,
    AvbySyncRunVinCheck,
    CarListing,
    CatalogItem,
    CatalogItemPhoto,
    ListingStatus,
    User,
    UserRole,
)
from app.security import decode_token, is_token_revoked
from app.seo import (
    INDEXABLE_CITIES,
    STATIC_SEO,
    SeoMeta,
    build_robots_txt,
    build_seo_context,
    build_sitemap_parts,
    catalog_generations_seo_meta,
    catalog_item_seo_meta,
    catalog_models_seo_meta,
    catalog_modifications_seo_meta,
    BELARUS_FAQ,
    CALCULATOR_FAQ,
    EUROPE_FAQ,
    INSPECTION_FAQ,
    belarus_seo_meta,
    blog_index_seo_meta,
    blog_post_seo_meta,
    europe_feed_seo_meta,
    guide_do_160_seo_meta,
    guide_vin_seo_meta,
    home_seo_meta,
    calculator_seo_meta,
    inspection_seo_meta,
    listing_seo_meta,
    listings_feed_seo_meta,
    render_sitemap_index,
    render_sitemap_xml,
    site_base_url,
    sitemap_part_lastmod,
)
from app.listing_display import (
    format_mileage_km,
    format_vin_found_specs_line,
    format_price_rub,
    format_listing_spec_value,
    listing_display_description,
    listing_display_title,
    listing_engine_summary,
    listing_feed_heading,
    listing_location_display,
    listing_price_display,
    listing_registration_date_label,
    listing_registration_date_value,
    listing_seller_label,
    listing_source_href,
    listing_source_label,
)
from app.listing_import_age import (
    parse_import_age_filters,
    paginate_query_with_import_age,
)
from app.listing_passable_age import (
    paginate_query_with_passable_age,
)
from app.listing_price_filter import (
    apply_listings_price_range_filter,
    listing_price_range_options,
    parse_listing_price_range,
)
from app.listing_photos import (
    pick_listing_cover_url,
    resolve_listing_cover_urls,
    resolve_listing_gallery_urls,
    resolve_listing_gallery_urls_map,
)
from app.storage import build_app_download_url, normalize_display_image_url
from app.sync_run_vin_log import PHASE_LABELS, summarize_sync_run_vin_checks
from app.vin_analytics import SORT_COLUMNS, VinListingSort, build_vin_listings_report, parse_filter_date
from app.seller_analytics import (
    BusinessSellerSort,
    SORT_COLUMNS as BUSINESS_SELLER_SORT_COLUMNS,
    build_business_seller_listings,
    build_business_seller_report,
)
from app.catalog_ratings import (
    DEFAULT_PAGE_SIZE,
    list_catalog_makes,
    list_generation_ratings,
)

router = APIRouter(tags=["pages"])
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["messenger_prefill"] = messenger_prefill_url
templates.env.filters["body_type_label"] = normalize_body_type_label
templates.env.filters["listing_display_title"] = listing_display_title
templates.env.filters["listing_feed_heading"] = listing_feed_heading
templates.env.filters["listing_location_display"] = listing_location_display
templates.env.filters["listing_registration_date_label"] = listing_registration_date_label
templates.env.filters["listing_registration_date_value"] = listing_registration_date_value
templates.env.filters["listing_display_description"] = listing_display_description
templates.env.filters["listing_source_href"] = listing_source_href
templates.env.filters["listing_source_label"] = listing_source_label
templates.env.filters["format_mileage_km"] = format_mileage_km
templates.env.filters["format_price_rub"] = format_price_rub
templates.env.filters["format_listing_spec_value"] = format_listing_spec_value
templates.env.filters["listing_price_display"] = listing_price_display
templates.env.filters["listing_seller_label"] = listing_seller_label
templates.env.filters["listing_engine_summary"] = listing_engine_summary
templates.env.filters["format_vin_found_specs_line"] = format_vin_found_specs_line
VERIFICATION_DIR = Path(__file__).resolve().parents[1] / "verification"


SPEC_LABELS_RU = {
    "acceleration0100KmH": "Разгон 0-100 км/ч",
    "backSuspension": "Задняя подвеска",
    "backTrackWidth": "Колея задняя",
    "bodyType": "Тип кузова",
    "boostType": "Наддув",
    "carClass": "Класс авто",
    "co2Emissions": "Выбросы CO2",
    "cityDrivingFuelConsumptionPer100Km": "Расход по городу, л/100 км",
    "compressionRatio": "Степень сжатия",
    "countryBrandItem": "Страна марки",
    "curbWeight": "Снаряженная масса",
    "cylinderBore": "Диаметр цилиндра",
    "cylinderLayout": "Расположение цилиндров",
    "emissionStandards": "Экостандарт",
    "engineCapacity": "Объем двигателя",
    "enginePlacement": "Расположение двигателя",
    "enginePower": "Мощность двигателя",
    "frontBrakes": "Передние тормоза",
    "frontSuspension": "Передняя подвеска",
    "frontTrack": "Колея передняя",
    "frontTrackWidth": "Колея передняя",
    "fuel": "Топливо",
    "fuelTankCapacity": "Объем бака",
    "fullWeight": "Полная масса",
    "gearBoxType": "Коробка передач",
    "groundClearance": "Клиренс",
    "height": "Высота",
    "highwayDrivingFuelConsumptionPer100Km": "Расход по трассе, л/100 км",
    "injectionType": "Тип впрыска",
    "length": "Длина",
    "maxPowerAtRpm": "Обороты макс. мощности",
    "maxPowerHP": "Мощность, л.с.",
    "maxPowerKW": "Мощность, кВт",
    "maxSpeed": "Максимальная скорость",
    "maxTrunkCapacity": "Макс. объем багажника",
    "maximumTorque": "Крутящий момент",
    "minTrunkCapacity": "Мин. объем багажника",
    "mixedDrivingFuelConsumptionPer100Km": "Расход (смешанный), л/100 км",
    "numberOfCylinders": "Количество цилиндров",
    "numberOfDoors": "Количество дверей",
    "numberOfGear": "Количество передач",
    "numberOfSeats": "Количество мест",
    "rearBrakes": "Задние тормоза",
    "rearTrack": "Колея задняя",
    "turningCircle": "Диаметр разворота",
    "cruisingRange": "Запас хода",
    "payload": "Грузоподъемность",
    "presenceOfIntercooler": "Наличие интеркулера",
    "trailerLoadWithBrakes": "Масса прицепа с тормозами",
    "frontRearAxleLoad": "Нагрузка на оси (перед/зад)",
    "loadingHeight": "Погрузочная высота",
    "batteryCapacity": "Емкость батареи",
    "safetyAssessment": "Оценка безопасности",
    "ratingName": "Рейтинг безопасности",
    "engineEndurance": "Ресурс двигателя",
    "batteryChargingTime": "Время зарядки батареи",
    "electricMotorPower": "Мощность электромотора",
    "totalPowerOutput": "Суммарная мощность",
    "cargoCompartmentLengthXWidthXHeight": "Размер грузового отсека (ДxШxВ)",
    "engineCode": "Код двигателя",
    "steeringWheel": "Руль",
    "turnoverOfMaximumTorque": "Обороты макс. крутящего момента",
    "valvesPerCylinder": "Клапанов на цилиндр",
    "wheelSize": "Размер колес",
    "wheelbase": "Колесная база",
    "width": "Ширина",
    "driveType": "Привод",
}

SPEC_SECTIONS = [
    ("Общая информация", ["модель", "поколение", "годы выпуска", "тип кузова", "класс авто", "страна", "руль"]),
    (
        "Двигатель и трансмиссия",
        [
            "двигател",
            "мощност",
            "крутящ",
            "цилинд",
            "клапанов",
            "наддув",
            "коробка",
            "передач",
            "привод",
            "топливо",
            "объем бака",
            "степень сжатия",
            "экостандарт",
            "выбросы",
        ],
    ),
    ("Динамика и расход", ["разгон", "максимальная скорость", "расход", "co2"]),
    (
        "Размеры и масса",
        [
            "длина",
            "ширина",
            "высота",
            "колесная база",
            "колея",
            "клиренс",
            "масса",
            "двер",
            "мест",
            "багаж",
        ],
    ),
    ("Шасси и тормоза", ["подвес", "тормоз", "размер колес", "размер кол"]),
]

SPEC_VALUE_LABELS_RU = {
    "left": "Левый",
    "right": "Правый",
    "fwd": "Передний",
    "rwd": "Задний",
    "awd": "Полный",
    "4wd": "Полный",
    "petrol": "Бензин",
    "gasoline": "Бензин",
    "diesel": "Дизель",
    "hybrid": "Гибрид",
    "electric": "Электро",
    "manual": "Механика",
    "automatic": "Автомат",
    "cvt": "Вариатор",
    "dct": "Робот",
    "robot": "Робот",
    "sedan": "Седан",
    "hatchback": "Хэтчбек",
    "wagon": "Универсал",
    "estate": "Универсал",
    "suv": "Внедорожник",
    "crossover": "Кроссовер",
    "coupe": "Купе",
    "cabrio": "Кабриолет",
    "convertible": "Кабриолет",
    "minivan": "Минивэн",
    "van": "Фургон",
    "pickup": "Пикап",
}

# Brand logos are self-hosted under /static/logos/ (Simple Icons CC0 + mono marks).
# Keys are lowercase make names with spaces normalized to hyphens.
MAKE_LOGO_SLUGS = frozenset(
    {
        "abarth",
        "alfa-romeo",
        "audi",
        "bmw",
        "buick",
        "chevrolet",
        "citroen",
        "cupra",
        "dacia",
        "ds",
        "fiat",
        "ford",
        "gmc",
        "honda",
        "hyundai",
        "infiniti",
        "jaguar",
        "jeep",
        "kia",
        "land-rover",
        "lexus",
        "mazda",
        "mercedes-benz",
        "mini",
        "mitsubishi",
        "nissan",
        "opel",
        "peugeot",
        "renault",
        "seat",
        "skoda",
        "subaru",
        "toyota",
        "volkswagen",
        "volvo",
    }
)


def _user_from_auth_cookie(db: Session, token: str | None, *, expected_type: str) -> User | None:
    if not token:
        return None
    try:
        payload = decode_token(token)
    except JWTError:
        return None
    if payload.get("type") != expected_type or is_token_revoked(payload):
        return None
    email = payload.get("sub")
    if not email:
        return None
    return db.query(User).filter(User.email == email).first()


def _resolve_user_from_request(request: Request, db: Session) -> User | None:
    """Resolve the signed-in user for HTML pages.

    Prefer the access cookie; if it expired, fall back to a still-valid refresh
    cookie so admin Belarus listing pages do not flip to a false 404 mid-session.
    """
    user = _user_from_auth_cookie(db, request.cookies.get("access_token"), expected_type="access")
    if user is not None:
        return user
    return _user_from_auth_cookie(db, request.cookies.get("refresh_token"), expected_type="refresh")


def _resolve_site_theme(request: Request, current_user: User | None) -> str:
    is_admin = current_user is not None and current_user.role == UserRole.admin
    return resolve_site_theme(request.cookies.get(SITE_THEME_COOKIE), is_admin=is_admin)


def _template_context(request: Request, current_user: User | None, seo: SeoMeta | None = None) -> dict:
    is_admin = current_user is not None and current_user.role == UserRole.admin
    can_contracts = current_user is not None and current_user.role in {UserRole.admin, UserRole.staff}
    can_av_search = current_user is not None and current_user.role in {UserRole.admin, UserRole.staff}
    site_theme = _resolve_site_theme(request, current_user)
    context = {
        "request": request,
        "current_user": current_user,
        "can_contracts": can_contracts,
        "can_av_search": can_av_search,
        "is_authenticated": current_user is not None,
        "is_admin": is_admin,
        # Rolled out site-wide; body.design-lab keeps scoped CSS working.
        "design_lab": True,
        "design_lab_rates": fetch_myfin_buy_rates(),
        "design_lab_messengers": header_messenger_links(),
        "site_theme": site_theme,
        "site_theme_uses_logo": site_theme_uses_logo(site_theme),
        "site_theme_body_class": site_theme_body_class(site_theme),
        "site_theme_logo_src": site_theme_logo_src(site_theme),
        "site_theme_labels": SITE_THEME_LABELS,
        "show_import_age_filters": False,
        "import_age_rf_passable": False,
        "import_age_over_10m": False,
        "show_listing_contact_cta": False,
    }
    context.update(build_seo_context(request, seo))
    context.update(yandex_metrika_context(request))
    context.update(company_public_context())
    return context


def _listing_match_score(listing: CarListing, item: CatalogItem) -> int:
    return score_listing_catalog_match(listing, item, require_cover=True)


def _extract_photo_url_from_entry(photo: dict) -> str | None:
    if not isinstance(photo, dict):
        return None
    for key in ("big", "medium", "small", "extrasmall"):
        variant = photo.get(key)
        if isinstance(variant, dict) and variant.get("url"):
            return variant["url"]
    if photo.get("url"):
        return photo["url"]
    file_obj = photo.get("file")
    if isinstance(file_obj, dict) and file_obj.get("url"):
        return file_obj["url"]
    return None


def _extract_photo_urls_from_raw_specs(raw_specs: dict) -> list[str]:
    if not isinstance(raw_specs, dict):
        return []
    detail = raw_specs.get("modification_detail") or {}
    if not isinstance(detail, dict):
        return []
    photos = detail.get("photos")
    if not isinstance(photos, list):
        return []
    urls: list[str] = []
    seen: set[str] = set()
    for photo in photos:
        url = _extract_photo_url_from_entry(photo)
        if url and url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


def _extract_raw_photo_url(raw_specs: dict) -> str | None:
    urls = _extract_photo_urls_from_raw_specs(raw_specs)
    return urls[0] if urls else None


def _fetch_listings_for_catalog_items(items: list[CatalogItem], db: Session) -> dict[tuple[str, str], list[CarListing]]:
    if not items:
        return {}
    pairs = {(item.make or "", _canonical_model_name(item.model)) for item in items if item.make and item.model}
    cache: dict[tuple[str, str], list[CarListing]] = {}
    for make, model in pairs:
        if not make or not model:
            continue
        cache[(make, model)] = exclude_hidden_body_type(
            db.query(CarListing).filter(
                CarListing.status == ListingStatus.published,
                CarListing.cover_photo_url.isnot(None),
                CarListing.brand.ilike(make),
                CarListing.model.ilike(model),
            ),
            CarListing.body_type,
        ).order_by(CarListing.created_at.desc()).limit(200).all()
    return cache


def _pick_listing_cover_for_item(item: CatalogItem, listings: list[CarListing]) -> str | None:
    scored: list[tuple[int, int, str]] = []
    for listing in listings:
        score = _listing_match_score(listing, item)
        cover = pick_listing_cover_url(listing)
        if score >= 0 and cover:
            scored.append((score, listing.id, cover))
    if not scored:
        return None
    scored.sort(key=lambda row: (-row[0], -row[1]))
    top_score = scored[0][0]
    top_matches = [row for row in scored if row[0] == top_score]
    return top_matches[item.id % len(top_matches)][2]


def _resolve_catalog_item_cover(
    item: CatalogItem,
    listings_cache: dict[tuple[str, str], list[CarListing]],
) -> str | None:
    listings = listings_cache.get((item.make or "", _canonical_model_name(item.model)), [])
    listing_cover = _pick_listing_cover_for_item(item, listings)
    if listing_cover:
        return listing_cover
    return _extract_raw_photo_url(item.raw_specs or {})


def _find_sibling_stored_cover(item: CatalogItem, db: Session) -> str | None:
    scopes: list[tuple[str, str, str | None]] = []
    if item.generation:
        scopes.append((item.make or "", item.model or "", item.generation))
    scopes.append((item.make or "", item.model or "", None))

    seen: set[tuple[str, str, str | None]] = set()
    for make, model, generation in scopes:
        if not make or not model:
            continue
        scope_key = (make, model, generation)
        if scope_key in seen:
            continue
        seen.add(scope_key)

        query = (
            db.query(CatalogItemPhoto)
            .join(CatalogItem, CatalogItem.id == CatalogItemPhoto.catalog_item_id)
            .filter(
                CatalogItem.make == make,
                CatalogItem.model == model,
                CatalogItem.source_site == "av.by",
            )
        )
        if generation:
            query = query.filter(CatalogItem.generation == generation)
        photo = (
            query.order_by(
                CatalogItemPhoto.is_cover.desc(),
                CatalogItemPhoto.sort_order.asc(),
                CatalogItemPhoto.id.asc(),
            )
            .first()
        )
        if photo:
            return build_app_download_url(photo.storage_key)
    return None


def _build_cover_url_map(item_ids: list[int], db: Session) -> dict[int, str]:
    if not item_ids:
        return {}
    photos = (
        db.query(CatalogItemPhoto)
        .filter(CatalogItemPhoto.catalog_item_id.in_(item_ids))
        .order_by(CatalogItemPhoto.is_cover.desc(), CatalogItemPhoto.sort_order.asc(), CatalogItemPhoto.id.asc())
        .all()
    )
    cover_map: dict[int, str] = {}
    for photo in photos:
        if photo.catalog_item_id in cover_map:
            continue
        cover_map[photo.catalog_item_id] = build_app_download_url(photo.storage_key)

    missing_ids = [item_id for item_id in item_ids if item_id not in cover_map]
    if not missing_ids:
        return cover_map

    items = db.query(CatalogItem).filter(CatalogItem.id.in_(missing_ids)).all()
    listings_cache = _fetch_listings_for_catalog_items(items, db)
    for item in items:
        sibling_cover = _find_sibling_stored_cover(item, db)
        if sibling_cover:
            cover_map[item.id] = sibling_cover
            continue
        cover_url = normalize_display_image_url(_resolve_catalog_item_cover(item, listings_cache))
        if cover_url:
            cover_map[item.id] = cover_url
    return cover_map


def _build_listing_catalog_cover_urls(
    listings: list[CarListing],
    catalog_items: list[CatalogItem],
    db: Session,
) -> dict[int, str]:
    if not listings or not catalog_items:
        return {}

    listing_to_catalog: dict[int, int] = {}
    for listing in listings:
        matched = _match_catalog_item_for_listing(listing, catalog_items)
        if matched:
            listing_to_catalog[listing.id] = matched.id

    cover_by_catalog = _build_cover_url_map(list(listing_to_catalog.values()), db)
    result: dict[int, str] = {}
    for listing in listings:
        cover = pick_listing_cover_url(listing)
        if cover:
            result[listing.id] = cover
            continue
        catalog_id = listing_to_catalog.get(listing.id)
        if catalog_id and catalog_id in cover_by_catalog:
            result[listing.id] = cover_by_catalog[catalog_id]
    return result


def _distinct_values(db: Session, column):
    return [row[0] for row in db.query(column).filter(column.isnot(None)).distinct().order_by(column.asc()).all() if row[0]]


def _year_options(db: Session) -> list[int]:
    from_values = [row[0] for row in db.query(CatalogItem.year_from).filter(CatalogItem.year_from.isnot(None)).distinct().all()]
    to_values = [row[0] for row in db.query(CatalogItem.year_to).filter(CatalogItem.year_to.isnot(None)).distinct().all()]
    years = sorted({*from_values, *to_values}, reverse=True)
    return years


def _catalog_fuel_type_values(db: Session) -> list[str]:
    return _distinct_values(db, CatalogItem.fuel_type)


def _sql_has_hybrid_marker(expr):
    lowered = func.lower(func.coalesce(expr, ""))
    return or_(*(lowered.like(f"%{marker}%") for marker in HYBRID_MARKERS))


def _catalog_engine_type_label_expr():
    return func.coalesce(
        CatalogItem.raw_specs["modification"]["engineType"]["label"].as_string(),
        CatalogItem.raw_specs["modification_detail"]["engineType"]["label"].as_string(),
        CatalogItem.raw_specs["modification_detail"]["engineType"].as_string(),
    )


def _catalog_is_hybrid_predicate():
    return or_(
        _sql_has_hybrid_marker(CatalogItem.fuel_type),
        _sql_has_hybrid_marker(_catalog_engine_type_label_expr()),
    )


def _catalog_fuel_filter_options(db: Session) -> list[str]:
    raw_values = list(_catalog_fuel_type_values(db))
    if db.query(CatalogItem.id).filter(_catalog_is_hybrid_predicate()).limit(1).first():
        raw_values.append("гибрид")
    return fuel_type_filter_options(raw_values)


def _parse_optional_year(value: str | None) -> int | None:
    if value is None:
        return None
    raw = value.strip()
    if raw == "":
        return None
    try:
        year = int(raw)
    except ValueError:
        return None
    if year < 1950 or year > 2100:
        return None
    return year


def _parse_optional_int(value: str | int | None) -> int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    raw = value.strip()
    if raw == "":
        return None
    try:
        parsed = int(raw)
    except ValueError:
        return None
    return parsed if parsed > 0 else None


def _parse_optional_mileage(value: str | int | None) -> int | None:
    """Mileage filter bounds: allow 0 (unlike _parse_optional_int)."""
    if value is None:
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    raw = str(value).strip()
    if raw == "":
        return None
    try:
        parsed = int(raw)
    except ValueError:
        return None
    return parsed if parsed >= 0 else None


def _parse_optional_float(value: str | float | int | None) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        parsed = float(value)
        return parsed if parsed > 0 else None
    raw = str(value).strip().replace(",", ".")
    if raw == "":
        return None
    try:
        parsed = float(raw)
    except ValueError:
        return None
    return parsed if parsed > 0 else None


def _format_volume_query_value(volume: float) -> str:
    text = f"{volume:.2f}".rstrip("0").rstrip(".")
    return text or str(volume)


def _listing_ids_for_catalog_item(db: Session, item: CatalogItem, *, published_only: bool = True) -> list[int]:
    listings = fetch_listings_for_catalog_items(db, [item], limit_per_item=10000).get(item.id, [])
    if published_only:
        listings = [row for row in listings if row.status == ListingStatus.published]
    return [row.id for row in listings]


def _catalog_filter_option_items_query(db: Session, *, include_hidden: bool = False):
    """Same visibility + ≤160 hp scope as public catalog pages (admins may include hidden)."""
    query = db.query(CatalogItem).filter(CatalogItem.source_site == "av.by")
    query = apply_visible_catalog_filter(query, include_hidden=include_hidden)
    return _apply_max_hp_filter(query)


def _make_model_map(db: Session, *, include_hidden: bool = False) -> dict[str, list[str]]:
    rows = (
        _catalog_filter_option_items_query(db, include_hidden=include_hidden)
        .with_entities(CatalogItem.make, CatalogItem.model)
        .filter(
            CatalogItem.make.isnot(None),
            CatalogItem.model.isnot(None),
        )
        .distinct()
        .order_by(CatalogItem.make.asc(), CatalogItem.model.asc())
        .all()
    )
    mapping: dict[str, list[str]] = {}
    for make, model in rows:
        if not make or not model:
            continue
        mapping.setdefault(make, []).append(_canonical_model_name(model))
    for make, models in mapping.items():
        mapping[make] = sorted(list(set(models)))
    return mapping


def _make_model_generation_map(db: Session, *, include_hidden: bool = False) -> dict[str, dict[str, list[str]]]:
    rows = (
        _catalog_filter_option_items_query(db, include_hidden=include_hidden)
        .with_entities(CatalogItem.make, CatalogItem.model, CatalogItem.generation)
        .filter(
            CatalogItem.make.isnot(None),
            CatalogItem.model.isnot(None),
            CatalogItem.generation.isnot(None),
        )
        .distinct()
        .order_by(CatalogItem.make.asc(), CatalogItem.model.asc(), CatalogItem.generation.asc())
        .all()
    )
    mapping: dict[str, dict[str, set[str]]] = {}
    for make, model, generation in rows:
        if not make or not model or not generation:
            continue
        canonical_model = _canonical_model_name(model)
        mapping.setdefault(make, {}).setdefault(canonical_model, set()).add(generation)
    return {
        make: {model: sorted(generations) for model, generations in models.items()}
        for make, models in mapping.items()
    }


def _published_listing_make_models(db: Session) -> set[tuple[str, str]]:
    rows = (
        exclude_hidden_body_type(
            db.query(CarListing.brand, CarListing.model).filter(
                CarListing.status == ListingStatus.published,
                CarListing.brand.isnot(None),
                CarListing.model.isnot(None),
            ),
            CarListing.body_type,
        )
        .distinct()
        .all()
    )
    return {
        (normalize_match_text(brand), _canonical_model_name(model))
        for brand, model in rows
        if brand and model
    }


def _query_flag(value: str | None) -> bool:
    return value in ("1", "true", "on")


def _is_admin_user(current_user) -> bool:
    return current_user is not None and current_user.role == UserRole.admin


def _catalog_admin_exact_hp(request: Request, current_user) -> bool:
    return _is_admin_user(current_user) and _query_flag(request.query_params.get("exact_hp"))


def _catalog_flag_query_pairs(request: Request, current_user) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    if _catalog_admin_exact_hp(request, current_user):
        pairs.append(("exact_hp", "1"))
    if _query_flag(request.query_params.get("with_listings")):
        pairs.append(("with_listings", "1"))
    if _query_flag(request.query_params.get("seats_7")):
        pairs.append(("seats_7", "1"))
    return pairs


def _published_listing_catalog_scope(db: Session) -> tuple[set[int], set[tuple[str, str]]]:
    rows = (
        exclude_hidden_body_type(
            db.query(CarListing.catalog_item_id, CarListing.brand, CarListing.model).filter(
                CarListing.status == ListingStatus.published,
                CarListing.brand.isnot(None),
                CarListing.model.isnot(None),
            ),
            CarListing.body_type,
        ).all()
    )
    linked_ids = {item_id for item_id, _, _ in rows if item_id is not None}
    pairs = {
        (normalize_match_text(brand), _canonical_model_name(model))
        for _, brand, model in rows
        if brand and model
    }
    return linked_ids, pairs


def _catalog_item_has_published_listing(
    item: CatalogItem,
    linked_ids: set[int],
    listing_pairs: set[tuple[str, str]],
) -> bool:
    if item.id in linked_ids:
        return True
    pair = (normalize_match_text(item.make), _canonical_model_name(item.model))
    return pair in listing_pairs


def _passable_year_bounds() -> tuple[int, int]:
    """Manufacture years for passable cars: age >= 3 and <= 5 years."""
    current = datetime.utcnow().year
    return current - 5, current - 3


def _is_passable_year(year: int | None) -> bool:
    if year is None:
        return False
    year_min, year_max = _passable_year_bounds()
    return year_min <= year <= year_max


def _apply_passable_catalog_filter(query):
    year_min, year_max = _passable_year_bounds()
    return query.filter(
        CatalogItem.year_from.isnot(None),
        CatalogItem.year_from <= year_max,
        or_(
            and_(CatalogItem.year_to.isnot(None), CatalogItem.year_to >= year_min),
            and_(CatalogItem.year_to.is_(None), CatalogItem.year_from >= year_min),
        ),
    )


def _listing_brand_model_map(
    db: Session,
    *,
    published_only: bool = True,
    listings_market: str | None = None,
) -> dict[str, list[str]]:
    query = exclude_hidden_body_type(
        db.query(CarListing.brand, CarListing.model).filter(
            CarListing.brand.isnot(None),
            CarListing.model.isnot(None),
        ),
        CarListing.body_type,
    )
    query = exclude_excluded_brands(query, CarListing.brand)
    query = exclude_excluded_models(query, CarListing.model)
    if published_only:
        query = query.filter(CarListing.status == ListingStatus.published)
    query = _apply_listings_market_source_filter(query, listings_market)
    if listings_market == "eu":
        from app.eu_listing_check import public_eu_listing_predicate

        query = query.filter(public_eu_listing_predicate())
    rows = query.distinct().order_by(CarListing.brand.asc(), CarListing.model.asc()).all()
    mapping: dict[str, list[str]] = {}
    for brand, model in rows:
        if not brand or not model or is_excluded_brand(brand) or is_excluded_model(model):
            continue
        mapping.setdefault(brand, []).append(_canonical_model_name(model))
    for brand, models in mapping.items():
        mapping[brand] = sorted(set(models))
    return mapping


def _listing_brand_model_generation_map(
    db: Session,
    *,
    published_only: bool = True,
    listings_market: str | None = None,
) -> dict[str, dict[str, list[str]]]:
    query = exclude_hidden_body_type(
        db.query(CarListing.brand, CarListing.model, CarListing.generation).filter(
            CarListing.brand.isnot(None),
            CarListing.model.isnot(None),
            CarListing.generation.isnot(None),
        ),
        CarListing.body_type,
    )
    query = exclude_excluded_brands(query, CarListing.brand)
    query = exclude_excluded_models(query, CarListing.model)
    if published_only:
        query = query.filter(CarListing.status == ListingStatus.published)
    query = _apply_listings_market_source_filter(query, listings_market)
    if listings_market == "eu":
        from app.eu_listing_check import public_eu_listing_predicate

        query = query.filter(public_eu_listing_predicate())
    rows = query.distinct().all()
    mapping: dict[str, dict[str, set[str]]] = {}
    for brand, model, generation in rows:
        if not brand or not model or not generation or is_excluded_brand(brand) or is_excluded_model(model):
            continue
        canonical_model = _canonical_model_name(model)
        mapping.setdefault(brand, {}).setdefault(canonical_model, set()).add(generation)
    return {
        brand: {model: sorted(generations) for model, generations in models.items()}
        for brand, models in mapping.items()
    }


FOREIGN_LISTING_SOURCES = ("autoplius", "auto24", "mobile_de")
# Public Europe feed: mobile.de hidden for now (still excluded from BY via FOREIGN_LISTING_SOURCES).
PUBLIC_EU_LISTING_SOURCES = ("autoplius", "auto24")
MILEAGE_FILTER_STEP = 25_000
MILEAGE_FILTER_MAX = 500_000
VOLUME_FILTER_MIN_L = 0.6
VOLUME_FILTER_MAX_L = 6.0
VOLUME_FILTER_STEP_L = 0.1


def _listings_market_source_predicate(market: str):
    if market == "eu":
        return CarListing.source.in_(PUBLIC_EU_LISTING_SOURCES)
    if market == "lt":
        return CarListing.source == "autoplius"
    if market == "ee":
        return CarListing.source == "auto24"
    if market == "de":
        # mobile.de temporarily removed from public feed
        return CarListing.id < 0
    return or_(
        CarListing.source.is_(None),
        ~CarListing.source.in_(FOREIGN_LISTING_SOURCES),
    )


def _listing_is_belarus_source(listing: CarListing | None) -> bool:
    if listing is None:
        return False
    source = (listing.source or "").strip().lower()
    if not source or source == "av.by":
        return True
    return source not in FOREIGN_LISTING_SOURCES


def _apply_listings_market_source_filter(query, market: str | None):
    if not market:
        return query
    return query.filter(_listings_market_source_predicate(market))


def _listing_year_options(
    db: Session,
    *,
    published_only: bool = True,
    listings_market: str | None = None,
) -> list[int]:
    query = db.query(CarListing.year).filter(CarListing.year.isnot(None))
    if published_only:
        query = query.filter(CarListing.status == ListingStatus.published)
    query = _apply_listings_market_source_filter(query, listings_market)
    years = sorted({row[0] for row in query.distinct().all() if row[0]})
    return years


def _listing_mileage_options() -> list[int]:
    return list(range(0, MILEAGE_FILTER_MAX + 1, MILEAGE_FILTER_STEP))


def _listing_volume_options() -> list[float]:
    steps = int(round((VOLUME_FILTER_MAX_L - VOLUME_FILTER_MIN_L) / VOLUME_FILTER_STEP_L))
    return [
        round(VOLUME_FILTER_MIN_L + index * VOLUME_FILTER_STEP_L, 1)
        for index in range(steps + 1)
    ]


def _normalize_volume_range(
    volume_from: float | None,
    volume_to: float | None,
) -> tuple[float | None, float | None]:
    if volume_from is not None and volume_to is not None and volume_from > volume_to:
        return volume_to, volume_from
    return volume_from, volume_to


def _distinct_listing_values(
    db: Session,
    column,
    *,
    published_only: bool = True,
    listings_market: str | None = None,
) -> list[str]:
    query = db.query(column).filter(column.isnot(None))
    if published_only:
        query = query.filter(CarListing.status == ListingStatus.published)
    query = _apply_listings_market_source_filter(query, listings_market)
    return [row[0] for row in query.distinct().order_by(column.asc()).all() if row[0]]


def _listing_body_type_values(
    db: Session,
    *,
    published_only: bool = True,
    listings_market: str | None = None,
) -> list[str]:
    return _distinct_listing_values(
        db,
        CarListing.body_type,
        published_only=published_only,
        listings_market=listings_market,
    )


def _catalog_body_type_values(db: Session) -> list[str]:
    return _distinct_values(db, CatalogItem.body_type)


def _parse_listings_body_fuel_filters(
    query_params,
    *,
    listings_market: str = "by",
) -> tuple[list[str], list[str]]:
    """Keep Russian canonical labels for BY; preserve native spellings for LT/EE/DE."""
    if listings_market == "by":
        body_types = _parse_multi_catalog_filter_values(
            query_params.getlist("body_type"),
            normalize_body_type_label,
        )
        fuel_types = _parse_multi_catalog_filter_values(
            query_params.getlist("engine_type"),
            normalize_fuel_type_label,
        )
        return body_types, fuel_types

    def _keep_raw(value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None

    body_types = _parse_multi_catalog_filter_values(query_params.getlist("body_type"), _keep_raw)
    fuel_types = _parse_multi_catalog_filter_values(query_params.getlist("engine_type"), _keep_raw)
    return body_types, fuel_types


def _apply_listings_characteristic_filters(
    query,
    db: Session,
    *,
    body_types: list[str],
    fuel_types: list[str],
    transmission_slugs: list[str],
    published_only: bool = True,
    listings_market: str | None = None,
):
    if body_types:
        raw_body = _listing_body_type_values(
            db,
            published_only=published_only,
            listings_market=listings_market,
        )
        body_matches: list[str] = []
        for body_type in body_types:
            canonical = normalize_body_type_label(body_type) or body_type
            body_matches.extend(body_type_db_values_for_filter(raw_body, canonical))
            if body_type not in body_matches:
                body_matches.append(body_type)
        unique_body = list(dict.fromkeys(body_matches))
        if unique_body:
            query = query.filter(CarListing.body_type.in_(unique_body))
    if fuel_types:
        raw_fuel = _distinct_listing_values(
            db,
            CarListing.engine_type,
            published_only=published_only,
            listings_market=listings_market,
        )
        fuel_matches: list[str] = []
        fuel_preds = []
        for fuel_type in fuel_types:
            classified = classify_fuel_type(fuel_type)
            canonical = normalize_fuel_type_label(fuel_type) or fuel_type
            if classified == FUEL_GROUP_HYBRID or canonical == FUEL_GROUP_HYBRID:
                fuel_preds.append(_listing_hybrid_predicate())
            else:
                fuel_matches.extend(fuel_type_db_values_for_filter(raw_fuel, canonical or fuel_type))
                if fuel_type not in fuel_matches:
                    fuel_matches.append(fuel_type)
        if fuel_matches:
            fuel_preds.append(CarListing.engine_type.in_(list(dict.fromkeys(fuel_matches))))
        if fuel_preds:
            query = query.filter(or_(*fuel_preds))
    if transmission_slugs:
        raw_transmission = _distinct_listing_values(
            db,
            CarListing.transmission_type,
            published_only=published_only,
            listings_market=listings_market,
        )
        query = apply_catalog_transmission_filter(
            query,
            CarListing.transmission_type,
            raw_values=raw_transmission,
            slugs=transmission_slugs,
        )
    return query


def _listing_hybrid_predicate():
    return or_(
        _sql_has_hybrid_marker(CarListing.engine_type),
        _sql_has_hybrid_marker(CarListing.description),
    )


def _listings_filters_payload(
    request: Request,
    db: Session,
    *,
    published_only: bool = True,
    listings_market: str = "by",
) -> dict:
    query = request.query_params
    parsed_year_from = _parse_optional_year(query.get("year_from"))
    parsed_year_to = _parse_optional_year(query.get("year_to"))
    parsed_mileage_from = _parse_optional_mileage(query.get("mileage_from"))
    parsed_mileage_to = _parse_optional_mileage(query.get("mileage_to"))
    parsed_volume_from, parsed_volume_to = _normalize_volume_range(
        _parse_optional_float(query.get("volume_from")),
        _parse_optional_float(query.get("volume_to")),
    )
    catalog_item_id = _parse_optional_int(query.get("catalog_item_id"))
    brand = (query.get("brand") or "").strip()
    model = _canonical_model_name(query.get("model") or "")
    generation = (query.get("generation") or "").strip()
    if catalog_item_id:
        catalog_item = db.get(CatalogItem, catalog_item_id)
        if catalog_item:
            brand = catalog_item.make or brand
            model = _canonical_model_name(catalog_item.model) or model
            generation = catalog_item.generation or generation
    vehicle_rows = _parse_vehicle_filter_rows(query, make_key="brand", model_key="model", generation_key="generation")
    if listings_market == "eu":
        # Europe feed: only brands/models present in published EU listings (not full catalog).
        brand_model_map = _listing_brand_model_map(
            db,
            published_only=published_only,
            listings_market="eu",
        )
        brand_model_generation_map = _listing_brand_model_generation_map(
            db,
            published_only=published_only,
            listings_market="eu",
        )
    else:
        brand_model_map = _merged_listing_brand_model_map(db, published_only=published_only)
        brand_model_generation_map = _make_model_generation_map(db)
    model_options = brand_model_map.get(brand, []) if brand else []
    generation_options = brand_model_generation_map.get(brand, {}).get(model, []) if brand and model else []
    body_type_raw = _listing_body_type_values(
        db,
        published_only=published_only,
        listings_market=listings_market,
    )
    engine_type_raw = _distinct_listing_values(
        db,
        CarListing.engine_type,
        published_only=published_only,
        listings_market=listings_market,
    )
    body_types, fuel_types = _parse_listings_body_fuel_filters(
        query,
        listings_market=listings_market,
    )
    transmission_slugs = parse_transmission_filter_values(
        query.getlist("transmission") or query.getlist("transmission_type")
    )
    location_regions, location_cities = parse_location_filter_values(
        query.getlist("region"),
        query.getlist("city"),
    )
    if listings_market == "eu":
        location_regions, location_cities = parse_europe_location_filter_values(
            query.getlist("region"),
            query.getlist("city"),
        )
        location_checked = europe_location_filter_checked_state(location_regions)
        location_display = europe_location_filter_display_label(location_regions)
        location_groups = europe_location_filter_groups()
    else:
        location_checked = location_filter_checked_state(location_regions, location_cities)
        location_display = location_filter_display_label(location_regions, location_cities)
        listing_cities = _distinct_listing_values(
            db,
            CarListing.city,
            published_only=published_only,
            listings_market=listings_market,
        )
        location_groups = location_filter_groups(listing_cities)
    if listings_market == "by":
        body_options = body_type_filter_options(body_type_raw)
        engine_options = fuel_type_filter_options(engine_type_raw)
        hybrid_query = db.query(CarListing.id).filter(_listing_hybrid_predicate())
        hybrid_query = _apply_listings_market_source_filter(hybrid_query, listings_market)
        if published_only:
            hybrid_query = hybrid_query.filter(CarListing.status == ListingStatus.published)
        if hybrid_query.limit(1).first() and FUEL_GROUP_HYBRID not in engine_options:
            engine_options = [*engine_options, FUEL_GROUP_HYBRID]
    else:
        body_options = body_type_filter_options_native(body_type_raw)
        engine_options = fuel_type_filter_options_native(engine_type_raw)
        hybrid_query = db.query(CarListing.id).filter(_listing_hybrid_predicate())
        hybrid_query = _apply_listings_market_source_filter(hybrid_query, listings_market)
        if published_only:
            hybrid_query = hybrid_query.filter(CarListing.status == ListingStatus.published)
        if hybrid_query.limit(1).first():
            has_hybrid_option = any(classify_fuel_type(opt) == FUEL_GROUP_HYBRID for opt in engine_options)
            if not has_hybrid_option:
                engine_options = [*engine_options, FUEL_GROUP_HYBRID]
    return {
        "filters": {
            "brand": brand,
            "model": model,
            "generation": generation,
            "catalog_item_id": catalog_item_id if catalog_item_id is not None else "",
            "location_regions": location_regions,
            "location_cities": location_cities,
            "location_checked": location_checked,
            "location_display": location_display,
            "body_types": body_types,
            "body_type_display": _multi_filter_display_label(body_types, "Любой"),
            "fuel_types": fuel_types,
            "engine_type_display": _multi_filter_display_label(fuel_types, "Любое"),
            "transmission_slugs": transmission_slugs,
            "transmission_checked": sorted(transmission_filter_checked_slugs(transmission_slugs)),
            "transmission_display": transmission_filter_display_label(transmission_slugs),
            "year_from": parsed_year_from if parsed_year_from is not None else "",
            "year_to": parsed_year_to if parsed_year_to is not None else "",
            "mileage_from": parsed_mileage_from if parsed_mileage_from is not None else "",
            "mileage_to": parsed_mileage_to if parsed_mileage_to is not None else "",
            "volume_from": parsed_volume_from if parsed_volume_from is not None else "",
            "volume_to": parsed_volume_to if parsed_volume_to is not None else "",
            "price_range": parse_listing_price_range(query.get("price_range")) or "",
            "passable": query.get("passable") in ("1", "true", "on"),
            "hide_skoda": query.get("hide_skoda") in ("1", "true", "on"),
            "freshness": query.get("freshness") or "all",
            "sort": query.get("sort") or "newest",
        },
        "options": {
            "brands": sorted(brand_model_map.keys()),
            "models": model_options,
            "generations": generation_options,
            "brand_model_map": brand_model_map,
            "brand_model_generation_map": brand_model_generation_map,
            "location_groups": location_groups,
            "body_type": body_options,
            "engine_type": engine_options,
            "transmission_groups": TRANSMISSION_FILTER_GROUPS,
            "years": _listing_year_options(
                db,
                published_only=published_only,
                listings_market=listings_market,
            ),
            "mileages": _listing_mileage_options(),
            "volumes": _listing_volume_options(),
            "price_ranges": listing_price_range_options(),
        },
        "vehicle_hierarchy": _build_vehicle_hierarchy_payload(
            make_field="brand",
            model_field="model",
            generation_field="generation",
            rows=vehicle_rows,
            make_model_map=brand_model_map,
            make_model_generation_map=brand_model_generation_map,
        ),
    }


LISTINGS_PAGE_SIZE = 21
VIN_FOUND_PAGE_SIZE = 100


def _build_listings_url(
    *,
    brand: str | None = None,
    model: str | None = None,
    generation: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    catalog_item_id: int | None = None,
    hp: int | None = None,
    volume: float | None = None,
    engine_type: str | None = None,
    transmission: str | None = None,
    drive: str | None = None,
) -> str:
    params: dict[str, str | int] = {}
    if catalog_item_id is not None:
        params["catalog_item_id"] = catalog_item_id
    if brand:
        params["brand"] = brand
    if model:
        params["model"] = model
    if generation:
        params["generation"] = generation
    if year_from is not None:
        params["year_from"] = year_from
    if year_to is not None:
        params["year_to"] = year_to
    if hp is not None:
        params["hp"] = hp
    if volume is not None:
        params["volume"] = _format_volume_query_value(float(volume))
    if engine_type:
        params["engine_type"] = engine_type
    if transmission:
        params["transmission"] = transmission
    if drive:
        params["drive"] = drive
    if not params:
        return "/listings"
    return "/listings?" + urlencode(params)


def _modification_listings_url(item: CatalogItem) -> str:
    """Listings feed URL matching this catalog modification's technical criteria."""
    attrs = _modification_attrs(item)
    make = (item.make or "").strip()
    model = _canonical_model_name(item.model)
    generation = (item.generation or "").strip() or None
    fuel = attrs.get("fuel") or ""
    if fuel in {"", "—"}:
        fuel = ""
    gearbox_raw = attrs.get("gearbox") or item.transmission or ""
    transmission = classify_transmission_slug(gearbox_raw) if gearbox_raw and gearbox_raw != "—" else None
    drive = attrs.get("drive") or ""
    if drive in {"", "—"}:
        drive = ""
    volume = float(item.engine_volume_l) if item.engine_volume_l is not None else None
    return _build_listings_url(
        brand=make or None,
        model=model or None,
        generation=generation,
        year_from=item.year_from,
        year_to=item.year_to,
        catalog_item_id=item.id,
        hp=item.engine_power_hp,
        volume=volume,
        engine_type=fuel or None,
        transmission=transmission,
        drive=drive or None,
    )


def _generation_listings_url(db: Session, item: CatalogItem) -> str | None:
    make = (item.make or "").strip()
    model = _canonical_model_name(item.model)
    generation = (item.generation or "").strip()
    if not make or not model or not generation:
        return None

    generation_items = (
        db.query(CatalogItem)
        .filter(
            CatalogItem.source_site == "av.by",
            CatalogItem.make == make,
            CatalogItem.model == model,
            CatalogItem.generation == generation,
        )
        .all()
    )
    year_from_values = [row.year_from for row in generation_items if row.year_from is not None]
    year_to_values = [row.year_to for row in generation_items if row.year_to is not None]
    return _build_listings_url(
        brand=make,
        model=model,
        generation=generation,
        year_from=min(year_from_values) if year_from_values else item.year_from,
        year_to=max(year_to_values) if year_to_values else item.year_to,
    )


def _merged_listing_brand_model_map(db: Session, *, published_only: bool = True) -> dict[str, list[str]]:
    listing_map = _listing_brand_model_map(db, published_only=published_only, listings_market="by")
    catalog_map = _make_model_map(db)
    merged: dict[str, set[str]] = {}
    for brand in set(listing_map) | set(catalog_map):
        if is_excluded_brand(brand):
            continue
        models = set(listing_map.get(brand, [])) | set(catalog_map.get(brand, []))
        merged[brand] = {m for m in models if not is_excluded_model(m)}
    return {brand: sorted(models) for brand, models in merged.items() if models}


def _parse_vehicle_filter_rows(
    query_params,
    *,
    make_key: str = "make",
    model_key: str = "model",
    generation_key: str = "generation",
) -> list[dict[str, str]]:
    makes = list(query_params.getlist(make_key))
    models = list(query_params.getlist(model_key))
    generations = list(query_params.getlist(generation_key))
    if not makes and not models and not generations:
        return [{"make": "", "model": "", "generation": ""}]
    count = max(len(makes), len(models), len(generations))
    rows: list[dict[str, str]] = []
    for index in range(count):
        make = (makes[index] if index < len(makes) else "").strip()
        model = _canonical_model_name(models[index] if index < len(models) else "")
        generation = (generations[index] if index < len(generations) else "").strip()
        if make or model or generation:
            rows.append({"make": make, "model": model, "generation": generation})
    if not rows:
        return [{"make": "", "model": "", "generation": ""}]
    return rows


def _vehicle_rows_to_query_pairs(
    rows: list[dict[str, str]],
    *,
    make_key: str,
    model_key: str,
    generation_key: str,
) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for row in rows:
        if not (row.get("make") or row.get("model") or row.get("generation")):
            continue
        pairs.append((make_key, row.get("make") or ""))
        pairs.append((model_key, row.get("model") or ""))
        pairs.append((generation_key, row.get("generation") or ""))
    return pairs


def _apply_catalog_vehicle_rows_filter(query, rows: list[dict[str, str]]):
    active_rows = [row for row in rows if row.get("make") or row.get("model") or row.get("generation")]
    if not active_rows:
        return query
    conditions = []
    for row in active_rows:
        parts = []
        if row.get("make"):
            parts.append(CatalogItem.make.ilike(f"%{row['make']}%"))
        if row.get("model"):
            parts.append(CatalogItem.model == row["model"])
        if row.get("generation"):
            parts.append(CatalogItem.generation == row["generation"])
        if parts:
            conditions.append(and_(*parts))
    if not conditions:
        return query
    return query.filter(or_(*conditions))


def _apply_listing_vehicle_rows_filter(query, rows: list[dict[str, str]]):
    active_rows = [row for row in rows if row.get("make") or row.get("model") or row.get("generation")]
    if not active_rows:
        return query
    conditions = []
    for row in active_rows:
        parts = []
        if row.get("make"):
            parts.append(CarListing.brand == row["make"])
        if row.get("model"):
            parts.append(CarListing.model.ilike(row["model"]))
        if row.get("generation"):
            parts.append(CarListing.generation == row["generation"])
        if parts:
            conditions.append(and_(*parts))
    if not conditions:
        return query
    return query.filter(or_(*conditions))


def _listing_modification_spec_predicate(
    db: Session,
    *,
    brand: str | None,
    model: str | None,
    generation: str | None,
    year_from: int | None,
    year_to: int | None,
    hp: int | None,
    volume: float | None,
    fuel_types: list[str],
    transmission_slugs: list[str],
    drive: str | None,
    published_only: bool = True,
):
    """AND of brand/model/years + modification tech criteria for listings."""
    parts = []
    if brand:
        parts.append(CarListing.brand.ilike(brand))
    if model:
        parts.append(CarListing.model.ilike(model))
    if generation:
        parts.append(CarListing.generation == generation)
    if year_from is not None:
        parts.append(CarListing.year >= year_from)
    if year_to is not None:
        parts.append(CarListing.year <= year_to)
    if hp is not None:
        parts.append(CarListing.engine_power_hp == hp)
    if volume is not None:
        parts.append(
            and_(
                CarListing.engine_capacity_l.isnot(None),
                func.abs(CarListing.engine_capacity_l - volume) <= 0.15,
            )
        )
    if fuel_types:
        raw_fuel = _distinct_listing_values(db, CarListing.engine_type, published_only=published_only)
        fuel_preds = []
        fuel_matches: list[str] = []
        for fuel_type in fuel_types:
            canonical = normalize_fuel_type_label(fuel_type) or fuel_type
            if canonical == FUEL_GROUP_HYBRID:
                fuel_preds.append(_listing_hybrid_predicate())
            else:
                fuel_matches.extend(fuel_type_db_values_for_filter(raw_fuel, canonical))
        if fuel_matches:
            fuel_preds.append(CarListing.engine_type.in_(list(dict.fromkeys(fuel_matches))))
        if fuel_preds:
            parts.append(or_(*fuel_preds))
    if transmission_slugs:
        raw_transmission = _distinct_listing_values(
            db,
            CarListing.transmission_type,
            published_only=published_only,
        )
        matched_values = transmission_db_values_for_slugs(raw_transmission, transmission_slugs)
        if matched_values:
            parts.append(CarListing.transmission_type.in_(matched_values))
    drive_pred = drive_type_sql_predicate(CarListing.drive_type, drive)
    if drive_pred is not None:
        parts.append(drive_pred)
    if not parts:
        return None
    return and_(*parts)


def _build_vehicle_hierarchy_payload(
    *,
    make_field: str,
    model_field: str,
    generation_field: str,
    rows: list[dict[str, str]],
    make_model_map: dict[str, list[str]],
    make_model_generation_map: dict[str, dict[str, list[str]]],
) -> dict:
    return {
        "make_field": make_field,
        "model_field": model_field,
        "generation_field": generation_field,
        "rows": rows,
        "labels": {"make": "Марка", "model": "Модель", "generation": "Поколение"},
        "config": {
            "makes": sorted(make_model_map.keys()),
            "modelMap": make_model_map,
            "generationMap": make_model_generation_map,
        },
    }


def _catalog_sidebar_payload(request: Request, db: Session, current_user=None) -> dict:
    query = request.query_params
    parsed_year_from = _parse_optional_year(query.get("year_from"))
    parsed_year_to = _parse_optional_year(query.get("year_to"))
    raw_page_size = query.get("page_size", "20")
    try:
        page_size = int(raw_page_size)
    except (TypeError, ValueError):
        page_size = 20
    make = (query.get("make") or "").strip()
    model = _canonical_model_name(query.get("model") or "")
    generation = (query.get("generation") or "").strip()
    vehicle_rows = _parse_vehicle_filter_rows(query, make_key="make", model_key="model", generation_key="generation")
    include_hidden = _is_admin_user(current_user)
    make_model_map = _make_model_map(db, include_hidden=include_hidden)
    make_model_generation_map = _make_model_generation_map(db, include_hidden=include_hidden)
    model_options = make_model_map.get(make, []) if make else []
    generation_options = make_model_generation_map.get(make, {}).get(model, []) if make and model else []
    body_type_raw = _catalog_body_type_values(db)
    body_types = _parse_multi_catalog_filter_values(query.getlist("body_type"), normalize_body_type_label)
    fuel_types = _parse_multi_catalog_filter_values(query.getlist("fuel_type"), normalize_fuel_type_label)
    transmission_slugs = parse_transmission_filter_values(query.getlist("transmission"))
    return {
        "filters": {
            "make": make,
            "model": model,
            "generation": generation,
            "body_types": body_types,
            "body_type_display": _multi_filter_display_label(body_types, "Любой"),
            "export_country": query.get("export_country", ""),
            "fuel_types": fuel_types,
            "fuel_type_display": _multi_filter_display_label(fuel_types, "Любое"),
            "transmission": transmission_slugs,
            "transmission_checked": sorted(transmission_filter_checked_slugs(transmission_slugs)),
            "transmission_display": transmission_filter_display_label(transmission_slugs),
            "year_from": parsed_year_from if parsed_year_from is not None else "",
            "year_to": parsed_year_to if parsed_year_to is not None else "",
            "sort": query.get("sort", "year_desc"),
            "page_size": page_size,
            "exact_hp": _catalog_admin_exact_hp(request, current_user),
            "with_listings": _query_flag(query.get("with_listings")),
            "seats_7": _query_flag(query.get("seats_7")),
        },
        "options": {
            "makes": sorted(make_model_map.keys()),
            "models": model_options,
            "generations": generation_options,
            "make_model_map": make_model_map,
            "make_model_generation_map": make_model_generation_map,
            "body_type": body_type_filter_options(body_type_raw),
            "export_country": list(EXPORT_COUNTRY_FILTER_OPTIONS),
            "fuel_type": _catalog_fuel_filter_options(db),
            "transmission_groups": TRANSMISSION_FILTER_GROUPS,
            "years": _year_options(db),
        },
        "vehicle_hierarchy": _build_vehicle_hierarchy_payload(
            make_field="make",
            model_field="model",
            generation_field="generation",
            rows=vehicle_rows,
            make_model_map=make_model_map,
            make_model_generation_map=make_model_generation_map,
        ),
    }


_CATALOG_FILTER_PARAM_KEYS = ("export_country", "year_from", "year_to")
_CATALOG_NAV_EXCLUDE = frozenset({"make", "model", "generation"})


def _parse_multi_catalog_filter_values(raw_values: list[str], normalize_fn) -> list[str]:
    result: list[str] = []
    for raw in raw_values:
        if not raw:
            continue
        val = normalize_fn(raw) or raw.strip()
        if val and val not in result:
            result.append(val)
    return result


def _multi_filter_display_label(selected: list[str], placeholder: str) -> str:
    return multi_filter_selection_label(selected, placeholder)


def _parse_catalog_sidebar_filter_kwargs(request: Request, current_user=None) -> tuple[dict, bool, bool]:
    q = request.query_params
    exact_hp = _catalog_admin_exact_hp(request, current_user)
    with_listings = _query_flag(q.get("with_listings"))
    body_types = _parse_multi_catalog_filter_values(q.getlist("body_type"), normalize_body_type_label)
    fuel_types = _parse_multi_catalog_filter_values(q.getlist("fuel_type"), normalize_fuel_type_label)
    transmission_slugs = parse_transmission_filter_values(q.getlist("transmission"))
    return (
        {
            "body_types": body_types,
            "export_country": (q.get("export_country") or "").strip() or None,
            "fuel_types": fuel_types,
            "transmission_slugs": transmission_slugs,
            "parsed_year_from": _parse_optional_year(q.get("year_from")),
            "parsed_year_to": _parse_optional_year(q.get("year_to")),
            "seats_7": _query_flag(q.get("seats_7")),
        },
        exact_hp,
        with_listings,
    )


def _catalog_filter_query_pairs(
    request: Request,
    *,
    exclude: frozenset[str] = frozenset(),
    include_makes: list[str] | None = None,
) -> list[tuple[str, str]]:
    q = request.query_params
    pairs: list[tuple[str, str]] = []
    for key in _CATALOG_FILTER_PARAM_KEYS:
        if key in exclude:
            continue
        val = (q.get(key) or "").strip()
        if val:
            pairs.append((key, val))
    if "body_type" not in exclude:
        for val in _parse_multi_catalog_filter_values(q.getlist("body_type"), normalize_body_type_label):
            pairs.append(("body_type", val))
    if "fuel_type" not in exclude:
        for val in _parse_multi_catalog_filter_values(q.getlist("fuel_type"), normalize_fuel_type_label):
            pairs.append(("fuel_type", val))
    if "exact_hp" not in exclude and _query_flag(q.get("exact_hp")):
        pairs.append(("exact_hp", "1"))
    if "with_listings" not in exclude and _query_flag(q.get("with_listings")):
        pairs.append(("with_listings", "1"))
    if "seats_7" not in exclude and _query_flag(q.get("seats_7")):
        pairs.append(("seats_7", "1"))
    for slug in parse_transmission_filter_values(q.getlist("transmission")):
        pairs.append(("transmission", slug))
    if "make" not in exclude:
        makes = include_makes if include_makes is not None else [m.strip() for m in q.getlist("make") if m.strip()]
        for make_name in makes:
            pairs.append(("make", make_name))
    if "model" not in exclude:
        model = _canonical_model_name(q.get("model") or "")
        if model:
            pairs.append(("model", model))
    if "generation" not in exclude:
        generation = (q.get("generation") or "").strip()
        if generation:
            pairs.append(("generation", generation))
    return pairs


def _build_catalog_filtered_url(path: str, pairs: list[tuple[str, str]]) -> str:
    if not pairs:
        return path
    return path + "?" + urlencode(pairs)


def _home_catalog_quick_links() -> list[dict[str, str]]:
    return [
        {
            "label": "Кроссовер на автомате",
            "url": _build_catalog_filtered_url(
                "/catalog/models",
                [
                    ("body_type", "Внедорожник 5 дв."),
                    ("transmission", TRANSMISSION_SLUG_AUTO),
                ],
            ),
        },
        {
            "label": "Дизельный универсал",
            "url": _build_catalog_filtered_url(
                "/catalog/models",
                [
                    ("body_type", "Универсал"),
                    ("fuel_type", "дизель"),
                ],
            ),
        },
    ]


def _catalog_items_base_query(db: Session, request: Request, current_user=None) -> tuple:
    filter_kwargs, exact_hp, with_listings = _parse_catalog_sidebar_filter_kwargs(request, current_user)
    include_hidden = _is_admin_user(current_user)
    query = db.query(CatalogItem).filter(CatalogItem.source_site == "av.by")
    query = apply_visible_catalog_filter(query, include_hidden=include_hidden)
    query = _apply_hp_filter(query, exact_hp=exact_hp)
    query = _apply_catalog_item_filters(query, db=db, **filter_kwargs)
    return query, exact_hp, with_listings


def _listing_source_at_expr():
    """Timestamp for feed order / freshness: renewed → published → local created.

    For Europe scrape imports, avby_* are filled from scrape first_seen_at so the
    mixed EU feed interleaves sources by appearance instead of local import batches.
    """
    return func.coalesce(
        CarListing.avby_renewed_at,
        CarListing.avby_published_at,
        CarListing.created_at,
    )


def _apply_freshness_filter(query, freshness: str | None):
    if not freshness or freshness == "all":
        return query
    now = datetime.utcnow()
    if freshness == "day":
        since = now - timedelta(days=1)
    elif freshness == "week":
        since = now - timedelta(days=7)
    elif freshness == "month":
        since = now - timedelta(days=30)
    else:
        return query
    return query.filter(_listing_source_at_expr() >= since)


def _resolve_listing_cover_urls(listings: list[CarListing], db: Session) -> dict[int, str]:
    if not listings:
        return {}
    result = resolve_listing_cover_urls(listings)
    need_catalog: set[tuple[str, str]] = set()
    for listing in listings:
        if listing.id in result:
            continue
        make = (listing.brand or "").strip()
        model = _canonical_model_name(listing.model)
        if make and model:
            need_catalog.add((make, model))

    catalog_by_pair: dict[tuple[str, str], list[CatalogItem]] = {}
    for make, model in need_catalog:
        catalog_by_pair[(make, model)] = (
            _apply_max_hp_filter(
                db.query(CatalogItem).filter(
                    CatalogItem.source_site == "av.by",
                    CatalogItem.make.ilike(make),
                    CatalogItem.model == model,
                )
            )
            .order_by(CatalogItem.year_from.desc())
            .limit(40)
            .all()
        )

    for listing in listings:
        if listing.id in result:
            continue
        make = (listing.brand or "").strip()
        model = _canonical_model_name(listing.model)
        catalog_items = catalog_by_pair.get((make, model), [])
        if catalog_items:
            fallback = _build_listing_catalog_cover_urls([listing], catalog_items, db)
            if listing.id in fallback:
                result[listing.id] = fallback[listing.id]
    return result


def _normalize_vin(vin: str | None) -> str:
    return normalize_vin(vin)


def _vin_is_valid(vin: str) -> bool:
    return vin_is_valid(vin)


def _resolve_latest_generation(db: Session, make: str, model: str) -> str | None:
    canonical_model = _canonical_model_name(model)
    rows = (
        db.query(CatalogItem.generation, CatalogItem.year_from)
        .filter(
            CatalogItem.make == make,
            CatalogItem.model == canonical_model,
            CatalogItem.generation.isnot(None),
            CatalogItem.source_site == "av.by",
        )
        .order_by(case((CatalogItem.source_site == "av.by", 0), else_=1), CatalogItem.year_from.desc())
        .all()
    )
    if not rows:
        return None
    best = None
    best_score = None
    for generation, year_from in rows:
        if not generation:
            continue
        score = (year_from or 0, generation)
        if best_score is None or score > best_score:
            best_score = score
            best = generation
    return best


def _humanize_spec_key(key: str) -> str:
    if key in SPEC_LABELS_RU:
        return SPEC_LABELS_RU[key]
    snake = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", key).replace("-", "_").lower()
    return snake.replace("_", " ").capitalize()


def _humanize_spec_value(value: str) -> str:
    source = str(value).strip()
    if not source:
        return "—"
    normalized = source.lower()
    if normalized in SPEC_VALUE_LABELS_RU:
        return SPEC_VALUE_LABELS_RU[normalized]
    return source


def _make_logo_slug(make: str) -> str:
    return make.strip().lower().replace(" ", "-")


def _make_logo_url(make: str | None) -> str | None:
    if not make:
        return None
    key = _make_logo_slug(make)
    if key not in MAKE_LOGO_SLUGS:
        return None
    return f"/static/logos/{key}.svg"


def _admin_page_redirect(
    current_user,
    *,
    allow_contracts: bool = False,
    allow_av_search: bool = False,
) -> RedirectResponse | None:
    if current_user is None:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role == UserRole.admin:
        return None
    if allow_contracts and current_user.role == UserRole.staff:
        return None
    if allow_av_search and current_user.role == UserRole.staff:
        return None
    return RedirectResponse(url="/", status_code=302)


def _catalog_beta_base_query(db: Session, *, include_hidden: bool = False):
    query = db.query(CatalogItem).filter(CatalogItem.source_site == "av.by")
    query = apply_visible_catalog_filter(query, include_hidden=include_hidden)
    return _apply_hp_filter(query, exact_hp=False)


def _load_catalog_makes(db: Session, *, include_hidden: bool = False) -> list[dict]:
    rows = (
        _catalog_beta_base_query(db, include_hidden=include_hidden)
        .filter(CatalogItem.make.isnot(None))
        .order_by(CatalogItem.make.asc(), CatalogItem.created_at.desc())
        .all()
    )
    grouped: dict[str, dict] = {}
    for item in rows:
        make = (item.make or "").strip()
        if not make:
            continue
        if make not in grouped:
            grouped[make] = {"make": make, "count": 0}
        grouped[make]["count"] += 1
    makes = sorted(grouped.values(), key=lambda row: row["make"])
    for make_row in makes:
        make_row["logo_url"] = _make_logo_url(make_row["make"])
    return makes


def _load_catalog_beta_models(db: Session, selected_makes: list[str], *, include_hidden: bool = False) -> list[dict]:
    query = _catalog_beta_base_query(db, include_hidden=include_hidden).filter(CatalogItem.model.isnot(None))
    if selected_makes:
        query = query.filter(CatalogItem.make.in_(selected_makes))
    rows = query.order_by(CatalogItem.make.asc(), CatalogItem.model.asc(), CatalogItem.created_at.desc()).all()
    grouped: dict[str, dict] = {}
    for item in rows:
        make_name = (item.make or "").strip()
        if not make_name:
            continue
        canonical_model = _canonical_model_name(item.model)
        if not canonical_model:
            continue
        group_key = f"{make_name}|||{canonical_model}"
        if group_key not in grouped:
            grouped[group_key] = {
                "make": make_name,
                "model": canonical_model,
                "count": 0,
            }
        grouped[group_key]["count"] += 1
    return sorted(grouped.values(), key=lambda row: (row["make"], row["model"]))


def _catalog_beta_make_query_pairs(selected_makes: list[str]) -> list[tuple[str, str]]:
    return [("make", make_name) for make_name in selected_makes]


def _catalog_beta_step_url(step: int, selected_makes: list[str], *, model: str | None = None, skip_model: bool = False) -> str:
    pairs = _catalog_beta_make_query_pairs(selected_makes)
    if model:
        pairs.append(("model", model))
    if skip_model:
        pairs.append(("skip_model", "1"))
    query = urlencode(pairs)
    return f"/catalog/beta/step/{step}" + (f"?{query}" if query else "")


def _distinct_canonical_models(db: Session) -> list[str]:
    raw_models = _distinct_values(db, CatalogItem.model)
    canonical = {_canonical_model_name(m) for m in raw_models if m}
    return sorted(canonical)


def _build_spec_rows(item: CatalogItem) -> list[tuple[str, str]]:
    raw = item.raw_specs or {}
    details = raw.get("modification_detail") or {}
    ignored = {"photos", "generation", "wheelSizes", "id", "name"}
    rows: list[tuple[str, str]] = []
    if isinstance(details, dict):
        for key, value in details.items():
            if key in ignored or value in (None, "", []):
                continue
            if isinstance(value, dict):
                display = value.get("label") or value.get("name") or value.get("id")
                if not display:
                    continue
            else:
                display = str(value)
            rows.append((_humanize_spec_key(key), _humanize_spec_value(display)))

    # Fallback for rows imported before deep detail was available.
    short_mod = raw.get("modification") or {}
    if not rows and isinstance(short_mod, dict):
        short_map = {
            "engineType": "Топливо",
            "gearBoxType": "Коробка передач",
            "driveType": "Привод",
            "bodyType": "Тип кузова",
        }
        for key, label in short_map.items():
            value = short_mod.get(key)
            if isinstance(value, dict):
                display = value.get("label") or value.get("name") or value.get("id")
            else:
                display = value
            if display:
                rows.append((label, _humanize_spec_value(display)))
    return rows


def _resolve_best_spec_rows(item: CatalogItem, db: Session) -> list[tuple[str, str]]:
    rows = _build_spec_rows(item)
    if rows:
        return rows

    candidates = (
        db.query(CatalogItem)
        .filter(
            CatalogItem.make == item.make,
            CatalogItem.model == item.model,
            CatalogItem.generation == item.generation,
            CatalogItem.raw_specs.isnot(None),
            CatalogItem.source_site == "av.by",
        )
        .order_by(case((CatalogItem.source_site == "av.by", 0), else_=1), CatalogItem.created_at.desc())
        .limit(40)
        .all()
    )
    for candidate in candidates:
        candidate_rows = _build_spec_rows(candidate)
        if candidate_rows:
            return candidate_rows
    return []


def _build_compare_value_map(item: CatalogItem, db: Session) -> dict[str, str]:
    values: dict[str, str] = {}
    for label, value in _resolve_best_spec_rows(item, db):
        values.setdefault(label, value)
    return values


def _parse_numeric_value(value: str) -> float | None:
    if not value:
        return None
    cleaned = value.replace("\u00a0", " ")
    cleaned = re.sub(r"(?<=\d)\s+(?=\d)", "", cleaned)
    match = re.search(r"[-+]?\d+(?:[.,]\d+)?", cleaned)
    if not match:
        return None
    try:
        return float(match.group(0).replace(",", "."))
    except ValueError:
        return None


def _section_for_label(label: str) -> str:
    normalized = label.lower()
    for section_name, keywords in SPEC_SECTIONS:
        if any(keyword in normalized for keyword in keywords):
            return section_name
    return "Прочее"


def _group_spec_rows(spec_rows: list[tuple[str, str]]) -> list[dict]:
    grouped: dict[str, list[dict[str, str]]] = {}
    for label, value in spec_rows:
        section = _section_for_label(label)
        grouped.setdefault(section, []).append({"label": label, "value": value})

    ordered_sections: list[dict] = []
    defined_order = [name for name, _ in SPEC_SECTIONS] + ["Прочее"]
    for section_name in defined_order:
        rows = grouped.get(section_name, [])
        if rows:
            ordered_sections.append({"title": section_name, "rows": rows})
    return ordered_sections


def _modification_display_name(item: CatalogItem) -> str:
    raw = item.raw_specs or {}
    detail = raw.get("modification_detail") or {}
    mod = raw.get("modification") or {}
    for source in (detail, mod):
        if isinstance(source, dict):
            name = (source.get("name") or "").strip()
            if name:
                return name
    return (item.source_external_id or "").strip()


def _modification_attrs(item: CatalogItem) -> dict[str, str]:
    raw = item.raw_specs or {}
    detail = raw.get("modification_detail") or {}

    def _extract(key: str) -> str:
        value = detail.get(key) if isinstance(detail, dict) else None
        if value is None:
            return ""
        if isinstance(value, dict):
            value = value.get("label") or value.get("name") or value.get("id")
        return _humanize_spec_value(value)

    volume_raw = ""
    if isinstance(detail, dict):
        volume_raw = str(detail.get("engineCapacity") or "").strip()
    if volume_raw.isdigit():
        volume = f"{int(volume_raw) / 1000:.1f} л".replace(".0", "")
    elif item.engine_volume_l is not None:
        volume = f"{item.engine_volume_l} л"
    else:
        volume = ""

    power_raw = ""
    if isinstance(detail, dict):
        power_raw = str(detail.get("maxPowerHP") or detail.get("enginePower") or "").strip()
    if power_raw.isdigit():
        power = f"{power_raw} л.с."
    elif item.engine_power_hp is not None:
        power = f"{item.engine_power_hp} л.с."
    else:
        power = ""

    effective_fuel = resolved_catalog_fuel_type(item.fuel_type, raw)
    fuel_label = classify_fuel_type(effective_fuel) if effective_fuel else None
    if not fuel_label:
        fuel_label = classify_fuel_type(_extract("fuel") or item.fuel_type)

    drive_raw = _extract("driveType") or _humanize_spec_value(item.drivetrain or "")

    return {
        "volume": volume,
        "power": power,
        "fuel": fuel_label or "—",
        "gearbox": _extract("gearBoxType") or _humanize_spec_value(item.transmission or ""),
        "drive": normalize_drive_display_label(drive_raw) if drive_raw else "—",
    }


def _format_catalog_year_range(item: CatalogItem) -> str:
    if item.year_from is not None and item.year_to is not None:
        if item.year_from == item.year_to:
            return str(item.year_from)
        return f"{item.year_from}–{item.year_to}"
    if item.year_from is not None:
        return f"{item.year_from}–"
    if item.year_to is not None:
        return f"–{item.year_to}"
    return "—"


def _modification_row(item: CatalogItem) -> dict:
    attrs = _modification_attrs(item)
    return {
        "id": item.id,
        "name": _modification_display_name(item) or f"{item.make or ''} {item.model or ''}".strip(),
        "volume": attrs.get("volume") or "—",
        "power": attrs.get("power") or "—",
        "fuel": attrs.get("fuel") or "—",
        "gearbox": attrs.get("gearbox") or "—",
        "drive": attrs.get("drive") or "—",
        "body_type": normalize_body_type_label(item.body_type) or "—",
        "rating": float(item.rating) if item.rating is not None else None,
        "url": f"/catalog/item/{item.id}",
        "listings_url": _modification_listings_url(item),
    }


def _catalog_items_year_range(items: list[CatalogItem]) -> str | None:
    if not items:
        return None
    year_from_values = [item.year_from for item in items if item.year_from is not None]
    year_to_values = [item.year_to for item in items if item.year_to is not None]
    if not year_from_values and not year_to_values:
        return None
    year_from = min(year_from_values) if year_from_values else None
    year_to = max(year_to_values) if year_to_values else None
    if year_from is not None and year_to is not None:
        if year_from == year_to:
            return str(year_from)
        return f"{year_from}–{year_to}"
    if year_from is not None:
        return f"{year_from}–"
    if year_to is not None:
        return f"–{year_to}"
    return None


def _modification_power_sort_key(row: dict) -> int:
    power = row.get("power") or ""
    match = re.search(r"(\d+)", power)
    return int(match.group(1)) if match else 0


def _build_modification_table_groups(items: list[CatalogItem]) -> list[dict]:
    grouped: dict[str, list[dict]] = {}
    order: list[str] = []
    for item in items:
        row = _modification_row(item)
        body_type = row["body_type"] or "—"
        if body_type not in grouped:
            grouped[body_type] = []
            order.append(body_type)
        grouped[body_type].append(row)

    result: list[dict] = []
    for body_type in order:
        rows = grouped[body_type]
        rows.sort(key=_modification_power_sort_key, reverse=True)
        result.append({"body_type": body_type, "rows": rows})
    return result


def _build_modification_titles(items: list[CatalogItem]) -> dict[int, str]:
    base_names: dict[int, str] = {}
    attrs_map: dict[int, dict[str, str]] = {}
    groups: dict[str, list[int]] = {}

    for item in items:
        base = _modification_display_name(item) or f"{item.make or ''} {item.model or ''}".strip()
        base_names[item.id] = base
        attrs_map[item.id] = _modification_attrs(item)
        groups.setdefault(base, []).append(item.id)

    result: dict[int, str] = {}
    for item in items:
        item_id = item.id
        base = base_names[item_id]
        attrs = attrs_map[item_id]
        duplicates = groups.get(base, [])

        # Always show key technical differentiators; for duplicate names it's critical.
        parts: list[str] = []
        for key in ("volume", "power", "fuel", "gearbox", "drive"):
            value = attrs.get(key, "").strip()
            if value and value != "—":
                parts.append(value)

        if duplicates and len(duplicates) > 1 and not parts:
            parts.append(f"ID {item_id}")

        if parts:
            result[item_id] = f"{base} ({' · '.join(parts)})"
        else:
            result[item_id] = base
    return result


def _apply_group_rating(group: dict, item: CatalogItem) -> None:
    if group.get("rating") is not None or item.rating is None:
        return
    group["rating"] = float(item.rating)


def _dedupe_modifications(items: list[CatalogItem]) -> list[CatalogItem]:
    unique: dict[tuple[str, str, str, str], CatalogItem] = {}
    for item in items:
        attrs = _modification_attrs(item)
        key = (
            (item.make or "").strip().lower(),
            (item.model or "").strip().lower(),
            (item.generation or "").strip().lower(),
            _modification_display_name(item).lower(),
            attrs.get("volume", "").lower(),
            attrs.get("power", "").lower(),
            attrs.get("fuel", "").lower(),
            attrs.get("gearbox", "").lower(),
            attrs.get("drive", "").lower(),
        )
        if key not in unique:
            unique[key] = item
            continue
        # Prefer AV.BY rows and newer rows when duplicates collide.
        current = unique[key]
        current_score = (0 if current.source_site == "av.by" else 1, current.created_at)
        new_score = (0 if item.source_site == "av.by" else 1, item.created_at)
        if new_score < current_score:
            unique[key] = item
    return list(unique.values())


def _apply_catalog_item_filters(
    query,
    *,
    db: Session,
    vehicle_rows: list[dict[str, str]] | None = None,
    make: str | None = None,
    model: str | None = None,
    generation: str | None = None,
    body_type: str | None = None,
    body_types: list[str] | None = None,
    export_country: str | None = None,
    fuel_type: str | None = None,
    fuel_types: list[str] | None = None,
    transmission_slugs: list[str] | None = None,
    parsed_year_from: int | None = None,
    parsed_year_to: int | None = None,
    seats_7: bool = False,
):
    if vehicle_rows:
        query = _apply_catalog_vehicle_rows_filter(query, vehicle_rows)
    else:
        if make:
            query = query.filter(CatalogItem.make.ilike(f"%{make}%"))
        if model:
            query = query.filter(CatalogItem.model == _canonical_model_name(model))
        if generation:
            query = query.filter(CatalogItem.generation == generation)
    selected_body_types = list(body_types or [])
    if body_type and not selected_body_types:
        selected_body_types = [body_type]
    if selected_body_types:
        all_body_matches: list[str] = []
        raw_body = _catalog_body_type_values(db)
        for bt in selected_body_types:
            canonical = normalize_body_type_label(bt) or bt
            all_body_matches.extend(body_type_db_values_for_filter(raw_body, canonical))
        unique_body = list(dict.fromkeys(all_body_matches))
        if unique_body:
            query = query.filter(CatalogItem.body_type.in_(unique_body))
    if export_country and not is_belarus_export_country(export_country):
        query = query.filter(CatalogItem.export_country.ilike(f"%{export_country}%"))
    selected_fuel_types = list(fuel_types or [])
    if fuel_type and not selected_fuel_types:
        selected_fuel_types = [fuel_type]
    if selected_fuel_types:
        hybrid_pred = _catalog_is_hybrid_predicate()
        fuel_preds = []
        raw_fuel = _catalog_fuel_type_values(db)
        for ft in selected_fuel_types:
            canonical = normalize_fuel_type_label(ft) or ft
            if canonical == FUEL_GROUP_HYBRID:
                fuel_preds.append(hybrid_pred)
            else:
                match_values = fuel_type_db_values_for_filter(raw_fuel, canonical)
                if match_values:
                    fuel_preds.append(CatalogItem.fuel_type.in_(match_values))
                else:
                    fuel_preds.append(CatalogItem.fuel_type.ilike(f"%{ft}%"))
        if fuel_preds:
            query = query.filter(or_(*fuel_preds))
            if not any((normalize_fuel_type_label(ft) or ft) == FUEL_GROUP_HYBRID for ft in selected_fuel_types):
                query = query.filter(~hybrid_pred)
    if transmission_slugs:
        query = apply_catalog_transmission_filter(
            query,
            CatalogItem.transmission,
            raw_values=_distinct_values(db, CatalogItem.transmission),
            slugs=transmission_slugs,
        )
    if parsed_year_from is not None:
        query = query.filter(CatalogItem.year_from >= parsed_year_from)
    if parsed_year_to is not None:
        query = query.filter(CatalogItem.year_to <= parsed_year_to)
    if seats_7:
        query = query.filter(CatalogItem.has_7_seats.is_(True))
    return query


def _apply_hp_filter(query, *, max_hp: int = 160, exact_hp: bool = False):
    query = exclude_hidden_body_type(query, CatalogItem.body_type)
    if exact_hp:
        return query.filter(CatalogItem.engine_power_hp == max_hp)
    return query.filter(or_(CatalogItem.engine_power_hp.is_(None), CatalogItem.engine_power_hp <= max_hp))


def _apply_max_hp_filter(query, max_hp: int = 160):
    return _apply_hp_filter(query, max_hp=max_hp, exact_hp=False)


_HOME_STATS_CACHE: tuple[float, dict] | None = None
_HOME_POPULAR_MAKES_CACHE: tuple[float, list[dict]] | None = None
_CATALOG_MAKES_DEFAULT_CACHE: tuple[float, list[dict]] | None = None
_HOME_BLOCK_CACHE_TTL_SEC = 600.0


def _home_cache_get(cache: tuple[float, object] | None):
    if cache is None:
        return None
    expires_at, value = cache
    if time.monotonic() >= expires_at:
        return None
    return deepcopy(value)


def _home_cache_set(value):
    return (time.monotonic() + _HOME_BLOCK_CACHE_TTL_SEC, deepcopy(value))


def _catalog_query_has_make_filters(request: Request, *, exact_hp: bool, with_listings: bool) -> bool:
    if exact_hp or with_listings:
        return True
    q = request.query_params
    if any((q.get(key) or "").strip() for key in ("export_country", "year_from", "year_to", "seats_7")):
        return True
    if q.getlist("body_type") or q.getlist("fuel_type") or q.getlist("transmission"):
        return True
    return False


def _catalog_make_groups_from_query(query) -> list[dict]:
    """Aggregate filtered CatalogItem rows by make in SQL (avoids loading every row)."""
    item_count = func.count(CatalogItem.id)
    rows = (
        query.filter(CatalogItem.make.isnot(None))
        .with_entities(
            CatalogItem.make,
            item_count.label("item_count"),
            func.min(CatalogItem.id).label("first_id"),
            func.min(CatalogItem.year_from).label("year_from"),
            func.max(CatalogItem.year_to).label("year_to"),
        )
        .group_by(CatalogItem.make)
        .order_by(CatalogItem.make.asc())
        .all()
    )
    makes: list[dict] = []
    for make, count, first_id, year_from, year_to in rows:
        make_name = (make or "").strip()
        if not make_name:
            continue
        makes.append(
            {
                "make": make_name,
                "count": int(count or 0),
                "first_id": int(first_id) if first_id is not None else None,
                "year_from": year_from,
                "year_to": year_to,
            }
        )
    return makes


def _home_stats(db: Session) -> dict:
    global _HOME_STATS_CACHE
    cached = _home_cache_get(_HOME_STATS_CACHE)
    if cached is not None:
        return cached

    hp_filter = or_(CatalogItem.engine_power_hp.is_(None), CatalogItem.engine_power_hp <= 160)
    catalog_filters = (
        CatalogItem.source_site == "av.by",
        hp_filter,
        CatalogItem.hidden_from_catalog.is_(False),
    )
    catalog_items_count = (
        db.query(CatalogItem)
        .filter(*catalog_filters)
        .count()
    )
    catalog_makes_count = int(
        db.query(func.count(func.distinct(CatalogItem.make)))
        .filter(CatalogItem.make.isnot(None), *catalog_filters)
        .scalar()
        or 0
    )
    listings_query = exclude_hidden_body_type(
        db.query(CarListing).filter(CarListing.status == ListingStatus.published),
        CarListing.body_type,
    )
    listings_count = listings_query.count()
    year_min, year_max = _passable_year_bounds()
    passable_listings_count = listings_query.filter(
        CarListing.year.isnot(None),
        CarListing.year >= year_min,
        CarListing.year <= year_max,
    ).count()
    result = {
        "catalog_items_count": catalog_items_count,
        "catalog_makes_count": catalog_makes_count,
        "listings_count": listings_count,
        "passable_listings_count": passable_listings_count,
        "passable_year_from": year_min,
        "passable_year_to": year_max,
    }
    _HOME_STATS_CACHE = _home_cache_set(result)
    return result


def _home_popular_makes(db: Session, *, limit: int = 10) -> list[dict]:
    global _HOME_POPULAR_MAKES_CACHE
    cached = _home_cache_get(_HOME_POPULAR_MAKES_CACHE)
    if cached is not None:
        return cached[:limit]

    item_count = func.count(CatalogItem.id)
    rows = (
        apply_visible_catalog_filter(
            _apply_max_hp_filter(
                db.query(
                    CatalogItem.make,
                    item_count.label("item_count"),
                    func.min(CatalogItem.id).label("first_id"),
                )
            )
        )
        .filter(CatalogItem.make.isnot(None), CatalogItem.source_site == "av.by")
        .group_by(CatalogItem.make)
        .order_by(item_count.desc(), CatalogItem.make.asc())
        .limit(limit)
        .all()
    )
    makes: list[dict] = []
    for make, count, first_id in rows:
        make_name = (make or "").strip()
        if not make_name:
            continue
        makes.append(
            {
                "make": make_name,
                "count": int(count or 0),
                "first_id": int(first_id) if first_id is not None else None,
                "models_url": "/catalog/models?" + urlencode({"make": make_name}),
                "logo_url": _make_logo_url(make_name),
            }
        )
    _HOME_POPULAR_MAKES_CACHE = _home_cache_set(makes)
    return makes


def _listing_modification_names(db: Session, listings: list[CarListing]) -> dict[int, str]:
    catalog_items = resolve_catalog_items_for_listings(db, listings)
    names: dict[int, str] = {}
    for listing in listings:
        item = catalog_items.get(listing.id)
        if not item:
            continue
        mod_name = _modification_display_name(item)
        if mod_name:
            names[listing.id] = mod_name
    return names


def _home_latest_listings(db: Session, *, limit: int = 20) -> list[CarListing]:
    """Newest published BY listings that have at least one displayable photo."""
    fetch_limit = max(limit * 5, 50)
    candidates = (
        exclude_hidden_body_type(
            db.query(CarListing)
            .filter(
                CarListing.status == ListingStatus.published,
                _listings_market_source_predicate("by"),
                or_(
                    and_(CarListing.cover_photo_url.isnot(None), CarListing.cover_photo_url != ""),
                    CarListing.raw_photos.isnot(None),
                ),
            ),
            CarListing.body_type,
        )
        .order_by(desc(_listing_source_at_expr()), desc(CarListing.created_at), desc(CarListing.id))
        .limit(fetch_limit)
        .all()
    )
    with_photos: list[CarListing] = []
    for listing in candidates:
        if resolve_listing_gallery_urls(listing, verify_remote=False):
            with_photos.append(listing)
            if len(with_photos) >= limit:
                break
    return with_photos


def _home_popular_directions() -> list[dict]:
    return [
        {
            "label": "Авто из Беларуси",
            "url": "/by",
            "flag_key": "by",
            "flag_src": "/static/flags/by-wide.svg?v=20261002-05",
        },
        {
            "label": "Авто из Европы",
            "url": "/eu",
            "flag_key": "eu",
            "flag_src": "/static/flags/eu-wide.svg?v=20261002-05",
        },
        {
            "label": "Авто с европейских аукционов",
            "url": "/auctions",
            "flag_key": "eu-auctions",
            "flag_src": "/static/flags/eu-wide.svg?v=20261002-05",
        },
    ]


@router.get("/")
def home(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    featured_listings = home_featured_listings(db)
    context = _template_context(request, current_user, home_seo_meta(request))
    context.update(_home_stats(db))
    context["popular_makes"] = _home_popular_makes(db)
    context["popular_directions"] = _home_popular_directions()
    context["featured_listings"] = featured_listings
    context["listing_gallery_urls"] = resolve_listing_gallery_urls_map(featured_listings, limit=1)
    context["catalog_quick_links"] = _home_catalog_quick_links()
    context["blog_posts"] = list_published_blog_posts(db, limit=3)
    return templates.TemplateResponse(request, "index.html", context)


@router.get("/calculator")
def calculator_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    context = _template_context(request, current_user, calculator_seo_meta(site_base_url(request)))
    context["calculator_faq"] = CALCULATOR_FAQ
    makes = list_customs_catalog_makes(db)
    if not makes:
        makes = public_make_names(db)
    if not makes:
        vehicle_specs = list_customs_vehicle_specs(db, active_only=True)
        makes = sorted({row.make for row in vehicle_specs}, key=lambda m: m.lower())
    context["customs_makes"] = makes
    context["customs_vehicle_count"] = len(makes)
    return templates.TemplateResponse(request, "calculator.html", context)


@router.get("/design-preview")
def design_preview(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    latest_listings = _home_latest_listings(db)
    context = _template_context(request, current_user)
    context.update(_home_stats(db))
    context["popular_makes"] = _home_popular_makes(db)
    context["latest_listings"] = latest_listings
    context["listing_cover_urls"] = _resolve_listing_cover_urls(latest_listings, db)
    return templates.TemplateResponse(request, "design_preview.html", context)


@router.get("/robots.txt", include_in_schema=False)
def robots_txt(request: Request):
    base = site_base_url(request)
    return PlainTextResponse(build_robots_txt(base), media_type="text/plain; charset=utf-8")


@router.get("/yandex_{code}.html", include_in_schema=False)
def yandex_webmaster_verification(code: str):
    path = VERIFICATION_DIR / f"yandex_{code}.html"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Not found")
    return HTMLResponse(path.read_text(encoding="utf-8"), media_type="text/html; charset=utf-8")


_SITEMAP_CACHE_HEADERS = {"Cache-Control": "public, max-age=3600"}


@router.get("/sitemap.xml", include_in_schema=False)
def sitemap_xml(request: Request, db: Session = Depends(get_db)):
    """Sitemap index pointing at split urlset files (≤40k URLs each)."""
    base = site_base_url(request)
    parts = build_sitemap_parts(db, base)
    index_parts = [(slug, sitemap_part_lastmod(entries)) for slug, entries in parts]
    xml = render_sitemap_index(base, index_parts)
    return Response(content=xml, media_type="application/xml; charset=utf-8", headers=_SITEMAP_CACHE_HEADERS)


@router.get("/sitemap-{slug}.xml", include_in_schema=False)
def sitemap_part_xml(slug: str, request: Request, db: Session = Depends(get_db)):
    if not re.fullmatch(r"[a-z]+(?:-\d+)?", slug or ""):
        raise HTTPException(status_code=404, detail="Not found")
    base = site_base_url(request)
    parts = {name: entries for name, entries in build_sitemap_parts(db, base)}
    entries = parts.get(slug)
    if entries is None:
        raise HTTPException(status_code=404, detail="Not found")
    xml = render_sitemap_xml(entries)
    return Response(content=xml, media_type="application/xml; charset=utf-8", headers=_SITEMAP_CACHE_HEADERS)

@router.get("/listings/auctions")
def listings_coming_soon_page():
    return RedirectResponse(url="/auctions", status_code=302)


@router.get("/listings/lt", include_in_schema=False)
@router.get("/listings/ee", include_in_schema=False)
@router.get("/listings/de", include_in_schema=False)
def listings_europe_country_redirect():
    """Legacy country tabs → unified Europe feed."""
    return RedirectResponse(url="/eu", status_code=301)


@router.get("/listings/eu", include_in_schema=False)
def listings_eu_legacy_redirect(request: Request):
    """Old Europe feed URL → /eu."""
    qs = request.url.query
    return RedirectResponse(url="/eu" + (f"?{qs}" if qs else ""), status_code=301)


@router.get("/by")
def belarus_landing_page(request: Request, db: Session = Depends(get_db)):
    """Public Belarus landing (consultation / import-date / lead capture)."""
    current_user = _resolve_user_from_request(request, db)
    seo = belarus_seo_meta(site_base_url(request))
    context = _template_context(request, current_user, seo)
    context["belarus_faq"] = BELARUS_FAQ
    return templates.TemplateResponse(request, "belarus_landing.html", context)


@router.get("/listings")
@router.get("/eu")
def listings_page(
    request: Request,
    year_from: str | None = Query(default=None),
    year_to: str | None = Query(default=None),
    catalog_item_id: int | None = Query(default=None),
    passable: bool = Query(default=False),
    hide_skoda: bool = Query(default=False),
    rf_passable: str | None = Query(default=None),
    import_over_10m: str | None = Query(default=None),
    freshness: str = Query(default="all"),
    sort: str = Query(default="newest"),
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
):
    path = request.url.path.rstrip("/")
    if path == "/eu" or path.endswith("/listings/eu"):
        listings_market = "eu"
        listings_base_path = "/eu"
    else:
        listings_market = "by"
        listings_base_path = "/listings"
    current_user = _resolve_user_from_request(request, db)
    is_admin = _is_admin_user(current_user)
    # Guests: public Belarus page lives at /by (keep old /listings bookmarks working).
    if listings_market == "by" and not is_admin:
        return RedirectResponse(url="/by", status_code=301)

    is_authenticated = current_user is not None
    import_age_selection = parse_import_age_filters(False, False)
    if listings_market == "by" and is_authenticated:
        import_age_selection = parse_import_age_filters(
            _parse_vin_check_bool_param(rf_passable),
            _parse_vin_check_bool_param(import_over_10m),
        )
    vehicle_rows = _parse_vehicle_filter_rows(request.query_params, make_key="brand", model_key="model", generation_key="generation")
    parsed_year_from = _parse_optional_year(year_from)
    parsed_year_to = _parse_optional_year(year_to)
    parsed_mileage_from = _parse_optional_mileage(request.query_params.get("mileage_from"))
    parsed_mileage_to = _parse_optional_mileage(request.query_params.get("mileage_to"))
    parsed_volume_from, parsed_volume_to = _normalize_volume_range(
        _parse_optional_float(request.query_params.get("volume_from")),
        _parse_optional_float(request.query_params.get("volume_to")),
    )
    body_types, fuel_types = _parse_listings_body_fuel_filters(
        request.query_params,
        listings_market=listings_market,
    )
    transmission_slugs = parse_transmission_filter_values(
        request.query_params.getlist("transmission") or request.query_params.getlist("transmission_type")
    )
    tech_hp = _parse_optional_int(request.query_params.get("hp") or request.query_params.get("engine_power_hp"))
    tech_volume = _parse_optional_float(
        request.query_params.get("volume") or request.query_params.get("engine_capacity_l")
    )
    tech_drive = (request.query_params.get("drive") or request.query_params.get("drive_type") or "").strip()
    location_regions, location_cities = parse_location_filter_values(
        request.query_params.getlist("region"),
        request.query_params.getlist("city"),
    )
    if listings_market == "eu":
        location_regions, location_cities = parse_europe_location_filter_values(
            request.query_params.getlist("region"),
            request.query_params.getlist("city"),
        )
    price_range = parse_listing_price_range(request.query_params.get("price_range"))
    query = exclude_hidden_body_type(db.query(CarListing), CarListing.body_type)
    query = exclude_excluded_brands(query, CarListing.brand)
    query = exclude_excluded_models(query, CarListing.model, CarListing.title)
    if not is_admin:
        query = query.filter(CarListing.status == ListingStatus.published)
    if listings_market == "eu":
        from app.eu_listing_check import public_eu_listing_predicate

        query = query.filter(
            _listings_market_source_predicate("eu"),
            public_eu_listing_predicate(),
        )
        if hide_skoda:
            query = query.filter(
                ~CarListing.brand.ilike("skoda%"),
                ~CarListing.brand.ilike("škoda%"),
            )
    else:
        query = query.filter(_listings_market_source_predicate("by"))

    catalog_item_filter = db.get(CatalogItem, catalog_item_id) if catalog_item_id else None
    if catalog_item_filter:
        # Enrich missing vehicle/tech query params from the selected modification.
        if not any(row.get("make") or row.get("model") or row.get("generation") for row in vehicle_rows):
            vehicle_rows = [
                {
                    "make": (catalog_item_filter.make or "").strip(),
                    "model": _canonical_model_name(catalog_item_filter.model),
                    "generation": (catalog_item_filter.generation or "").strip(),
                }
            ]
        if parsed_year_from is None:
            parsed_year_from = catalog_item_filter.year_from
        if parsed_year_to is None:
            parsed_year_to = catalog_item_filter.year_to
        if tech_hp is None:
            tech_hp = catalog_item_filter.engine_power_hp
        if tech_volume is None and catalog_item_filter.engine_volume_l is not None:
            tech_volume = float(catalog_item_filter.engine_volume_l)
        if not fuel_types:
            mod_fuel = _modification_attrs(catalog_item_filter).get("fuel") or ""
            if mod_fuel and mod_fuel != "—":
                fuel_types = _parse_multi_catalog_filter_values([mod_fuel], normalize_fuel_type_label)
        if not transmission_slugs:
            gearbox = _modification_attrs(catalog_item_filter).get("gearbox") or catalog_item_filter.transmission
            slug = classify_transmission_slug(gearbox)
            if slug:
                transmission_slugs = [slug]
        if not tech_drive:
            drive_label = _modification_attrs(catalog_item_filter).get("drive") or ""
            if drive_label and drive_label != "—":
                tech_drive = drive_label

    match_conditions = []
    if catalog_item_filter:
        linked_ids = _listing_ids_for_catalog_item(db, catalog_item_filter, published_only=not is_admin)
        if linked_ids:
            match_conditions.append(CarListing.id.in_(linked_ids))

    active_vehicle = next(
        (row for row in vehicle_rows if row.get("make") or row.get("model") or row.get("generation")),
        None,
    )
    has_modification_tech = bool(tech_hp or tech_volume or fuel_types or transmission_slugs or tech_drive)
    if catalog_item_filter or has_modification_tech:
        # Years + tech criteria define the modification; generation labels often differ on listings.
        spec_pred = _listing_modification_spec_predicate(
            db,
            brand=(active_vehicle or {}).get("make") or None,
            model=(active_vehicle or {}).get("model") or None,
            generation=None,
            year_from=parsed_year_from,
            year_to=parsed_year_to,
            hp=tech_hp,
            volume=tech_volume,
            fuel_types=fuel_types,
            transmission_slugs=transmission_slugs,
            drive=tech_drive or None,
            published_only=not is_admin,
        )
        if spec_pred is not None:
            match_conditions.append(spec_pred)

    if match_conditions:
        query = query.filter(or_(*match_conditions))
    else:
        query = _apply_listing_vehicle_rows_filter(query, vehicle_rows)
    available_listing_cities = set(
        _distinct_listing_values(
            db,
            CarListing.city,
            published_only=not is_admin,
            listings_market=listings_market,
        )
    )
    if listings_market == "eu":
        query = apply_europe_location_filter(
            query,
            CarListing.source,
            region_slugs=location_regions,
        )
    else:
        query = apply_listings_location_filter(
            query,
            CarListing.city,
            region_slugs=location_regions,
            city_names=location_cities,
            available_cities=available_listing_cities,
        )
    # Characteristic sidebar filters still apply on top unless already used as modification tech.
    # Body type / location / price stay as usual; fuel/transmission already in modification match.
    if not (catalog_item_filter or has_modification_tech):
        query = _apply_listings_characteristic_filters(
            query,
            db,
            body_types=body_types,
            fuel_types=fuel_types,
            transmission_slugs=transmission_slugs,
            published_only=not is_admin,
            listings_market=listings_market,
        )
    else:
        query = _apply_listings_characteristic_filters(
            query,
            db,
            body_types=body_types,
            fuel_types=[],
            transmission_slugs=[],
            published_only=not is_admin,
            listings_market=listings_market,
        )
    if not (catalog_item_filter or has_modification_tech):
        if parsed_year_from is not None:
            query = query.filter(CarListing.year >= parsed_year_from)
        if parsed_year_to is not None:
            query = query.filter(CarListing.year <= parsed_year_to)
    if parsed_mileage_from is not None:
        query = query.filter(CarListing.mileage >= parsed_mileage_from)
    if parsed_mileage_to is not None:
        query = query.filter(CarListing.mileage <= parsed_mileage_to)
    if parsed_volume_from is not None or parsed_volume_to is not None:
        query = query.filter(CarListing.engine_capacity_l.isnot(None))
        if parsed_volume_from is not None:
            query = query.filter(CarListing.engine_capacity_l >= parsed_volume_from)
        if parsed_volume_to is not None:
            query = query.filter(CarListing.engine_capacity_l <= parsed_volume_to)
    query = apply_listings_price_range_filter(query, price_range)
    # BY / legacy: calendar-year passable band. EU uses first-registration age window below.
    if passable and listings_market != "eu":
        year_min, year_max = _passable_year_bounds()
        query = query.filter(CarListing.year >= year_min, CarListing.year <= year_max)
    query = _apply_freshness_filter(query, freshness)

    if sort == "price_asc":
        query = query.order_by(CarListing.price.asc(), desc(_listing_source_at_expr()), desc(CarListing.id))
    elif sort == "price_desc":
        query = query.order_by(CarListing.price.desc(), desc(_listing_source_at_expr()), desc(CarListing.id))
    elif sort == "year_desc":
        query = query.order_by(CarListing.year.desc(), desc(_listing_source_at_expr()), desc(CarListing.id))
    elif sort == "year_asc":
        query = query.order_by(CarListing.year.asc(), desc(_listing_source_at_expr()), desc(CarListing.id))
    else:
        query = query.order_by(desc(_listing_source_at_expr()), desc(CarListing.created_at), desc(CarListing.id))

    total = query.count()
    page_size = LISTINGS_PAGE_SIZE
    offset = (page - 1) * page_size
    if import_age_selection.active:
        listings, total = paginate_query_with_import_age(
            db,
            query,
            selection=import_age_selection,
            page=page,
            page_size=page_size,
        )
        offset = (page - 1) * page_size
    elif passable and listings_market == "eu":
        listings, total = paginate_query_with_passable_age(
            query,
            page=page,
            page_size=page_size,
        )
        offset = (page - 1) * page_size
    else:
        listings = query.offset(offset).limit(page_size).all()
    context = _template_context(request, current_user)
    context["listings"] = listings
    context["listing_cover_urls"] = _resolve_listing_cover_urls(listings, db)
    context["listing_gallery_urls"] = resolve_listing_gallery_urls_map(listings, limit=5)
    context["listing_catalog_items"] = resolve_catalog_items_for_listings(db, listings)
    context["total"] = total
    context["page"] = page
    context["total_pages"] = max(1, (total + page_size - 1) // page_size) if total else 1
    context["has_prev"] = page > 1 and total > 0
    context["has_next"] = offset + len(listings) < total
    context["listings_filters"] = _listings_filters_payload(
        request,
        db,
        published_only=not is_admin,
        listings_market=listings_market,
    )
    context["catalog_item_filter"] = catalog_item_filter
    context["listings_market"] = listings_market
    context["listings_base_path"] = listings_base_path
    context["show_import_age_filters"] = listings_market == "by" and is_authenticated
    context["import_age_rf_passable"] = import_age_selection.rf_passable
    context["import_age_over_10m"] = import_age_selection.months_10_12
    query_params: list[tuple[str, str]] = []
    if catalog_item_id:
        query_params.append(("catalog_item_id", str(catalog_item_id)))
    if tech_hp is not None:
        query_params.append(("hp", str(tech_hp)))
    if tech_volume is not None:
        query_params.append(("volume", _format_volume_query_value(tech_volume)))
    if tech_drive:
        query_params.append(("drive", tech_drive))
    for val in location_regions:
        query_params.append(("region", val))
    for val in location_cities:
        query_params.append(("city", val))
    for val in body_types:
        query_params.append(("body_type", val))
    for val in fuel_types:
        query_params.append(("engine_type", val))
    for slug in transmission_slugs:
        query_params.append(("transmission", slug))
    if parsed_year_from is not None:
        query_params.append(("year_from", str(parsed_year_from)))
    if parsed_year_to is not None:
        query_params.append(("year_to", str(parsed_year_to)))
    if parsed_mileage_from is not None:
        query_params.append(("mileage_from", str(parsed_mileage_from)))
    if parsed_mileage_to is not None:
        query_params.append(("mileage_to", str(parsed_mileage_to)))
    if parsed_volume_from is not None:
        query_params.append(("volume_from", _format_volume_query_value(parsed_volume_from)))
    if parsed_volume_to is not None:
        query_params.append(("volume_to", _format_volume_query_value(parsed_volume_to)))
    if price_range:
        query_params.append(("price_range", price_range))
    if passable:
        query_params.append(("passable", "1"))
    if hide_skoda and listings_market == "eu":
        query_params.append(("hide_skoda", "1"))
    if import_age_selection.rf_passable:
        query_params.append(("rf_passable", "1"))
    if import_age_selection.months_10_12:
        query_params.append(("import_over_10m", "1"))
    if freshness and freshness != "all":
        query_params.append(("freshness", freshness))
    if sort and sort != "newest":
        query_params.append(("sort", sort))

    def build_page_url(page_num: int) -> str:
        pairs = _vehicle_rows_to_query_pairs(vehicle_rows, make_key="brand", model_key="model", generation_key="generation")
        pairs.extend(query_params)
        pairs.append(("page", str(page_num)))
        return listings_base_path + "?" + urlencode(pairs)

    context["prev_url"] = build_page_url(page - 1) if context["has_prev"] else None
    context["next_url"] = build_page_url(page + 1) if context["has_next"] else None
    context["listing_customs_map"] = build_listing_customs_map(db, listings) if listings else {}

    brand = None
    model = None
    if len(vehicle_rows) == 1:
        brand = (vehicle_rows[0].get("make") or "").strip() or None
        model = (vehicle_rows[0].get("model") or "").strip() or None
    elif len(vehicle_rows) > 1:
        brand = "__multi__"
    noisy_filters = bool(
        catalog_item_id
        or body_types
        or fuel_types
        or transmission_slugs
        or parsed_year_from is not None
        or parsed_year_to is not None
        or parsed_mileage_from is not None
        or parsed_mileage_to is not None
        or price_range
        or passable
        or (hide_skoda and listings_market == "eu")
        or import_age_selection.active
        or (freshness and freshness != "all")
        or (sort and sort != "newest")
        or brand == "__multi__"
        or any((row.get("generation") or "").strip() for row in vehicle_rows)
        or location_regions
        or len(location_cities) > 1
        or (
            len(location_cities) == 1
            and location_cities[0] not in INDEXABLE_CITIES
            and not brand
        )
    )
    seo_city = None
    if not location_regions and len(location_cities) == 1:
        seo_city = location_cities[0]
    seo_brand = None if brand == "__multi__" else brand
    if listings_market == "eu":
        eu_noisy = bool(noisy_filters or brand == "__multi__")
        seo = build_seo_context(
            request,
            europe_feed_seo_meta(site_base_url(request), page=page, noisy=eu_noisy),
        )
        context["eu_show_intro"] = page == 1 and not eu_noisy
        context["europe_faq"] = EUROPE_FAQ
    else:
        seo = build_seo_context(
            request,
            listings_feed_seo_meta(
                city=seo_city,
                brand=seo_brand,
                model=model if seo_brand else None,
                page=page,
                total=total,
                noisy_filters=noisy_filters or (brand == "__multi__"),
            ),
        )
    context.update(seo)
    return templates.TemplateResponse(request, "listings.html", context)


@router.get("/listings/{listing_id}")
def listing_item(request: Request, listing_id: int, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    is_admin = _is_admin_user(current_user)
    listing = db.query(CarListing).filter(CarListing.id == listing_id).first()
    if listing and listing.status != ListingStatus.published:
        if not is_admin:
            listing = None
    # Belarus/av.by detail pages are admin-only (public teaser goes to av.by via modal).
    if listing and _listing_is_belarus_source(listing) and not is_admin:
        if current_user is None:
            next_path = f"/listings/{listing_id}"
            return RedirectResponse(url=f"/login?next={quote(next_path, safe='')}", status_code=302)
        listing = None
    seo = None
    if listing:
        cover_urls = _resolve_listing_cover_urls([listing], db)
        seo = listing_seo_meta(
            listing,
            cover_url=cover_urls.get(listing.id),
            base=site_base_url(request),
        )
    else:
        seo = SeoMeta(
            title="Объявление не найдено — Auto160",
            description="Объявление не найдено или снято с публикации.",
            path=f"/listings/{listing_id}",
            noindex=True,
        )
    context = _template_context(request, current_user, seo)
    context["listing"] = listing
    context["brand_listings_url"] = None
    context["model_listings_url"] = None
    context["generation_listings_url"] = None
    context["modification_listings_url"] = None
    context["show_listing_contact_cta"] = True
    if listing:
        catalog_items = resolve_catalog_items_for_listings(db, [listing])
        catalog_item = catalog_items.get(listing.id)
        context["catalog_item"] = catalog_item
        context["gallery_urls"] = resolve_listing_gallery_urls(listing)
        brand = (listing.brand or "").strip()
        model = _canonical_model_name(listing.model) or (listing.model or "").strip()
        generation = (listing.generation or "").strip()
        if brand:
            context["brand_listings_url"] = _build_listings_url(brand=brand)
        if brand and model:
            context["model_listings_url"] = _build_listings_url(brand=brand, model=model)
        if catalog_item:
            context["generation_listings_url"] = _generation_listings_url(db, catalog_item)
            context["modification_listings_url"] = _modification_listings_url(catalog_item)
        if not context["generation_listings_url"] and brand and model and generation:
            context["generation_listings_url"] = _build_listings_url(
                brand=brand,
                model=model,
                generation=generation,
            )
    else:
        context["catalog_item"] = None
        context["gallery_urls"] = []
    context["listing_customs"] = get_listing_customs_summary(db, listing) if listing else None
    status_code = 200 if listing else 404
    return templates.TemplateResponse(
        request, "listing_detail.html", context, status_code=status_code
    )


@router.get("/inspection")
def vin_inspection_page(
    request: Request,
    vin: str | None = Query(default=None),
    q: str | None = Query(default=None),
    listing_id: int | None = Query(default=None),
    refresh: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    account: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    has_query = bool((vin or "").strip() or (q or "").strip() or listing_id is not None or refresh)
    seo = inspection_seo_meta(site_base_url(request), has_query=has_query)
    context = _template_context(request, current_user, seo)
    context["inspection_faq"] = INSPECTION_FAQ
    listing = None
    is_admin = _is_admin_user(current_user)
    if listing_id is not None:
        listing = db.query(CarListing).filter(CarListing.id == listing_id).first()
        if listing and listing.status != ListingStatus.published and not is_admin:
            listing = None
        if listing and _listing_is_belarus_source(listing) and not is_admin:
            listing = None

    initial_query = (q or vin or "").strip()
    if not initial_query and listing is not None:
        if listing.source_url:
            initial_query = listing.source_url.strip()
        elif is_admin and listing.vin:
            initial_query = listing.vin.strip().upper()

    context["listing"] = listing
    context["vin"] = initial_query
    context["initial_query"] = initial_query
    context["vin_error"] = None
    context["vin_report"] = None
    context["customs_result"] = None
    context["inspection_messengers"] = [
        item for item in header_messenger_links() if item.get("url") and item.get("url") != "#"
    ]

    _populate_manual_vin_check_context(
        context=context,
        db=db,
        current_user=current_user,
        page=page,
        account=account,
        base_path="/inspection",
        is_admin=is_admin,
    )

    return templates.TemplateResponse(request, "inspection.html", context)


@router.get("/catalog")
def catalog(
    request: Request,
    db: Session = Depends(get_db),
):
    global _CATALOG_MAKES_DEFAULT_CACHE
    current_user = _resolve_user_from_request(request, db)
    query, exact_hp, with_listings = _catalog_items_base_query(db, request, current_user)
    listing_pairs = _published_listing_make_models(db) if with_listings else None
    use_default_cache = (
        not _is_admin_user(current_user)
        and not _catalog_query_has_make_filters(request, exact_hp=exact_hp, with_listings=with_listings)
    )
    makes: list[dict] | None = _home_cache_get(_CATALOG_MAKES_DEFAULT_CACHE) if use_default_cache else None
    if makes is None:
        makes = _catalog_make_groups_from_query(query)
        if listing_pairs is not None:
            makes = [
                make_row
                for make_row in makes
                if any(pair[0] == normalize_match_text(make_row["make"]) for pair in listing_pairs)
            ]
        if use_default_cache:
            _CATALOG_MAKES_DEFAULT_CACHE = _home_cache_set(makes)

    filter_pairs = _catalog_filter_query_pairs(request, exclude=_CATALOG_NAV_EXCLUDE)
    for make_row in makes:
        make_row["models_url"] = _build_catalog_filtered_url(
            "/catalog/models",
            [("make", make_row["make"]), *filter_pairs],
        )
        make_row["logo_url"] = _make_logo_url(make_row["make"])

    context = _template_context(request, current_user)
    context["makes"] = makes
    context["total"] = len(makes)
    context["catalog_filters_action"] = "/catalog"
    context["filters_reset_url"] = "/catalog"
    context["switch_to_models_url"] = _build_catalog_filtered_url(
        "/catalog/models",
        _catalog_filter_query_pairs(request, exclude=_CATALOG_NAV_EXCLUDE),
    )
    context["catalog_filter_query"] = urlencode(
        _catalog_filter_query_pairs(request, exclude=_CATALOG_NAV_EXCLUDE)
    )
    context["catalog_sidebar"] = _catalog_sidebar_payload(request, db, current_user)
    return templates.TemplateResponse(request, "catalog.html", context)


@router.get("/catalog/models")
def catalog_models(
    request: Request,
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    selected_makes = [m.strip() for m in request.query_params.getlist("make") if m.strip()]
    make = selected_makes[0] if len(selected_makes) == 1 else None
    query, exact_hp, with_listings = _catalog_items_base_query(db, request, current_user)
    listing_pairs = _published_listing_make_models(db) if with_listings else None
    query = query.filter(CatalogItem.model.isnot(None))
    if selected_makes:
        query = query.filter(CatalogItem.make.in_(selected_makes))
    rows = query.order_by(CatalogItem.make.asc(), CatalogItem.model.asc(), CatalogItem.created_at.desc()).all()
    grouped: dict[str, dict] = {}
    for item in rows:
        make_name = (item.make or "").strip()
        if not make_name:
            continue
        canonical_model = _canonical_model_name(item.model)
        if not canonical_model:
            continue
        group_key = f"{make_name}|||{canonical_model}"
        if group_key not in grouped:
            grouped[group_key] = {
                "make": make_name,
                "model": canonical_model,
                "count": 0,
                "first_id": item.id,
                "year_from": item.year_from,
                "year_to": item.year_to,
                "generations": set(),
                "generation_cards": {},
            }
        grouped[group_key]["count"] += 1
        if item.generation:
            grouped[group_key]["generations"].add(item.generation)
            generation_key = item.generation
            cards = grouped[group_key]["generation_cards"]
            if generation_key not in cards:
                cards[generation_key] = {
                    "generation": generation_key,
                    "count": 0,
                    "first_id": item.id,
                    "year_from": item.year_from,
                    "year_to": item.year_to,
                    "make": make_name,
                    "model": canonical_model,
                    "rating": None,
                }
            cards[generation_key]["count"] += 1
            _apply_group_rating(cards[generation_key], item)
            if cards[generation_key]["year_from"] is None or (
                item.year_from is not None and item.year_from < cards[generation_key]["year_from"]
            ):
                cards[generation_key]["year_from"] = item.year_from
            if cards[generation_key]["year_to"] is None or (
                item.year_to is not None and item.year_to > cards[generation_key]["year_to"]
            ):
                cards[generation_key]["year_to"] = item.year_to
        if grouped[group_key]["year_from"] is None or (
            item.year_from is not None and item.year_from < grouped[group_key]["year_from"]
        ):
            grouped[group_key]["year_from"] = item.year_from
        if grouped[group_key]["year_to"] is None or (
            item.year_to is not None and item.year_to > grouped[group_key]["year_to"]
        ):
            grouped[group_key]["year_to"] = item.year_to

    models = sorted(grouped.values(), key=lambda m: (m["make"], m["model"]))
    if listing_pairs is not None:
        models = [
            model_row
            for model_row in models
            if (normalize_match_text(model_row["make"]), _canonical_model_name(model_row["model"])) in listing_pairs
        ]
    filter_pairs = _catalog_filter_query_pairs(request, exclude=_CATALOG_NAV_EXCLUDE)
    generation_preview_ids: list[int] = []
    show_by_listing_links = _is_admin_user(current_user)
    for model_item in models:
        model_item["generation_count"] = len(model_item["generations"])
        gen_pairs = [
            ("make", model_item["make"]),
            ("model", model_item["model"]),
            *filter_pairs,
        ]
        model_item["generations_url"] = _build_catalog_filtered_url("/catalog/generations", gen_pairs)
        model_item["listings_url"] = (
            _build_listings_url(
                brand=model_item["make"],
                model=model_item["model"],
                year_from=model_item.get("year_from"),
                year_to=model_item.get("year_to"),
            )
            if show_by_listing_links
            else None
        )
        generation_cards = list(model_item["generation_cards"].values())
        generation_cards.sort(key=lambda g: (g["count"], g["year_to"] or 0, g["year_from"] or 0), reverse=True)
        for generation_card in generation_cards:
            params = [
                ("make", generation_card["make"]),
                ("model", generation_card["model"]),
                ("generation", generation_card["generation"]),
                *filter_pairs,
            ]
            generation_card["mods_url"] = _build_catalog_filtered_url("/catalog/modifications", params)
        model_item["generation_previews"] = generation_cards[:3]
        generation_preview_ids.extend([g["first_id"] for g in model_item["generation_previews"]])

    context = _template_context(
        request,
        current_user,
        catalog_models_seo_meta(make, total=len(models)),
    )
    if exact_hp or with_listings or _query_flag(request.query_params.get("seats_7")) or not make:
        context["seo_noindex"] = True
    context["make"] = make
    context["selected_makes"] = selected_makes
    context["models"] = models
    context["cover_urls"] = _build_cover_url_map([item["first_id"] for item in models], db)
    context["generation_cover_urls"] = _build_cover_url_map(generation_preview_ids, db)
    context["total"] = len(models)
    context["catalog_filters_action"] = _build_catalog_filtered_url(
        "/catalog/models",
        _catalog_filter_query_pairs(request, exclude=frozenset({"model", "generation"})),
    )
    context["filters_reset_url"] = _build_catalog_filtered_url(
        "/catalog/models",
        [("make", make_name) for make_name in selected_makes],
    )
    context["switch_to_makes_url"] = _build_catalog_filtered_url(
        "/catalog",
        _catalog_filter_query_pairs(request, exclude=_CATALOG_NAV_EXCLUDE),
    )
    context["preserve_makes"] = selected_makes
    context["catalog_sidebar"] = _catalog_sidebar_payload(request, db, current_user)
    return templates.TemplateResponse(request, "catalog_models.html", context)


@router.get("/catalog/generations")
def catalog_generations(
    request: Request,
    make: str | None = Query(default=None),
    model: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    canonical_model = _canonical_model_name(model) if model else ""
    query, exact_hp, with_listings = _catalog_items_base_query(db, request, current_user)
    listing_pairs = _published_listing_make_models(db) if with_listings else None
    if make:
        query = query.filter(CatalogItem.make == make)
    if canonical_model:
        query = query.filter(CatalogItem.model == canonical_model)
    rows = query.order_by(CatalogItem.make.asc(), CatalogItem.model.asc(), CatalogItem.year_from.desc()).all()
    grouped: dict[str, dict] = {}
    for item in rows:
        make_name = (item.make or "").strip()
        model_name = _canonical_model_name(item.model)
        if not make_name or not model_name:
            continue
        generation_name = item.generation or "Без поколения"
        group_key = f"{make_name}|||{model_name}|||{generation_name}"
        if group_key not in grouped:
            grouped[group_key] = {
                "make": make_name,
                "model": model_name,
                "generation": generation_name,
                "count": 0,
                "first_id": item.id,
                "year_from": item.year_from,
                "year_to": item.year_to,
                "rating": None,
            }
        grouped[group_key]["count"] += 1
        _apply_group_rating(grouped[group_key], item)
        if grouped[group_key]["year_from"] is None or (
            item.year_from is not None and item.year_from < grouped[group_key]["year_from"]
        ):
            grouped[group_key]["year_from"] = item.year_from
        if grouped[group_key]["year_to"] is None or (
            item.year_to is not None and item.year_to > grouped[group_key]["year_to"]
        ):
            grouped[group_key]["year_to"] = item.year_to

    generations = sorted(
        grouped.values(),
        key=lambda g: (g["make"], g["model"], -(g["year_from"] or 0), g["generation"]),
    )
    if listing_pairs is not None:
        generations = [
            generation_row
            for generation_row in generations
            if (
                normalize_match_text(generation_row["make"]),
                _canonical_model_name(generation_row["model"]),
            )
            in listing_pairs
        ]
    filter_pairs = _catalog_filter_query_pairs(request, exclude=_CATALOG_NAV_EXCLUDE)
    show_by_listing_links = _is_admin_user(current_user)
    for generation_item in generations:
        params = [
            ("make", generation_item["make"]),
            ("model", generation_item["model"]),
            *filter_pairs,
        ]
        if generation_item["generation"] != "Без поколения":
            params.append(("generation", generation_item["generation"]))
        generation_item["mods_url"] = _build_catalog_filtered_url("/catalog/modifications", params)
        generation_item["listings_url"] = (
            _build_listings_url(
                brand=generation_item["make"],
                model=generation_item["model"],
                year_from=generation_item.get("year_from"),
                year_to=generation_item.get("year_to"),
            )
            if show_by_listing_links
            else None
        )

    context = _template_context(
        request,
        current_user,
        catalog_generations_seo_meta(make, canonical_model or None, total=len(generations)),
    )
    if exact_hp or with_listings or _query_flag(request.query_params.get("seats_7")) or not (make and canonical_model):
        context["seo_noindex"] = True
    context["make"] = make
    context["model"] = canonical_model
    context["generations"] = generations
    context["cover_urls"] = _build_cover_url_map([item["first_id"] for item in generations], db)
    context["total"] = len(generations)
    context["back_to_models_url"] = _build_catalog_filtered_url(
        "/catalog/models",
        [("make", make), *_catalog_filter_query_pairs(request, exclude=frozenset({"model", "generation"}))],
    ) if make else _build_catalog_filtered_url(
        "/catalog/models",
        _catalog_filter_query_pairs(request, exclude=frozenset({"model", "generation"})),
    )
    reset_pairs: list[tuple[str, str]] = []
    if make:
        reset_pairs.append(("make", make))
    if canonical_model:
        reset_pairs.append(("model", canonical_model))
    context["catalog_filters_action"] = _build_catalog_filtered_url(
        "/catalog/generations",
        _catalog_filter_query_pairs(request, exclude=frozenset({"generation"})),
    )
    context["filters_reset_url"] = _build_catalog_filtered_url("/catalog/generations", reset_pairs)
    context["preserve_makes"] = [make] if make else []
    context["preserve_model"] = canonical_model or ""
    context["catalog_sidebar"] = _catalog_sidebar_payload(request, db, current_user)
    return templates.TemplateResponse(request, "catalog_generations.html", context)


@router.get("/catalog/modifications")
def catalog_modifications(
    request: Request,
    export_country: str | None = Query(default=None),
    year_from: str | None = Query(default=None),
    year_to: str | None = Query(default=None),
    exact_hp: bool = Query(default=False),
    sort: str = Query(default="year_desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    exact_hp = _catalog_admin_exact_hp(request, current_user)
    with_listings = _query_flag(request.query_params.get("with_listings"))
    seats_7 = _query_flag(request.query_params.get("seats_7"))
    vehicle_rows = _parse_vehicle_filter_rows(request.query_params)
    primary_row = vehicle_rows[0] if vehicle_rows else {"make": "", "model": "", "generation": ""}
    make = primary_row.get("make") or None
    model = primary_row.get("model") or None
    generation = primary_row.get("generation") or None
    parsed_year_from = _parse_optional_year(request.query_params.get("year_from"))
    parsed_year_to = _parse_optional_year(request.query_params.get("year_to"))
    body_types = _parse_multi_catalog_filter_values(
        request.query_params.getlist("body_type"),
        normalize_body_type_label,
    )
    fuel_types = _parse_multi_catalog_filter_values(
        request.query_params.getlist("fuel_type"),
        normalize_fuel_type_label,
    )
    transmission_slugs = parse_transmission_filter_values(request.query_params.getlist("transmission"))
    include_hidden = _is_admin_user(current_user)
    query = db.query(CatalogItem).filter(CatalogItem.source_site == "av.by")
    query = apply_visible_catalog_filter(query, include_hidden=include_hidden)
    query = _apply_hp_filter(query, exact_hp=exact_hp)
    query = _apply_catalog_item_filters(
        query=query,
        db=db,
        vehicle_rows=vehicle_rows,
        body_types=body_types,
        export_country=export_country,
        fuel_types=fuel_types,
        transmission_slugs=transmission_slugs,
        parsed_year_from=parsed_year_from,
        parsed_year_to=parsed_year_to,
        seats_7=seats_7,
    )

    avby_first = case((CatalogItem.source_site == "av.by", 0), else_=1)
    if sort == "price_asc":
        query = query.order_by(avby_first, CatalogItem.min_price_rub.asc(), CatalogItem.created_at.desc())
    elif sort == "price_desc":
        query = query.order_by(avby_first, CatalogItem.min_price_rub.desc(), CatalogItem.created_at.desc())
    elif sort == "year_asc":
        query = query.order_by(avby_first, CatalogItem.year_from.asc(), CatalogItem.created_at.desc())
    elif sort == "year_desc":
        query = query.order_by(avby_first, CatalogItem.year_from.desc(), CatalogItem.created_at.desc())
    else:
        query = query.order_by(avby_first, desc(CatalogItem.created_at))

    deduped_items = _dedupe_modifications(query.all())
    if with_listings:
        linked_ids, listing_pairs = _published_listing_catalog_scope(db)
        deduped_items = [
            item
            for item in deduped_items
            if _catalog_item_has_published_listing(item, linked_ids, listing_pairs)
        ]
    total = len(deduped_items)
    generation_rating = next((item.rating for item in deduped_items if item.rating is not None), None)
    offset = (page - 1) * page_size
    items = deduped_items[offset : offset + page_size]
    extra_filters = bool(
        body_types
        or export_country
        or fuel_types
        or transmission_slugs
        or parsed_year_from is not None
        or parsed_year_to is not None
        or exact_hp
        or with_listings
        or seats_7
        or sort not in ("", "year_desc")
        or page > 1
        or page_size != 20
        or len(vehicle_rows) > 1
    )
    context = _template_context(
        request,
        current_user,
        catalog_modifications_seo_meta(
            make, model, generation, total=total, extra_filters=extra_filters
        ),
    )
    context["items"] = items
    context["generation_rating"] = float(generation_rating) if generation_rating is not None else None
    context["mod_titles"] = _build_modification_titles(items)
    context["mod_table_groups"] = _build_modification_table_groups(items)
    context["generation_years"] = _catalog_items_year_range(deduped_items)
    context["total"] = total
    context["page"] = page
    context["page_size"] = page_size
    context["total_pages"] = max(1, (total + page_size - 1) // page_size)
    context["has_prev"] = page > 1
    context["has_next"] = offset + len(items) < total
    context["filters"] = {
        "vehicle_rows": vehicle_rows,
        "make": make or "",
        "model": model or "",
        "generation": generation or "",
        "body_types": body_types,
        "export_country": export_country or "",
        "fuel_types": fuel_types,
        "transmission": transmission_slugs,
        "year_from": parsed_year_from if parsed_year_from is not None else "",
        "year_to": parsed_year_to if parsed_year_to is not None else "",
        "exact_hp": exact_hp,
        "sort": sort,
    }

    def build_page_url(page_num: int) -> str:
        pairs = _vehicle_rows_to_query_pairs(vehicle_rows, make_key="make", model_key="model", generation_key="generation")
        if body_types:
            for val in body_types:
                pairs.append(("body_type", val))
        if export_country:
            pairs.append(("export_country", export_country))
        if fuel_types:
            for val in fuel_types:
                pairs.append(("fuel_type", val))
        for slug in transmission_slugs:
            pairs.append(("transmission", slug))
        if parsed_year_from is not None:
            pairs.append(("year_from", str(parsed_year_from)))
        if parsed_year_to is not None:
            pairs.append(("year_to", str(parsed_year_to)))
        if exact_hp:
            pairs.append(("exact_hp", "1"))
        if with_listings:
            pairs.append(("with_listings", "1"))
        if seats_7:
            pairs.append(("seats_7", "1"))
        if sort:
            pairs.append(("sort", sort))
        if page_size != 20:
            pairs.append(("page_size", str(page_size)))
        pairs.append(("page", str(page_num)))
        return "/catalog/modifications?" + urlencode(pairs)

    context["prev_url"] = build_page_url(page - 1) if context["has_prev"] else None
    context["next_url"] = build_page_url(page + 1) if context["has_next"] else None
    context["back_to_catalog_url"] = "/catalog/generations?" + urlencode(
        [
            *[(k, v) for k, v in (("make", make or None), ("model", _canonical_model_name(model or "") or None)) if v],
            *_catalog_flag_query_pairs(request, current_user),
        ]
    )
    ad_listings: list[CarListing] = []
    ad_listing_mod_names: dict[int, str] = {}
    generation_items: list[CatalogItem] = []
    canonical_model = _canonical_model_name(model or "")
    if make and canonical_model and generation and generation != "Без поколения":
        generation_items_query = _apply_hp_filter(
            db.query(CatalogItem).filter(
                CatalogItem.source_site == "av.by",
                CatalogItem.make == make,
                CatalogItem.model == canonical_model,
                CatalogItem.generation == generation,
            ),
            exact_hp=exact_hp,
        )
        generation_items = generation_items_query.all()
        items_by_id = {item.id: item for item in generation_items}
        if generation_items:
            listings_by_item = fetch_listings_for_catalog_items(db, generation_items, limit_per_item=8)
            seen_ids: set[int] = set()
            for item in generation_items:
                mod_name = _modification_display_name(item)
                for listing in listings_by_item.get(item.id, []):
                    if listing.id in seen_ids or is_hidden_body_type(listing.body_type):
                        continue
                    seen_ids.add(listing.id)
                    ad_listings.append(listing)
                    if mod_name:
                        ad_listing_mod_names[listing.id] = mod_name
                    if len(ad_listings) >= 8:
                        break
                if len(ad_listings) >= 8:
                    break
            if not ad_listings:
                year_from_values = [row.year_from for row in generation_items if row.year_from is not None]
                year_to_values = [row.year_to for row in generation_items if row.year_to is not None]
                generation_year_from = min(year_from_values) if year_from_values else None
                generation_year_to = max(year_to_values) if year_to_values else None
                listings_query = exclude_hidden_body_type(
                    db.query(CarListing).filter(
                        CarListing.status == ListingStatus.published,
                        CarListing.brand.ilike(make),
                        CarListing.model.ilike(canonical_model),
                    ),
                    CarListing.body_type,
                )
                if generation_year_from is not None:
                    listings_query = listings_query.filter(CarListing.year >= generation_year_from)
                if generation_year_to is not None:
                    listings_query = listings_query.filter(CarListing.year <= generation_year_to)
                ad_listings = listings_query.order_by(desc(_listing_source_at_expr()), desc(CarListing.id)).limit(8).all()
        for listing in ad_listings:
            if listing.id in ad_listing_mod_names:
                continue
            linked_item = items_by_id.get(listing.catalog_item_id) if listing.catalog_item_id else None
            if linked_item is None and listing.catalog_item_id:
                linked_item = db.get(CatalogItem, listing.catalog_item_id)
                if linked_item:
                    items_by_id[linked_item.id] = linked_item
            if linked_item:
                mod_name = _modification_display_name(linked_item)
                if mod_name:
                    ad_listing_mod_names[listing.id] = mod_name
    if not _is_admin_user(current_user):
        ad_listings = [row for row in ad_listings if not _listing_is_belarus_source(row)]
    context["ad_listings"] = ad_listings
    context["ad_listing_mod_names"] = ad_listing_mod_names
    context["ad_listing_cover_urls"] = _build_listing_catalog_cover_urls(ad_listings, generation_items, db)
    listings_all_url = None
    if make and canonical_model and generation and generation != "Без поколения":
        year_from_values = [row.year_from for row in generation_items if row.year_from is not None]
        year_to_values = [row.year_to for row in generation_items if row.year_to is not None]
        listings_all_url = _build_listings_url(
            brand=make,
            model=canonical_model,
            year_from=min(year_from_values) if year_from_values else None,
            year_to=max(year_to_values) if year_to_values else None,
        )
    if not _is_admin_user(current_user):
        listings_all_url = None
    context["listings_all_url"] = listings_all_url
    context["catalog_filters_action"] = _build_catalog_filtered_url(
        "/catalog/modifications",
        _catalog_filter_query_pairs(request),
    )
    context["filters_reset_url"] = "/catalog/modifications"
    context["catalog_sidebar"] = _catalog_sidebar_payload(request, db, current_user)
    return templates.TemplateResponse(request, "catalog_modifications.html", context)


@router.get("/catalog/item/{item_id}")
def catalog_item_detail(request: Request, item_id: int, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    item = db.query(CatalogItem).filter(CatalogItem.id == item_id).first()
    hide_from_public = bool(item and item.hidden_from_catalog and not _is_admin_user(current_user))
    if (
        not item
        or (item.engine_power_hp is not None and item.engine_power_hp > 160)
        or is_hidden_body_type(item.body_type)
        or hide_from_public
    ):
        context = _template_context(
            request,
            current_user,
            SeoMeta(
                title="Комплектация не найдена — Auto160",
                description="Позиция каталога не найдена или не подходит под фильтр до 160 л.с.",
                path=f"/catalog/item/{item_id}",
                noindex=True,
            ),
        )
        context["item"] = None
        context["photos"] = []
        return templates.TemplateResponse(
            request, "catalog_item_detail.html", context, status_code=404
        )

    photos = (
        db.query(CatalogItemPhoto)
        .filter(CatalogItemPhoto.catalog_item_id == item_id)
        .order_by(CatalogItemPhoto.is_cover.desc(), CatalogItemPhoto.sort_order.asc(), CatalogItemPhoto.id.asc())
        .all()
    )
    photo_urls = [build_app_download_url(photo.storage_key) for photo in photos]
    if not photo_urls:
        listings_cache = _fetch_listings_for_catalog_items([item], db)
        resolved_cover = _resolve_catalog_item_cover(item, listings_cache)
        raw_urls = _extract_photo_urls_from_raw_specs(item.raw_specs or {})
        if resolved_cover and resolved_cover not in raw_urls:
            photo_urls = [resolved_cover, *raw_urls]
        elif raw_urls:
            photo_urls = raw_urls
        elif resolved_cover:
            photo_urls = [resolved_cover]
    photo_urls = [normalize_display_image_url(url) or url for url in photo_urls]
    cover_url = photo_urls[0] if photo_urls else None
    context = _template_context(
        request,
        current_user,
        catalog_item_seo_meta(item, cover_url=cover_url, base=site_base_url(request)),
    )
    context["item"] = item
    context["photos"] = photo_urls
    spec_rows = _resolve_best_spec_rows(item, db)
    context["spec_rows"] = spec_rows
    context["spec_sections"] = _group_spec_rows(spec_rows)
    is_admin = _is_admin_user(current_user)
    if is_admin:
        context["listings_url"] = _modification_listings_url(item)
        context["generation_listings_url"] = _generation_listings_url(db, item)
        related_listings = fetch_listings_for_catalog_items(db, [item], limit_per_item=8).get(item.id, [])
    else:
        # Guests: no av.by mirror feed — point to Belarus landing / hide related ads.
        context["listings_url"] = None
        context["generation_listings_url"] = None
        related_listings = []
    context["related_listings"] = related_listings
    context["related_listing_cover_urls"] = _resolve_listing_cover_urls(related_listings, db)
    return templates.TemplateResponse(request, "catalog_item_detail.html", context)


@router.get("/catalog/compare")
def catalog_compare(
    request: Request,
    ids: list[int] = Query(default=[]),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    compare_seo = SeoMeta(
        title="Сравнение комплектаций — Auto160",
        description="Сравнение комплектаций автомобилей до 160 л.с.",
        path="/catalog/compare",
        noindex=True,
    )
    if not ids:
        context = _template_context(request, current_user, compare_seo)
        context["items"] = []
        context["rows"] = []
        return templates.TemplateResponse(request, "catalog_compare.html", context)

    unique_ids: list[int] = []
    seen: set[int] = set()
    for item_id in ids:
        if item_id in seen:
            continue
        seen.add(item_id)
        unique_ids.append(item_id)

    found_items = db.query(CatalogItem).filter(CatalogItem.id.in_(unique_ids)).all()
    by_id = {item.id: item for item in found_items}
    include_hidden = _is_admin_user(current_user)
    items = [
        by_id[item_id]
        for item_id in unique_ids
        if item_id in by_id
        and (by_id[item_id].engine_power_hp is None or by_id[item_id].engine_power_hp <= 160)
        and (include_hidden or not by_id[item_id].hidden_from_catalog)
    ]

    compare_maps = [_build_compare_value_map(item, db) for item in items]
    ordered_labels: list[str] = []
    for mapping in compare_maps:
        for label in mapping.keys():
            if label not in ordered_labels:
                ordered_labels.append(label)

    rows = [
        {
            "label": label,
            "values": [mapping.get(label, "—") for mapping in compare_maps],
            "classes": [],
        }
        for label in ordered_labels
    ]

    for row in rows:
        numeric_values = [_parse_numeric_value(v) for v in row["values"]]
        valid = [v for v in numeric_values if v is not None]
        if len(valid) < 2:
            row["classes"] = ["compare-neutral"] * len(row["values"])
            continue
        max_value = max(valid)
        min_value = min(valid)
        if max_value == min_value:
            row["classes"] = ["compare-neutral"] * len(row["values"])
            continue
        classes: list[str] = []
        for v in numeric_values:
            if v is None:
                classes.append("compare-neutral")
            elif v == max_value:
                classes.append("compare-better")
            elif v == min_value:
                classes.append("compare-worse")
            else:
                classes.append("compare-neutral")
        row["classes"] = classes

    grouped_rows: dict[str, list[dict]] = {}
    for row in rows:
        section = _section_for_label(row["label"])
        grouped_rows.setdefault(section, []).append(row)
    compare_sections: list[dict] = []
    for section_name, _ in SPEC_SECTIONS:
        section_rows = grouped_rows.get(section_name, [])
        if section_rows:
            compare_sections.append({"title": section_name, "rows": section_rows})
    if grouped_rows.get("Прочее"):
        compare_sections.append({"title": "Прочее", "rows": grouped_rows["Прочее"]})

    context = _template_context(request, current_user, compare_seo)
    context["items"] = items
    context["rows"] = rows
    context["compare_sections"] = compare_sections
    return templates.TemplateResponse(request, "catalog_compare.html", context)


@router.get("/blog")
def blog_index_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    base = site_base_url(request)
    context = _template_context(request, current_user, blog_index_seo_meta(base))
    context["posts"] = list_published_blog_posts(db, limit=50)
    return templates.TemplateResponse(request, "blog.html", context)


@router.get("/blog/{slug}")
def blog_post_page(request: Request, slug: str, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    post = get_published_blog_post_by_slug(db, slug)
    if post is None:
        raise HTTPException(status_code=404, detail="Not found")
    base = site_base_url(request)
    context = _template_context(
        request,
        current_user,
        blog_post_seo_meta(base, slug=post.slug, title=post.title, excerpt=post.excerpt),
    )
    context["post"] = post
    return templates.TemplateResponse(request, "blog_post.html", context)


@router.get("/guides/vin")
def guide_vin_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    context = _template_context(request, current_user, guide_vin_seo_meta(site_base_url(request)))
    return templates.TemplateResponse(request, "guide_vin.html", context)


@router.get("/guides/do-160-hp")
def guide_do_160_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    context = _template_context(request, current_user, guide_do_160_seo_meta(site_base_url(request)))
    return templates.TemplateResponse(request, "guide_do_160.html", context)


@router.get("/privacy")
def privacy_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    context = _template_context(
        request,
        current_user,
        SeoMeta(
            title="Политика персональных данных — Auto160",
            description="Как Auto160 обрабатывает персональные данные, cookie и аналитику Яндекс.Метрики.",
            path="/privacy",
        ),
    )
    return templates.TemplateResponse(request, "privacy.html", context)


@router.get("/oferta")
def oferta_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    context = _template_context(
        request,
        current_user,
        SeoMeta(
            title="Условия оказания услуг — Auto160",
            description=(
                "Общие условия оказания услуг Auto160 (ООО «Сканди Моторс»): состав услуг, "
                "оплата, ответственность, возврат и порядок споров."
            ),
            path="/oferta",
        ),
    )
    return templates.TemplateResponse(request, "oferta.html", context)


@router.get("/requisites")
def requisites_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    context = _template_context(
        request,
        current_user,
        SeoMeta(
            title="Реквизиты ООО «Сканди Моторс» — Auto160",
            description=(
                "Реквизиты оператора сервиса Auto160: ООО «Сканди Моторс», УНП 193866357, "
                "юридический адрес в Минске, банковские реквизиты."
            ),
            path="/requisites",
        ),
    )
    return templates.TemplateResponse(request, "requisites.html", context)


@router.get("/catalog/beta")
def catalog_beta_makes(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    redirect = _admin_page_redirect(current_user)
    if redirect:
        return redirect

    makes = _load_catalog_makes(db, include_hidden=True)
    context = _template_context(
        request,
        current_user,
        SeoMeta(
            title="beta Каталог — шаг 1 — Auto160",
            description="beta-версия каталога Auto160 для администраторов.",
            path="/catalog/beta",
            noindex=True,
        ),
    )
    context["makes"] = makes
    context["total"] = len(makes)
    return templates.TemplateResponse(request, "catalog_beta_makes.html", context)


@router.get("/catalog/beta/models")
def catalog_beta_models(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    redirect = _admin_page_redirect(current_user)
    if redirect:
        return redirect

    selected_makes = [make.strip() for make in request.query_params.getlist("make") if make.strip()]
    models = _load_catalog_beta_models(db, selected_makes, include_hidden=True)
    for model_row in models:
        model_row["step_url"] = _catalog_beta_step_url(3, selected_makes, model=model_row["model"])

    context = _template_context(
        request,
        current_user,
        SeoMeta(
            title="beta Каталог — шаг 2 — Auto160",
            description="beta-версия каталога Auto160 для администраторов.",
            path="/catalog/beta/models",
            noindex=True,
        ),
    )
    context["selected_makes"] = selected_makes
    context["models"] = models
    context["total"] = len(models)
    context["show_make_labels"] = len(selected_makes) != 1
    context["skip_model_url"] = _catalog_beta_step_url(3, selected_makes, skip_model=True)
    return templates.TemplateResponse(request, "catalog_beta_models.html", context)


@router.get("/catalog/beta/step/{step}")
def catalog_beta_step(
    request: Request,
    step: int,
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    redirect = _admin_page_redirect(current_user)
    if redirect:
        return redirect

    if step < 3:
        return RedirectResponse(url="/catalog/beta", status_code=302)

    selected_makes = [make.strip() for make in request.query_params.getlist("make") if make.strip()]
    selected_model = (request.query_params.get("model") or "").strip() or None
    skip_model = _query_flag(request.query_params.get("skip_model"))

    step_titles = {
        3: "поколение",
        4: "комплектации",
    }
    step_title = step_titles.get(step, f"шаг {step}")

    back_url = "/catalog/beta/models"
    if selected_makes:
        back_url += "?" + urlencode(_catalog_beta_make_query_pairs(selected_makes))

    context = _template_context(
        request,
        current_user,
        SeoMeta(
            title=f"beta Каталог — шаг {step} — Auto160",
            description="beta-версия каталога Auto160 для администраторов.",
            path=f"/catalog/beta/step/{step}",
            noindex=True,
        ),
    )
    context["step"] = step
    context["step_title"] = step_title
    context["selected_makes"] = selected_makes
    context["selected_model"] = selected_model
    context["skip_model"] = skip_model and not selected_model
    context["back_url"] = back_url
    return templates.TemplateResponse(request, "catalog_beta_stub.html", context)


@router.get("/catalog/{listing_id}")
def catalog_item(request: Request, listing_id: int, db: Session = Depends(get_db)):
    return RedirectResponse(url=f"/listings/{listing_id}", status_code=302)


@router.get("/login")
def login_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    if current_user:
        return RedirectResponse(url="/", status_code=302)
    return templates.TemplateResponse(request, "login.html", _template_context(request, current_user))


@router.get("/register")
def register_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    if current_user:
        return RedirectResponse(url="/", status_code=302)
    return RedirectResponse(url="/login?tab=register", status_code=301)


@router.get("/create-listing")
def create_listing_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)
    return templates.TemplateResponse(request, "create_listing.html", _template_context(request, current_user))


@router.get("/profile/my-listings")
def profile_my_listings(
    request: Request,
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)
    per_page = 48
    total = db.query(CatalogItem).count()
    offset = (page - 1) * per_page
    listings = (
        db.query(CatalogItem)
        .order_by(desc(CatalogItem.created_at))
        .offset(offset)
        .limit(per_page)
        .all()
    )
    total_pages = max(1, (total + per_page - 1) // per_page)
    if page > total_pages:
        return RedirectResponse(url=f"/profile/my-listings?page={total_pages}", status_code=302)
    context = _template_context(request, current_user)
    context["listings"] = listings
    context["cover_urls"] = _build_cover_url_map([item.id for item in listings], db)
    context["page"] = page
    context["total"] = total
    context["total_pages"] = total_pages
    context["has_prev"] = page > 1
    context["has_next"] = page < total_pages
    context["prev_url"] = f"/profile/my-listings?page={page - 1}" if page > 1 else None
    context["next_url"] = f"/profile/my-listings?page={page + 1}" if page < total_pages else None
    return templates.TemplateResponse(request, "profile_listings.html", context)


@router.get("/admin/catalog/{item_id}/photos")
def admin_catalog_item_photos(request: Request, item_id: int, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)

    item = db.query(CatalogItem).filter(CatalogItem.id == item_id).first()
    if not item:
        return RedirectResponse(url="/profile/my-listings", status_code=302)

    photos = (
        db.query(CatalogItemPhoto)
        .filter(CatalogItemPhoto.catalog_item_id == item_id)
        .order_by(CatalogItemPhoto.is_cover.desc(), CatalogItemPhoto.sort_order.asc(), CatalogItemPhoto.id.asc())
        .all()
    )
    photo_cards = [
        {
            "id": p.id,
            "is_cover": p.is_cover,
            "sort_order": p.sort_order,
            "content_type": p.content_type,
            "file_url": build_app_download_url(p.storage_key),
        }
        for p in photos
    ]

    context = _template_context(request, current_user)
    context["item"] = item
    context["photos"] = photo_cards
    return templates.TemplateResponse(request, "admin_catalog_photos.html", context)


@router.get("/admin/users")
def admin_users_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)
    users = db.query(User).order_by(User.created_at.desc()).all()
    context = _template_context(request, current_user)
    context["users"] = users
    return templates.TemplateResponse(request, "admin_users.html", context)


def _build_admin_vin_found_url(
    *,
    page: int = 1,
    date_filter: VinFoundDateFilter | None = None,
    import_filter: VinFoundImportFilter | None = None,
    stats_from: date | None = None,
    stats_to: date | None = None,
) -> str:
    params: dict[str, str | int] = {}
    if page > 1:
        params["page"] = page
    if date_filter is not None:
        if date_filter.date_from is not None:
            params["checked_from"] = date_filter.date_from.isoformat()
        if date_filter.date_to is not None:
            params["checked_to"] = date_filter.date_to.isoformat()
    current_import = (import_filter or VinFoundImportFilter()).normalized()
    if current_import.active:
        params["import_age"] = current_import.value
    if stats_from is not None:
        params["stats_from"] = stats_from.isoformat()
    if stats_to is not None:
        params["stats_to"] = stats_to.isoformat()
    if not params:
        return "/admin/vin-check/found"
    return f"/admin/vin-check/found?{urlencode(params)}"


@router.get("/admin/vin-check/found")
def admin_vin_found_page(
    request: Request,
    page: int = Query(default=1, ge=1),
    checked_from: str | None = Query(default=None),
    checked_to: str | None = Query(default=None),
    import_age: str | None = Query(default=None),
    stats_from: str | None = Query(default=None),
    stats_to: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    redirect = _admin_page_redirect(current_user, allow_av_search=True)
    if redirect:
        return redirect

    date_from = parse_filter_date(checked_from)
    date_to = parse_filter_date(checked_to)
    if date_from and date_to and date_from > date_to:
        date_from, date_to = date_to, date_from
    vin_found_date_filter = VinFoundDateFilter(date_from=date_from, date_to=date_to)
    vin_found_import_filter = VinFoundImportFilter(value=(import_age or "").strip() or "all").normalized()

    stats_date_from = parse_filter_date(stats_from)
    stats_date_to = parse_filter_date(stats_to)
    if stats_date_from and stats_date_to and stats_date_from > stats_date_to:
        stats_date_from, stats_date_to = stats_date_to, stats_date_from

    vin_found_listings, vin_found_total = paginate_rating_one_listings_with_vin(
        db,
        page=page,
        page_size=VIN_FOUND_PAGE_SIZE,
        date_filter=vin_found_date_filter,
        import_filter=vin_found_import_filter,
    )
    total_pages = max(1, (vin_found_total + VIN_FOUND_PAGE_SIZE - 1) // VIN_FOUND_PAGE_SIZE)
    if page > total_pages and vin_found_total > 0:
        page = total_pages
        vin_found_listings, vin_found_total = paginate_rating_one_listings_with_vin(
            db,
            page=page,
            page_size=VIN_FOUND_PAGE_SIZE,
            date_filter=vin_found_date_filter,
            import_filter=vin_found_import_filter,
        )

    context = _template_context(
        request,
        current_user,
        SeoMeta(
            title="Найден VIN — Auto160",
            description="Собранные VIN-коды объявлений моделей с рейтингом 1.",
            path="/admin/vin-check/found",
            noindex=True,
        ),
    )
    context["vin_found_rows"] = build_vin_found_rows(
        db,
        vin_found_listings,
        resolve_cover_urls=_resolve_listing_cover_urls,
        build_customs_map=build_listing_customs_map,
    )
    context["vin_found_total"] = vin_found_total
    context["vin_found_date_filter"] = vin_found_date_filter
    context["vin_found_import_filter"] = vin_found_import_filter
    context["vin_found_import_filter_options"] = [
        {"value": value, "label": label}
        for value, label in VIN_FOUND_IMPORT_FILTER_LABELS.items()
    ]
    context["vin_found_day_stats"] = build_vin_found_collection_stats_by_day(
        db,
        date_from=stats_date_from,
        date_to=stats_date_to,
    )
    context["vin_found_account_stats_30d"] = build_vin_found_collection_stats_by_account(db, days=30)
    context["vin_found_account_stats_30d_total"] = sum(
        row["count"] for row in context["vin_found_account_stats_30d"]
    )
    context["vin_stats_from"] = stats_date_from
    context["vin_stats_to"] = stats_date_to
    context["vin_stats_range_total"] = sum(day["total"] for day in context["vin_found_day_stats"])
    context["vin_stats_reset_url"] = _build_admin_vin_found_url(
        page=1,
        date_filter=vin_found_date_filter,
        import_filter=vin_found_import_filter,
    )
    context["page"] = page
    context["total_pages"] = total_pages
    context["has_prev"] = page > 1
    context["has_next"] = page < total_pages
    context["prev_url"] = (
        _build_admin_vin_found_url(
            page=page - 1,
            date_filter=vin_found_date_filter,
            import_filter=vin_found_import_filter,
            stats_from=stats_date_from,
            stats_to=stats_date_to,
        )
        if context["has_prev"]
        else None
    )
    context["next_url"] = (
        _build_admin_vin_found_url(
            page=page + 1,
            date_filter=vin_found_date_filter,
            import_filter=vin_found_import_filter,
            stats_from=stats_date_from,
            stats_to=stats_date_to,
        )
        if context["has_next"]
        else None
    )
    return templates.TemplateResponse(request, "admin_vin_found.html", context)


def _parse_vin_check_bool_param(value: str | None) -> bool:
    if value is None:
        return False
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _build_admin_vin_check_url(
    *,
    page: int = 1,
    vehicle_rows: list[dict[str, str]] | None = None,
    query_params: list[tuple[str, str]] | None = None,
) -> str:
    pairs = _vehicle_rows_to_query_pairs(
        vehicle_rows or [],
        make_key="brand",
        model_key="model",
        generation_key="generation",
    )
    pairs.extend(query_params or [])
    if page > 1:
        pairs.append(("page", str(page)))
    if not pairs:
        return "/admin/vin-check"
    return f"/admin/vin-check?{urlencode(pairs)}"


def _vin_check_filters_payload(request: Request, db: Session) -> dict:
    payload = _listings_filters_payload(
        request,
        db,
        published_only=True,
        listings_market="by",
    )
    brand_model_map, generation_map = build_vin_check_vehicle_maps(db)
    vehicle_rows = _parse_vehicle_filter_rows(
        request.query_params,
        make_key="brand",
        model_key="model",
        generation_key="generation",
    )
    payload["vehicle_hierarchy"] = _build_vehicle_hierarchy_payload(
        make_field="brand",
        model_field="model",
        generation_field="generation",
        rows=vehicle_rows,
        make_model_map=brand_model_map,
        make_model_generation_map=generation_map,
    )
    payload["options"]["brands"] = sorted(brand_model_map.keys())
    payload["options"]["brand_model_map"] = brand_model_map
    payload["options"]["brand_model_generation_map"] = generation_map
    first_row = next(
        (row for row in vehicle_rows if row.get("make") or row.get("model") or row.get("generation")),
        {"make": "", "model": "", "generation": ""},
    )
    make = first_row.get("make") or ""
    model = first_row.get("model") or ""
    payload["filters"]["brand"] = make
    payload["filters"]["model"] = model
    payload["filters"]["generation"] = first_row.get("generation") or ""
    payload["options"]["models"] = brand_model_map.get(make, []) if make else []
    payload["options"]["generations"] = (
        generation_map.get(make, {}).get(model, []) if make and model else []
    )
    payload["filters"]["sort"] = normalize_vin_check_sort(str(payload["filters"].get("sort") or ""))
    return payload


@router.get("/admin/vin-check")
def admin_vin_check_page(
    request: Request,
    page: int = Query(default=1, ge=1),
    year_from: str | None = Query(default=None),
    year_to: str | None = Query(default=None),
    rf_passable: str | None = Query(default=None),
    import_over_10m: str | None = Query(default=None),
    freshness: str = Query(default="all"),
    sort: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    redirect = _admin_page_redirect(current_user, allow_av_search=True)
    if redirect:
        return redirect

    listings_base_path = "/admin/vin-check"
    vehicle_rows = _parse_vehicle_filter_rows(
        request.query_params,
        make_key="brand",
        model_key="model",
        generation_key="generation",
    )
    brand_model_map, generation_map = build_vin_check_vehicle_maps(db)
    normalized_rows: list[dict[str, str]] = []
    for row in vehicle_rows:
        make = (row.get("make") or "").strip()
        model = (row.get("model") or "").strip()
        generation = (row.get("generation") or "").strip()
        if make and make not in brand_model_map:
            continue
        if make and model and model not in brand_model_map.get(make, []):
            model = ""
            generation = ""
        if make and model and generation and generation not in generation_map.get(make, {}).get(model, []):
            generation = ""
        if make or model or generation:
            normalized_rows.append({"make": make, "model": model, "generation": generation})
    if not normalized_rows:
        normalized_rows = [{"make": "", "model": "", "generation": ""}]
    vehicle_rows = normalized_rows

    parsed_year_from = _parse_optional_year(year_from)
    parsed_year_to = _parse_optional_year(year_to)
    parsed_mileage_from = _parse_optional_mileage(request.query_params.get("mileage_from"))
    parsed_mileage_to = _parse_optional_mileage(request.query_params.get("mileage_to"))
    parsed_volume_from, parsed_volume_to = _normalize_volume_range(
        _parse_optional_float(request.query_params.get("volume_from")),
        _parse_optional_float(request.query_params.get("volume_to")),
    )
    body_types, fuel_types = _parse_listings_body_fuel_filters(
        request.query_params,
        listings_market="by",
    )
    transmission_slugs = parse_transmission_filter_values(
        request.query_params.getlist("transmission") or request.query_params.getlist("transmission_type")
    )
    location_regions, location_cities = parse_location_filter_values(
        request.query_params.getlist("region"),
        request.query_params.getlist("city"),
    )
    price_range = parse_listing_price_range(request.query_params.get("price_range"))
    sort_value = normalize_vin_check_sort(sort or request.query_params.get("sort"))
    import_age_selection = parse_import_age_filters(
        _parse_vin_check_bool_param(rf_passable),
        _parse_vin_check_bool_param(import_over_10m),
    )

    vehicle_tuple_rows = tuple(
        (
            (row.get("make") or "").strip(),
            (row.get("model") or "").strip(),
            (row.get("generation") or "").strip(),
        )
        for row in vehicle_rows
        if (row.get("make") or row.get("model") or row.get("generation"))
    )
    vin_check_filters = VinCheckListingFilters(
        vehicle_rows=vehicle_tuple_rows,
        year_from=parsed_year_from,
        year_to=parsed_year_to,
        mileage_from=parsed_mileage_from,
        mileage_to=parsed_mileage_to,
        volume_from=parsed_volume_from,
        volume_to=parsed_volume_to,
        body_types=tuple(body_types),
        fuel_types=tuple(fuel_types),
        transmission_slugs=tuple(transmission_slugs),
        price_range=price_range,
        freshness=freshness or "all",
        sort=sort_value,
    )

    query = exclude_hidden_body_type(db.query(CarListing), CarListing.body_type)
    query = exclude_excluded_brands(query, CarListing.brand)
    query = exclude_excluded_models(query, CarListing.model, CarListing.title)
    query = query.filter(CarListing.status == ListingStatus.published)
    query = query.filter(_listings_market_source_predicate("by"))
    query = query.filter(CarListing.year >= VIN_CHECK_DEFAULT_YEAR_FROM)
    query = _apply_listing_vehicle_rows_filter(query, vehicle_rows)
    available_listing_cities = set(
        _distinct_listing_values(
            db,
            CarListing.city,
            published_only=True,
            listings_market="by",
        )
    )
    query = apply_listings_location_filter(
        query,
        CarListing.city,
        region_slugs=location_regions,
        city_names=location_cities,
        available_cities=available_listing_cities,
    )
    query = _apply_listings_characteristic_filters(
        query,
        db,
        body_types=body_types,
        fuel_types=fuel_types,
        transmission_slugs=transmission_slugs,
        published_only=True,
        listings_market="by",
    )
    if parsed_year_from is not None:
        query = query.filter(CarListing.year >= parsed_year_from)
    if parsed_year_to is not None:
        query = query.filter(CarListing.year <= parsed_year_to)
    if parsed_mileage_from is not None:
        query = query.filter(CarListing.mileage >= parsed_mileage_from)
    if parsed_mileage_to is not None:
        query = query.filter(CarListing.mileage <= parsed_mileage_to)
    if parsed_volume_from is not None or parsed_volume_to is not None:
        query = query.filter(CarListing.engine_capacity_l.isnot(None))
        if parsed_volume_from is not None:
            query = query.filter(CarListing.engine_capacity_l >= parsed_volume_from)
        if parsed_volume_to is not None:
            query = query.filter(CarListing.engine_capacity_l <= parsed_volume_to)
    query = apply_listings_price_range_filter(query, price_range)
    query = _apply_freshness_filter(query, freshness)

    if sort_value == VIN_CHECK_SORT_PRICE_ASC:
        query = query.order_by(CarListing.price.asc(), desc(_listing_source_at_expr()), desc(CarListing.id))
    elif sort_value == VIN_CHECK_SORT_PRICE_DESC:
        query = query.order_by(CarListing.price.desc(), desc(_listing_source_at_expr()), desc(CarListing.id))
    elif sort_value == VIN_CHECK_SORT_YEAR_DESC:
        query = query.order_by(CarListing.year.desc(), desc(_listing_source_at_expr()), desc(CarListing.id))
    elif sort_value == VIN_CHECK_SORT_YEAR_ASC:
        query = query.order_by(CarListing.year.asc(), desc(_listing_source_at_expr()), desc(CarListing.id))
    elif sort_value == VIN_CHECK_SORT_MILEAGE:
        query = query.order_by(CarListing.mileage.asc(), desc(_listing_source_at_expr()), desc(CarListing.id))
    else:
        query = query.order_by(desc(_listing_source_at_expr()), desc(CarListing.created_at), desc(CarListing.id))

    page_size = LISTINGS_PAGE_SIZE
    if import_age_selection.active:
        age_listings, age_total = paginate_query_with_import_age(
            db,
            query,
            selection=import_age_selection,
            page=1,
            page_size=10**9,
        )
        from app.listing_enrichment import build_rating_one_targets, listing_matches_rating_one

        targets = build_rating_one_targets(db)
        filtered = [row for row in age_listings if listing_matches_rating_one(row, targets)]
        total = len(filtered)
        total_pages = max(1, (total + page_size - 1) // page_size) if total else 1
        if page > total_pages and total > 0:
            page = total_pages
        offset = (page - 1) * page_size
        listings = filtered[offset : offset + page_size]
    else:
        listings, total = paginate_rating_one_listings(
            db,
            page=page,
            page_size=page_size,
            filters=vin_check_filters,
            base_query=query,
            skip_python_filters=True,
        )
        total_pages = max(1, (total + page_size - 1) // page_size) if total else 1
        if page > total_pages and total > 0:
            page = total_pages
            listings, total = paginate_rating_one_listings(
                db,
                page=page,
                page_size=page_size,
                filters=vin_check_filters,
                base_query=query,
                skip_python_filters=True,
            )

    query_params: list[tuple[str, str]] = []
    for val in location_regions:
        query_params.append(("region", val))
    for val in location_cities:
        query_params.append(("city", val))
    for val in body_types:
        query_params.append(("body_type", val))
    for val in fuel_types:
        query_params.append(("engine_type", val))
    for slug in transmission_slugs:
        query_params.append(("transmission", slug))
    if parsed_year_from is not None:
        query_params.append(("year_from", str(parsed_year_from)))
    if parsed_year_to is not None:
        query_params.append(("year_to", str(parsed_year_to)))
    if parsed_mileage_from is not None:
        query_params.append(("mileage_from", str(parsed_mileage_from)))
    if parsed_mileage_to is not None:
        query_params.append(("mileage_to", str(parsed_mileage_to)))
    if parsed_volume_from is not None:
        query_params.append(("volume_from", _format_volume_query_value(parsed_volume_from)))
    if parsed_volume_to is not None:
        query_params.append(("volume_to", _format_volume_query_value(parsed_volume_to)))
    if price_range:
        query_params.append(("price_range", price_range))
    if import_age_selection.rf_passable:
        query_params.append(("rf_passable", "1"))
    if import_age_selection.months_10_12:
        query_params.append(("import_over_10m", "1"))
    if freshness and freshness != "all":
        query_params.append(("freshness", freshness))
    if sort_value and sort_value != VIN_CHECK_SORT_NEWEST:
        query_params.append(("sort", sort_value))

    context = _template_context(
        request,
        current_user,
        SeoMeta(
            title="AV Search — Auto160",
            description="Служебный поиск объявлений av.by для моделей VIN CHECK.",
            path="/admin/vin-check",
            noindex=True,
        ),
    )
    vin_check_stats = build_vin_check_page_stats(listings)
    context["vin_found_count"] = count_rating_one_listings_with_vin(db)
    context["listings"] = listings
    context["listing_gallery_urls"] = resolve_listing_gallery_urls_map(listings, limit=5)
    context["listing_customs_map"] = build_listing_customs_map(db, listings) if listings else {}
    context["vin_check_stats"] = vin_check_stats
    context["vin_check_stats_summary"] = format_vin_check_stats_summary(vin_check_stats)
    context["listing_vin_check_launched"] = {
        listing.id: listing_vin_check_was_launched(listing) for listing in listings
    }
    context["total"] = total
    context["page"] = page
    context["total_pages"] = total_pages
    context["has_prev"] = page > 1 and total > 0
    context["has_next"] = page < total_pages
    context["vin_check_filters"] = vin_check_filters
    context["vin_check_brand_model_map"] = brand_model_map
    context["listings_filters"] = _vin_check_filters_payload(request, db)
    context["listings_base_path"] = listings_base_path
    context["listings_market"] = "by"
    context["show_import_age_filters"] = True
    context["import_age_rf_passable"] = import_age_selection.rf_passable
    context["import_age_over_10m"] = import_age_selection.months_10_12
    context["vin_check_sort_options"] = [
        {"value": value, "label": label} for value, label in VIN_CHECK_SORT_LABELS.items()
    ]
    context["prev_url"] = (
        _build_admin_vin_check_url(
            page=page - 1,
            vehicle_rows=vehicle_rows,
            query_params=query_params,
        )
        if context["has_prev"]
        else None
    )
    context["next_url"] = (
        _build_admin_vin_check_url(
            page=page + 1,
            vehicle_rows=vehicle_rows,
            query_params=query_params,
        )
        if context["has_next"]
        else None
    )
    return templates.TemplateResponse(request, "admin_vin_check.html", context)


def _parse_manual_account_filter(account: str | None) -> tuple[int | None, bool]:
    """Return (launched_by_user_id, admins_only)."""
    raw = (account or "").strip().lower()
    if not raw:
        return None, False
    if raw == "admin":
        return None, True
    try:
        user_id = int(raw)
    except ValueError:
        return None, False
    if user_id <= 0:
        return None, False
    return user_id, False


def _build_manual_vin_check_url(
    *,
    base_path: str,
    page: int = 1,
    account: str | None = None,
) -> str:
    params: dict[str, str | int] = {}
    if page > 1:
        params["page"] = page
    account_value = (account or "").strip()
    if account_value:
        params["account"] = account_value
    if not params:
        return base_path
    return f"{base_path}?{urlencode(params)}"


def _populate_manual_vin_check_context(
    *,
    context: dict,
    db: Session,
    current_user,
    page: int,
    account: str | None,
    base_path: str,
    is_admin: bool,
) -> None:
    """Fill template context for the manual VIN check section."""
    if current_user is None:
        context["listings"] = []
        context["listing_gallery_urls"] = {}
        context["listing_customs_map"] = {}
        context["listing_vin_check_launched"] = {}
        context["manual_check_account_labels"] = {}
        context["manual_check_account_options"] = []
        context["manual_check_account"] = ""
        context["show_manual_account_filter"] = False
        context["show_manual_account_labels"] = False
        context["manual_vin_run_api"] = "/api/v1/vin-check/manual/run"
        context["manual_vin_check_api_prefix"] = "/api/v1/vin-check/listings"
        context["manual_vin_reload_url"] = f"{base_path}#results" if base_path == "/inspection" else base_path
        context["manual_vin_page_base"] = base_path
        context["manual_vin_requires_login"] = True
        context["total"] = 0
        context["page"] = 1
        context["total_pages"] = 1
        context["has_prev"] = False
        context["has_next"] = False
        context["prev_url"] = None
        context["next_url"] = None
        return

    context["manual_vin_requires_login"] = False
    account_raw = (account or "").strip()
    if is_admin:
        launched_by_user_id, admins_only = _parse_manual_account_filter(account_raw)
    else:
        launched_by_user_id, admins_only = current_user.id, False
        account_raw = ""

    page_size = LISTINGS_PAGE_SIZE
    listings, total = paginate_manual_vin_check_listings(
        db,
        page=page,
        page_size=page_size,
        launched_by_user_id=launched_by_user_id,
        admins_only=admins_only,
    )
    total_pages = max(1, (total + page_size - 1) // page_size)
    if page > total_pages and total > 0:
        page = total_pages
        listings, total = paginate_manual_vin_check_listings(
            db,
            page=page,
            page_size=page_size,
            launched_by_user_id=launched_by_user_id,
            admins_only=admins_only,
        )

    reload_url = _build_manual_vin_check_url(
        base_path=base_path,
        account=account_raw if is_admin else None,
    )
    if base_path == "/inspection" and "#" not in reload_url:
        reload_url = f"{reload_url}#results"

    context["listings"] = listings
    context["listing_gallery_urls"] = resolve_listing_gallery_urls_map(listings, limit=5)
    context["listing_customs_map"] = build_listing_customs_map(db, listings) if listings else {}
    context["listing_vin_check_launched"] = {
        listing.id: listing_vin_check_was_launched(listing) for listing in listings
    }
    if is_admin:
        context["manual_check_account_labels"] = build_manual_vin_check_account_labels(db, listings)
        context["manual_check_account_options"] = list_manual_vin_check_account_options(db)
        context["manual_check_account"] = account_raw
        context["show_manual_account_filter"] = True
        context["show_manual_account_labels"] = True
        context["manual_vin_run_api"] = "/api/v1/admin/vin-check/manual/run"
        context["manual_vin_check_api_prefix"] = "/api/v1/admin/listings"
    else:
        context["manual_check_account_labels"] = {}
        context["manual_check_account_options"] = []
        context["manual_check_account"] = ""
        context["show_manual_account_filter"] = False
        context["show_manual_account_labels"] = False
        context["manual_vin_run_api"] = "/api/v1/vin-check/manual/run"
        context["manual_vin_check_api_prefix"] = "/api/v1/vin-check/listings"
    context["manual_vin_reload_url"] = reload_url
    context["manual_vin_page_base"] = base_path
    context["total"] = total
    context["page"] = page
    context["total_pages"] = total_pages
    context["has_prev"] = page > 1
    context["has_next"] = page < total_pages
    context["prev_url"] = (
        _build_manual_vin_check_url(
            base_path=base_path,
            page=page - 1,
            account=account_raw if is_admin else None,
        )
        if context["has_prev"]
        else None
    )
    context["next_url"] = (
        _build_manual_vin_check_url(
            base_path=base_path,
            page=page + 1,
            account=account_raw if is_admin else None,
        )
        if context["has_next"]
        else None
    )
    if base_path == "/inspection":
        if context["prev_url"]:
            context["prev_url"] = f"{context['prev_url']}#results"
        if context["next_url"]:
            context["next_url"] = f"{context['next_url']}#results"


@router.get("/admin/vin-check/manual")
def admin_vin_check_manual_page(
    request: Request,
    page: int = Query(default=1, ge=1),
    account: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    redirect = _admin_page_redirect(current_user, allow_av_search=True)
    if redirect:
        return redirect
    target = _build_manual_vin_check_url(
        base_path="/inspection",
        page=page,
        account=account,
    )
    return RedirectResponse(url=f"{target}#manual", status_code=302)


@router.get("/vin-check/manual")
def user_vin_check_manual_page(
    request: Request,
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    if current_user is None:
        return RedirectResponse(url="/login?next=/inspection%23manual", status_code=302)
    target = _build_manual_vin_check_url(base_path="/inspection", page=page)
    return RedirectResponse(url=f"{target}#manual", status_code=302)


@router.get("/admin/ratings")
def admin_ratings_page(
    request: Request,
    q: str = Query(default=""),
    make: str = Query(default=""),
    max_hp: str | None = Query(default=None),
    year_from: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)

    # Select sends "" for "Любая" or "160" for the product filter.
    hp_filter = 160 if (max_hp or "").strip() == "160" else None
    year_min = None
    year_raw = (year_from or "").strip()
    if year_raw:
        try:
            parsed_year = int(year_raw)
        except ValueError:
            parsed_year = None
        if parsed_year is not None and 1950 <= parsed_year <= 2100:
            year_min = parsed_year
    per_page = DEFAULT_PAGE_SIZE
    rows, total = list_generation_ratings(
        db,
        make=make,
        q=q,
        status="all",
        max_hp=hp_filter,
        year_min=year_min,
        page=page,
        per_page=per_page,
    )
    total_pages = max((total + per_page - 1) // per_page, 1)
    if page > total_pages:
        page = total_pages
        rows, total = list_generation_ratings(
            db,
            make=make,
            q=q,
            status="all",
            max_hp=hp_filter,
            year_min=year_min,
            page=page,
            per_page=per_page,
        )

    def _ratings_url(**overrides) -> str:
        params = {
            "q": q.strip(),
            "make": make.strip(),
            "max_hp": hp_filter,
            "year_from": year_min,
            "page": page,
        }
        params.update(overrides)
        pairs = []
        if params["q"]:
            pairs.append(("q", params["q"]))
        if params["make"]:
            pairs.append(("make", params["make"]))
        if params.get("max_hp"):
            pairs.append(("max_hp", str(params["max_hp"])))
        if params.get("year_from"):
            pairs.append(("year_from", str(params["year_from"])))
        if int(params["page"] or 1) > 1:
            pairs.append(("page", str(params["page"])))
        query = urlencode(pairs)
        return "/admin/ratings" + (f"?{query}" if query else "")

    photo_item_ids = [row.photo_item_id for row in rows if row.photo_item_id]
    rating_cover_urls = _build_cover_url_map(photo_item_ids, db)

    context = _template_context(request, current_user)
    context.update(
        {
            "rating_rows": rows,
            "rating_cover_urls": rating_cover_urls,
            "rating_total": total,
            "rating_page": page,
            "rating_total_pages": total_pages,
            "rating_has_prev": page > 1,
            "rating_has_next": page < total_pages,
            "rating_prev_url": _ratings_url(page=page - 1) if page > 1 else None,
            "rating_next_url": _ratings_url(page=page + 1) if page < total_pages else None,
            "rating_q": q.strip(),
            "rating_make": make.strip(),
            "rating_max_hp": hp_filter,
            "rating_year_from": year_min,
            "rating_makes": list_catalog_makes(db),
        }
    )
    return templates.TemplateResponse(request, "admin_ratings.html", context)


def _format_duration(seconds: int | None) -> str:
    if seconds is None:
        return "—"
    if seconds < 60:
        return f"{seconds} сек"
    minutes, sec = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} мин {sec} сек"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} ч {minutes} мин"


AVBY_SYNC_TRIGGER_LABELS = {
    "scheduler": "Планировщик",
    "manual": "Вручную",
    "admin": "Админ",
}

AVBY_SYNC_STATUS_LABELS = {
    "running": "В процессе",
    "success": "Успех",
    "failed": "Ошибка",
}


@router.get("/admin/avby-sync")
def admin_avby_sync_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)

    runs = db.query(AvbySyncRun).order_by(desc(AvbySyncRun.started_at)).limit(50).all()
    avby_filter = CarListing.avby_id.isnot(None)

    avby_total = db.query(CarListing).filter(avby_filter).count()
    avby_published = (
        db.query(CarListing)
        .filter(avby_filter, CarListing.status == ListingStatus.published)
        .count()
    )
    avby_archived = (
        db.query(CarListing)
        .filter(avby_filter, CarListing.status == ListingStatus.archived)
        .count()
    )
    avby_missing_byn = count_listings_missing_byn_price(db)
    catalog_models = (
        db.query(CatalogItem)
        .filter(CatalogItem.source_site == "av.by")
        .count()
    )

    last_run = runs[0] if runs else None
    last_success = (
        db.query(AvbySyncRun)
        .filter(AvbySyncRun.status == "success")
        .order_by(desc(AvbySyncRun.started_at))
        .first()
    )
    running_sync = (
        db.query(AvbySyncRun)
        .filter(AvbySyncRun.status == "running")
        .order_by(desc(AvbySyncRun.started_at))
        .first()
    )

    since_24h = datetime.utcnow() - timedelta(hours=24)
    recent_success_runs = (
        db.query(AvbySyncRun)
        .filter(AvbySyncRun.started_at >= since_24h, AvbySyncRun.status == "success")
        .all()
    )
    created_24h = sum(run.created_count for run in recent_success_runs)
    updated_24h = sum(run.updated_count for run in recent_success_runs)
    pages_24h = sum(run.pages_fetched_count for run in recent_success_runs)
    syncs_24h = len(recent_success_runs)

    run_ids = [run.id for run in runs]
    vin_checks_by_run: dict[int, list[AvbySyncRunVinCheck]] = {}
    if run_ids:
        vin_check_rows = (
            db.query(AvbySyncRunVinCheck)
            .filter(AvbySyncRunVinCheck.sync_run_id.in_(run_ids))
            .all()
        )
        for row in vin_check_rows:
            vin_checks_by_run.setdefault(row.sync_run_id, []).append(row)

    run_rows = []
    for run in runs:
        duration_sec = None
        if run.started_at and run.finished_at:
            duration_sec = int((run.finished_at - run.started_at).total_seconds())
        vin_summary = summarize_sync_run_vin_checks(vin_checks_by_run.get(run.id, []))
        run_rows.append(
            {
                "run": run,
                "duration": _format_duration(duration_sec),
                "trigger_label": AVBY_SYNC_TRIGGER_LABELS.get(run.trigger, run.trigger),
                "status_label": AVBY_SYNC_STATUS_LABELS.get(run.status, run.status),
                "vin_summary": vin_summary,
            }
        )

    last_run_duration = None
    if last_run and last_run.started_at and last_run.finished_at:
        last_run_duration = _format_duration(
            int((last_run.finished_at - last_run.started_at).total_seconds())
        )

    context = _template_context(request, current_user)
    context.update(
        {
            "runs": run_rows,
            "avby_total": avby_total,
            "avby_published": avby_published,
            "avby_archived": avby_archived,
            "avby_missing_byn": avby_missing_byn,
            "catalog_models": catalog_models,
            "last_run": last_run,
            "last_run_duration": last_run_duration,
            "last_success": last_success,
            "running_sync": running_sync,
            "created_24h": created_24h,
            "updated_24h": updated_24h,
            "pages_24h": pages_24h,
            "syncs_24h": syncs_24h,
            "trigger_labels": AVBY_SYNC_TRIGGER_LABELS,
            "status_labels": AVBY_SYNC_STATUS_LABELS,
        }
    )
    return templates.TemplateResponse(request, "admin_avby_sync.html", context)


@router.get("/admin/archived-listings")
def admin_archived_listings_page(
    request: Request,
    reason: str = Query(default="all"),
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)

    allowed_reasons = {
        "all",
        ARCHIVE_REASON_NON_CATALOG,
        ARCHIVE_REASON_WRONG_GENERATION,
        ARCHIVE_REASON_OTHER,
    }
    reason_filter = reason if reason in allowed_reasons else "all"
    per_page = 48
    brand_models = build_catalog_brand_model_index(db)
    generation_index = build_catalog_generation_index(db)
    scope_counts = count_archived_by_scope(
        db,
        brand_models=brand_models,
        generation_index=generation_index,
    )
    archived_total = archived_avby_listings_query(db).count()
    listings, filtered_total, reason_by_id = paginate_archived_listings(
        db,
        reason=reason_filter,
        q=q,
        page=page,
        per_page=per_page,
        brand_models=brand_models,
        generation_index=generation_index,
    )
    total_pages = max(1, (filtered_total + per_page - 1) // per_page)
    if page > total_pages and filtered_total:
        pairs = [("reason", reason_filter)] if reason_filter != "all" else []
        if q.strip():
            pairs.append(("q", q.strip()))
        pairs.append(("page", str(total_pages)))
        return RedirectResponse(url="/admin/archived-listings?" + urlencode(pairs), status_code=302)

    def _archived_url(**params) -> str:
        pairs: list[tuple[str, str]] = []
        next_reason = params.get("reason", reason_filter)
        next_q = params.get("q", q.strip())
        next_page = params.get("page", page)
        if next_reason and next_reason != "all":
            pairs.append(("reason", str(next_reason)))
        if next_q:
            pairs.append(("q", str(next_q)))
        if int(next_page or 1) > 1:
            pairs.append(("page", str(next_page)))
        query = urlencode(pairs)
        return "/admin/archived-listings" + (f"?{query}" if query else "")

    listing_rows = [
        {
            "listing": listing,
            "reason": reason_by_id.get(listing.id, ARCHIVE_REASON_OTHER),
            "reason_label": ARCHIVE_REASON_LABELS.get(
                reason_by_id.get(listing.id, ARCHIVE_REASON_OTHER),
                "Другое",
            ),
        }
        for listing in listings
    ]

    context = _template_context(request, current_user)
    context.update(
        {
            "archived_total": archived_total,
            "scope_counts": scope_counts,
            "listing_rows": listing_rows,
            "archived_q": q.strip(),
            "archived_reason": reason_filter,
            "archived_page": page,
            "archived_total_filtered": filtered_total,
            "archived_total_pages": total_pages,
            "archived_has_prev": page > 1,
            "archived_has_next": page < total_pages,
            "archived_prev_url": _archived_url(page=page - 1) if page > 1 else None,
            "archived_next_url": _archived_url(page=page + 1) if page < total_pages else None,
            "archived_reason_labels": ARCHIVE_REASON_LABELS,
            "archived_filter_urls": {
                "all": _archived_url(reason="all", page=1),
                ARCHIVE_REASON_NON_CATALOG: _archived_url(reason=ARCHIVE_REASON_NON_CATALOG, page=1),
                ARCHIVE_REASON_WRONG_GENERATION: _archived_url(reason=ARCHIVE_REASON_WRONG_GENERATION, page=1),
                ARCHIVE_REASON_OTHER: _archived_url(reason=ARCHIVE_REASON_OTHER, page=1),
            },
        }
    )
    return templates.TemplateResponse(request, "admin_archived_listings.html", context)


def _auction_list_url(
    *,
    country: str = "",
    q: str = "",
    make: str = "",
    model: str = "",
    phase: str = "",
    page: int = 1,
) -> str:
    pairs: list[tuple[str, str]] = []
    country_code = (country or "").strip().upper()
    if country_code:
        pairs.append(("country", country_code))
    query_text = (q or "").strip()
    if query_text:
        pairs.append(("q", query_text))
    make_text = (make or "").strip()
    if make_text:
        pairs.append(("make", make_text))
    model_text = (model or "").strip()
    if make_text and model_text:
        pairs.append(("model", model_text))
    phase_text = (phase or "").strip().lower()
    if phase_text in {"upcoming", "live"}:
        pairs.append(("phase", phase_text))
    if int(page or 1) > 1:
        pairs.append(("page", str(int(page))))
    query = urlencode(pairs)
    return "/auctions" + (f"?{query}" if query else "")


@router.get("/auctions")
@router.get("/admin/auctions")
def admin_auctions_page(
    request: Request,
    country: str = Query(default=""),
    q: str = Query(default=""),
    make: str = Query(default=""),
    model: str = Query(default=""),
    phase: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
):
    if request.url.path.startswith("/admin/"):
        return RedirectResponse(url="/auctions", status_code=302)
    current_user = _resolve_user_from_request(request, db)

    from app.bca_admin import auction_admin_view

    view = auction_admin_view(
        db,
        country=country,
        q=q,
        make=make,
        model=model,
        phase=phase,
        page=page,
    )
    if page > view["page"] and view["total"]:
        return RedirectResponse(
            url=_auction_list_url(
                country=country,
                q=q,
                make=make,
                model=model,
                phase=phase,
                page=view["page"],
            ),
            status_code=302,
        )

    context = _template_context(request, current_user)
    context.update(
        {
            "auction_rows": view["rows"],
            "auction_shown": view["total"],
            "auction_lot_total": view["total"],
            "auction_catalog_total": view["lot_total"],
            "auction_filters_active": view["filters_active"],
            "auction_count": view["auction_count"],
            "auction_countries": view["countries"],
            "auction_country": (country or "").strip().upper(),
            "auction_q": q.strip(),
            "auction_make": view["make"],
            "auction_model": view["model"],
            "auction_phase": view["phase"],
            "auction_makes": view["makes"],
            "auction_models": view["models"],
            "auction_models_by_make": view["models_by_make"],
            "auction_page": view["page"],
            "auction_total_pages": view["total_pages"],
            "auction_has_prev": view["page"] > 1,
            "auction_has_next": view["page"] < view["total_pages"],
            "auction_prev_url": _auction_list_url(
                country=country,
                q=q,
                make=make,
                model=model,
                phase=phase,
                page=view["page"] - 1,
            )
            if view["page"] > 1
            else None,
            "auction_next_url": _auction_list_url(
                country=country,
                q=q,
                make=make,
                model=model,
                phase=phase,
                page=view["page"] + 1,
            )
            if view["page"] < view["total_pages"]
            else None,
            "auction_reset_url": _auction_list_url(
                country=country, q="", make="", model="", phase="", page=1
            ),
            "auction_all_countries_url": _auction_list_url(
                country="",
                q=q,
                make=make,
                model=model,
                phase=phase,
                page=1,
            ),
            "auction_country_links": [
                {
                    "code": item["code"],
                    "label": item["label"],
                    "count": item["count"],
                    "url": _auction_list_url(
                        country=item["code"],
                        q=q,
                        make=make,
                        model=model,
                        phase=phase,
                        page=1,
                    ),
                }
                for item in view["countries"]
            ],
        }
    )
    return templates.TemplateResponse(request, "admin_auctions.html", context)


@router.get("/auctions/{lot_id}")
def auction_lot_page(lot_id: int, request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    from app.bca_admin import auction_lot_view

    lot = auction_lot_view(db, lot_id)
    if lot is None:
        raise HTTPException(status_code=404, detail="Объявление не найдено")
    context = _template_context(request, current_user)
    context["auction_lot"] = lot
    return templates.TemplateResponse(request, "auction_lot.html", context)


@router.get("/admin/eu-check")
def admin_eu_check_page(
    request: Request,
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
):
    from app.eu_listing_check import (
        count_eu_check_pending,
        format_eu_check_reason,
        paginate_eu_check_pending,
    )

    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)

    per_page = 48
    listings, filtered_total = paginate_eu_check_pending(
        db,
        q=q,
        page=page,
        per_page=per_page,
    )
    pending_total = count_eu_check_pending(db)
    total_pages = max(1, (filtered_total + per_page - 1) // per_page)
    if page > total_pages and filtered_total:
        pairs = [("page", str(total_pages))]
        if q.strip():
            pairs.insert(0, ("q", q.strip()))
        return RedirectResponse(url="/admin/eu-check?" + urlencode(pairs), status_code=302)

    def _eu_check_url(**params) -> str:
        pairs: list[tuple[str, str]] = []
        next_q = params.get("q", q.strip())
        next_page = params.get("page", page)
        if next_q:
            pairs.append(("q", str(next_q)))
        if int(next_page or 1) > 1:
            pairs.append(("page", str(next_page)))
        query = urlencode(pairs)
        return "/admin/eu-check" + (f"?{query}" if query else "")

    listing_rows = [
        {
            "listing": listing,
            "reason_label": format_eu_check_reason(listing.eu_check_reason),
            "source_label": "autoplius.lt" if listing.source == "autoplius" else "auto24.ee",
        }
        for listing in listings
    ]

    context = _template_context(request, current_user)
    context.update(
        {
            "listing_rows": listing_rows,
            "eu_check_total": pending_total,
            "eu_check_total_filtered": filtered_total,
            "eu_check_q": q.strip(),
            "eu_check_page": page,
            "eu_check_total_pages": total_pages,
            "eu_check_has_prev": page > 1,
            "eu_check_has_next": page < total_pages,
            "eu_check_prev_url": _eu_check_url(page=page - 1) if page > 1 else None,
            "eu_check_next_url": _eu_check_url(page=page + 1) if page < total_pages else None,
        }
    )
    return templates.TemplateResponse(request, "admin_eu_check.html", context)


@router.get("/admin/listings-without-byn")
def admin_listings_without_byn_page(
    request: Request,
    q: str = Query(default=""),
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)

    per_page = 48
    listings, filtered_total = paginate_listings_missing_byn_price(
        db,
        q=q,
        page=page,
        per_page=per_page,
    )
    missing_byn_total = count_listings_missing_byn_price(db)
    total_pages = max(1, (filtered_total + per_page - 1) // per_page)
    if page > total_pages and filtered_total:
        pairs = [("page", str(total_pages))]
        if q.strip():
            pairs.insert(0, ("q", q.strip()))
        return RedirectResponse(url="/admin/listings-without-byn?" + urlencode(pairs), status_code=302)

    def _missing_byn_url(**params) -> str:
        pairs: list[tuple[str, str]] = []
        next_q = params.get("q", q.strip())
        next_page = params.get("page", page)
        if next_q:
            pairs.append(("q", str(next_q)))
        if int(next_page or 1) > 1:
            pairs.append(("page", str(next_page)))
        query = urlencode(pairs)
        return "/admin/listings-without-byn" + (f"?{query}" if query else "")

    avby_filter = CarListing.avby_id.isnot(None)
    avby_published = (
        db.query(CarListing)
        .filter(avby_filter, CarListing.status == ListingStatus.published)
        .count()
    )
    avby_archived = (
        db.query(CarListing)
        .filter(avby_filter, CarListing.status == ListingStatus.archived)
        .count()
    )

    context = _template_context(request, current_user)
    context.update(
        {
            "listing_rows": listings,
            "missing_byn_total": missing_byn_total,
            "missing_byn_total_filtered": filtered_total,
            "missing_byn_q": q.strip(),
            "missing_byn_page": page,
            "missing_byn_total_pages": total_pages,
            "missing_byn_has_prev": page > 1,
            "missing_byn_has_next": page < total_pages,
            "missing_byn_prev_url": _missing_byn_url(page=page - 1) if page > 1 else None,
            "missing_byn_next_url": _missing_byn_url(page=page + 1) if page < total_pages else None,
            "avby_published": avby_published,
            "avby_archived": avby_archived,
        }
    )
    return templates.TemplateResponse(request, "admin_listings_without_byn.html", context)


@router.get("/admin/avby-sync/{run_id}")
def admin_avby_sync_run_page(request: Request, run_id: int, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)

    run = db.query(AvbySyncRun).filter(AvbySyncRun.id == run_id).first()
    if run is None:
        return RedirectResponse(url="/admin/avby-sync", status_code=302)

    checks = (
        db.query(AvbySyncRunVinCheck)
        .filter(AvbySyncRunVinCheck.sync_run_id == run_id)
        .order_by(AvbySyncRunVinCheck.id.asc())
        .all()
    )
    listing_ids = {check.listing_id for check in checks}
    listings_by_id: dict[int, CarListing] = {}
    if listing_ids:
        listings_by_id = {
            listing.id: listing
            for listing in db.query(CarListing).filter(CarListing.id.in_(listing_ids)).all()
        }

    check_rows = []
    for check in checks:
        listing = listings_by_id.get(check.listing_id)
        check_rows.append(
            {
                "check": check,
                "listing": listing,
                "phase_label": PHASE_LABELS.get(check.phase, check.phase),
            }
        )

    duration_sec = None
    if run.started_at and run.finished_at:
        duration_sec = int((run.finished_at - run.started_at).total_seconds())

    context = _template_context(request, current_user)
    context.update(
        {
            "run": run,
            "run_duration": _format_duration(duration_sec),
            "trigger_label": AVBY_SYNC_TRIGGER_LABELS.get(run.trigger, run.trigger),
            "status_label": AVBY_SYNC_STATUS_LABELS.get(run.status, run.status),
            "vin_summary": summarize_sync_run_vin_checks(checks),
            "check_rows": check_rows,
            "trigger_labels": AVBY_SYNC_TRIGGER_LABELS,
            "status_labels": AVBY_SYNC_STATUS_LABELS,
        }
    )
    return templates.TemplateResponse(request, "admin_avby_sync_run.html", context)


AVBY_ACCOUNT_STATUS_LABELS = {
    "confirmed": "Подтверждён",
    "phone_verified": "Телефон OK",
    "failed": "Ошибка",
    "mailtm_only": "Только почта",
    "pending": "Ожидает",
}

AVBY_ACCOUNT_PURPOSE_LABELS = {
    "parser": "Парсер",
    "vin_test": "VIN",
}


@router.get("/admin/avby-accounts")
def admin_avby_accounts_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)

    rows = db.query(AvbyServiceAccount).order_by(AvbyServiceAccount.created_at.desc()).all()
    accounts = []
    for account in rows:
        item = serialize_account_public(account)
        item["registered_at"] = account.registered_at
        item["created_at"] = account.created_at
        accounts.append(item)

    confirmed = sum(1 for row in rows if row.status in {"confirmed", "phone_verified"})
    vin_pool = list_active_vin_accounts(db)
    vin_daily = build_vin_fetch_daily_stats(db, days=14)
    context = _template_context(request, current_user)
    context.update(
        {
            "accounts": accounts,
            "json_path": settings.avby_accounts_json_path,
            "status_labels": AVBY_ACCOUNT_STATUS_LABELS,
            "purpose_labels": AVBY_ACCOUNT_PURPOSE_LABELS,
            "vin_daily": vin_daily,
            "stats": {
                "total": len(rows),
                "confirmed": confirmed,
                "with_api_key": sum(1 for row in rows if row.api_key),
                "active": sum(1 for row in rows if row.is_active),
                "vin_rotation": len(vin_pool),
                "failed": sum(1 for row in rows if row.status == "failed"),
            },
        }
    )
    return templates.TemplateResponse(request, "admin_avby_accounts.html", context)


@router.get("/admin/business-sellers")
def admin_business_sellers_page(
    request: Request,
    q: str | None = Query(default=None),
    seller: str | None = Query(default=None),
    sort: str = Query(default="archived_sum"),
    dir: str = Query(default="desc"),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)

    seller_q = (q or "").strip()
    selected_name = (seller or "").strip()
    seller_sort = BusinessSellerSort(sort=sort, direction=dir).normalized()
    summary, seller_rows = build_business_seller_report(db, q=seller_q or None, sort=seller_sort)

    selected_seller = None
    seller_listing_rows: list = []
    if selected_name:
        selected_seller, seller_listing_rows = build_business_seller_listings(db, selected_name)

    context = _template_context(request, current_user)
    context.update(
        {
            "summary": summary,
            "seller_rows": seller_rows,
            "seller_q": seller_q,
            "seller_sort": seller_sort,
            "seller_sort_urls": {
                column: seller_sort.toggle_url(column, q=seller_q or None)
                for column in BUSINESS_SELLER_SORT_COLUMNS
            },
            "selected_seller": selected_seller,
            "seller_listing_rows": seller_listing_rows,
        }
    )
    return templates.TemplateResponse(request, "admin_business_sellers.html", context)


@router.get("/admin/messages")
def admin_messages_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    redirect = _admin_page_redirect(current_user)
    if redirect:
        return redirect
    context = _template_context(request, current_user)
    return templates.TemplateResponse(request, "admin_messages.html", context)


@router.get("/admin/customs")
def admin_customs_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    redirect = _admin_page_redirect(current_user)
    if redirect:
        return redirect
    context = _template_context(request, current_user)
    makes = list_customs_catalog_makes(db)
    if not makes:
        makes = public_make_names(db)
    if not makes:
        vehicle_specs = list_customs_vehicle_specs(db, active_only=True)
        makes = sorted({row.make for row in vehicle_specs}, key=lambda m: m.lower())
    context["customs_makes"] = makes
    return templates.TemplateResponse(request, "admin_customs.html", context)


@router.get("/admin/featured")
def admin_featured_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    redirect = _admin_page_redirect(current_user)
    if redirect:
        return redirect
    rows = list_featured_rows(db)
    listing_ids = [row.listing_id for row in rows]
    listings = db.query(CarListing).filter(CarListing.id.in_(listing_ids)).all() if listing_ids else []
    by_id = {item.id: item for item in listings}
    customs_map = build_listing_customs_map(db, listings) if listings else {}
    featured_rows = []
    for row in rows:
        listing = by_id.get(row.listing_id)
        customs = customs_map.get(row.listing_id)
        featured_rows.append(
            {
                "id": row.id,
                "listing_id": row.listing_id,
                "sort_weight": row.sort_weight,
                "is_active": row.is_active,
                "listing": listing,
                "release_date": customs.release_date if customs else None,
            }
        )
    context = _template_context(request, current_user)
    context["featured_rows"] = featured_rows
    context["home_limit"] = FEATURED_HOME_LIMIT
    context["pool_limit"] = FEATURED_POOL_LIMIT
    return templates.TemplateResponse(request, "admin_featured.html", context)


@router.get("/admin/site-leads")
def admin_site_leads_page(request: Request, status: str | None = None, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    redirect = _admin_page_redirect(current_user)
    if redirect:
        return redirect
    context = _template_context(request, current_user)
    context["leads"] = list_site_leads(db, limit=300, status=status)
    context["funnel"] = site_lead_funnel(db)
    context["lead_statuses"] = LEAD_STATUSES
    context["lead_currencies"] = LEAD_CURRENCIES
    context["active_status"] = status or ""
    return templates.TemplateResponse(request, "admin_site_leads.html", context)


@router.get("/admin/contracts")
def admin_contracts_page():
    # Contracts UI moved to the numeric IP portal only.
    raise HTTPException(status_code=404, detail="Not Found")


def _desk_root() -> str:
    raw = (settings.desk_portal_path or "73948126").strip().strip("/")
    return f"/{raw or '73948126'}"


def _desk_contracts_redirect(current_user) -> RedirectResponse | None:
    root = _desk_root()
    login = f"{root}?next={root}/contracts"
    if current_user is None:
        return RedirectResponse(url=login, status_code=302)
    if current_user.role in {UserRole.admin, UserRole.staff}:
        return None
    return RedirectResponse(url=login, status_code=302)


@router.get("/73948126")
@router.get("/73948126/")
def desk_login_page(request: Request, db: Session = Depends(get_db)):
    # Served on bare IP via nginx; blocked on auto160.ru host.
    current_user = _resolve_user_from_request(request, db)
    root = _desk_root()
    if current_user is not None and current_user.role in {UserRole.admin, UserRole.staff}:
        return RedirectResponse(url=f"{root}/contracts", status_code=302)
    return templates.TemplateResponse(
        request,
        "desk_login.html",
        {"request": request, "seo_noindex": True, "desk_root": root},
    )


@router.get("/73948126/contracts")
def desk_contracts_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    redirect = _desk_contracts_redirect(current_user)
    if redirect:
        return redirect
    context = _template_context(request, current_user)
    context["seo_noindex"] = True
    context["desk_root"] = _desk_root()
    return templates.TemplateResponse(request, "desk_contracts.html", context)


@router.get("/73948126/sold")
def desk_sold_page(request: Request, db: Session = Depends(get_db)):
    """Sold-cars archive (Excel import). Admin role only — staff (dir_max) is redirected."""
    current_user = _resolve_user_from_request(request, db)
    root = _desk_root()
    if current_user is None or current_user.role != UserRole.admin:
        return RedirectResponse(url=f"{root}?next={root}/sold", status_code=302)
    context = _template_context(request, current_user)
    context["seo_noindex"] = True
    context["desk_root"] = root
    return templates.TemplateResponse(request, "desk_sold.html", context)


@router.get("/admin/blog")
def admin_blog_list_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    redirect = _admin_page_redirect(current_user)
    if redirect:
        return redirect
    context = _template_context(request, current_user)
    context["posts"] = list_all_blog_posts(db)
    return templates.TemplateResponse(request, "admin_blog.html", context)


@router.get("/admin/blog/new")
def admin_blog_new_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    redirect = _admin_page_redirect(current_user)
    if redirect:
        return redirect
    context = _template_context(request, current_user)
    context["post"] = None
    return templates.TemplateResponse(request, "admin_blog_edit.html", context)


@router.get("/admin/blog/{post_id}/edit")
def admin_blog_edit_page(request: Request, post_id: int, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    redirect = _admin_page_redirect(current_user)
    if redirect:
        return redirect
    post = get_blog_post(db, post_id)
    if post is None:
        return RedirectResponse(url="/admin/blog", status_code=302)
    context = _template_context(request, current_user)
    context["post"] = post
    return templates.TemplateResponse(request, "admin_blog_edit.html", context)


@router.get("/admin/price-stats")
def admin_price_stats_page(
    request: Request,
    q: str | None = Query(default=None),
    make: str | None = Query(default=None),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)

    q_clean = (q or "").strip() or None
    make_clean = (make or "").strip() or None
    status_clean = (status or "").strip() or None
    if status_clean and status_clean not in RESOLVE_STATUS_LABELS:
        status_clean = None

    per_page = 50
    rows, total = list_price_stat_targets(
        db,
        q=q_clean,
        make=make_clean,
        status=status_clean,
        page=page,
        per_page=per_page,
    )
    total_pages = max((total + per_page - 1) // per_page, 1)
    if page > total_pages:
        page = total_pages
        rows, total = list_price_stat_targets(
            db,
            q=q_clean,
            make=make_clean,
            status=status_clean,
            page=page,
            per_page=per_page,
        )

    base_qs = list_query_string(q=q_clean, make=make_clean, status=status_clean)
    prev_qs = list_query_string(q=q_clean, make=make_clean, status=status_clean, page=page - 1)
    next_qs = list_query_string(q=q_clean, make=make_clean, status=status_clean, page=page + 1)
    context = _template_context(request, current_user)
    context.update(
        {
            "summary": build_price_stats_summary(db),
            "rows": rows,
            "makes": list_makes(db),
            "q": q_clean or "",
            "make": make_clean or "",
            "status": status_clean or "",
            "status_labels": RESOLVE_STATUS_LABELS,
            "page": page,
            "total": total,
            "total_pages": total_pages,
            "has_prev": page > 1,
            "has_next": page < total_pages,
            "prev_url": f"/admin/price-stats?{prev_qs}" if page > 1 else None,
            "next_url": f"/admin/price-stats?{next_qs}" if page < total_pages else None,
            "list_base_qs": base_qs,
        }
    )
    return templates.TemplateResponse(request, "admin_price_stats.html", context)


@router.get("/admin/price-stats/{target_id}")
def admin_price_stats_detail_page(
    request: Request,
    target_id: int,
    year: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)

    detail = build_target_detail(db, target_id, selected_year=year)
    if detail is None:
        return RedirectResponse(url="/admin/price-stats", status_code=302)

    context = _template_context(request, current_user)
    context["detail"] = detail
    return templates.TemplateResponse(request, "admin_price_stats_detail.html", context)


@router.get("/admin/arbitrage")
def admin_arbitrage_page(
    request: Request,
    q: str | None = Query(default=None),
    make: str | None = Query(default=None),
    max_hp: int | None = Query(default=None, ge=1, le=1000),
    max_price_usd: float | None = Query(default=None, ge=1000, le=200000),
    min_sold_n: int | None = Query(default=8, ge=1, le=200),
    max_median_days: float | None = Query(default=None, ge=1, le=365),
    year_from: int | None = Query(default=None, ge=1990, le=2035),
    year_to: int | None = Query(default=None, ge=1990, le=2035),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)

    filters = parse_arbitrage_filters(
        max_hp=max_hp,
        max_price_usd=max_price_usd,
        min_sold_n=min_sold_n,
        max_median_days=max_median_days,
        year_from=year_from,
        year_to=year_to,
        make=make,
        q=q,
    )
    rows, kpi = list_arbitrage_niches(db, filters)
    charts = arbitrage_chart_payload(rows)
    coverage = arbitrage_coverage_hint(db)
    makes = list_arbitrage_makes(db, filters)
    context = _template_context(request, current_user)
    context.update(
        {
            "rows": [r.as_dict() for r in rows],
            "kpi": kpi,
            "charts": charts,
            "coverage": coverage,
            "makes": makes,
            "q": filters.q or "",
            "make": filters.make or "",
            "max_hp": filters.max_hp or "",
            "max_price_usd": int(filters.max_price_usd) if filters.max_price_usd else "",
            "min_sold_n": filters.min_sold_n,
            "max_median_days": (
                int(filters.max_median_days) if filters.max_median_days else ""
            ),
            "year_from": filters.year_from or "",
            "year_to": filters.year_to or "",
            "reset_url": "/admin/arbitrage",
        }
    )
    return templates.TemplateResponse(request, "admin_arbitrage.html", context)


@router.get("/admin/arbitrage/{year_stat_id}")
def admin_arbitrage_detail_page(
    request: Request,
    year_stat_id: int,
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)

    detail = get_arbitrage_niche_detail(db, year_stat_id)
    if detail is None:
        return RedirectResponse(url="/admin/arbitrage", status_code=302)

    context = _template_context(request, current_user)
    context["detail"] = detail
    context["detail_charts"] = {
        "histogram": detail.get("histogram") or {},
        "price_history": detail.get("price_history") or {},
    }
    return templates.TemplateResponse(request, "admin_arbitrage_detail.html", context)


@router.get("/admin/analytics")
def admin_analytics_page(
    request: Request,
    tab: str = Query(default="traffic"),
    days: int = Query(default=7, ge=1, le=90),
    page: int = Query(default=1, ge=1),
    sort: str = Query(default="dates"),
    dir: str = Query(default="desc"),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)

    active_tab = "vin" if tab == "vin" else "traffic"
    context = _template_context(request, current_user)
    context.update(
        {
            "active_tab": active_tab,
            "days": days,
            "day_options": [1, 7, 14, 30],
            "event_labels": EVENT_LABELS,
            "refresh_seconds": 30,
        }
    )

    if active_tab == "vin":
        per_page = 50
        vin_sort = VinListingSort(sort=sort, direction=dir).normalized()
        vin_rows, vin_total = build_vin_listings_report(
            db,
            page=page,
            per_page=per_page,
            sort=vin_sort,
        )
        total_pages = max((vin_total + per_page - 1) // per_page, 1)
        if page > total_pages:
            page = total_pages
            vin_rows, vin_total = build_vin_listings_report(
                db,
                page=page,
                per_page=per_page,
                sort=vin_sort,
            )
        context.update(
            {
                "vin_rows": vin_rows,
                "vin_total": vin_total,
                "vin_page": page,
                "vin_total_pages": total_pages,
                "vin_has_prev": page > 1,
                "vin_has_next": page < total_pages,
                "vin_sort": vin_sort,
                "vin_sort_columns": SORT_COLUMNS,
                "vin_sort_urls": {
                    column: f"/admin/analytics?{vin_sort.toggle_url(column)}"
                    for column in SORT_COLUMNS
                },
                "vin_prev_url": f"/admin/analytics?{vin_sort.query_string(page=page - 1)}" if page > 1 else None,
                "vin_next_url": f"/admin/analytics?{vin_sort.query_string(page=page + 1)}" if page < total_pages else None,
            }
        )
    else:
        summary = build_analytics_summary(db, days=days)
        context.update(summary)

    return templates.TemplateResponse(request, "admin_analytics.html", context)


@router.get("/admin/logs")
def admin_logs_page(
    request: Request,
    service: str = Query(default="api"),
    lines: int = Query(default=200, ge=10, le=2000),
    db: Session = Depends(get_db),
):
    current_user = _resolve_user_from_request(request, db)
    if not current_user:
        return RedirectResponse(url="/login", status_code=302)
    if current_user.role != UserRole.admin:
        return RedirectResponse(url="/", status_code=302)

    if service not in LOG_SERVICES:
        service = "api"
    content, path = tail_log(service, lines=lines)

    services = [{"id": service_id, "label": LOG_SERVICE_LABELS[service_id]} for service_id in LOG_SERVICES]
    context = _template_context(request, current_user)
    context.update(
        {
            "service": service,
            "lines": lines,
            "line_options": [100, 200, 500, 1000],
            "services": services,
            "log_content": content,
            "log_path": str(path) if path else None,
            "log_dir": str(log_dir()),
            "log_timezone": str(log_timezone()),
            "refresh_seconds": 5,
            "fetched_at": format_log_time(),
        }
    )
    return templates.TemplateResponse(request, "admin_logs.html", context)


@router.get("/logout")
def logout_page(request: Request, db: Session = Depends(get_db)):
    current_user = _resolve_user_from_request(request, db)
    if current_user:
        record_auth_event(request, current_user, "logout")
    response = RedirectResponse(url="/login", status_code=302)
    response.delete_cookie("access_token", path="/")
    response.delete_cookie("refresh_token", path="/")
    return response
