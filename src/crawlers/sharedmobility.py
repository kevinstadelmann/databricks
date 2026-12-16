"""Snapshot crawler for sharedmobility.ch (Swiss Federal Office of Energy).

sharedmobility.ch publishes one aggregated GBFS 2.0 feed covering all shared
bike / e-scooter / car providers in Switzerland. It only ever shows the
*current* state, so the history exists only if we keep the snapshots.

Each run fetches the requested feeds and writes one gzipped JSON Lines file per
feed: one line per station / vehicle / provider, with snapshot metadata added.

    <output_dir>/sharedmobility/<feed>/date=YYYY-MM-DD/<feed>_<YYYYMMDDTHHMMSSZ>.jsonl.gz

Usage:
    python src/crawlers/sharedmobility.py --output-dir /Volumes/<catalog>/<schema>/raw
    python src/crawlers/sharedmobility.py --output-dir ./landing --feeds providers

Only the standard library is used, so it runs on serverless compute without
extra dependencies. Data: sharedmobility.ch, Swiss Federal Office of Energy
(open data, source must be credited).
"""

from __future__ import annotations

import argparse
import gzip
import json
import logging
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE_URL = "https://sharedmobility.ch"
USER_AGENT = "shop-analytics-gbfs-crawler/1.0 (open-data research)"

# feed name -> key of the record list inside the GBFS "data" object
FEEDS = {
    "free_bike_status": "bikes",       # free-floating vehicles (changes every minute)
    "station_status": "stations",      # dock/station availability (changes every minute)
    "station_information": "stations", # station master data (changes rarely)
    "providers": "providers",          # provider master data (changes rarely)
}
# sanity floor per feed: fewer records means a broken/empty response, not reality
MIN_RECORDS = {
    "free_bike_status": 1000,
    "station_status": 1000,
    "station_information": 1000,
    "providers": 10,
}
REALTIME_FEEDS = ["free_bike_status", "station_status"]
REFERENCE_FEEDS = ["station_information", "providers"]

log = logging.getLogger("sharedmobility")


def fetch_json(url: str, retries: int = 3, timeout: int = 60) -> dict:
    """GET a JSON document, retrying transient errors with backoff."""
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
            return json.loads(body)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = exc
            # 4xx (except 429) won't fix itself; don't retry
            if isinstance(exc, urllib.error.HTTPError) and exc.code < 500 and exc.code != 429:
                break
            wait = 5 * attempt
            log.warning("fetch %s failed (attempt %d/%d): %s; retrying in %ds",
                        url, attempt, retries, exc, wait)
            time.sleep(wait)
    raise RuntimeError(f"could not fetch {url}") from last_error


def to_records(feed: str, payload: dict, snapshot_at: datetime) -> list[dict]:
    """Flatten a GBFS payload into one dict per entity, with snapshot metadata."""
    data = payload.get("data")
    if not isinstance(data, dict) or FEEDS[feed] not in data:
        raise ValueError(f"unexpected payload for {feed}: top-level keys {list(payload)}")
    feed_last_updated = payload.get("last_updated")
    meta = {
        "_snapshot_at": snapshot_at.isoformat(timespec="seconds"),
        "_feed": feed,
        "_feed_last_updated": (
            datetime.fromtimestamp(feed_last_updated, timezone.utc).isoformat(timespec="seconds")
            if isinstance(feed_last_updated, (int, float)) else None
        ),
    }
    return [{**meta, **record} for record in data[FEEDS[feed]]]


def write_jsonl_gz(records: list[dict], output_dir: Path, feed: str, snapshot_at: datetime) -> Path:
    """Write records atomically (tmp file + rename) so readers never see partial files."""
    target_dir = output_dir / "sharedmobility" / feed / f"date={snapshot_at:%Y-%m-%d}"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{feed}_{snapshot_at:%Y%m%dT%H%M%SZ}.jsonl.gz"
    tmp = target_dir / f".{target.name}.tmp"
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
            f.write("\n")
    os.replace(tmp, target)
    return target


def crawl(output_dir: Path, feeds: list[str], check_min_records: bool = True) -> dict[str, int]:
    # one timestamp per run, so all feeds of a run line up
    snapshot_at = datetime.now(timezone.utc).replace(microsecond=0)
    counts: dict[str, int] = {}
    failures: list[str] = []
    for feed in feeds:
        url = f"{BASE_URL}/{feed}.json"
        try:
            records = to_records(feed, fetch_json(url), snapshot_at)
            if check_min_records and len(records) < MIN_RECORDS[feed]:
                raise ValueError(f"only {len(records)} records (expected >= {MIN_RECORDS[feed]})")
            path = write_jsonl_gz(records, output_dir, feed, snapshot_at)
            counts[feed] = len(records)
            log.info("%-20s %6d records -> %s", feed, len(records), path)
        except Exception as exc:  # keep going so one broken feed doesn't lose the others
            log.error("%s failed: %s", feed, exc)
            failures.append(feed)
    if failures:
        raise RuntimeError(f"feeds failed: {', '.join(failures)}")
    return counts


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--output-dir", required=True, type=Path,
                        help="landing root, e.g. /Volumes/<catalog>/<schema>/raw")
    parser.add_argument("--feeds", default="realtime",
                        help="'realtime', 'reference', 'all' or a comma-separated list of feeds")
    parser.add_argument("--no-min-records", action="store_true",
                        help="don't fail on suspiciously small feeds (see MIN_RECORDS)")
    args = parser.parse_args(argv)

    groups = {"realtime": REALTIME_FEEDS, "reference": REFERENCE_FEEDS, "all": list(FEEDS)}
    args.feed_list = groups.get(args.feeds) or [f.strip() for f in args.feeds.split(",")]
    unknown = set(args.feed_list) - set(FEEDS)
    if unknown:
        parser.error(f"unknown feeds: {', '.join(sorted(unknown))}")
    return args


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        stream=sys.stdout)
    args = parse_args(argv)
    counts = crawl(args.output_dir, args.feed_list, not args.no_min_records)
    log.info("done: %s", counts)


if __name__ == "__main__":
    main()
