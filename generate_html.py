"""Generate a single self-contained interactive HTML file (offer_curves.html)
with the 24-panel 6x4 plot. No server required - open in any browser."""
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from pipeline import run

CSV = "Generator_Offer_Curve_Data_for_Assessment.csv"
TARGET = "2026-05-29"

long, forecasts, report = run(CSV, TARGET)

fig = make_subplots(
    rows=6, cols=4,
    subplot_titles=[f"Hour {h:02d}" for h in range(24)],
    horizontal_spacing=0.04, vertical_spacing=0.06,
)

for h in range(24):
    row, col = h // 4 + 1, h % 4 + 1
    hist = long[long["hour"] == h]
    for _, day in hist.groupby("date"):
        day = day.sort_values("mw")
        fig.add_trace(
            go.Scatter(x=day["mw"], y=day["price"], mode="lines",
                       line=dict(color="rgba(70,130,180,0.12)", width=1),
                       hoverinfo="skip", showlegend=False),
            row=row, col=col)
    fdf, method = forecasts[h]
    fig.add_trace(
        go.Scatter(x=fdf["mw"], y=fdf["price"], mode="lines+markers",
                   line=dict(color="#0b3d91", width=2.5),
                   marker=dict(color="#0b3d91", size=5),
                   name="Forecast", showlegend=(h == 0),
                   hovertemplate="MW %{x:.1f}<br>$%{y:.2f}<extra></extra>"),
        row=row, col=col)

fig.update_layout(height=1400, width=1500, template="plotly_white",
                  title_text=f"Generator Offer Curves by Hour — Forecast for {TARGET}",
                  margin=dict(t=80, l=40, r=20, b=40))
fig.update_xaxes(title_text="MW", title_font_size=9, tickfont_size=8)
fig.update_yaxes(title_text="Price ($/MWh)", title_font_size=9, tickfont_size=8)

fig.write_html("offer_curves.html", include_plotlyjs="cdn")
print("wrote offer_curves.html")
print("Cleaning report:", report)
