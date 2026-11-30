"""Export clean tables for the Power BI (or Tableau) dashboard as a small star schema.

Out: powerbi/data/*.csv  (ISO dates, '.' decimal separator, UTF-8)
  fact_daily        one row per day: PM2.5 (measured hours only), weather, WHO flag (blank = unknown)
  fact_hourly       one row per hour (hour x month heatmap, data-quality flags)
  dim_date          calendar table (mark as date table in Power BI)
  dim_station       station name and coordinates
  seasons           heating seasons with real coverage
  model_predictions daily measured vs model vs seasonal baseline (validation + test)
  model_metrics, feature_importance, cleaning_log, coverage, events
"""
import numpy as np
import pandas as pd

import config as C
from build_dataset import season_of

OUT = C.ROOT / "powerbi" / "data"
OUT.mkdir(parents=True, exist_ok=True)
BAND_EDGES = [-1, 15, 35, 55, 150, 1e9]
BAND_NAMES = ["≤15 (WHO ok)", "15–35", "35–55", "55–150", ">150"]


def save(df, name):
    df.to_csv(OUT / f"{name}.csv", index=False, encoding="utf-8")
    print(f"{name:18s} {len(df):>7,} rows")


def main():
    d = pd.read_csv(C.PROCESSED / "dashboard_daily.csv", parse_dates=["date_local"])
    st = pd.read_csv(C.PROCESSED / "stations.csv").rename(columns={"location_id": "station_id", "name": "station"})

    fd = pd.DataFrame({
        "date": d.date_local.dt.date, "station_id": d.location_id,
        "pm25": d.pm25.round(1), "pm25_max": d.pm25_max.round(1), "measured_hours": d.n_hours,
        "above_who": np.where(d.pm25.isna(), np.nan, (d.pm25 > C.WHO_24H).astype(float)),
        "temperature": d.temp_mean.round(1), "temperature_min": d.temp_min.round(1), "wind": d.wind_mean.round(1),
        "humidity": d.humidity_mean.round(0), "precipitation": d.precip_sum.round(1),
        "mixing_height": d.blh_mean.round(0),
    })
    band = pd.cut(d.pm25, BAND_EDGES, labels=BAND_NAMES)
    fd["band"] = band.astype(str).replace("nan", "")
    fd["band_order"] = band.cat.codes.replace(-1, np.nan) + 1
    save(fd, "fact_daily")

    h = pd.read_csv(C.PROCESSED / "analysis_hourly.csv")
    save(pd.DataFrame({"date": h.date_local, "hour": h.hour, "station_id": h.location_id,
                       "pm25": h.pm25.where(h.flag == "ok").round(1), "flag": h.flag}), "fact_hourly")

    dates = pd.Series(pd.date_range(d.date_local.min().replace(month=1, day=1), d.date_local.max(), freq="D"))
    heating, season = season_of(dates)
    save(pd.DataFrame({
        "date": dates.dt.date, "year": dates.dt.year, "month": dates.dt.month, "month_name": dates.dt.strftime("%b"),
        "year_month": dates.dt.strftime("%Y-%m"), "day_of_week": dates.dt.day_of_week + 1,
        "weekday": dates.dt.strftime("%a"), "is_weekend": (dates.dt.day_of_week >= 5).astype(int),
        "heating": heating.astype(int), "season": season}), "dim_date")
    save(st, "dim_station")
    save(pd.read_csv(C.PROCESSED / "seasons.csv"), "seasons")
    save(pd.read_csv(C.EXTERNAL / "events.csv"), "events")

    for src, name in [(C.PROCESSED / "model_predictions.csv", "model_predictions"),
                      (C.REPORTS / "model_metrics.csv", "model_metrics"),
                      (C.REPORTS / "feature_importance.csv", "feature_importance"),
                      (C.REPORTS / "cleaning_log.csv", "cleaning_log")]:
        if src.exists():
            df = pd.read_csv(src)
            save(df.rename(columns={"date_local": "date"}), name)

    fh = h.assign(ok=h.flag == "ok")
    cov = fh.groupby(["location_id", "year", "month"]).ok.mean().round(3).rename("share_measured").reset_index()
    save(cov.rename(columns={"location_id": "station_id"}), "coverage")


if __name__ == "__main__":
    main()
