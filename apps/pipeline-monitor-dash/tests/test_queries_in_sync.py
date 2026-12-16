"""The SQL in queries/ is a copy of the AppKit app's config/queries/*.obo.sql.

Both apps must show the same numbers, so the files have to stay identical. When this fails,
copy the changed file over (scripts/sync_queries.sh). Skipped outside this repository.
"""

from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
APPKIT = HERE.parent / "pipeline-monitor" / "config" / "queries"


@pytest.mark.skipif(not APPKIT.is_dir(), reason="AppKit app not next to this one")
def test_queries_match_appkit_app():
    ours = {p.stem: p.read_text() for p in (HERE / "queries").glob("*.sql")}
    theirs = {p.name.removesuffix(".obo.sql"): p.read_text() for p in APPKIT.glob("*.obo.sql")}
    assert ours.keys() == theirs.keys()
    for name, sql in ours.items():
        assert sql == theirs[name], f"queries/{name}.sql differs from the AppKit app"
