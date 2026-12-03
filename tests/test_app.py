"""Streamlit smoke tests: every page renders from committed artifacts without exceptions,
and pressing the replay button changes the counters. Uses a temporary event store."""
import os
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
os.environ["CITYPULSE_EVENTS_DB"] = str(Path(tempfile.mkdtemp()) / "app_test_events.duckdb")

from streamlit.testing.v1 import AppTest  # noqa: E402

HAS_ARTIFACTS = (ROOT / "artifacts" / "agg_hourly_zone_trips.parquet").exists()
pytestmark = pytest.mark.skipif(not HAS_ARTIFACTS, reason="app artifacts not built")
APP = str(ROOT / "app" / "app.py")
PAGES = ["views/overview.py", "views/geography.py", "views/time_patterns.py", "views/forecasts.py",
         "views/allocation.py", "views/incoming.py", "views/methodology.py"]


@pytest.mark.parametrize("page", PAGES)
def test_page_renders(page):
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    at.switch_page(page).run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.title) + len(at.markdown) > 0


def test_period_filter_changes_kpis():
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    full = [m.value for m in at.markdown if "Observed trips" in m.value][0]
    at.select_slider(key="period_widget").set_value(("2026-09", "2026-09")).run()
    assert not at.exception
    one = [m.value for m in at.markdown if "Observed trips" in m.value][0]
    assert full != one and "3.66M" in one  # Sep 2026: 3,656,719 eligible trips


def test_allocation_empty_selection_shows_message():
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    at.switch_page("views/allocation.py").run()
    ms = at.multiselect[0]
    ms.set_value([]).run()
    assert not at.exception
    assert any("Select at least one zone" in i.value for i in at.info)


def test_replay_button_updates_counters():
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    at.switch_page("views/incoming.py").run()
    btn = [b for b in at.button if b.label == "Ingest next replay batch"][0]
    btn.click().run()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "Last ingestion changed the dashboard" in text and "(+250)" in text
