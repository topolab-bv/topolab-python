# Changelog

## Unreleased
- **Download links need your API key.** The links `download()` and `archive()`
  follow (the file and its documents) are now URLs on the API, no longer signed
  storage URLs. They are fetched with the client's `X-API-Key` header, only
  when the link's origin equals the `base_url` origin; a link to another host,
  or a redirect to one, never gets the key, and neither does a later hop once a redirect has left the API's origin. A refused link is a typed error
  carrying `LINK_WRONG_CALLER`, `LINK_NOT_CHARGED`, `LINK_NOT_FOUND` or
  `LINK_EXPIRED` as `.code`. Links expire after 10 minutes. Patch release.
- **Breaking: coordinate rows are flat.** `coordinates()` follows the API's new
  row: each `CoordinateRow` is the free sample's row for your tier plus the
  record's `id`. The dataset's columns are extra fields on the row (`row.city`,
  was `row.metadata["city"]`; all of them in `row.model_extra`). `latitude` and
  `longitude` are floats or `None` (were decimal strings), `geo_type` is the
  served geometry's type (`"POINT"`) and `geometry` is a GeoJSON Point (was
  `location`). `metadata` and `location` are gone, and `id` is required.
  `model_dump()` returns the row in the API's column order. Needs an API that
  serves flat rows; pre-1.0, so this is a minor release.
- The API-key add-on refusal `ADDON_REQUIRED` (403) is recognised by its code: the add-on is read from `details.addon` (`api_access` reads as `api-access`) and the message is ignored. The message match stays only as a fallback for older servers and goes when the server always sends the code.
- The Advanced refusal is recognised by the error envelope's `code`
  (`ADVANCED_REQUIRED`, or the old `HIGH_VALUE_DATA_REQUIRED` in `code` or
  `legacyCode`), not by message prose: it is an `AddonRequiredError` with
  `.addon == "advanced"`. The old slug `high-value-data` is no longer reported
  (a message that names it reads as `advanced`). The message match stays only
  for the API-key guards' add-on 403, which carries no string code.
- `download()` (sync and async) writes the build's documents the link route
  names beside the file: `<path>.columns.json` and `<path>.notices/<name>`,
  fetched like the file, without the `X-API-Key` header. A notice whose name
  is not a plain file name is skipped; a document that cannot be fetched fails
  the call. `archive()` writes the zip only, which holds them.
- `download()` and `archive()` (sync and async) fetch files through the link
  route, `POST /v1/dataset/{table}/exports`: `download()` asks for the current
  month's file (`bundle: "file"`), `archive()` for one month's zip
  (`month`, `bundle: "zip"`). A 200 names a 10-minute signed link, which a
  separate `httpx.Client` fetches without the `X-API-Key` header. A 202 means
  the file is being prepared: the SDK waits `retryAfterSeconds` (at least 1
  second, 5 when absent) and asks again, for at most 30 minutes, then raises
  `ServerError` with `code == "FILE_PREPARING"` and `details["build"]`.
- A 404 or 405 from the link route (a server without it) falls back, on that
  call only, to the old route (`GET .../files/{format}` or
  `GET .../archives/{month}/{format}`) with today's behaviour and retries.
  402, 403 and 5xx answers from the link route are raised, never a fallback.
- An error while fetching the signed link is raised with the class of its
  status and a message that does not repeat the storage host's body.
- The signed link's query (its signature) never reaches a log record or an
  error: httpx's `HTTP Request:` line for the signed fetch is logged without
  the query, and a connection failure or timeout raises `ConnectionError`
  without it. That error has no implicit `__context__`, and it keeps the
  transport error as `__cause__` only when no exception linked to it (cause or
  context) carries the query. The query of any other URL the error quotes (a
  redirect from the storage host to a second signed link) is removed too. The
  request still sends the query byte for byte.
- `sample()` and `to_geojson()` are unchanged.
- `docs/errors.md` lists `FILE_PREPARING`, `FILE_BUILD_FAILED` and
  `FILE_TOO_LARGE`.
- The staging base URL is now `https://api.topolab.dev` (was
  `https://api-staging.topolab.nl`). `environment="staging"` resolves to it.

## [0.2.1]
- Fixed: a 400 whose `message` is a list (the engine's request validation)
  crashed with `AttributeError: 'list' object has no attribute 'lower'` instead
  of raising an SDK error. `message` now joins the list with `"; "`, and the new
  `TopolabError.messages` keeps every message as a list (one item for a plain
  message). Add-on and configuration detection read the joined text.
- 429 handling follows the engine's `RATE_LIMIT_EXCEEDED` and
  `USAGE_QUOTA_EXCEEDED` codes. The wait is read from the `Retry-After` header
  (seconds or an HTTP date), then `details.retryAfter`, then the older top-level
  `retryAfter`; `RateLimitError.retry_after` and the retry delay use the same
  rule. A `Retry-After` header that is neither a number nor a date is ignored
  instead of raising `ValueError`.
- `docs/errors.md` lists both 429 codes and their `details`.
- `docs/errors.md` names the chat API's stream error codes in upper-snake case
  (`AI_BUSY`, `AI_INTERRUPTED`, `AI_CANCELLED`), matching the engine, which
  renamed every chat error code from lower-snake.

## [0.2.0]
- **Errors expose `status`, `code` and `details`.** The engine's error envelope
  now carries a string `code` when the error has its own (upper-snake, such as
  `SPENDING_LIMIT_EXCEEDED`), and otherwise the numeric HTTP status, so `code` no
  longer always equals the status.
  - `TopolabError.code` is `str | int` (exported as `topolab.ErrorCode`); it falls
    back to the HTTP status when the body has no usable code.
  - `TopolabError.status` is the HTTP status of the response, always an `int`.
    `status_code` is kept as an alias, so existing code keeps working.
  - `TopolabError.details` is the envelope's allow-listed `details` dict, or
    `None`.
  - Error classes are still chosen from the HTTP status: a 403 with
    `SPENDING_LIMIT_EXCEEDED` is an `AccessDeniedError`.
  - `docs/errors.md` lists the known string codes and what they mean.
- `tl.datasets.owned()` and `tl.datasets.iter_owned()` — list and page the datasets
  the organization licences, with absolute `links` to current files and archives.
- `ds.archives()` and `ds.archive(path, month=, format=)` — list monthly archives
  and stream one to disk. `month` accepts `latest`, `YYYY-MM` or `YYYY-MM-DD` and
  is validated as a real calendar value before the request is sent.
- `ds.coordinates(limit=, offset=)` — coordinate rows plus the paging counts the
  route returns as `X-Total-Count` / `X-Returned-Count` / `X-Offset` headers.
  `latitude`/`longitude` stay the fixed-scale decimal strings the API returns; a
  numeric value degrades to its string form instead of failing the page.
- `tl.sql(query, max_rows=)` — read-only SELECT across licensed datasets
  (Enterprise `sql-access` entitlement).
- New models: `OwnedDatasets`, `OwnedDataset`, `OwnedDatasetLinks`, `Archive`,
  `CoordinatePage`, `CoordinateRow`, `SqlResult`.
- New error `QueryTimeoutError` (408).
- Fixed: add-on 403s were never recognised — the message pattern stopped at the
  hyphen in identifiers like `api-access`, so every add-on error surfaced as
  `AccessDeniedError`. Both message shapes now normalise to the add-on slug.
- Fixed: `request_id` falls back to the envelope's `requestId` when the
  `X-Request-Id` header is absent.
- Every addition has an `AsyncClient` twin.

## [0.1.0] - initial preview
- Sync `Client` and async `AsyncClient`.
- Dataset catalog, metadata, sample, bulk GeoJSON, streaming download.
- OGC spatial `items()` with slug→collection resolution and `iter_items()` pagination.
- Optional `to_geodataframe()` via the `[geo]` extra.
- Typed error hierarchy with retry/backoff.
