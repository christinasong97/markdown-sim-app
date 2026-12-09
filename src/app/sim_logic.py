"""Pure business logic for the Markdown Simulator.

There are no Streamlit or Databricks imports here, so CI can unit test it on a plain
GitHub runner with no workspace access.
"""
from __future__ import annotations

HORIZON_WEEKS = 8


def build_rows(product: dict, discount: float, promo_weeks: int, start_week: int, start_age: int,
               horizon: int = HORIZON_WEEKS) -> list[dict]:
    """One model-input row per forecast week. The discount applies to the first `promo_weeks` weeks."""
    if not 0 <= discount < 1:
        raise ValueError(f"discount must be in [0, 1), got {discount}")
    return [{
        "category": product["category"], "brand": product["brand"], "region": product["region"],
        "base_price": float(product["base_price"]),
        "discount_pct": discount if w < promo_weeks else 0.0,
        "week_of_year": float((start_week + w - 1) % 52 + 1),
        "weeks_since_launch": float(start_age + w),
    } for w in range(horizon)]


def summarize(rows: list[dict], units: list[float], unit_cost: float) -> dict:
    """Total units, revenue and gross margin for one scenario."""
    if len(rows) != len(units):
        raise ValueError("rows and units must be the same length")
    revenue = margin = 0.0
    for row, u in zip(rows, units):
        price = row["base_price"] * (1 - row["discount_pct"])
        revenue += u * price
        margin += u * (price - unit_cost)
    return {"units": float(sum(units)), "revenue": revenue, "margin": margin}


def best_discount(results: list[dict]) -> dict:
    """Pick the scenario with the highest gross margin. Ties go to the smaller discount."""
    return max(results, key=lambda r: (r["margin"], -r["discount"]))
