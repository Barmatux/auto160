"""SEO helpers: meta tags, robots.txt, sitemap.xml, JSON-LD."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urlencode

from fastapi import Request
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.body_type_labels import exclude_hidden_body_type
from app.config import settings
from app.listing_display import build_listing_price_display
from app.models import CarListing, CatalogItem, ListingStatus

# Europe sources shown on the public /eu feed (Belarus/av.by detail URLs stay out of sitemap).
_SITEMAP_PUBLIC_LISTING_SOURCES = ("autoplius", "auto24")

SITE_NAME = "Auto160"
DEFAULT_DESCRIPTION = (
    "Auto160 — подбор авто до 160 л.с. в Европе и Беларуси: каталог комплектаций, "
    "проверка VIN и даты ввоза, сопровождение покупки. Объявления из Беларуси — на av.by."
)

# City landings that are allowed to be indexed (unique title/H1/canonical).
INDEXABLE_CITIES = frozenset({"Минск", "Гродно", "Брест", "Гомель"})

NOINDEX_PREFIXES = (
    "/admin",
    "/auctions",
    "/login",
    "/register",
    "/logout",
    "/profile",
    "/create-listing",
    "/design-preview",
    "/catalog/compare",
)

STATIC_SEO: dict[str, tuple[str, str]] = {
    "/": (
        "Подберём авто из Беларуси под льготный утильсбор — Auto160",
        "Авто из Беларуси под льготный утильсбор за 3 дня и подбор из Европы: "
        "проверка VIN, расчёт таможни, доставка в Москву и регионы.",
    ),
    "/catalog": (
        "Каталог авто до 160 л.с. — Auto160",
        "Комплектации автомобилей до 160 л.с.: марки, модели, поколения, характеристики и фото.",
    ),
    "/by": (
        "Авто из Беларуси под льготный утильсбор — Auto160",
        "Заявка на подбор или ссылка av.by: проверим дату ввоза, мощность до 160 л.с. и доставим авто в Москву и регионы.",
    ),
    "/listings": (
        "Лента объявлений авто под льготный утильсбор (до 160 л.с.) — Auto160",
        "Актуальные объявления автомобилей до 160 л.с. в Беларуси: фильтры по марке, городу и параметрам.",
    ),
    "/inspection": (
        "Проверка даты ввоза по VIN — Auto160",
        "VIN или ссылка av.by: дата ввоза из базы ГТК и оценка льготного утильсбора на РФ.",
    ),
    "/calculator": (
        "Калькулятор растаможки и утильсбора — Auto160",
        "Расчёт пошлины и утильсбора для легкового авто в РФ по марке и модели. Льгота физлиц — до 160 л.с. и 3000 см³.",
    ),
    "/guides/vin": (
        "Проверка VIN и таможня РБ: как пользоваться — Auto160",
        "Как проверить VIN автомобиля в Беларуси: база ГТК, что смотреть в отчёте и как не купить проблемное авто.",
    ),
    "/guides/do-160-hp": (
        "Зачем выбирать авто до 160 л.с. в Беларуси — Auto160",
        "Почему порог 160 л.с. важен при выборе авто в Беларуси: налоги, страховка, эксплуатация и подбор на Auto160.",
    ),
    "/privacy": (
        "Политика персональных данных — Auto160",
        "Как Auto160 (ООО «Сканди Моторс») обрабатывает персональные данные, cookie и аналитику.",
    ),
    "/oferta": (
        "Условия оказания услуг — Auto160",
        "Общие условия оказания услуг Auto160 (ООО «Сканди Моторс»): состав услуг, оплата, возврат и ответственность.",
    ),
    "/requisites": (
        "Реквизиты ООО «Сканди Моторс» — Auto160",
        "Реквизиты оператора Auto160: ООО «Сканди Моторс», УНП 193866357, адрес и банковские реквизиты.",
    ),
    "/blog": (
        "Блог — Auto160",
        "Статьи Auto160 об импорте авто из Беларуси и Европы, растаможке и подборе под льготный утильсбор.",
    ),
}


@dataclass
class SeoMeta:
    title: str
    description: str
    path: str | None = None
    image: str | None = None
    noindex: bool | None = None
    json_ld: list[dict[str, Any]] = field(default_factory=list)
    h1: str | None = None
    intro: str | None = None


def _truncate(value: str, limit: int) -> str:
    cleaned = " ".join(value.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def site_base_url(request: Request | None = None) -> str:
    configured = (settings.public_site_url or "").strip().rstrip("/")
    if configured:
        return configured
    if request is not None:
        return str(request.base_url).rstrip("/")
    return "https://auto160.ru"


def absolute_url(base: str, url: str | None) -> str | None:
    if not url:
        return None
    if url.startswith(("http://", "https://")):
        return url
    if url.startswith("/"):
        return f"{base}{url}"
    return f"{base}/{url}"


def _should_noindex(path: str) -> bool:
    return any(path.startswith(prefix) for prefix in NOINDEX_PREFIXES)


def seo_meta_for_request(request: Request, meta: SeoMeta | None = None) -> SeoMeta:
    path = request.url.path
    if meta is not None:
        return meta
    if path in STATIC_SEO:
        title, description = STATIC_SEO[path]
        return SeoMeta(title=title, description=description, path=path)
    return SeoMeta(title=SITE_NAME, description=DEFAULT_DESCRIPTION, path=path)


def dumps_json_ld(blocks: list[dict[str, Any]]) -> str:
    return json.dumps(blocks, ensure_ascii=False, separators=(",", ":"))


def organization_json_ld(base: str) -> dict[str, Any]:
    from app.company import (
        COMPANY_LEGAL_ADDRESS,
        COMPANY_SHORT_NAME,
        COMPANY_UNP,
    )

    return {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": SITE_NAME,
        "legalName": COMPANY_SHORT_NAME,
        "taxID": COMPANY_UNP,
        "url": base,
        "logo": f"{base}/static/brand/logo-admin-v8-horizontal.png",
        "description": DEFAULT_DESCRIPTION,
        "address": {
            "@type": "PostalAddress",
            "streetAddress": COMPANY_LEGAL_ADDRESS,
            "addressLocality": "Минск",
            "addressCountry": "BY",
        },
    }


def website_json_ld(base: str) -> dict[str, Any]:
    return {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": SITE_NAME,
        "url": base,
        "description": DEFAULT_DESCRIPTION,
        "publisher": {"@type": "Organization", "name": SITE_NAME, "url": base},
    }


def breadcrumb_json_ld(base: str, crumbs: list[tuple[str, str]]) -> dict[str, Any]:
    elements = []
    for index, (name, path) in enumerate(crumbs, start=1):
        item = absolute_url(base, path) or f"{base}/"
        elements.append(
            {
                "@type": "ListItem",
                "position": index,
                "name": name,
                "item": item,
            }
        )
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": elements,
    }


def listing_offer_json_ld(
    listing: CarListing,
    *,
    base: str,
    cover_url: str | None = None,
) -> dict[str, Any]:
    url = f"{base}/listings/{listing.id}"
    image = absolute_url(base, cover_url)
    vehicle: dict[str, Any] = {
        "@type": "Car",
        "name": f"{listing.brand} {listing.model} {listing.year}",
        "brand": {"@type": "Brand", "name": listing.brand},
        "model": listing.model,
        "vehicleModelDate": str(listing.year) if listing.year else None,
        "mileageFromOdometer": {
            "@type": "QuantitativeValue",
            "value": listing.mileage,
            "unitCode": "KMT",
        }
        if listing.mileage is not None
        else None,
        "vehicleEngine": {
            "@type": "EngineSpecification",
            "enginePower": {
                "@type": "QuantitativeValue",
                "value": listing.engine_power_hp,
                "unitCode": "BHP",
            },
        }
        if listing.engine_power_hp
        else None,
        "vehicleTransmission": listing.transmission_type,
        "driveWheelConfiguration": listing.drive_type,
        "bodyType": listing.body_type,
        "vehicleIdentificationNumber": listing.vin if listing.vin_indicated and listing.vin else None,
        "image": image,
        "url": url,
    }
    vehicle = {k: v for k, v in vehicle.items() if v is not None}
    offer: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Offer",
        "url": url,
        "priceCurrency": "BYN",
        "price": str(listing.price) if listing.price is not None else None,
        "availability": "https://schema.org/InStock",
        "itemOffered": vehicle,
        "areaServed": listing.city,
    }
    return {k: v for k, v in offer.items() if v is not None}


def catalog_item_json_ld(
    item: CatalogItem,
    *,
    base: str,
    cover_url: str | None = None,
) -> dict[str, Any]:
    url = f"{base}/catalog/item/{item.id}"
    name_parts = [item.make, item.model]
    if item.generation:
        name_parts.append(item.generation)
    payload: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": " ".join(p for p in name_parts if p),
        "brand": {"@type": "Brand", "name": item.make},
        "model": item.model,
        "url": url,
        "image": absolute_url(base, cover_url),
        "description": _truncate(
            f"Комплектация {item.make} {item.model}"
            + (f" {item.generation}" if item.generation else "")
            + " до 160 л.с. на Auto160.",
            160,
        ),
    }
    if item.engine_power_hp:
        payload["additionalProperty"] = [
            {
                "@type": "PropertyValue",
                "name": "enginePowerHp",
                "value": item.engine_power_hp,
            }
        ]
    return {k: v for k, v in payload.items() if v is not None}


def faq_page_json_ld(base: str, path: str, questions: list[tuple[str, str]]) -> dict[str, Any]:
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "url": f"{base}{path}",
        "mainEntity": [
            {
                "@type": "Question",
                "name": q,
                "acceptedAnswer": {"@type": "Answer", "text": a},
            }
            for q, a in questions
        ],
    }


def article_json_ld(base: str, path: str, title: str, description: str) -> dict[str, Any]:
    return {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": title,
        "description": description,
        "url": f"{base}{path}",
        "author": {"@type": "Organization", "name": SITE_NAME},
        "publisher": {"@type": "Organization", "name": SITE_NAME, "url": base},
    }


def build_seo_context(request: Request, meta: SeoMeta | None = None) -> dict:
    resolved = seo_meta_for_request(request, meta)
    base = site_base_url(request)
    path = resolved.path or request.url.path
    canonical = f"{base}{path}" if path.startswith("/") else f"{base}/{path}"
    noindex = resolved.noindex if resolved.noindex is not None else _should_noindex(request.url.path)
    og_image = absolute_url(base, resolved.image) or f"{base}/static/og-default.png"
    return {
        "seo_title": resolved.title,
        "seo_description": _truncate(resolved.description, 160),
        "seo_canonical": canonical,
        "seo_og_image": og_image,
        "seo_noindex": noindex,
        "site_base_url": base,
        "seo_json_ld": resolved.json_ld,
        "seo_json_ld_script": dumps_json_ld(resolved.json_ld) if resolved.json_ld else None,
        "seo_h1": resolved.h1,
        "seo_intro": resolved.intro,
    }


BELARUS_FAQ: list[tuple[str, str]] = [
    (
        "Почему в подбор не попадают авто младше года в РБ?",
        "В подбор не берём авто, которые в Беларуси меньше года. Оставляем лоты с подтверждённой датой ввоза и мощностью до 160 л.с.",
    ),
    (
        "Как узнать дату ввоза?",
        "Введите VIN или ссылку на объявление av.by на этой странице. Покажем дату ввоза из базы ГТК.",
    ),
    (
        "Auto160 продаёт машины с av.by?",
        "Нет. Объявления размещают владельцы на av.by. Мы подбираем, проверяем дату ввоза и сопровождаем сделку. Актуальная цена и наличие — на av.by.",
    ),
    (
        "Консультация по ссылке платная?",
        "Нет. Пришлите ссылку на авто — проконсультируем бесплатно. Для подбора опишите бюджет и требования.",
    ),
]


EUROPE_FAQ: list[tuple[str, str]] = [
    (
        "Какие авто в ленте?",
        "Литва и Эстония: не старше 8 лет, двигатель до 1.9 л, мощность до 160 л.с.",
    ),
    (
        "Что входит в подбор из Европы?",
        "Подбор на европейских площадках или аукционе, проверка истории и пробега, расчёт таможни и утильсбора до сделки, сопровождение покупки и логистики, оплата по безналичному расчёту для РФ и доставка в Москву и регионы.",
    ),
    (
        "Где посчитать пошлину и утильсбор?",
        "В калькуляторе на сайте — до сделки.",
    ),
]


def europe_feed_seo_meta(base: str, *, page: int = 1, noisy: bool = False) -> SeoMeta:
    title = "Авто из Европы под льготный утильсбор — Auto160"
    if page > 1:
        title = f"Авто из Европы под льготный утильсбор, стр. {page} — Auto160"
    description = (
        "Литва и Эстония: авто до 8 лет, двигатель до 1.9 л и до 160 л.с. "
        "Подбор, расчёт таможни и доставка в Москву и регионы."
    )
    json_ld: list[dict[str, Any]] = [
        breadcrumb_json_ld(base, [("Главная", "/"), ("Авто из Европы", "/eu")]),
    ]
    if page == 1 and not noisy:
        json_ld.append(faq_page_json_ld(base, "/eu", EUROPE_FAQ))
    return SeoMeta(
        title=title,
        description=description,
        path="/eu",
        noindex=page > 1 or noisy,
        json_ld=json_ld,
        h1="Авто из Европы под льготный утильсбор",
        intro=(
            "Литва и Эстония: машины не старше 8 лет, двигатель до 1.9 л и до 160 л.с. "
            "Подберём на площадках, посчитаем пошлину и утильсбор до сделки и доставим в Москву и регионы."
        ),
    )


def belarus_seo_meta(base: str) -> SeoMeta:
    title, description = STATIC_SEO["/by"]
    return SeoMeta(
        title=title,
        description=description,
        path="/by",
        json_ld=[
            breadcrumb_json_ld(base, [("Главная", "/"), ("Авто из Беларуси", "/by")]),
            faq_page_json_ld(base, "/by", BELARUS_FAQ),
        ],
        h1="Авто из Беларуси под льготный утильсбор",
    )


def home_seo_meta(request: Request) -> SeoMeta:
    base = site_base_url(request)
    title, description = STATIC_SEO["/"]
    return SeoMeta(
        title=title,
        description=description,
        path="/",
        image="/static/og-default.png",
        json_ld=[organization_json_ld(base), website_json_ld(base)],
        h1="Подберём и привезём под ключ авто из Беларуси под льготный утильсбор в течение 3 дней",
    )


def listing_seo_meta(
    listing: CarListing,
    *,
    cover_url: str | None = None,
    base: str | None = None,
) -> SeoMeta:
    resolved_base = (base or "").rstrip("/") or "https://auto160.ru"
    hp_part = f", {listing.engine_power_hp} л.с." if listing.engine_power_hp else ""
    title = _truncate(
        f"{listing.brand} {listing.model} {listing.year}{hp_part} — {listing.city} — Auto160",
        70,
    )
    price_label = build_listing_price_display(listing.price).byn_formatted
    description = _truncate(
        f"{listing.title}. {listing.brand} {listing.model}, {listing.year} г., "
        f"{listing.mileage:,} км, {listing.city}. Цена {price_label} Br.".replace(",", " "),
        160,
    )
    crumbs = [
        ("Главная", "/"),
        ("Авто из Беларуси", "/by"),
        (f"{listing.brand} {listing.model}", f"/listings/{listing.id}"),
    ]
    return SeoMeta(
        title=title,
        description=description,
        path=f"/listings/{listing.id}",
        image=cover_url,
        json_ld=[
            breadcrumb_json_ld(resolved_base, crumbs),
            listing_offer_json_ld(listing, base=resolved_base, cover_url=cover_url),
        ],
    )


def catalog_item_seo_meta(
    item: CatalogItem,
    *,
    cover_url: str | None = None,
    base: str | None = None,
) -> SeoMeta:
    resolved_base = (base or "").rstrip("/") or "https://auto160.ru"
    generation = f", {item.generation}" if item.generation else ""
    hp_part = f", {item.engine_power_hp} л.с." if item.engine_power_hp else ""
    title = _truncate(f"{item.make} {item.model}{generation}{hp_part} — Auto160", 70)
    years = ""
    if item.year_from or item.year_to:
        years = f" Годы: {item.year_from or '?'}–{item.year_to or '?'}."
    description = _truncate(
        f"Комплектация {item.make} {item.model}{generation}.{years} "
        f"Характеристики, фото и связанные объявления на Auto160.",
        160,
    )
    crumbs = [("Главная", "/"), ("Каталог", "/catalog")]
    if item.make:
        crumbs.append((item.make, f"/catalog/models?make={quote(item.make)}"))
    if item.make and item.model:
        crumbs.append(
            (
                item.model,
                f"/catalog/generations?make={quote(item.make)}&model={quote(item.model)}",
            )
        )
    crumbs.append((title.split(" — ")[0], f"/catalog/item/{item.id}"))
    return SeoMeta(
        title=title,
        description=description,
        path=f"/catalog/item/{item.id}",
        image=cover_url,
        json_ld=[
            breadcrumb_json_ld(resolved_base, crumbs),
            catalog_item_json_ld(item, base=resolved_base, cover_url=cover_url),
        ],
        h1=f"{item.make} {item.model}{generation} до 160 л.с.",
        intro=(
            f"Характеристики комплектации {item.make} {item.model}"
            f"{generation} в каталоге Auto160 — подбор авто до 160 л.с. в Беларуси."
        ),
    )


def catalog_models_seo_meta(make: str | None, *, total: int) -> SeoMeta:
    if make:
        title = f"Модели {make} под льготный утильсбор (до 160 л.с.) — Auto160"
        description = (
            f"Модели {make} под льготный утильсбор (до 160 л.с.) в каталоге Auto160: поколения, "
            f"комплектации и объявления. Найдено моделей: {total}."
        )
        path = f"/catalog/models?make={quote(make)}"
        h1 = f"Модели {make} под льготный утильсбор (до 160 л.с.)"
        intro = (
            f"Выберите модель {make} под льготный утильсбор (до 160 л.с.): сравните поколения и "
            f"перейдите к актуальным объявлениям в Беларуси."
        )
        noindex = total <= 0
    else:
        title = "Все модели под льготный утильсбор (до 160 л.с.) — Auto160"
        description = f"Модели автомобилей до 160 л.с. в каталоге Auto160. Найдено: {total}."
        path = "/catalog/models"
        h1 = "Все модели под льготный утильсбор (до 160 л.с.)"
        intro = "Каталог моделей под льготный утильсбор (до 160 л.с.) для рынка Беларуси."
        noindex = True
    return SeoMeta(
        title=title,
        description=description,
        path=path,
        noindex=noindex,
        h1=h1,
        intro=intro,
    )


def catalog_generations_seo_meta(make: str | None, model: str | None, *, total: int) -> SeoMeta:
    if make and model:
        title = f"Поколения {make} {model} до 160 л.с. — Auto160"
        description = (
            f"Поколения {make} {model} до 160 л.с.: годы выпуска, комплектации и объявления. "
            f"Найдено: {total}."
        )
        path = f"/catalog/generations?make={quote(make)}&model={quote(model)}"
        h1 = f"Поколения {make} {model} до 160 л.с."
        intro = (
            f"Сравните поколения {make} {model} до 160 л.с. и перейдите к комплектациям "
            f"и объявлениям в Беларуси."
        )
        noindex = total <= 0
    else:
        title = "Поколения — Auto160"
        description = f"Поколения автомобилей до 160 л.с. Найдено: {total}."
        path = "/catalog/generations"
        h1 = "Поколения автомобилей"
        intro = None
        noindex = True
    return SeoMeta(
        title=title,
        description=description,
        path=path,
        noindex=noindex,
        h1=h1,
        intro=intro,
    )


def catalog_modifications_seo_meta(
    make: str | None,
    model: str | None,
    generation: str | None,
    *,
    total: int,
    extra_filters: bool = False,
) -> SeoMeta:
    parts = [part for part in (make, model, generation) if part]
    label = " ".join(parts) if parts else "Комплектации"
    if make and model:
        title = f"{label} до 160 л.с. — Auto160"
        description = (
            f"Комплектации {label} до 160 л.с.: характеристики, фото и объявления. Найдено: {total}."
        )
        h1 = f"{label} до 160 л.с. в Беларуси"
        intro = (
            f"Подбор комплектаций {label} с мощностью до 160 л.с. — сравните параметры "
            f"и смотрите связанные объявления."
        )
        noindex = extra_filters or total <= 0
    else:
        title = f"{label} — Auto160"
        description = f"Комплектации {label} до 160 л.с. Найдено: {total}."
        h1 = label
        intro = None
        noindex = True
    query: list[str] = []
    if make:
        query.append(f"make={quote(make)}")
    if model:
        query.append(f"model={quote(model)}")
    if generation:
        query.append(f"generation={quote(generation)}")
    path = "/catalog/modifications"
    if query:
        path = f"{path}?{'&'.join(query)}"
    return SeoMeta(
        title=title,
        description=description,
        path=path,
        noindex=noindex,
        h1=h1,
        intro=intro,
    )


def listings_feed_seo_meta(
    *,
    city: str | None = None,
    brand: str | None = None,
    model: str | None = None,
    page: int = 1,
    total: int = 0,
    noisy_filters: bool = False,
) -> SeoMeta:
    """Build SEO for /listings. Only clean city or brand(+model) landings are indexed."""
    indexable_city = bool(city and city in INDEXABLE_CITIES and not brand and not noisy_filters and page == 1)
    indexable_brand = bool(brand and not city and not noisy_filters and page == 1)

    if indexable_city:
        title = f"Авто до 160 л.с. в городе {city} — Auto160"
        description = (
            f"Объявления автомобилей до 160 л.с. в городе {city}: цена, пробег, двигатель. "
            f"Сейчас в ленте: {total}."
        )
        path = f"/listings?city={quote(city)}"
        h1 = f"Авто до 160 л.с. в городе {city}"
        intro = (
            f"Актуальные объявления машин до 160 л.с. в городе {city}. "
            f"Сравнивайте комплектации в каталоге и проверяйте VIN перед покупкой."
        )
        return SeoMeta(
            title=title,
            description=description,
            path=path,
            noindex=False,
            h1=h1,
            intro=intro,
        )

    if indexable_brand:
        label = f"{brand} {model}".strip() if model else brand
        title = f"{label} до 160 л.с. — объявления — Auto160"
        description = (
            f"Объявления {label} до 160 л.с. в Беларуси. Найдено: {total}."
        )
        params = [("brand", brand)]
        if model:
            params.append(("model", model))
        path = "/listings?" + urlencode(params)
        h1 = f"{label} до 160 л.с. — объявления"
        intro = f"Лента объявлений {label} с ограничением по мощности до 160 л.с."
        return SeoMeta(
            title=title,
            description=description,
            path=path,
            noindex=False,
            h1=h1,
            intro=intro,
        )

    title, description = STATIC_SEO["/listings"]
    noindex = bool(noisy_filters or page > 1 or city or brand)
    return SeoMeta(
        title=title,
        description=description,
        path="/listings",
        noindex=noindex if (noisy_filters or page > 1 or city or brand) else False,
        h1="Лента объявлений авто под льготный утильсбор (до 160 л.с.)",
        intro=(
            "Актуальные объявления автомобилей до 160 л.с. в Беларуси: фильтруйте по марке, "
            "городу и требуемым параметрам."
        ),
    )


INSPECTION_FAQ: list[tuple[str, str]] = [
    (
        "Что показывает проверка?",
        "Дату ввоза из базы ГТК и оценку, проходит ли авто на РФ под льготный утильсбор. Введите VIN или ссылку на объявление av.by.",
    ),
    (
        "Проверка платная?",
        "Нет. На Auto160 проверка доступна бесплатно.",
    ),
    (
        "Нужен полный VIN?",
        "Да. Для VIN — 17 символов без I, O и Q. Вместо номера можно вставить ссылку на объявление av.by.",
    ),
    (
        "Это юридическая экспертиза?",
        "Нет. Это быстрый предварительный контроль. Для сделки всё равно нужны осмотр, проверка документов и при необходимости помощь специалиста.",
    ),
]


def inspection_seo_meta(base: str, *, has_query: bool) -> SeoMeta:
    title, description = STATIC_SEO["/inspection"]
    json_ld: list[dict[str, Any]] = [
        breadcrumb_json_ld(base, [("Главная", "/"), ("Проверка", "/inspection")]),
    ]
    if not has_query:
        json_ld.append(faq_page_json_ld(base, "/inspection", INSPECTION_FAQ))
    return SeoMeta(
        title=title,
        description=description,
        path="/inspection",
        noindex=has_query,
        json_ld=json_ld,
        h1="Проверка даты ввоза по VIN",
    )


CALCULATOR_FAQ: list[tuple[str, str]] = [
    (
        "Что считает калькулятор?",
        "Ориентировочный расчёт таможенной пошлины, таможенного сбора и утильсбора для легкового авто категории M1.",
    ),
    (
        "Для каких авто действует льготный утильсбор?",
        "Для физлиц — до 160 л.с. (117,68 кВт) и не более 3000 куб. см (до 3 литров включительно).",
    ),
    (
        "Расчёт — это сумма к уплате на таможне?",
        "Нет. Итог — ориентир; точную сумму подтверждает таможня по документам на дату оформления. НДС и акциз для коммерческого ввоза не включены.",
    ),
]


def calculator_seo_meta(base: str) -> SeoMeta:
    title, description = STATIC_SEO["/calculator"]
    return SeoMeta(
        title=title,
        description=description,
        path="/calculator",
        json_ld=[
            breadcrumb_json_ld(base, [("Главная", "/"), ("Калькулятор", "/calculator")]),
            faq_page_json_ld(base, "/calculator", CALCULATOR_FAQ),
        ],
        h1="Калькулятор растаможки и утильсбора",
    )


def guide_vin_seo_meta(base: str) -> SeoMeta:
    title, description = STATIC_SEO["/guides/vin"]
    faq = [
        (
            "Что проверяет Auto160 по VIN?",
            "Сервис обращается к данным о ввезённом автотранспорте и показывает сведения, "
            "доступные по VIN в контексте таможни Республики Беларусь.",
        ),
        (
            "Заменяет ли проверка отчёт дилера или нотариуса?",
            "Нет. Это быстрый предварительный контроль перед осмотром и сделкой, а не юридическая экспертиза.",
        ),
        (
            "Нужен ли полный VIN из 17 символов?",
            "Да. Без полного корректного VIN проверка невозможна — символы I, O и Q в VIN не используются.",
        ),
    ]
    return SeoMeta(
        title=title,
        description=description,
        path="/guides/vin",
        json_ld=[
            article_json_ld(base, "/guides/vin", title, description),
            faq_page_json_ld(base, "/guides/vin", faq),
            breadcrumb_json_ld(base, [("Главная", "/"), ("Гайды", "/guides/vin"), ("Проверка VIN", "/guides/vin")]),
        ],
        h1="Проверка VIN и таможня РБ",
    )


def blog_index_seo_meta(base: str) -> SeoMeta:
    title, description = STATIC_SEO["/blog"]
    return SeoMeta(
        title=title,
        description=description,
        path="/blog",
        json_ld=[breadcrumb_json_ld(base, [("Главная", "/"), ("Блог", "/blog")])],
        h1="Блог",
    )


def blog_post_seo_meta(base: str, *, slug: str, title: str, excerpt: str | None) -> SeoMeta:
    path = f"/blog/{slug}"
    description = (excerpt or title).strip()[:300]
    return SeoMeta(
        title=f"{title} — Auto160",
        description=description,
        path=path,
        json_ld=[
            article_json_ld(base, path, title, description),
            breadcrumb_json_ld(base, [("Главная", "/"), ("Блог", "/blog"), (title, path)]),
        ],
        h1=title,
    )


def guide_do_160_seo_meta(base: str) -> SeoMeta:
    title, description = STATIC_SEO["/guides/do-160-hp"]
    return SeoMeta(
        title=title,
        description=description,
        path="/guides/do-160-hp",
        json_ld=[
            article_json_ld(base, "/guides/do-160-hp", title, description),
            breadcrumb_json_ld(
                base,
                [("Главная", "/"), ("Гайды", "/guides/do-160-hp"), ("До 160 л.с.", "/guides/do-160-hp")],
            ),
        ],
        h1="Зачем выбирать авто до 160 л.с. в Беларуси",
    )


# Google/Yandex hard limit is 50_000 URLs per sitemap file; stay under it.
SITEMAP_MAX_URLS = 40_000

_ROBOTS_DISALLOW = (
    "/admin/",
    "/auctions",
    "/73948126",
    "/73948126/",
    "/api/",
    "/login",
    "/register",
    "/logout",
    "/profile/",
    "/create-listing",
    "/design-preview",
    "/catalog/compare",
)

# Yandex Clean-param: drop tracking query noise so landings share one URL.
_ROBOTS_CLEAN_PARAM = (
    "utm_source&utm_medium&utm_campaign&utm_content&utm_term&utm_id"
    "&yclid&ysclid&fbclid&gclid&from&_openstat&ref&fb_action_ids&fb_action_types"
)


def build_robots_txt(base_url: str) -> str:
    host = base_url.replace("https://", "").replace("http://", "").rstrip("/")
    lines = [
        "User-agent: *",
        "Allow: /",
    ]
    for path in _ROBOTS_DISALLOW:
        lines.append(f"Disallow: {path}")
    lines.extend(
        [
            f"Clean-param: {_ROBOTS_CLEAN_PARAM}",
            "",
            # Yandex still honors Host when HTTPS canonical is set.
            f"Host: {host}",
            f"Sitemap: {base_url}/sitemap.xml",
            "",
        ]
    )
    return "\n".join(lines)


def _hp_filter():
    return or_(CatalogItem.engine_power_hp.is_(None), CatalogItem.engine_power_hp <= 160)


def _format_lastmod(value: datetime | None) -> str:
    if value is None:
        return datetime.now(UTC).strftime("%Y-%m-%d")
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).strftime("%Y-%m-%d")


def _chunk_entries(
    entries: list[tuple[str, str]],
    *,
    prefix: str,
    max_urls: int = SITEMAP_MAX_URLS,
) -> list[tuple[str, list[tuple[str, str]]]]:
    """Split entries into named sitemap parts: prefix, prefix-2, …"""
    if not entries:
        return []
    if len(entries) <= max_urls:
        return [(prefix, entries)]
    parts: list[tuple[str, list[tuple[str, str]]]] = []
    for index in range(0, len(entries), max_urls):
        chunk = entries[index : index + max_urls]
        part_no = index // max_urls + 1
        slug = prefix if part_no == 1 else f"{prefix}-{part_no}"
        parts.append((slug, chunk))
    return parts


def _visible_catalog_query(db: Session, *columns):
    """Same rows the public catalog shows: not hidden, up to 160 hp, no cargo bodies."""
    query = db.query(*columns).filter(
        CatalogItem.source_site == "av.by",
        CatalogItem.hidden_from_catalog.is_(False),
        _hp_filter(),
    )
    return exclude_hidden_body_type(query, CatalogItem.body_type)


def build_sitemap_sections(db: Session, base_url: str) -> dict[str, list[tuple[str, str]]]:
    """Group sitemap URLs into static / catalog / listings sections."""
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    static: list[tuple[str, str]] = []
    catalog: list[tuple[str, str]] = []
    listings_entries: list[tuple[str, str]] = []

    for path in (
        "/",
        "/catalog",
        "/by",
        "/eu",
        "/inspection",
        "/calculator",
        "/guides/vin",
        "/guides/do-160-hp",
        "/privacy",
        "/oferta",
        "/requisites",
        "/blog",
    ):
        static.append((f"{base_url}{path}", today))

    makes = (
        _visible_catalog_query(db, CatalogItem.make)
        .filter(CatalogItem.make.isnot(None))
        .distinct()
        .order_by(CatalogItem.make.asc())
        .all()
    )
    for (make,) in makes:
        if not make:
            continue
        make = make.strip()
        model_rows = (
            _visible_catalog_query(db, CatalogItem.model)
            .filter(CatalogItem.make == make, CatalogItem.model.isnot(None))
            .distinct()
            .order_by(CatalogItem.model.asc())
            .all()
        )
        visible_models = [model.strip() for (model,) in model_rows if model and model.strip()]
        if not visible_models:
            continue
        catalog.append((f"{base_url}/catalog/models?make={quote(make)}", today))
        for model in visible_models:
            catalog.append(
                (
                    f"{base_url}/catalog/generations?make={quote(make)}&model={quote(model)}",
                    today,
                )
            )
            gen_rows = (
                _visible_catalog_query(db, CatalogItem.generation)
                .filter(
                    CatalogItem.make == make,
                    CatalogItem.model == model,
                    CatalogItem.generation.isnot(None),
                )
                .distinct()
                .order_by(CatalogItem.generation.asc())
                .all()
            )
            for (generation,) in gen_rows:
                if not generation or not generation.strip():
                    continue
                catalog.append(
                    (
                        f"{base_url}/catalog/modifications?"
                        f"make={quote(make)}&model={quote(model)}&generation={quote(generation.strip())}",
                        today,
                    )
                )
            catalog.append(
                (
                    f"{base_url}/catalog/modifications?make={quote(make)}&model={quote(model)}",
                    today,
                )
            )

    catalog_items = (
        _visible_catalog_query(db, CatalogItem.id, CatalogItem.created_at)
        .order_by(CatalogItem.id.asc())
        .all()
    )
    for item_id, created_at in catalog_items:
        catalog.append((f"{base_url}/catalog/item/{item_id}", _format_lastmod(created_at)))

    # Only public Europe listings — Belarus/av.by detail pages are admin-only.
    listings = (
        exclude_hidden_body_type(
            db.query(CarListing.id, CarListing.created_at).filter(
                CarListing.status == ListingStatus.published,
                CarListing.source.in_(_SITEMAP_PUBLIC_LISTING_SOURCES),
            ),
            CarListing.body_type,
        )
        .order_by(CarListing.id.asc())
        .all()
    )
    for listing_id, created_at in listings:
        listings_entries.append((f"{base_url}/listings/{listing_id}", _format_lastmod(created_at)))

    return {
        "static": static,
        "catalog": catalog,
        "listings": listings_entries,
    }


def build_sitemap_entries(db: Session, base_url: str) -> list[tuple[str, str]]:
    """Flat list of all sitemap URLs (tests / debugging)."""
    sections = build_sitemap_sections(db, base_url)
    entries: list[tuple[str, str]] = []
    for key in ("static", "catalog", "listings"):
        entries.extend(sections.get(key) or [])
    return entries


def build_sitemap_parts(
    db: Session,
    base_url: str,
    *,
    max_urls: int = SITEMAP_MAX_URLS,
) -> list[tuple[str, list[tuple[str, str]]]]:
    """Return ordered (slug, entries) parts for sitemap index children."""
    sections = build_sitemap_sections(db, base_url)
    parts: list[tuple[str, list[tuple[str, str]]]] = []
    for prefix in ("static", "catalog", "listings"):
        parts.extend(_chunk_entries(sections.get(prefix) or [], prefix=prefix, max_urls=max_urls))
    return parts


def sitemap_part_lastmod(entries: list[tuple[str, str]]) -> str:
    if not entries:
        return datetime.now(UTC).strftime("%Y-%m-%d")
    return max(lastmod for _loc, lastmod in entries)


def render_sitemap_index(base_url: str, parts: list[tuple[str, str]]) -> str:
    """Render sitemap index. ``parts`` is [(slug, lastmod), ...]."""
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for slug, lastmod in parts:
        lines.extend(
            [
                "  <sitemap>",
                f"    <loc>{base_url}/sitemap-{slug}.xml</loc>",
                f"    <lastmod>{lastmod}</lastmod>",
                "  </sitemap>",
            ]
        )
    lines.append("</sitemapindex>")
    return "\n".join(lines) + "\n"


def render_sitemap_xml(entries: list[tuple[str, str]]) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for loc, lastmod in entries:
        lines.extend(
            [
                "  <url>",
                f"    <loc>{loc}</loc>",
                f"    <lastmod>{lastmod}</lastmod>",
                "  </url>",
            ]
        )
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"
