"""Unit tests for the simulator's business logic. Run on every pull request, no workspace needed."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "app"))
from sim_logic import HORIZON_WEEKS, best_discount, build_rows, summarize  # noqa: E402

PRODUCT = {"category": "Lifestyle", "brand": "Nike", "region": "Northeast", "base_price": 120.0}


def test_build_rows_applies_discount_only_during_promo():
    rows = build_rows(PRODUCT, discount=0.2, promo_weeks=3, start_week=50, start_age=26)
    assert len(rows) == HORIZON_WEEKS
    assert [r["discount_pct"] for r in rows] == [0.2] * 3 + [0.0] * (HORIZON_WEEKS - 3)


def test_build_rows_wraps_week_of_year():
    rows = build_rows(PRODUCT, 0.1, 2, start_week=51, start_age=0)
    assert [r["week_of_year"] for r in rows[:4]] == [51.0, 52.0, 1.0, 2.0]


def test_build_rows_matches_model_schema():
    expected = {"category", "brand", "region", "base_price", "discount_pct", "week_of_year", "weeks_since_launch"}
    assert set(build_rows(PRODUCT, 0.0, 0, 1, 0)[0]) == expected


@pytest.mark.parametrize("bad", [-0.1, 1.0, 1.5])
def test_build_rows_rejects_bad_discount(bad):
    with pytest.raises(ValueError):
        build_rows(PRODUCT, bad, 2, 1, 0)


def test_summarize_margin():
    rows = build_rows(PRODUCT, 0.25, HORIZON_WEEKS, 1, 0)
    out = summarize(rows, [10.0] * HORIZON_WEEKS, unit_cost=58.0)
    assert out["units"] == 80
    assert out["revenue"] == pytest.approx(80 * 90.0)
    assert out["margin"] == pytest.approx(80 * (90.0 - 58.0))


def test_best_discount_prefers_smaller_on_tie():
    results = [{"discount": 0.3, "margin": 100.0}, {"discount": 0.1, "margin": 100.0}, {"discount": 0.0, "margin": 50.0}]
    assert best_discount(results)["discount"] == 0.1
