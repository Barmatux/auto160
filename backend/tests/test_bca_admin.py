from types import SimpleNamespace

from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.bca_admin import (
    AUCTION_PHASE_LIVE,
    AUCTION_PHASE_UPCOMING,
    _lot_row,
    build_bca_catalog_search_url,
    _parse_sync_utc,
    auction_admin_view,
    auction_filters_active,
    build_public_lot_url,
    canonical_peep_lot_url,
    corrected_mileage,
    country_label,
    detail_spec_rows,
    format_auction_start,
    merge_detail_specs,
    fuel_label,
    media_download_url,
    normalize_auction_phase,
    public_lot_url_ok,
    resolved_public_lot_url,
    upsert_parsed_lots,
)
from app.models import BcaAuction, BcaLot
from app.routers.pages import _auction_list_url


def test_corrected_mileage_drops_trailing_decimal_zero():
    assert corrected_mileage(1463080) == 146308
    assert corrected_mileage(25812) == 25812
    assert corrected_mileage(None) is None


def test_country_and_fuel_labels():
    assert country_label("DE") == "Германия (DE)"
    assert fuel_label("BEV - battery electric vehicle  100% electric") == "Электро"
    assert fuel_label("Diesel") == "Дизель"
    assert fuel_label("Benzyna") == "Бензин"


def test_merge_detail_specs():
    base = [("VIN", "1HGCM82633A")]
    detail = {"specs": {"Transmission": "Automatic", "Vin": "other"}, "remarks": ["Scratch"]}
    merged = merge_detail_specs(base, detail)
    labels = [label for label, _ in merged]
    assert "Transmission" in labels
    assert "Замечание" in labels
    assert labels.count("VIN") == 1
    assert detail_spec_rows(None) == []


def test_parse_sync_utc_from_bca_iso():
    parsed = _parse_sync_utc("2026-11-26T13:30:00Z")
    assert parsed is not None
    assert format_auction_start(parsed) == "26.11.2026 13:30 UTC"
    end = _parse_sync_utc("2026-11-26T18:00:00+00:00")
    assert end is not None
    assert format_auction_start(end) == "26.11.2026 18:00 UTC"


def test_parse_sync_utc_accepts_asp_date():
    asp = _parse_sync_utc("/Date(1764163800000)/")
    assert asp is not None
    assert format_auction_start(asp) == "26.11.2025 13:30 UTC"


def test_auction_filters_active():
    assert not auction_filters_active()
    assert auction_filters_active(make="BMW")
    assert auction_filters_active(phase="upcoming")
    assert not auction_filters_active(phase="nope")


def test_build_public_lot_url_from_vehicle_and_lot_id():
    url = build_public_lot_url(
        vehicle_id="95331246-3c38-44cb-90e4-9dba519304c5",
        lot_id="24186345",
        sale_id="c3501219-972a-4785-9775-3fea7d41e8fb",
        registration="AB12CDE",
    )
    assert "id=24186345" in url
    assert "ItemId=95331246" in url
    assert "SourceSystem=PEEP" in url
    assert public_lot_url_ok(url)


def test_resolved_public_lot_url_uses_catalog_lot_id_from_detail():
    lot = SimpleNamespace(
        vehicle_id="6a59e1bb-4df9-f111-9509-005056b54cb8",
        lot_id="",
        registration="0116971649",
        lot_url="",
        lot_detail={"catalog_lot_id": "24186444"},
    )
    auction = SimpleNamespace(sale_id="c3501219-972a-4785-9775-3fea7d41e8fb")
    url = resolved_public_lot_url(lot, auction)
    assert "id=24186444" in url
    assert public_lot_url_ok(url)


def test_resolved_public_lot_url_rebuilds_when_stored_buyer_gateway():
    lot = SimpleNamespace(
        vehicle_id="95331246-3c38-44cb-90e4-9dba519304c5",
        lot_id="24186345",
        registration="",
        lot_url="https://ee.bca-europe.com/Lot?id=95331246-3c38-44cb-90e4-9dba519304c5&SourceSystem=BuyerGateway",
    )
    auction = SimpleNamespace(sale_id="c3501219-972a-4785-9775-3fea7d41e8fb")
    url = resolved_public_lot_url(lot, auction)
    assert "id=24186345" in url
    assert public_lot_url_ok(url)


def test_lot_row_includes_auction_end_time():
    from datetime import datetime

    lot = SimpleNamespace(
        id=1,
        headline="BMW 320",
        vehicle_id="aaaa-bbbb-cccc",
        lot_id="",
        registration="",
        registration_date="2020",
        mileage_km=50_000,
        fuel_type="Diesel",
        vehicle_location="Berlin",
        image_url="",
        photo_urls=None,
        lot_url="",
        condition_report_url="",
        vin="",
    )
    auction = SimpleNamespace(
        country="DE",
        name="Sale A",
        sale_id="",
        starts_at=datetime(2026, 11, 26, 13, 30),
        ends_at=datetime(2026, 11, 26, 18, 0),
    )
    row = _lot_row(lot, auction)
    assert row["auction_starts_at"] == "26.11.2026 13:30 UTC"
    assert row["auction_ends_at"] == "26.11.2026 18:00 UTC"


def test_canonical_peep_lot_url_adds_page_and_encodes_bq():
    raw = (
        "https://ee.bca-europe.com/Lot?id=24186345&ItemId=aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        "&bq=saleid_exact:c3501219-972a-4785-9775-3fea7d41e8fb"
        "&SourceSystem=PEEP"
    )
    fixed = canonical_peep_lot_url(raw)
    assert "page=1" in fixed
    assert "saleid_exact%3A" in fixed
    assert "saleid_exact:" not in fixed.split("?", 1)[-1]


def test_public_lot_url_ok_rejects_broken_peep_links():
    ok = (
        "https://ee.bca-europe.com/Lot?"
        "id=24179092&ItemId=aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee&SourceSystem=PEEP"
    )
    bad = (
        "https://ee.bca-europe.com/Lot?"
        "id=0&ItemId=aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee&SourceSystem=PEEP"
    )
    assert public_lot_url_ok(ok)
    assert not public_lot_url_ok(bad)
    assert not public_lot_url_ok("https://ee.bca-europe.com/Lot?id=1&SourceSystem=BuyerGateway")


def test_normalize_auction_phase():
    assert normalize_auction_phase("upcoming") == AUCTION_PHASE_UPCOMING
    assert normalize_auction_phase(" LIVE ") == AUCTION_PHASE_LIVE
    assert normalize_auction_phase("ended") == ""


def test_auction_list_url_preserves_filters():
    url = _auction_list_url(
        country="de",
        q="bmw",
        make="BMW",
        model="320",
        phase="live",
        page=2,
    )
    assert "country=DE" in url
    assert "make=BMW" in url
    assert "model=320" in url
    assert "phase=live" in url
    assert "page=2" in url


@pytest.fixture()
def bca_db():
    engine = create_engine("sqlite://")
    for model in (BcaAuction, BcaLot):
        model.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def _seed_auction_lots(session):
    now = datetime(2026, 6, 1, 12, 0)
    upcoming = BcaAuction(
        sale_id="upcoming",
        name="Future sale",
        country="DE",
        starts_at=now + timedelta(days=2),
        ends_at=now + timedelta(days=2, hours=5),
    )
    live = BcaAuction(
        sale_id="live",
        name="Live sale",
        country="DE",
        starts_at=now - timedelta(hours=1),
        ends_at=now + timedelta(hours=4),
    )
    ended = BcaAuction(
        sale_id="ended",
        name="Ended sale",
        country="FR",
        starts_at=now - timedelta(days=2),
        ends_at=now - timedelta(hours=1),
    )
    session.add_all([upcoming, live, ended])
    session.flush()
    session.add_all(
        [
            BcaLot(vehicle_id="bmw-up", auction_id=upcoming.id, make="BMW", model="X5", headline="BMW X5"),
            BcaLot(vehicle_id="bmw-live", auction_id=live.id, make="BMW", model="320", headline="BMW 320"),
            BcaLot(vehicle_id="audi-live", auction_id=live.id, make="Audi", model="A4", headline="Audi A4"),
            BcaLot(vehicle_id="bmw-end", auction_id=ended.id, make="BMW", model="320", headline="BMW 320 old"),
        ]
    )
    session.commit()
    return now


def test_build_bca_catalog_search_url_prefers_registration():
    url = build_bca_catalog_search_url(registration="2CRG236", vin="WBA7M710907L62987")
    assert url == "https://ee.bca-europe.com/search?q=2CRG236"


def test_build_bca_catalog_search_url_falls_back_to_vin():
    url = build_bca_catalog_search_url(registration="", vin="WBA7M710907L62987")
    assert url == "https://ee.bca-europe.com/search?q=WBA7M710907L62987"
    assert build_bca_catalog_search_url(registration="", vin="short") == ""


def test_build_bca_catalog_search_url_prefers_stock_number_over_vin_suffix():
    """Lot 2724: RegistrationNumber 45521 is BCA stock, not a plate; searchable on BCA."""
    url = build_bca_catalog_search_url(
        registration="45521",
        vin="WBA81GE0307V45521",
    )
    assert url == "https://ee.bca-europe.com/search?q=45521"


def test_build_bca_catalog_search_url_sale_name_when_no_identifiers():
    url = build_bca_catalog_search_url(
        registration="",
        vin="",
        auction_name="BMW and MINI Used Car Selection",
    )
    assert "q=BMW" in url and "MINI%20Used%20Car%20Selection" in url


def test_lot_row_includes_bca_search_when_peep_missing():
    from types import SimpleNamespace

    lot = SimpleNamespace(
        id=127,
        headline="BMW",
        registration_date="2022",
        mileage_km=1000,
        fuel_type="Diesel",
        vehicle_location="BE",
        image_url="",
        photo_urls=[],
        lot_url="",
        lot_id="",
        lot_detail={},
        lot_number="",
        derivative="",
        power_kw=None,
        power_ps=None,
        registration="2CRG236",
        vin="WBA7M710907L62987",
        vehicle_id="79694275-aee9-f111-94fe-005056b591b3",
        condition_report_url="",
    )
    auction = SimpleNamespace(
        country="BE",
        name="BMW and MINI Used Car Selection",
        starts_at=None,
        ends_at=None,
        sale_id="x",
    )
    row = _lot_row(lot, auction)
    assert row["lot_url"] == ""
    assert row["bca_search_url"] == "https://ee.bca-europe.com/search?q=2CRG236"
    assert "MINI%20Used%20Car%20Selection" in row["bca_sale_search_url"]


def test_build_public_lot_url_rejects_buyergateway_without_numeric_id():
    url = build_public_lot_url(
        vehicle_id="df1968b4-77f9-f111-9509-005056b54cb8",
        stored_url=(
            "https://ee.bca-europe.com/Lot?id=df1968b4-77f9-f111-9509-005056b54cb8"
            "&SourceSystem=BuyerGateway"
        ),
    )
    assert url == ""


def test_upsert_parsed_lots_backfills_lot_url_from_catalog_lot_id(bca_db):
    items = [
        {
            "vehicle_id": "v1",
            "sale_id": "c3501219-972a-4785-9775-3fea7d41e8fb",
            "auction_name": "Sale",
            "country": "BE",
            "title": "Car",
            "registration": "1-ABC-123",
            "lot_id": "24186444",
        }
    ]
    upsert_parsed_lots(bca_db, items)
    lot = bca_db.query(BcaLot).filter(BcaLot.vehicle_id == "v1").one()
    assert "id=24186444" in lot.lot_url
    assert public_lot_url_ok(lot.lot_url)


def test_upsert_parsed_lots_backfills_auction_dates_from_sibling_sale_id(bca_db):
    """Same auction name split across sale_ids gets dates from the sibling row."""
    items = [
        {
            "vehicle_id": "v-dated",
            "sale_id": "uuid-sale-a",
            "auction_name": "BMW and MINI Used Car Selection",
            "country": "BE",
            "title": "BMW 116d",
            "sale_starts_at": "2026-12-16T08:00:00Z",
            "sale_ends_at": "2026-12-16T13:00:00Z",
        },
        {
            "vehicle_id": "v-undated",
            "sale_id": "uuid-sale-b",
            "auction_name": "BMW and MINI Used Car Selection",
            "country": "BE",
            "title": "BMW 116d other",
        },
    ]
    assert upsert_parsed_lots(bca_db, items) == 2
    undated_auction = bca_db.query(BcaAuction).filter(BcaAuction.sale_id == "uuid-sale-b").one()
    assert format_auction_start(undated_auction.starts_at) == "16.12.2026 08:00 UTC"
    assert format_auction_start(undated_auction.ends_at) == "16.12.2026 13:00 UTC"


def test_upsert_parsed_lots_applies_sale_dates_on_every_item(bca_db):
    sale_id = "sale-1"
    items = [
        {
            "vehicle_id": "v1",
            "sale_id": sale_id,
            "auction_name": "Sale",
            "country": "DE",
            "title": "Car A",
        },
        {
            "vehicle_id": "v2",
            "sale_id": sale_id,
            "auction_name": "Sale",
            "country": "DE",
            "title": "Car B",
            "sale_starts_at": "2026-12-20T10:00:00Z",
            "sale_ends_at": "2026-12-20T18:00:00Z",
        },
    ]
    saved = upsert_parsed_lots(bca_db, items)
    assert saved == 2
    auction = bca_db.query(BcaAuction).filter(BcaAuction.sale_id == sale_id).one()
    assert format_auction_start(auction.starts_at) == "20.12.2026 10:00 UTC"
    assert format_auction_start(auction.ends_at) == "20.12.2026 18:00 UTC"


def test_auction_admin_view_filters_make_and_phase(bca_db):
    now = _seed_auction_lots(bca_db)

    upcoming_bmw = auction_admin_view(
        bca_db, make="BMW", phase=AUCTION_PHASE_UPCOMING, page=1, per_page=10, now=now
    )
    assert upcoming_bmw["total"] == 1
    assert upcoming_bmw["rows"][0]["headline"] == "BMW X5"

    live_bmw = auction_admin_view(
        bca_db, make="BMW", phase=AUCTION_PHASE_LIVE, page=1, per_page=10, now=now
    )
    assert live_bmw["total"] == 1
    assert live_bmw["rows"][0]["headline"] == "BMW 320"

    all_bmw = auction_admin_view(bca_db, make="BMW", page=1, per_page=10)
    assert all_bmw["total"] == 3

    bmw_320 = auction_admin_view(bca_db, make="BMW", model="320", page=1, per_page=10, now=now)
    assert bmw_320["total"] == 2

    paged = auction_admin_view(bca_db, make="BMW", page=2, per_page=1)
    assert paged["total"] == 3
    assert len(paged["rows"]) == 1

    filtered = auction_admin_view(bca_db, make="BMW", page=1, per_page=10, now=now)
    assert filtered["filters_active"] is True
    assert filtered["total"] == 3
    assert filtered["lot_total"] == 4


def test_media_download_url_points_at_our_bucket():
    url = media_download_url("bca/abc/inspection_deadbeef.pdf")
    assert url.startswith("/media/object?key=")
    assert url.endswith("&download=1")
    assert "inspection_deadbeef.pdf" in url
    assert media_download_url("../secret.pdf") == ""
    assert media_download_url("/etc/passwd") == ""

