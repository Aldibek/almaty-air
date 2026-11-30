"""Join clean PM2.5 with weather and calendar; write the tables used by notebooks, model, app and Power BI.

Out: data/processed/analysis_hourly.csv   station-hour + weather + calendar (hourly patterns)
     data/processed/daily_weather.csv     every local day: daily weather + previous-day weather
     data/processed/dashboard_daily.csv   station-day: PM2.5 (measured hours only) + daily weather + calendar
     data/processed/seasons.csv           heating seasons with real coverage (measured / possible hours)
"""
import json

import numpy as np
import pandas as pd

import config as C

BAND_EDGES = [-1, 15, 35, 55, 150, 1e9]
BAND_NAMES = ["<=15 (WHO ok)", "15-35", "35-55", "55-150", ">150"]


def load_weather():
    w = json.loads((C.RAW / "weather" / "open_meteo_hourly.json").read_text())["hourly"]
    w = pd.DataFrame(w)
    w["ts_utc"] = pd.to_datetime(w.pop("time"), utc=True)
    return w


def season_of(ts_local):
    """Heating-season flag and label (e.g. '2023/24') for local timestamps or dates."""
    md = ts_local.dt.month * 100 + ts_local.dt.day
    start = C.HEATING_START[0] * 100 + C.HEATING_START[1]
    end = C.HEATING_END[0] * 100 + C.HEATING_END[1]
    in_season = (md >= start) | (md <= end)
    y0 = np.where(md >= start, ts_local.dt.year, ts_local.dt.year - 1)
    label = pd.Series([f"{a}/{str(a + 1)[-2:]}" for a in y0], index=ts_local.index)
    return in_season, label.where(in_season, "off-season")


def calendar(df, t):
    df["year"], df["month"] = t.dt.year, t.dt.month
    df["dow"] = t.dt.day_of_week
    df["weekend"] = df.dow >= 5
    df["heating"], df["season"] = season_of(t)
    return df


def daily_weather(w):
    t = w.ts_utc.dt.tz_convert(C.LOCAL_TZ)
    d = (w.assign(date_local=t.dt.date)
          .groupby("date_local")
          .agg(temp_mean=("temperature_2m", "mean"), temp_min=("temperature_2m", "min"),
               temp_max=("temperature_2m", "max"), wind_mean=("wind_speed_10m", "mean"),
               humidity_mean=("relative_humidity_2m", "mean"), precip_sum=("precipitation", "sum"),
               snow_sum=("snowfall", "sum"), blh_mean=("boundary_layer_height", "mean"),
               blh_min=("boundary_layer_height", "min"), n_weather_hours=("temperature_2m", "count"))
          .reset_index())
    d = d[d.n_weather_hours >= 20].drop(columns="n_weather_hours")  # drop the cut UTC/local edge days
    full = pd.DataFrame({"date_local": pd.date_range(d.date_local.min(), d.date_local.max(), freq="D").date})
    d = full.merge(d, on="date_local", how="left")
    for c in ["temp_mean", "wind_mean", "blh_mean", "precip_sum"]:
        d[f"{c}_prev"] = d[c].shift(1)  # weather of the day before (smog builds up over days)
    return d.round(2)


def seasons_table(h):
    t = h.ts_utc.dt.tz_convert(C.LOCAL_TZ)
    h = h.assign(heating=season_of(t)[0], season=season_of(t)[1], measured=h.flag == "ok")
    rows = []
    for s, g in h[h.heating].groupby("season"):
        y0 = int(s[:4])
        start = pd.Timestamp(y0, *C.HEATING_START, tz=C.LOCAL_TZ)
        end = pd.Timestamp(y0 + 1, *C.HEATING_END, 23, tz=C.LOCAL_TZ)
        possible = len(pd.date_range(start, end, freq="h"))
        rows.append({"season": s, "median_pm25": g.pm25.where(g.measured).median(),
                     "measured_hours": int(g.measured.sum()), "possible_hours": possible,
                     "coverage": round(g.measured.sum() / possible, 3),
                     "finished": end.date() <= C.END})
    return pd.DataFrame(rows)


def main():
    h = pd.read_csv(C.PROCESSED / "pm25_hourly.csv")
    h["ts_utc"] = pd.to_datetime(h.ts_utc, utc=True)
    st = pd.read_csv(C.PROCESSED / "stations.csv")
    w = load_weather()

    df = h.merge(w, on="ts_utc", how="left")
    print(f"station-hours with PM2.5 but no weather: {(df.temperature_2m.isna() & df.pm25.notna()).sum()}")
    t = df.ts_utc.dt.tz_convert(C.LOCAL_TZ)
    df["date_local"], df["hour"] = t.dt.date, t.dt.hour
    df = calendar(df, t).merge(st[["location_id", "name"]], on="location_id", how="left")
    df.to_csv(C.PROCESSED / "analysis_hourly.csv", index=False)

    dw = daily_weather(w)
    dw.to_csv(C.PROCESSED / "daily_weather.csv", index=False)

    d = pd.read_csv(C.PROCESSED / "pm25_daily.csv", parse_dates=["date_local"])
    d["date_local"] = d.date_local.dt.date
    d = d.merge(dw, on="date_local", how="left")
    dt = pd.to_datetime(d.date_local)
    d = calendar(d, dt)
    d["above_who"] = (d.pm25 > C.WHO_24H).astype("boolean").mask(d.pm25.isna())  # unknown stays unknown
    d["band"] = pd.cut(d.pm25, BAND_EDGES, labels=BAND_NAMES)
    d = d.merge(st, on="location_id", how="left")
    d.to_csv(C.PROCESSED / "dashboard_daily.csv", index=False)

    s = seasons_table(h)
    s.to_csv(C.PROCESSED / "seasons.csv", index=False)
    print(f"analysis_hourly: {len(df):,} | daily_weather: {len(dw):,} | dashboard_daily: {len(d):,} "
          f"({d.pm25.notna().sum()} days with a daily mean)")
    print(s.to_string(index=False))


if __name__ == "__main__":
    main()
