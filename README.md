# Data platform practice project: Python crawlers + dbt on Databricks

A practice project with the same stack as a typical Databricks data-engineering team:

- **Python crawlers** (Databricks job tasks) that land source data unchanged
- **dbt** (`dbt-databricks`) for everything after landing: history, snapshots (SCD2), modeling, tests
- **Databricks Asset Bundles** (`databricks.yml`) to deploy jobs, schemas and volumes
- **Unity Catalog** with three catalogs: `landing` → `unified` → `serving`
- **uv**, **sqlfluff**, **pytest** and **pre-commit** for local tooling

Two sources so far:
- **Shared mobility** (live): every shared bike, e-scooter and car in Switzerland, snapshotted every 15 min
  from [sharedmobility.ch](https://sharedmobility.ch) (Swiss Federal Office of Energy).
- **Shop** (sample data): a small online coffee shop for 2024–2025, loaded as dbt seeds.

## Architecture

```
            Python jobs                           dbt (job: shop_analytics_dbt)
 source ─────────────────▶ landing ──────────────────▶ unified ──────────────────▶ serving
                           as delivered                history, kept forever       modelled for use
```

| Catalog | What's in it | Who writes it | Example |
|---|---|---|---|
| `landing` | Data exactly as the source delivers it: raw API responses in volumes, seeds | Python crawlers, `dbt seed` | `/Volumes/landing/sharedmobility/raw/free_bike_status/…json.gz`, `landing.shop.orders` |
| `unified` | Cleaned, typed, deduplicated history. Append-only, never truncated; SCD2 snapshots of master data | dbt models + dbt snapshots | `unified.sharedmobility.vehicle_status`, `unified.sharedmobility.stations` (SCD2) |
| `serving` | Facts and dimensions for dashboards and applications | dbt models | `serving.mobility.fct_vehicle_availability`, `serving.shop.fct_orders` |

One schema per **source** in `landing` and `unified`, one schema per **domain** in `serving`.

**Dev vs. prod:** both use the same catalogs. In dev every schema gets your prefix:
`unified.dev_<you>_sharedmobility` vs. `unified.sharedmobility` in prod. The bundle prefixes its own schemas
(the landing volumes) the same way in development mode, and `macros/generate_schema_name.sql` does it for dbt.
So dbt in dev reads the dev landing volume, and nobody's dev work touches prod.

**Table names:** nodes are named `<schema>__<table>` (node names must be unique across a dbt project), and
`macros/generate_alias_name.sql` drops the prefix: model `shop__customers` → table `unified.shop.customers`.

## Layout

```
databricks.yml                          # bundle: variables + dev/prod targets
resources/
  landing.yml                           # landing schema + volume per crawled source
  sharedmobility_snapshot.job.yml       # crawler job, every 15 min
  sharedmobility_reference.job.yml      # crawler job, daily
  shop_analytics_dbt.job.yml            # dbt build, daily
src/crawlers/sharedmobility.py          # crawler (stdlib only, runs on serverless)
tests_py/                               # pytest unit tests for the crawlers
dbt_project.yml                         # folder -> catalog/schema mapping
dbt_profiles/profiles.yml               # local dbt connection (jobs generate their own)
seeds/src_shop__*.csv                   # shop sample data -> landing.shop.*
snapshots/                              # dbt snapshots (SCD2) -> unified
models/
  unified/
    sharedmobility/                     # append-only history from landing files (incremental)
    shop/                               # cleaned shop tables
  serving/
    mobility/                           # dim_mobility_*, fct_vehicle_availability, fct_station_availability_hourly
    shop/                               # dim_*, fct_*, rpt_* (+ ephemeral intermediate/)
macros/                                 # schema/alias naming, landing file helpers, cents_to_currency
tests/                                  # singular data tests
scripts/bootstrap_catalogs.sh           # one-time: create the three catalogs
scripts/generate_sample_data.py         # regenerate / resize the shop sample data
```

## Shared mobility pipeline

```
sharedmobility.ch ──crawler──▶ landing.sharedmobility (volume `raw`)
  free_bike_status (every 15 min)  ──▶ unified.sharedmobility.vehicle_status  ──▶ serving.mobility.fct_vehicle_availability
  station_status   (every 15 min)  ──▶ unified.sharedmobility.station_status  ──▶ serving.mobility.fct_station_availability_hourly
  providers           (daily)      ──▶ unified.sharedmobility.providers (SCD2) ──▶ serving.mobility.dim_mobility_providers
  station_information (daily)      ──▶ unified.sharedmobility.stations  (SCD2) ──▶ serving.mobility.dim_mobility_stations
```

- **Landing:** the crawler stores every API response byte-for-byte (gzipped). The snapshot time is in the file name:
  `<feed>/date=YYYY-MM-DD/<feed>_<YYYYMMDDTHHMMSSZ>.json.gz`. The source has no history of its own, so these
  files are the only record of it.
- **Unified:** incremental, append-only models parse the JSON, type and deduplicate it, and record the source file
  of every row. Each run reads only files newer than what's loaded (`macros/landing.sql`). dbt snapshots keep
  SCD2 history of providers and stations: when a station is renamed, moved or removed, the old version is kept.
- **Serving:** vehicle availability per 15-min snapshot × provider × [H3](https://h3geo.org) cell (resolution 8,
  about 0.7 km²), hourly availability per station, and current provider and station dimensions. Times are given
  in UTC and Europe/Zurich.

GBFS rotates vehicle IDs after every trip for privacy, so individual trips can't be tracked. Analyse counts per
area, provider and time instead.

```sql
-- available vehicles around Zurich main station over the day
select snapshot_at_local, sum(vehicles_available) as available
from serving.mobility.fct_vehicle_availability
where h3_cell_r8 = '881f8ed951fffff'
group by 1 order by 1;
```

## 1. Get a workspace

If you don't have a private workspace, sign up for
**[Databricks Free Edition](https://www.databricks.com/learn/free-edition)**. It's free, serverless-only, and has a
"Serverless Starter Warehouse", which is the default this project uses.

## 2. Setup

```bash
databricks auth login --host https://<your-workspace>.cloud.databricks.com   # once; OAuth in the browser
scripts/bootstrap_catalogs.sh --profile <profile>   # once per workspace: landing, unified, serving

uv sync                                # .venv with dbt-databricks, sqlfluff, pytest, pre-commit
uv run pre-commit install              # optional: lint on commit

cp .env.example .env                   # host, HTTP path, token, DBT_SCHEMA=dev_<you>
set -a && source .env && set +a
uv run dbt deps
uv run dbt debug                       # checks the connection
```

Find the values in the workspace:
- **Host / HTTP path:** SQL Warehouses → your warehouse → *Connection details*
- **Token:** your avatar → Settings → Developer → Access tokens
- **`DBT_SCHEMA`:** `dev_` + your Databricks short name (`k.pownig@…` → `dev_k_pownig`), so local dbt reads the
  same dev landing volume the bundle created.

## 3. Develop

```bash
uv run dbt build                                   # seeds + snapshots + models + tests
uv run dbt build --select unified.sharedmobility+  # a folder and everything downstream
uv run dbt run --select fct_orders --full-refresh  # rebuild an incremental model
uv run dbt docs generate && uv run dbt docs serve  # lineage graph + docs in the browser

uv run python src/crawlers/sharedmobility.py --output-dir ./landing --feeds all   # crawl locally
uv run pytest                                      # crawler unit tests
uv run sqlfluff lint models                        # lint SQL (fix: sqlfluff fix models)
```

Careful with `--full-refresh` on `unified` models: it rebuilds them from whatever is still in landing.

## 4. Deploy

```bash
databricks bundle validate                         # check config
databricks bundle deploy                           # dev: "[dev <you>] …" jobs, schedules paused
databricks bundle run sharedmobility_reference     # crawl stations + providers
databricks bundle run sharedmobility_snapshot      # crawl vehicles + station status
databricks bundle run shop_analytics_dbt           # dbt build
databricks bundle deploy -t prod                   # prod: schedules active
databricks bundle destroy                          # remove the dev deployment
```

| Job | Schedule (prod) | What |
|---|---|---|
| `sharedmobility_snapshot` | every 15 min | crawler: vehicles + station status (about 1 MB gz per run) |
| `sharedmobility_reference` | daily 03:30 | crawler: stations + providers (about 0.5 MB gz) |
| `shop_analytics_dbt` | daily 06:00 | `dbt build`: landing → unified → serving |

The dbt job runs a **dbt task on serverless compute** against the SQL warehouse, which is looked up by name
("Serverless Starter Warehouse"). Override it with `--var="warehouse_id=<id>"`. With a warehouse set, Databricks
generates the dbt profile itself, so `dbt_profiles/` is only for local runs.

## Things to try

- **Fresher serving data:** run the dbt job hourly, or only `--select +tag:…` for mobility.
- **More sources:** add a crawler + landing schema (`resources/landing.yml`) + `unified/<source>/` models,
  e.g. MeteoSwiss 10-min weather or the daily train delays from opentransportdata.swiss, then join them in serving.
- **Dashboards:** build a Databricks AI/BI dashboard on `serving.mobility` (H3 cells render as a map).
- **Landing retention:** unified keeps everything, so landing files older than N days could be deleted.
- **CI:** a GitHub Action that runs `pytest`, `sqlfluff lint` and `dbt build` against a CI schema, and
  `databricks bundle deploy -t prod` on merge to `main`.
