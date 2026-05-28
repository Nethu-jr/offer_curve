"""
ERCOT Generator Offer Curve - cleaning & forecasting pipeline.

Reads the raw hourly offer-curve CSV, cleans it into a tidy long table of
(timestamp, hour, point_index, mw, price) rows, and builds a forecast offer
curve for each hour of a target date.

All cleaning thresholds are defined as module-level constants and documented
inline so the choices are easy to audit.
"""
from __future__ import annotations

import pandas as pd
import numpy as np

# ---------------------------------------------------------------------------
# Cleaning thresholds (documented & defensible)
# ---------------------------------------------------------------------------
N_POINTS = 13                       # 13 MW/price breakpoints per hour

# ERCOT system-wide offer price cap / floor (ORDC). Offers must lie within
# [-250, 5000] $/MWh, so anything outside this band is a bad data point.
PRICE_MIN = -250.0
PRICE_MAX = 5000.0

# This unit's High Limit sits ~190 MW (max observed ~202). A single offer
# breakpoint should never exceed the physical capability by a wide margin.
# We allow generous headroom (250 MW) before calling an MW value impossible.
MW_MAX = 250.0
MW_MIN = 0.0                        # negative MW is non-physical

MW_COLS = [f"Quantity-MW{i}" for i in range(1, N_POINTS + 1)]
PRICE_COLS = [f"Price{i}" for i in range(1, N_POINTS + 1)]


def load_raw(path: str) -> pd.DataFrame:
    """Step 1: load the CSV exactly as-is (all columns as strings first so we
    control numeric coercion ourselves)."""
    return pd.read_csv(path, dtype=str)


def clean_row_level(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Row-level cleaning: timestamps, duplicate rows, duplicate timestamps,
    and High/Low limit consistency. Returns the cleaned wide frame plus a
    report dict of how many records each step removed/fixed."""
    report = {"rows_in": len(df)}

    # --- 3. Exact duplicate rows -------------------------------------------
    df = df.drop_duplicates()
    report["exact_dup_rows_removed"] = report["rows_in"] - len(df)

    # --- 1. Invalid timestamps ---------------------------------------------
    df = df.copy()
    df["Timestamp"] = pd.to_datetime(df["Timestamp"], errors="coerce")
    bad_ts = df["Timestamp"].isna().sum()
    df = df[df["Timestamp"].notna()].copy()
    report["unparseable_timestamps_removed"] = int(bad_ts)

    # --- 2. Duplicate timestamps -------------------------------------------
    # Keep the first valid record per timestamp.
    dup_ts = df["Timestamp"].duplicated().sum()
    df = df.sort_values("Timestamp").drop_duplicates(subset="Timestamp", keep="first")
    report["duplicate_timestamps_removed"] = int(dup_ts)

    # --- 5/9. Numeric coercion of limits + Low>High correction -------------
    df["High Limit"] = pd.to_numeric(df["High Limit"], errors="coerce")
    df["Low Limit"] = pd.to_numeric(df["Low Limit"], errors="coerce")
    swapped = (df["Low Limit"] > df["High Limit"]) & df["High Limit"].notna() & df["Low Limit"].notna()
    report["swapped_limits_fixed"] = int(swapped.sum())
    # Swap obviously-inverted limits rather than discarding the hour.
    lo = df.loc[swapped, "High Limit"].copy()
    df.loc[swapped, "High Limit"] = df.loc[swapped, "Low Limit"]
    df.loc[swapped, "Low Limit"] = lo

    df = df.sort_values("Timestamp").reset_index(drop=True)
    report["rows_after_row_cleaning"] = len(df)
    return df, report


def to_long(df: pd.DataFrame) -> pd.DataFrame:
    """Step 6: reshape the 13 wide MW/price pairs into one row per breakpoint."""
    records = []
    base = df[["Timestamp", "High Limit", "Low Limit"]].copy()
    for i in range(1, N_POINTS + 1):
        part = base.copy()
        part["point_index"] = i
        part["mw"] = pd.to_numeric(df[f"Quantity-MW{i}"], errors="coerce")
        part["price"] = pd.to_numeric(df[f"Price{i}"], errors="coerce")
        records.append(part)
    long = pd.concat(records, ignore_index=True)
    long["hour"] = long["Timestamp"].dt.hour
    long["date"] = long["Timestamp"].dt.normalize()
    return long


def clean_points(long: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Point-level cleaning: drop missing/invalid breakpoints, clip outliers,
    and enforce monotonic MW within each hour."""
    report = {"points_in": len(long)}

    # --- 4/5. Missing MW or price -> drop that breakpoint pair only --------
    valid = long["mw"].notna() & long["price"].notna()
    report["missing_or_nonnumeric_points_removed"] = int((~valid).sum())
    long = long[valid].copy()

    # --- 7. Impossible MW values -------------------------------------------
    bad_mw = (long["mw"] < MW_MIN) | (long["mw"] > MW_MAX)
    report["impossible_mw_points_removed"] = int(bad_mw.sum())
    long = long[~bad_mw].copy()

    # --- 6. Extreme price outliers -----------------------------------------
    bad_price = (long["price"] < PRICE_MIN) | (long["price"] > PRICE_MAX)
    report["price_outlier_points_removed"] = int(bad_price.sum())
    long = long[~bad_price].copy()

    # --- 8. Non-monotonic MW breakpoints -----------------------------------
    # Within each hour, sort the surviving points by MW. This guarantees the
    # plotted curve never loops backward on the x-axis. We also drop exact
    # duplicate MW values (keeping the first) so the curve is strictly usable.
    long = long.sort_values(["Timestamp", "mw"]).reset_index(drop=True)
    before = len(long)
    long = long.drop_duplicates(subset=["Timestamp", "mw"], keep="first")
    report["duplicate_mw_points_removed"] = before - len(long)

    report["points_after_cleaning"] = len(long)
    return long, report


def median_curve(group: pd.DataFrame) -> pd.DataFrame:
    """Median offer curve across several days: align points by rank order
    (1st point, 2nd point, ...) and take the median MW & price per rank."""
    g = group.copy()
    g["rank"] = g.groupby("Timestamp")["mw"].rank(method="first").astype(int)
    med = g.groupby("rank").agg(mw=("mw", "median"), price=("price", "median")).reset_index()
    med = med.sort_values("mw").reset_index(drop=True)
    return med[["mw", "price"]]


def forecast_for_date(long: pd.DataFrame, target_date: pd.Timestamp) -> dict:
    """Build a forecast offer curve for each hour of `target_date`.

    Method (in priority order):
      1. Same calendar date from the prior year, if present.
      2. Median curve for same hour + month + weekday.
      3. Median curve for same hour across the full dataset.
    Returns {hour: (DataFrame[mw, price], method_label)}.
    """
    prior = target_date - pd.DateOffset(years=1)
    out = {}
    for hour in range(24):
        hour_df = long[long["hour"] == hour]

        # 1. exact prior-year date
        exact = hour_df[hour_df["date"] == prior.normalize()]
        if len(exact) >= 2:
            out[hour] = (exact.sort_values("mw")[["mw", "price"]].reset_index(drop=True),
                         f"Prior-year same date ({prior.date()})")
            continue

        # 2. same hour + month + weekday median
        same = hour_df[(hour_df["Timestamp"].dt.month == target_date.month) &
                       (hour_df["Timestamp"].dt.weekday == target_date.weekday())]
        if same["Timestamp"].nunique() >= 2:
            out[hour] = (median_curve(same), "Median: same hour/month/weekday")
            continue

        # 3. full-dataset median for the hour
        out[hour] = (median_curve(hour_df), "Median: same hour (all data)")
    return out


def run(path: str, target_date_str: str = "2026-05-29"):
    """Full pipeline. Returns (long_clean, forecasts, combined_report)."""
    raw = load_raw(path)
    wide, r1 = clean_row_level(raw)
    long = to_long(wide)
    long, r2 = clean_points(long)
    target = pd.Timestamp(target_date_str)
    forecasts = forecast_for_date(long, target)
    report = {**r1, **r2}
    return long, forecasts, report


if __name__ == "__main__":
    long, fc, rep = run("Generator_Offer_Curve_Data_for_Assessment.csv")
    for k, v in rep.items():
        print(f"{k:38s}: {v}")
    print("hours forecast:", len(fc))
