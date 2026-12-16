import app
import backend


def test_with_job_details_fills_new_jobs_only(monkeypatch):
    asked = []

    def fake_details(ids):
        asked.extend(ids)
        return {"2": ("[dev me] failure_demo", "me@example.com")}

    monkeypatch.setattr(backend, "job_details", fake_details)
    cached = [
        {"job_id": "1", "job_name": "known", "owner": "a", "in_jobs_table": True},
        {"job_id": "2", "job_name": "job 2", "owner": None, "in_jobs_table": False},
        {"job_id": "3", "job_name": "job 3", "owner": None, "in_jobs_table": False},  # SP can't see it
    ]
    rows = app.with_job_details(cached)
    assert asked == ["2", "3"]
    assert [(r["job_name"], r["owner"]) for r in rows] == [("known", "a"), ("[dev me] failure_demo", "me@example.com"), ("job 3", None)]
    assert cached[1]["job_name"] == "job 2"  # cached query rows are not modified


def test_with_job_details_no_lookup_when_all_known(monkeypatch):
    monkeypatch.setattr(backend, "job_details", lambda ids: (_ for _ in ()).throw(AssertionError("no lookup expected")))
    rows = [{"job_id": "1", "written_by_job": "x", "job_in_jobs_table": True}]
    assert app.with_job_details(rows, flag="job_in_jobs_table", name_key="written_by_job", owner_key=None) == rows


def test_new_job_badge():
    assert app.new_job_badge({"in_jobs_table": True}) is None
    assert app.new_job_badge({"in_jobs_table": False}) is not None
