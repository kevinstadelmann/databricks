import gzip
import json
from datetime import datetime, timezone

import pytest

from crawlers import sharedmobility as sm

SNAPSHOT = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def payload(key: str, n: int) -> dict:
    return {"last_updated": 1767323045, "ttl": 60, "version": "2.0",
            "data": {key: [{"id": i} for i in range(n)]}}


def test_count_records():
    assert sm.count_records("free_bike_status", payload("bikes", 3)) == 3
    assert sm.count_records("providers", payload("providers", 0)) == 0


@pytest.mark.parametrize("bad", [{}, {"data": []}, {"data": {"bikes": []}}, {"data": {"stations": {}}}])
def test_count_records_rejects_unexpected_payload(bad):
    with pytest.raises(ValueError):
        sm.count_records("station_status", bad)


def test_write_raw_keeps_bytes_unchanged(tmp_path):
    body = '{"data": {"providers": [{"name": "Zürich"}]}}'.encode()
    path = sm.write_raw(body, tmp_path, "providers", SNAPSHOT)
    assert path == tmp_path / "providers/date=2026-01-02/providers_20260102T030405Z.json.gz"
    assert gzip.decompress(path.read_bytes()) == body
    assert not list(path.parent.glob(".*.tmp"))


def test_crawl_writes_all_feeds(tmp_path, monkeypatch):
    bodies = {
        "providers": payload("providers", 20),
        "station_information": payload("stations", 2000),
    }
    monkeypatch.setattr(sm, "fetch", lambda url: json.dumps(bodies[url.rsplit("/", 1)[1][:-5]]).encode())
    counts = sm.crawl(tmp_path, ["providers", "station_information"])
    assert counts == {"providers": 20, "station_information": 2000}
    assert len(list(tmp_path.rglob("*.json.gz"))) == 2


def test_crawl_fails_on_too_few_records_but_keeps_other_feeds(tmp_path, monkeypatch):
    bodies = {"providers": payload("providers", 1), "station_status": payload("stations", 5000)}
    monkeypatch.setattr(sm, "fetch", lambda url: json.dumps(bodies[url.rsplit("/", 1)[1][:-5]]).encode())
    with pytest.raises(RuntimeError, match="providers"):
        sm.crawl(tmp_path, ["providers", "station_status"])
    assert [p.name.split("_2")[0] for p in tmp_path.rglob("*.json.gz")] == ["station_status"]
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
