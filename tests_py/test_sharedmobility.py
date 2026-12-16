import gzip
import json
from datetime import datetime, timezone

import pytest

from crawlers import sharedmobility as sm

SNAPSHOT = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def test_to_records_adds_metadata():
    payload = {"last_updated": 1767323045, "ttl": 60,
               "data": {"bikes": [{"bike_id": "a", "lat": 47.0}, {"bike_id": "b", "lat": 46.0}]}}
    records = sm.to_records("free_bike_status", payload, SNAPSHOT)
    assert [r["bike_id"] for r in records] == ["a", "b"]
    assert records[0]["_snapshot_at"] == "2026-01-02T03:04:05+00:00"
    assert records[0]["_feed"] == "free_bike_status"
    assert records[0]["_feed_last_updated"] == "2026-01-02T03:04:05+00:00"


def test_to_records_rejects_unexpected_payload():
    with pytest.raises(ValueError):
        sm.to_records("station_status", {"data": {"bikes": []}}, SNAPSHOT)


def test_write_jsonl_gz_layout_and_content(tmp_path):
    path = sm.write_jsonl_gz([{"x": 1}, {"x": "ü"}], tmp_path, "providers", SNAPSHOT)
    assert path == tmp_path / "sharedmobility/providers/date=2026-01-02/providers_20260102T030405Z.jsonl.gz"
    with gzip.open(path, "rt", encoding="utf-8") as f:
        assert [json.loads(line) for line in f] == [{"x": 1}, {"x": "ü"}]
    assert not list(path.parent.glob(".*.tmp"))


def test_crawl_fails_on_too_few_records(tmp_path, monkeypatch):
    monkeypatch.setattr(sm, "fetch_json", lambda url: {"data": {"providers": [{"provider_id": "x"}]}})
    with pytest.raises(RuntimeError, match="providers"):
        sm.crawl(tmp_path, ["providers"])
    assert sm.crawl(tmp_path, ["providers"], check_min_records=False) == {"providers": 1}


@pytest.mark.parametrize("arg,expected", [
    ("realtime", ["free_bike_status", "station_status"]),
    ("reference", ["station_information", "providers"]),
    ("providers, station_status", ["providers", "station_status"]),
])
def test_feed_groups(arg, expected):
    assert sm.parse_args(["--output-dir", "x", "--feeds", arg]).feed_list == expected


def test_unknown_feed_rejected():
    with pytest.raises(SystemExit):
        sm.parse_args(["--output-dir", "x", "--feeds", "nope"])
