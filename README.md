<p align="center">
  <img src="assets/banner.png" alt="Topolab Python SDK" width="100%">
</p>

<p align="center">
  <a href="https://pypi.org/project/topolab/"><img src="https://img.shields.io/pypi/v/topolab?color=1E3A8A&label=PyPI" alt="PyPI version"></a>
  <a href="https://pypi.org/project/topolab/"><img src="https://img.shields.io/pypi/pyversions/topolab?color=1E3A8A" alt="Python versions"></a>
  <a href="https://github.com/topolab-bv/topolab-python/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/topolab-bv/topolab-python/ci.yml?branch=main&label=CI" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="License: MIT"></a>
  <a href="https://docs.topolab.nl"><img src="https://img.shields.io/badge/docs-topolab.nl-1E3A8A" alt="Documentation"></a>
</p>

<h1 align="center">topolab</h1>

<p align="center">
  The official <b>Python</b> client for the <a href="https://topolab.nl">Topolab</a> dataset and geospatial API.<br>
  Lightweight, GeoJSON-first, sync &amp; async.
</p>

---

📖 **Docs:** [topolab-bv.github.io/topolab-python](https://topolab-bv.github.io/topolab-python/) · full platform docs at [docs.topolab.nl](https://docs.topolab.nl)

## Install

```bash
pip install topolab          # core — GeoJSON-first, minimal dependencies
pip install "topolab[geo]"   # adds GeoPandas for .to_geodataframe()
```

> **Pre-release:** until the first version is published to PyPI, install from Git:
> `pip install "git+https://github.com/topolab-bv/topolab-python.git"`

Requires Python 3.10+.

## Quickstart

```python
# Fetch all NL Domino's locations and write to disk
from topolab import Client

tl = Client(api_key="tlb_prod_...")
df = tl.dataset("nl-domino-poi").to_geodataframe()
df.to_file("dominos-nl.geojson")
```

Your API key carries your scope and add-ons — bulk downloads need `API_ACCESS`,
spatial queries need `GIS_ACCESS`, and data routes require an
organization-scoped key. Set `TOPOLAB_API_KEY` in the environment to avoid
hard-coding it:

```python
import os
from topolab import Client

tl = Client(api_key=os.environ["TOPOLAB_API_KEY"])
```

## Staging vs production

The client targets **production** (`https://api.topolab.nl`) by default. Point it
at staging with the `environment` argument:

```python
tl = Client(api_key="tlb_staging_...", environment="staging")  # https://api.topolab.dev
```

Or set `TOPOLAB_ENV=staging` in the environment. An explicit `base_url=` always
wins (for self-hosting or tests). Precedence: `base_url` → `environment` →
`TOPOLAB_BASE_URL` → `TOPOLAB_ENV` → production.

## What you can do

### Browse the catalog

```python
for ds in tl.datasets.list(country="NL", limit=10).data:
    print(ds.table, ds.metadata)
```

### Pull a whole dataset (bulk)

```python
ds = tl.dataset("nl-domino-poi")

fc   = ds.to_geojson()                 # GeoJSON FeatureCollection (a dict)
gdf  = ds.to_geodataframe()            # GeoPandas GeoDataFrame  (needs [geo])
path = ds.download("dominos.geojson")  # streamed to disk, never buffered
```

`download()` and `archive()` fetch the file through a download link that
expires after 10 minutes. The link is opened with your API key, and only when it
points at the API's own host. On a server without
the link route they use the old routes, decided on every call. See
[the guide](docs/guide.md#how-download-and-archive-fetch-a-file).

### Pull everything you own

```python
# Discover what the organization licences, then pull each newest snapshot
for ds in tl.datasets.iter_owned():
    tl.dataset(ds.table).archive(f"{ds.table}.zip", month="latest", format="geojson")
```

One page at a time, with `total` counting every licensed dataset:

```python
page = tl.datasets.owned(limit=50)
print(page.total, [d.table for d in page.items])
```

### Monthly archives

```python
ds = tl.dataset("nl-domino-poi")
for a in ds.archives():                       # newest month first
    print(a.month, a.formats)

ds.archive("snapshot.zip", month="2026-07")   # "latest" | YYYY-MM | YYYY-MM-DD
```

Team plans see a trailing 12 months, Enterprise sees everything. A month that is
not a real calendar value raises `ValueError` locally; a real month with no
archive available is a `NotFoundError`.

### Coordinates as flat rows

```python
page = tl.dataset("nl-domino-poi").coordinates(limit=1000)
print(page.total, page.returned, page.offset)
row = page.rows[0]
print(row.latitude, row.longitude)   # floats, None for a record with no position
print(row.city)                      # the dataset's columns sit on the row itself
print(row.model_dump())              # the whole row, in the API's column order
```

Each row is the free sample's row for your tier plus the record's `id`.

### SQL (Enterprise)

```python
res = tl.sql("SELECT city, count(*) AS n FROM nl_domino_poi GROUP BY 1", max_rows=100)
print(res.columns, res.rows, res.elapsedMs)
```

Requires the `sql-access` entitlement, part of the Enterprise plan.

### Query features in an area (spatial, paged)

```python
fc = tl.dataset("nl-domino-poi").items(limit=100, bbox=[4.7, 52.2, 5.1, 52.5])

# or stream every feature, paging transparently:
for feature in tl.dataset("nl-domino-poi").iter_items(page_size=500):
    ...
```

### Async

Every call has an `await`-able mirror on `AsyncClient`:

```python
import asyncio
from topolab import AsyncClient

async def main():
    async with AsyncClient() as tl:               # reads TOPOLAB_API_KEY
        md = await tl.dataset("nl-domino-poi").metadata()
        print(md.table)

asyncio.run(main())
```

## Errors

Every failure raises a subclass of `TopolabError`, so you never parse raw JSON:

| Exception | When |
|---|---|
| `AuthenticationError` | missing or invalid API key (401) |
| `AddonRequiredError` | key lacks the add-on — `.addon` names it (403) |
| `AccessDeniedError` | dataset not accessible to your organization (403) |
| `InsufficientCreditsError` | not enough credits — `.required` / `.available` (402) |
| `NotFoundError` | unknown dataset (404) |
| `QueryTimeoutError` | SQL exceeded the server statement timeout (408) |
| `RateLimitError` | rate limited — `.retry_after`, retried automatically (429) |

```python
from topolab import Client, AddonRequiredError

try:
    tl.dataset("nl-domino-poi").download("out.geojson")
except AddonRequiredError as e:
    print("Your key needs the add-on:", e.addon)
```

Every error from a response also carries `.status` (the HTTP status), `.code`
(a string such as `"SPENDING_LIMIT_EXCEEDED"` when the error has its own code,
otherwise the numeric status) and `.details` (extra fields, when present). See
[docs/errors.md](docs/errors.md) for the known codes.

## Documentation

- **Full docs:** [docs.topolab.nl](https://docs.topolab.nl)
- **Two access patterns** (bulk export vs. spatial OGC query), credits, and
  add-ons are explained in the [SDK conventions](https://docs.topolab.nl) and in
  the [`topolab-sdk-spec`](../topolab-sdk-spec) repository.
- A runnable example lives in [`examples/quickstart.py`](examples/quickstart.py).

## Contributing

Issues and pull requests are welcome. See [`CONTRIBUTING.md`](CONTRIBUTING.md).
Run the test suite with `pytest`; build the wheel with `uv build`.

## License

[MIT](LICENSE) © Topolab B.V.
