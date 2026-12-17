import json

import httpx
import respx
import pytest
from topolab import Client
from topolab.errors import AddonRequiredError, NotFoundError, QueryTimeoutError
from topolab.models import CoordinateRow

BASE = "https://api.topolab.nl"
TABLE = "business_professional_services_autocrew"


def client() -> Client:
    return Client(api_key="k", base_url=BASE)


def owned_page(tables, total, limit, offset):
    return {"items": [{"table": t, "name": t, "links": {}} for t in tables],
            "total": total, "limit": limit, "offset": offset}


# --- owned ---

@respx.mock
def test_owned_page(fx_owned):
    route = respx.get(f"{BASE}/v1/dataset/owned").mock(
        return_value=httpx.Response(200, json=fx_owned("owned.json")))
    page = client().datasets.owned(limit=2)
    assert page.total == 193 and page.limit == 2 and page.offset == 0
    assert len(page.items) == 2
    first = page.items[0]
    assert first.table == TABLE
    assert first.recordCount == 119
    assert first.latestArchiveMonth == "2026-07"
    assert first.archiveMonthsAvailable == 11
    assert "{format}" in first.links.current
    assert "{format}" in first.links.latestArchive
    assert first.links.archives.endswith("/archives/list")
    assert route.calls.last.request.url.params["limit"] == "2"


@respx.mock
def test_owned_omits_unset_params():
    route = respx.get(f"{BASE}/v1/dataset/owned").mock(
        return_value=httpx.Response(200, json=owned_page(["a"], 1, 50, 0)))
    client().datasets.owned()
    assert route.calls.last.request.url.params == httpx.QueryParams()


@pytest.mark.parametrize("limit,offset", [(0, None), (201, None), (None, -1)])
def test_owned_rejects_out_of_range(limit, offset):
    with pytest.raises(ValueError):
        client().datasets.owned(limit=limit, offset=offset)


@respx.mock
def test_iter_owned_pages_without_repeats_or_gaps():
    route = respx.get(f"{BASE}/v1/dataset/owned").mock(side_effect=[
        httpx.Response(200, json=owned_page(["a", "b"], 5, 2, 0)),
        httpx.Response(200, json=owned_page(["c", "d"], 5, 2, 2)),
        httpx.Response(200, json=owned_page(["e"], 5, 2, 4)),
    ])
    tables = [d.table for d in client().datasets.iter_owned(page_size=2)]
    assert tables == ["a", "b", "c", "d", "e"]
    assert len(set(tables)) == 5
    assert [c.request.url.params["offset"] for c in route.calls] == ["0", "2", "4"]


@respx.mock
def test_iter_owned_stops_when_total_reached():
    route = respx.get(f"{BASE}/v1/dataset/owned").mock(
        return_value=httpx.Response(200, json=owned_page(["a", "b"], 2, 2, 0)))
    assert len(list(client().datasets.iter_owned(page_size=2))) == 2
    assert route.call_count == 1        # total reached; no empty trailing page


@respx.mock
def test_iter_owned_stops_on_short_page():
    # total over-reports; a short page still terminates the loop
    route = respx.get(f"{BASE}/v1/dataset/owned").mock(
        return_value=httpx.Response(200, json=owned_page(["a"], 99, 2, 0)))
    assert [d.table for d in client().datasets.iter_owned(page_size=2)] == ["a"]
    assert route.call_count == 1


@respx.mock
def test_iter_owned_total_limit():
    respx.get(f"{BASE}/v1/dataset/owned").mock(
        return_value=httpx.Response(200, json=owned_page(["a", "b"], 99, 2, 0)))
    assert len(list(client().datasets.iter_owned(page_size=2, total_limit=1))) == 1


# --- archives ---

@respx.mock
def test_archives_newest_first(fx_owned):
    respx.get(f"{BASE}/v1/dataset/{TABLE}/archives/list").mock(
        return_value=httpx.Response(200, json=fx_owned("archives.json")))
    archives = client().dataset(TABLE).archives()
    months = [a.month for a in archives]
    assert len(archives) == 11
    assert months[0] == "2026-07"
    assert months == sorted(months, reverse=True)
    assert "shp" in archives[0].formats
    assert archives[0].archiveDate == "2026-07-01"


@respx.mock
def test_archives_addon_error(fx):
    respx.get(f"{BASE}/v1/dataset/{TABLE}/archives/list").mock(
        return_value=httpx.Response(403, json=fx("error-403-addon-archive.json")))
    with pytest.raises(AddonRequiredError) as e:
        client().dataset(TABLE).archives()
    assert e.value.addon == "archived-data"


@respx.mock
def test_archive_streams_to_disk(tmp_path, no_link_route):
    no_link_route(BASE, TABLE)
    route = respx.get(f"{BASE}/v1/dataset/{TABLE}/archives/latest/geojson").mock(
        return_value=httpx.Response(200, content=b"PK\x03\x04zip"))
    out = tmp_path / "a.zip"
    assert client().dataset(TABLE).archive(str(out)) == str(out)
    assert out.read_bytes() == b"PK\x03\x04zip"
    assert route.call_count == 1


@respx.mock
def test_archive_addresses_an_explicit_month(tmp_path, no_link_route):
    no_link_route(BASE, TABLE)
    route = respx.get(f"{BASE}/v1/dataset/{TABLE}/archives/2026-07-15/csv").mock(
        return_value=httpx.Response(200, content=b"zip"))
    client().dataset(TABLE).archive(str(tmp_path / "a.zip"), month="2026-07-15", format="csv")
    assert route.call_count == 1


@respx.mock
def test_archive_missing_month_is_not_found(tmp_path, fx_owned, no_link_route):
    no_link_route(BASE, TABLE)
    respx.get(f"{BASE}/v1/dataset/{TABLE}/archives/2026-01/csv").mock(
        return_value=httpx.Response(404, json=fx_owned("error-404-archive.json")))
    with pytest.raises(NotFoundError):
        client().dataset(TABLE).archive(str(tmp_path / "a.zip"), month="2026-01", format="csv")


@pytest.mark.parametrize("month", ["latest", "LATEST", "2026-07", "2026-07-15", "2024-02-29"])
def test_archive_accepts_valid_months(month, tmp_path, no_link_route):
    with respx.mock:
        no_link_route(BASE, TABLE)
        route = respx.get(url__regex=rf"{BASE}/v1/dataset/{TABLE}/archives/.+/geojson").mock(
            return_value=httpx.Response(200, content=b"zip"))
        client().dataset(TABLE).archive(str(tmp_path / "a.zip"), month=month)
        assert route.call_count == 1


@pytest.mark.parametrize("month", [
    "2026-13", "2026-00", "2026-07-99", "2026-07-00", "2026-02-29",
    "julyish", "2026-7", "26-07", "2026-07-15T00:00:00", "", "latest ",
])
def test_archive_rejects_impossible_months(month, tmp_path):
    with pytest.raises(ValueError):
        client().dataset(TABLE).archive(str(tmp_path / "a.zip"), month=month)


def test_archive_rejects_unknown_format(tmp_path):
    with pytest.raises(ValueError):
        client().dataset(TABLE).archive(str(tmp_path / "a.zip"), format="xlsx")


# --- coordinates ---

@respx.mock
def test_coordinates_reads_paging_headers(fx_owned):
    rows = fx_owned("coordinates.json")
    route = respx.get(f"{BASE}/v1/dataset/{TABLE}/coordinates").mock(
        return_value=httpx.Response(200, json=rows, headers={
            "X-Total-Count": "119", "X-Returned-Count": "2", "X-Offset": "10"}))
    page = client().dataset(TABLE).coordinates(limit=2, offset=10)
    assert page.total == 119 and page.returned == 2 and page.offset == 10
    assert len(page.rows) == 2
    assert route.calls.last.request.url.params["limit"] == "2"


@respx.mock
def test_coordinates_rows_are_flat(fx_owned):
    respx.get(f"{BASE}/v1/dataset/{TABLE}/coordinates").mock(
        return_value=httpx.Response(200, json=fx_owned("coordinates.json")))
    row = client().dataset(TABLE).coordinates().rows[0]
    assert row.id == "02be5c77-fe43-44ca-878a-48cddddde98c"
    assert row.latitude == 51.496386 and row.longitude == 3.655321
    assert isinstance(row.latitude, float) and isinstance(row.longitude, float)
    assert row.geo_type == "POINT"
    assert row.geometry == {"type": "Point", "coordinates": [3.655321, 51.496386]}
    # The dataset's columns sit on the row itself.
    assert row.city == "Middelburg" and row.street == "Amp\u00e8reweg"
    assert row.model_extra["city"] == "Middelburg"
    assert row.tags == [] and row.category_path == [] and row.unit is None
    dumped = row.model_dump()
    for gone in ("metadata", "location", "datasetId", "dataset"):
        assert gone not in dumped


@respx.mock
def test_coordinates_rows_keep_the_api_key_order(fx_owned):
    rows = fx_owned("coordinates.json")
    respx.get(f"{BASE}/v1/dataset/{TABLE}/coordinates").mock(
        return_value=httpx.Response(200, json=rows))
    page = client().dataset(TABLE).coordinates()
    for got, sent in zip(page.rows, rows):
        keys = list(got.model_dump())
        assert keys == list(sent)
        assert keys[0] == "id" and keys[-1] == "geometry"
        at = keys.index("location_name")
        assert keys[at + 1:at + 3] == ["latitude", "longitude"]
        # The row round-trips to exactly what the API sent, in its order.
        assert got.model_dump() == sent
        assert list(json.loads(got.model_dump_json())) == list(sent)
    # A page dumps its rows in the same order.
    assert list(page.model_dump()["rows"][0]) == list(rows[0])


@respx.mock
def test_coordinates_without_headers_falls_back(fx_owned):
    respx.get(f"{BASE}/v1/dataset/{TABLE}/coordinates").mock(
        return_value=httpx.Response(200, json=fx_owned("coordinates.json")))
    page = client().dataset(TABLE).coordinates()
    assert page.total == 2 and page.returned == 2 and page.offset == 0


@respx.mock
def test_coordinates_with_unparseable_headers_falls_back(fx_owned):
    respx.get(f"{BASE}/v1/dataset/{TABLE}/coordinates").mock(
        return_value=httpx.Response(200, json=fx_owned("coordinates.json"), headers={
            "X-Total-Count": "many", "X-Returned-Count": "", "X-Offset": "nope"}))
    page = client().dataset(TABLE).coordinates()
    assert page.total == 2 and page.returned == 2 and page.offset == 0


@pytest.mark.parametrize("raw,expected", [
    (51.496386, 51.496386),           # what the API returns: a JSON number
    (51, 51.0),
    (None, None),                     # a record with no position
    ("51.49638600", 51.496386),       # decimal text from an older server still reads
])
def test_coordinate_row_reads_lat_lon_as_numbers(raw, expected):
    row = CoordinateRow.model_validate({"id": "r", "latitude": raw, "longitude": raw})
    assert row.latitude == expected and row.longitude == expected


def test_coordinate_row_without_position_keeps_nulls():
    sent = {"id": "r", "location_name": "Unplaced", "latitude": None, "longitude": None,
            "city": None, "geo_type": "POINT",
            "geometry": {"type": "Point", "coordinates": [None, None]}}
    row = CoordinateRow.model_validate(sent)
    assert row.latitude is None and row.longitude is None and row.city is None
    assert row.geometry["coordinates"] == [None, None]
    assert row.model_dump() == sent and list(row.model_dump()) == list(sent)


@pytest.mark.parametrize("limit,offset", [(0, None), (50001, None), (None, -1)])
def test_coordinates_rejects_out_of_range(limit, offset):
    with pytest.raises(ValueError):
        client().dataset(TABLE).coordinates(limit=limit, offset=offset)


# --- sql ---

@respx.mock
def test_sql(fx_owned):
    route = respx.post(f"{BASE}/v1/sql/query").mock(
        return_value=httpx.Response(200, json=fx_owned("sql-result.json")))
    res = client().sql("SELECT city, count(*) n FROM t GROUP BY 1", max_rows=5)
    assert res.columns == ["city", "n"]
    assert res.rowCount == 2 and res.truncated is False
    assert res.rows[0]["city"] == "Amsterdam"
    assert res.datasets == [TABLE]
    import json
    body = json.loads(route.calls.last.request.content)
    assert body == {"sql": "SELECT city, count(*) n FROM t GROUP BY 1", "maxRows": 5}


@respx.mock
def test_sql_omits_max_rows_when_unset(fx_owned):
    route = respx.post(f"{BASE}/v1/sql/query").mock(
        return_value=httpx.Response(200, json=fx_owned("sql-result.json")))
    client().sql("SELECT 1")
    import json
    assert json.loads(route.calls.last.request.content) == {"sql": "SELECT 1"}


@respx.mock
def test_sql_requires_the_addon(fx_owned):
    respx.post(f"{BASE}/v1/sql/query").mock(
        return_value=httpx.Response(403, json=fx_owned("error-403-sql-access.json")))
    with pytest.raises(AddonRequiredError) as e:
        client().sql("SELECT 1")
    assert e.value.addon == "sql-access"


@respx.mock
def test_sql_timeout_maps_to_query_timeout():
    respx.post(f"{BASE}/v1/sql/query").mock(
        return_value=httpx.Response(408, json={"code": 408, "message": "Query exceeded the time limit"}))
    with pytest.raises(QueryTimeoutError):
        client().sql("SELECT pg_sleep(60)")


@respx.mock
def test_sql_string_code_reaches_the_caller():
    respx.post(f"{BASE}/v1/sql/query").mock(return_value=httpx.Response(400, json={
        "path": "/v1/sql/query", "method": "POST", "code": "SQL_DATA_ERROR",
        "message": "The query raised a data error (SQLSTATE 22P02) while evaluating a value.",
        "time": "2026-11-07T11:52:28.000Z", "requestId": "3c5e7a9b"}))
    from topolab.errors import ValidationError
    with pytest.raises(ValidationError) as e:
        client().sql("SELECT 'x'::int")
    assert e.value.code == "SQL_DATA_ERROR"
    assert e.value.status == 400
    assert e.value.request_id == "3c5e7a9b"


@respx.mock
def test_spending_limit_string_code_with_details_through_the_client():
    respx.post(f"{BASE}/v1/sql/query").mock(return_value=httpx.Response(403, json={
        "path": "/v1/sql/query", "method": "POST", "code": "SPENDING_LIMIT_EXCEEDED",
        "message": "Organization monthly spending limit exceeded",
        "details": {"limit": 5000, "consumed": 4995, "remaining": 5,
                    "periodEnd": "2026-11-30T23:59:59.999Z"},
        "time": "2026-11-07T11:52:28.000Z", "requestId": "8f0c41d2"}))
    from topolab.errors import AccessDeniedError
    with pytest.raises(AccessDeniedError) as e:
        client().sql("SELECT 1")
    assert e.value.code == "SPENDING_LIMIT_EXCEEDED"
    assert e.value.status == 403
    assert e.value.details["remaining"] == 5
