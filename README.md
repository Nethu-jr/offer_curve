# ERCOT Generator Offer Curve — Cleaning & Forecast

Reads one year of hourly ERCOT offer-curve data, cleans the dirty records, and
produces an interactive **6×4 grid of 24 subplots** (one per hour of day). Each
panel shows every historical daily curve for that hour in light blue, with the
forecast curve for **05/29/2026** overlaid as a solid navy line with breakpoint
dots.

## Project layout

```
pipeline.py        # data loading, cleaning, reshaping, forecasting
app.py             # Streamlit interactive app (preferred)
generate_html.py   # writes a standalone offer_curves.html (no server needed)
requirements.txt
Generator_Offer_Curve_Data_for_Assessment.csv
```

## Setup

```bash
python -m venv venv && source venv/bin/activate   # optional
pip install -r requirements.txt
```

## Run

**Streamlit (preferred):**
```bash
streamlit run app.py
```

**Standalone HTML:**
```bash
python generate_html.py        # creates offer_curves.html, open in a browser
```

## Data cleaning approach

The pipeline cleans at two levels and logs a count for every action.

**Row level** (`clean_row_level`): drop exact duplicate rows; parse `Timestamp`
to datetime and drop unparseable ones; keep the first record per duplicate
timestamp; coerce `High/Low Limit` to numeric and swap any rows where
`Low Limit > High Limit` rather than discarding the hour.

**Point level** (`clean_points`, after reshaping the 13 wide MW/price pairs into
one row per breakpoint with `to_long`):

- **Missing / non-numeric** MW or price → drop that single breakpoint pair only,
  keeping the rest of the hour's curve.
- **Impossible MW** → drop points `< 0` or `> 250 MW`. The unit's High Limit
  sits ~190 MW (max observed 202), so 250 MW is generous headroom; anything
  above is non-physical.
- **Extreme price outliers** → drop points outside `[-250, 5000] $/MWh`, the
  ERCOT system-wide offer floor/cap. Values outside this band cannot be valid
  market offers.
- **Non-monotonic MW** → within each hour, sort surviving points by MW and drop
  duplicate-MW points, so the plotted curve never loops backward on the x-axis.

All thresholds are module-level constants in `pipeline.py`.

## Forecast method

For each hour of the target date (`forecast_for_date`), in priority order:

1. **Prior-year same date** (05/29/2025) if it has ≥2 valid points — used here,
   since the dataset contains all 24 hours of that day.
2. Else the **median curve for the same hour + month + weekday** (points aligned
   by rank, median MW & price per rank).
3. Else the **median curve for that hour across the full dataset**.

Median-of-rank is robust to remaining outliers and preserves a monotonic,
plausibly-shaped curve.

## Assumptions

- Data is a single ERCOT generator for calendar year 2025; hour-of-day is the
  natural grouping for offer behavior.
- ERCOT offer price band `[-250, 5000]` and unit capacity ceiling (~250 MW)
  define validity for individual points.
- A repeated leading MW value (e.g. the flat 85 MW segment) is legitimate curve
  shape; only *strictly* duplicate MW points within an hour are dropped to keep
  the curve a usable function of MW.
- Forecasting one representative day from history is sufficient; no exogenous
  fuel/load drivers were modeled.

## AI tools disclosure

Claude (Anthropic) was used to scaffold the pipeline, plotting code, and this
README. All cleaning thresholds and the forecast logic were reviewed and are
documented above.
