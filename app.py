"""
Streamlit app: 24-panel (6x4) interactive offer-curve plot.

Each panel = one hour of day. Light blue lines = all historical daily curves
for that hour. Bold navy line + dots = the forecast curve for the target date.

Run:  streamlit run app.py
"""
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from pipeline import run

CSV = "Generator_Offer_Curve_Data_for_Assessment.csv"
TARGET = "2026-05-29"

st.set_page_config(page_title="ERCOT Offer Curves by Hour", layout="wide")
st.title("Generator Offer Curves by Hour of Day")
st.caption(f"Historical curves (light blue) with forecast overlay for {TARGET} (navy).")

uploaded = st.file_uploader(
    "Upload offer-curve CSV (optional — falls back to the bundled file)",
    type="csv",
)


@st.cache_data
def load(source):
    # source is either an UploadedFile object or a path string; pandas handles both.
    return run(source, TARGET)


if uploaded is not None:
    long, forecasts, report = load(uploaded)
    st.success(f"Loaded uploaded file: {uploaded.name}")
else:
    long, forecasts, report = load(CSV)

with st.expander("Data cleaning summary"):
    st.json(report)

fig = make_subplots(
    rows=6, cols=4,
    subplot_titles=[f"Hour {h:02d}" for h in range(24)],
    horizontal_spacing=0.04, vertical_spacing=0.06,
)

for h in range(24):
    row, col = h // 4 + 1, h % 4 + 1
    hist = long[long["hour"] == h]

    # historical daily curves (one trace per day, thin transparent blue)
    for _, day in hist.groupby("date"):
        day = day.sort_values("mw")
        fig.add_trace(
            go.Scatter(x=day["mw"], y=day["price"], mode="lines",
                       line=dict(color="rgba(70,130,180,0.12)", width=1),
                       hoverinfo="skip", showlegend=False),
            row=row, col=col,
        )

    # forecast curve
    fdf, method = forecasts[h]
    fig.add_trace(
        go.Scatter(x=fdf["mw"], y=fdf["price"], mode="lines+markers",
                   line=dict(color="#0b3d91", width=2.5),
                   marker=dict(color="#0b3d91", size=5),
                   name="Forecast", showlegend=(h == 0),
                   hovertemplate="MW %{x:.1f}<br>$%{y:.2f}<extra></extra>"),
        row=row, col=col,
    )

fig.update_layout(height=1400, template="plotly_white",
                  margin=dict(t=60, l=40, r=20, b=40))
fig.update_xaxes(title_text="MW", title_font_size=9, tickfont_size=8)
fig.update_yaxes(title_text="Price ($/MWh)", title_font_size=9, tickfont_size=8)

st.plotly_chart(fig, use_container_width=True)
