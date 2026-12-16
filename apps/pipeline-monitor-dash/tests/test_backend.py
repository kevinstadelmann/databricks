from datetime import date, datetime

from backend import _convert, _param


def test_convert_statement_api_strings():
    assert _convert("LONG", "28") == 28
    assert _convert("DOUBLE", "0.964") == 0.964
    assert _convert("BOOLEAN", "false") is False
    assert _convert("TIMESTAMP", "2026-12-16T08:25:15.066Z") == datetime.fromisoformat("2026-12-16T08:25:15.066+00:00")
    assert _convert("DATE", "2026-12-16") == date(2026, 12, 16)
    assert _convert("STRING", "x") == "x"
    assert _convert("LONG", None) is None


def test_params_typed():
    assert _param("window_hours", 24) == {"name": "window_hours", "value": "24", "type": "INT"}
    assert _param("owner", "all") == {"name": "owner", "value": "all", "type": "STRING"}
    assert _param("workspaceId", "1891297312597325")["type"] == "STRING"


def test_cache_fresh_stale_and_shared_runs(monkeypatch):
    import threading
    import time

    import backend

    calls = []
    release = threading.Event()

    def fake_execute(token, statement, params):
        calls.append(params["window_hours"])
        release.wait(5)
        return [{"n": len(calls)}]

    monkeypatch.setattr(backend, "_execute", fake_execute)
    monkeypatch.setattr(backend, "workspace_id", lambda: "1")
    backend._results.clear()

    # two callers at once share one warehouse run
    out = []
    threads = [
        threading.Thread(target=lambda: out.append(backend._cached_query("v", None, "owners", {"window_hours": 24}))) for _ in range(2)
    ]
    for t in threads:
        t.start()
    time.sleep(0.2)
    release.set()
    for t in threads:
        t.join()
    assert calls == [24] and out == [[{"n": 1}], [{"n": 1}]]

    # fresh: served from cache, nothing runs
    assert backend._cached_query("v", None, "owners", {"window_hours": 24}) == [{"n": 1}]
    assert calls == [24]

    # stale: the old rows come back at once, a refresh runs in the background
    key = ("v", "owners", (("window_hours", 24),))
    fetched_at, rows = backend._results[key]
    backend._results[key] = (fetched_at - backend.FRESH_S - 1, rows)
    assert backend._cached_query("v", None, "owners", {"window_hours": 24}) == [{"n": 1}]
    for _ in range(50):
        if backend._results[key][1] == [{"n": 2}]:
            break
        time.sleep(0.05)
    assert backend._results[key][1] == [{"n": 2}]
