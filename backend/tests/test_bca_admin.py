from types import SimpleNamespace

from app.bca_admin import (
    _lot_row,
    _parse_sync_utc,
    canonical_peep_lot_url,
    corrected_mileage,
    country_label,
    detail_spec_rows,
    format_auction_start,
    merge_detail_specs,
    fuel_label,
    media_download_url,
    public_lot_url_ok,
)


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


def test_lot_row_includes_auction_end_time():
    from datetime import datetime

    lot = SimpleNamespace(
        id=1,
        headline="BMW 320",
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


def test_media_download_url_points_at_our_bucket():
    url = media_download_url("bca/abc/inspection_deadbeef.pdf")
    assert url.startswith("/media/object?key=")
    assert url.endswith("&download=1")
    assert "inspection_deadbeef.pdf" in url
    assert media_download_url("../secret.pdf") == ""
    assert media_download_url("/etc/passwd") == ""

