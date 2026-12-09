"""Markdown & Promo Simulator for footwear planners.

The deployment demo ships this app with Declarative Automation Bundles and GitHub Actions.
  1. Discount and promo-weeks sliders with a promo-vs-baseline forecast chart
  2. KPI cards: units, revenue, gross margin, sell-through
  3. "Optimize" scores a 0-50% discount sweep in one batched request and picks the best margin
  4. Overstock tab lists the top overstocked styles from Unity Catalog via the SQL warehouse
Business logic lives in sim_logic.py so CI can unit test it without a workspace.
"""
import os
from datetime import date
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
from databricks import sql
from databricks.sdk import WorkspaceClient
from databricks.sdk.core import Config
from sim_logic import HORIZON_WEEKS, best_discount, build_rows, summarize

st.set_page_config(page_title="Markdown Simulator", page_icon="👟", layout="wide")

ENDPOINT = os.getenv("SERVING_ENDPOINT", "demand-forecast")
WAREHOUSE_ID = os.getenv("DATABRICKS_WAREHOUSE_ID")
INVENTORY_TABLE = os.getenv("INVENTORY_TABLE")  # from the inventory-table app resource
APP_VERSION = (Path(__file__).parent / "VERSION").read_text().strip()
# Set automatically by Databricks Apps at runtime, e.g. markdown-sim-prod
APP_NAME = os.getenv("DATABRICKS_APP_NAME", "local")


@st.cache_resource
def get_client() -> WorkspaceClient:
    return WorkspaceClient()


@st.cache_data(ttl=600, show_spinner=False)
def run_query(query: str) -> pd.DataFrame:
    cfg = Config()
    with sql.connect(server_hostname=cfg.host, http_path=f"/sql/1.0/warehouses/{WAREHOUSE_ID}",
                     credentials_provider=lambda: cfg.authenticate) as conn:
        with conn.cursor() as cur:
            cur.execute(query)
            return cur.fetchall_arrow().to_pandas()


def predict(rows: list[dict]) -> list[float]:
    """Score many rows in a single endpoint call (never one call per row)."""
    return get_client().serving_endpoints.query(name=ENDPOINT, dataframe_records=rows).predictions


st.title("👟 Markdown & Promo Simulator")
st.caption(f"{HORIZON_WEEKS}-week what-if forecasts from model serving endpoint `{ENDPOINT}`")
# Deployment banner: shows which environment and release is running (handy for the CI/CD demo).
st.info(f"**{APP_NAME}** · release **{APP_VERSION}**", icon="🚀")

with st.sidebar:
    st.header("Product")
    product = {
        "category": st.selectbox("Category", ["Lifestyle", "Running", "Basketball", "Kids"]),
        "brand": st.selectbox("Brand", ["Nike", "Jordan", "adidas", "New Balance", "Puma", "ASICS"]),
        "region": st.selectbox("Region", ["Northeast", "Southeast", "Midwest", "West"]),
        "base_price": st.number_input("Base price ($)", 30.0, 300.0, 119.99, step=5.0),
    }
    unit_cost = st.number_input("Unit cost ($)", 10.0, 200.0, 58.00, step=1.0)
    on_hand = st.number_input("On-hand units", 0, 50_000, 900, step=50)
    start_week = st.number_input("Start week of year", 1, 52, date.today().isocalendar().week)
    start_age = st.number_input("Weeks since launch", 0, 150, 26)

simulate_tab, overstock_tab = st.tabs(["📈 Simulate", "📦 Overstock"])

with simulate_tab:
    c1, c2 = st.columns(2)
    discount = c1.slider("Discount %", 0, 60, 20, step=5) / 100
    promo_weeks = c2.slider("Promo weeks", 1, HORIZON_WEEKS, 4)

    promo_rows = build_rows(product, discount, promo_weeks, start_week, start_age)
    base_rows = build_rows(product, 0.0, 0, start_week, start_age)
    preds = predict(promo_rows + base_rows)
    promo_units, base_units = preds[:HORIZON_WEEKS], preds[HORIZON_WEEKS:]
    promo, base = summarize(promo_rows, promo_units, unit_cost), summarize(base_rows, base_units, unit_cost)

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Units", f"{promo['units']:,.0f}", f"{promo['units'] - base['units']:+,.0f} vs baseline")
    k2.metric("Revenue", f"${promo['revenue']:,.0f}", f"{promo['revenue'] - base['revenue']:+,.0f}")
    k3.metric("Gross margin", f"${promo['margin']:,.0f}", f"{promo['margin'] - base['margin']:+,.0f}")
    k4.metric("Sell-through", f"{min(promo['units'] / max(on_hand, 1), 1):.0%}",
              f"{(promo['units'] - base['units']) / max(on_hand, 1):+.0%}")

    chart_df = pd.DataFrame({"Week": list(range(1, HORIZON_WEEKS + 1)) * 2,
                             "Units": promo_units + base_units,
                             "Scenario": ["With promo"] * HORIZON_WEEKS + ["Baseline (no promo)"] * HORIZON_WEEKS})
    st.altair_chart(alt.Chart(chart_df).mark_line(point=True).encode(
        x="Week:O", y="Units:Q",
        color=alt.Color("Scenario:N", scale=alt.Scale(domain=["With promo", "Baseline (no promo)"],
                                                      range=["#FF3621", "#8A9BA8"])),
    ).properties(height=320), use_container_width=True)

    st.subheader("Optimize")
    if st.button("Find the margin-maximizing discount", type="primary"):
        discounts = [d / 100 for d in range(0, 55, 5)]
        sweep = [build_rows(product, d, promo_weeks, start_week, start_age) for d in discounts]
        with st.spinner(f"Scoring {len(discounts)} scenarios in one batched request..."):
            flat = predict([r for rows in sweep for r in rows])
        results = pd.DataFrame([
            {"Discount": f"{d:.0%}", "discount": d,
             **summarize(rows, flat[i * HORIZON_WEEKS:(i + 1) * HORIZON_WEEKS], unit_cost)}
            for i, (d, rows) in enumerate(zip(discounts, sweep))])
        best = pd.Series(best_discount(results.to_dict("records")))
        st.success(f"Best discount: **{best.Discount}** for {promo_weeks} weeks → "
                   f"${best.margin:,.0f} margin, {best.units:,.0f} units")
        results["Best"] = results.Discount == best.Discount
        st.altair_chart(alt.Chart(results).mark_bar().encode(
            x=alt.X("Discount:N", sort=None), y=alt.Y("margin:Q", title="Gross margin ($)"),
            color=alt.condition("datum.Best", alt.value("#FF3621"), alt.value("#8A9BA8")),
            tooltip=["Discount", alt.Tooltip("units:Q", format=",.0f"), alt.Tooltip("margin:Q", format="$,.0f")],
        ).properties(height=280), use_container_width=True)
        # v1.1.0: planners asked to take the scenarios into their markdown review deck
        st.download_button("⬇️ Download scenarios (CSV)", results.drop(columns=["Best"]).to_csv(index=False),
                           file_name=f"markdown_scenarios_{product['brand']}_{product['region']}.csv".replace(" ", "_"),
                           mime="text/csv")

with overstock_tab:
    st.subheader("Top 20 overstocked styles")
    st.caption(f"From `{INVENTORY_TABLE}` via SQL warehouse")
    overstock = run_query(f"""
        SELECT sku, style_name, brand, category, region, on_hand_units,
               avg_weekly_units_4w, weeks_of_supply, base_price
        FROM {INVENTORY_TABLE}
        ORDER BY weeks_of_supply DESC
        LIMIT 20""")
    st.dataframe(overstock, hide_index=True, use_container_width=True,
                 column_config={"weeks_of_supply": st.column_config.ProgressColumn(
                     "Weeks of supply", min_value=0, max_value=float(overstock.weeks_of_supply.max()), format="%.1f")})
