# shop_analytics: dbt on Databricks, deployed with Asset Bundles

A practice project with the same stack as a typical Databricks data-engineering team:

- **dbt** (`dbt-databricks`) for modeling: seeds → staging → intermediate → marts, with tests
- **Databricks Asset Bundles** (`databricks.yml`) to deploy the dbt project as a scheduled job
- **Unity Catalog / SQL warehouse** as the execution target
- **uv**, **sqlfluff** and **pre-commit** for local tooling

The sample data is a small online coffee shop for 2024–2025: 500 customers, 20 products,
5,000 orders, about 8.7k order lines and about 5.1k payments.

## Layout

```
databricks.yml                     # bundle: variables + dev/prod targets
resources/shop_analytics_dbt.job.yml  # the Databricks job (dbt task on serverless)
dbt_project.yml                    # dbt project config (schemas per layer)
dbt_profiles/profiles.yml          # connection profile, driven by env vars / --vars
seeds/raw_*.csv                    # sample raw data (generated)
models/
  staging/       stg_shop__*       # 1:1 with raw tables: rename, cast, clean   (views)
  intermediate/  int_*             # joins + business logic                      (ephemeral)
  marts/         fct_* dim_* rpt_* # what analysts/BI use                       (tables; fct_orders incremental)
macros/                            # generate_schema_name (dev/prod schemas), cents_to_currency
tests/                             # singular data tests
scripts/generate_sample_data.py    # regenerate / resize the sample data
src/crawlers/                      # Python crawlers (run as Databricks job tasks)
tests_py/                          # pytest unit tests for the crawlers
```

### Lineage

```
raw_customers ─ stg_shop__customers ──────────────────────────────┐
raw_orders ──── stg_shop__orders ─────┐                            ├─ dim_customers
raw_payments ── stg_shop__payments ───┼─ int_orders__aggregated ───┼─ fct_orders ─ rpt_daily_revenue
raw_order_items stg_shop__order_items ┼─ int_order_items__enriched ┴─ fct_order_items ─ dim_products
raw_products ── stg_shop__products ───┘
```

### Schemas

| target | catalog | schemas |
|---|---|---|
| `dev` (default) | `workspace` | `dbt_<you>_raw`, `dbt_<you>_staging`, `dbt_<you>_marts` |
| `prod` | `workspace` | `raw`, `staging`, `marts` |

This is handled by `macros/generate_schema_name.sql`, so everyone's dev work stays isolated.

## 1. Get a workspace

If you don't have a private workspace, sign up for
**[Databricks Free Edition](https://www.databricks.com/learn/free-edition)**. It's free, serverless-only, and
already has a `workspace` catalog and a "Serverless Starter Warehouse", which are the defaults this project uses.

## 2. Local setup

```bash
uv sync                                # creates .venv with dbt-databricks, sqlfluff, pre-commit
uv run pre-commit install              # optional: lint on commit

cp .env.example .env                   # fill in host, HTTP path, token, DBT_SCHEMA
set -a && source .env && set +a

uv run dbt deps
uv run dbt debug                       # checks the connection
```

Find the values in the workspace:
- **Host / HTTP path:** SQL Warehouses → your warehouse → *Connection details*
- **Token:** your avatar → Settings → Developer → Access tokens

## 3. Develop with dbt

```bash
uv run dbt build                                   # seed + run + test everything
uv run dbt build --select staging                  # one layer
uv run dbt run --select +fct_orders                # a model and everything upstream
uv run dbt run --select fct_orders --full-refresh  # rebuild the incremental model
uv run dbt test --select dim_customers
uv run dbt docs generate && uv run dbt docs serve  # lineage graph + docs in the browser

uv run sqlfluff lint models                        # lint SQL
uv run sqlfluff fix models                         # auto-format SQL
```

## 4. Deploy with Asset Bundles

The Databricks CLI is installed at `~/.local/bin/databricks`.

```bash
databricks auth login --host https://<your-workspace>.cloud.databricks.com   # once; OAuth in the browser

databricks bundle validate                         # check config
databricks bundle deploy                           # dev target: "[dev <you>] shop_analytics_dbt", schedule paused
databricks bundle run shop_analytics_dbt           # run it now and stream the result
databricks bundle deploy -t prod                   # production deployment (schedule active, daily 06:00)
databricks bundle destroy                          # remove the dev deployment
```

The job runs a single **dbt task on serverless compute** against the SQL warehouse. The warehouse is looked up
by name ("Serverless Starter Warehouse"). Override it with `--var="warehouse_id=<id>"` or edit `databricks.yml`.

## Crawler: shared mobility snapshots

`src/crawlers/sharedmobility.py` snapshots [sharedmobility.ch](https://sharedmobility.ch), a feed run by the
Swiss Federal Office of Energy that aggregates every shared bike, e-scooter and car provider in Switzerland.
The source only shows the *current* state, so the snapshots are the history.

| Job | Schedule | Feeds | Per run |
|---|---|---|---|
| `sharedmobility_snapshot` | every 15 min | `free_bike_status` (about 22k vehicles), `station_status` (about 12.6k stations) | about 1 MB gz |
| `sharedmobility_reference` | daily 03:30 | `station_information`, `providers` | about 0.5 MB gz |

Files land in a Unity Catalog volume as gzipped JSON Lines with `_snapshot_at` added to every record:

```
/Volumes/<catalog>/<landing schema>/raw/sharedmobility/<feed>/date=YYYY-MM-DD/<feed>_<ts>.jsonl.gz
```

The landing schema is `dev_<you>_landing` in dev and `landing` in prod. Both are created by the bundle
(`resources/landing.yml`).

```bash
uv run python src/crawlers/sharedmobility.py --output-dir ./landing --feeds all   # run locally
uv run pytest                                                                     # unit tests
databricks bundle run sharedmobility_snapshot                                     # run in the workspace
```

```sql
select provider_id, count_if(not is_disabled and not is_reserved) as available
from read_files('/Volumes/workspace/dev_<you>_landing/raw/sharedmobility/free_bike_status/', format => 'json')
group by all;
```

Note: GBFS rotates `bike_id` after every trip for privacy, so individual trips can't be tracked. Analyse
counts per area, provider and time instead.

Schedules are paused in the dev target. To actually build up history, deploy to prod
(`databricks bundle deploy -t prod`), or unpause the dev job in the Jobs UI.

## Things to try

- **Incremental loads:** change `updated_at` / `status` for a few rows in `seeds/raw_orders.csv`, run
  `dbt build`, and check that `fct_orders` merges only those rows (`_loaded_at` changes).
- **More data:** `uv run python scripts/generate_sample_data.py --customers 5000 --orders 100000`
- **Snapshots:** add an SCD2 snapshot on `raw_customers` (`snapshots/`) and change a customer's city.
- **Sources instead of seeds:** land the CSVs in a UC volume and read them with `read_files()` in a
  `sources:` setup, which is closer to real ingestion.
- **CI:** add a GitHub Action that runs `sqlfluff lint`, `dbt build` against a CI schema, and `databricks bundle deploy -t prod` on merge to `main`.
- **A Python/notebook task** in the job before dbt (e.g. an ingestion step), with `depends_on` between tasks.
- **Databricks built-in data:** every workspace has `samples.tpch` and `samples.nyctaxi`; declare them as dbt sources and model them.
