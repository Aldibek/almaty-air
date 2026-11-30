"""Clean raw OpenAQ PM2.5 data and write a log of every problem found.

In : data/raw/openaq/<location_id>/*.csv.gz
Out: data/processed/pm25_hourly.csv   one row per station-hour (regular grid, with flag)
     data/processed/pm25_daily.csv    daily means (only days with enough hours)
     data/processed/stations.csv      station name and coordinates
     reports/coverage.csv             valid hours per station x year x month
     reports/cleaning_log.md          what was wrong and what we did (counts)
"""
from glob import glob

import numpy as np
import pandas as pd

import config as C

log = []  # (step, affected, what we did)


def note(step, n, action):
    log.append((step, int(n), action))
    print(f"- {step}: {n} -> {action}")


def load_raw():
    files = sorted(glob(str(C.RAW / "openaq" / "*" / "*.csv.gz")))
    if not files:
        raise SystemExit("No raw files. Run download_openaq.py first.")
    df = pd.concat((pd.read_csv(f) for f in files), ignore_index=True)
    note("Raw rows loaded", len(df), f"{len(files)} daily files, {df.location_id.nunique()} stations")
    return df


def basic_fixes(df):
    other = df.parameter != "pm25"
    note("Rows with other pollutants", other.sum(), f"kept aside, only PM2.5 used ({sorted(df.parameter.unique())})")
    df = df[~other].copy()

    bad_units = df.units != "µg/m³"
    note("PM2.5 rows with unexpected units", bad_units.sum(), "dropped")
    df = df[~bad_units]

    offsets = df.datetime.str[-6:].value_counts().to_dict()
    note("Timestamps with mixed UTC offsets", len(offsets), f"offsets {offsets}; all converted to UTC "
         "(Kazakhstan moved from UTC+6 to UTC+5 on 2024-03-01)")
    df["ts_utc"] = pd.to_datetime(df.datetime, utc=True)
    if C.PM25_TIME_SHIFT_HOURS:
        df["ts_utc"] += pd.Timedelta(hours=C.PM25_TIME_SHIFT_HOURS)
        note("Manual time shift", len(df), f"shifted by {C.PM25_TIME_SHIFT_HOURS} h (see eda lag diagnostic)")

    dup = df.duplicated(["location_id", "sensors_id", "ts_utc", "value"])
    note("Exact duplicate rows", dup.sum(), "dropped")
    df = df[~dup]

    neg = df.value < 0
    note("Negative concentrations", neg.sum(), "set to missing (physically impossible)")
    big = df.value > C.PM25_MAX
    note(f"Values above {C.PM25_MAX} µg/m³", big.sum(), "set to missing (sensor error)")
    df.loc[neg | big, "value"] = np.nan
    note("Exact zeros", (df.value == 0).sum(), "kept but suspicious (detection limit / sensor off)")
    return df


def to_hourly(df):
    df["ts_hour"] = df.ts_utc.dt.floor("h")
    sub = df.groupby(["location_id", "ts_hour"]).size()
    note("Station-hours with >1 reading (sub-hourly or several sensors)", (sub > 1).sum(),
         "averaged to one value per hour")
    return (df.groupby(["location_id", "ts_hour"])
              .agg(pm25=("value", "mean"), n_raw=("value", "count"))
              .reset_index())


def run_lengths(mask):
    """Length of the run each element belongs to (for a boolean or value series)."""
    grp = (mask != mask.shift()).cumsum()
    return mask.groupby(grp).transform("size")


def clean_station(h):
    loc = h.location_id.iloc[0]
    h = h.set_index("ts_hour").sort_index()
    grid = pd.date_range(h.index.min(), h.index.max(), freq="h", name="ts_hour")
    s = h.pm25.reindex(grid)
    n_raw = h.n_raw.reindex(grid).fillna(0).astype(int)
    flag = pd.Series(np.where(s.isna(), "missing", "ok"), index=grid, dtype=object)
    note(f"[{loc}] hours in period / missing", len(grid), f"{s.isna().sum()} missing ({s.isna().mean():.1%})")

    # stuck sensor: identical non-zero value for many hours in a row
    same = run_lengths(s.fillna(-1))
    stuck = s.notna() & (s != 0) & (same >= C.STUCK_HOURS)
    note(f"[{loc}] stuck-sensor hours (same value >= {C.STUCK_HOURS} h)", stuck.sum(), "set to missing")
    s[stuck] = np.nan
    flag[stuck] = "removed_stuck"

    # spikes: Hampel filter (robust to the normal daily cycle)
    w = 2 * C.HAMPEL_WINDOW + 1
    med = s.rolling(w, center=True, min_periods=3).median()
    mad = (s - med).abs().rolling(w, center=True, min_periods=3).median() * 1.4826
    spike = ((s - med).abs() > C.HAMPEL_K * mad) & ((s - med).abs() > C.SPIKE_MIN_JUMP)
    note(f"[{loc}] isolated spikes (rolling-median/MAD filter, k={C.HAMPEL_K}, jump>{C.SPIKE_MIN_JUMP})", spike.sum(),
         "set to missing and kept as missing (not a proven sensor error; notebook 01 checks the effect)")
    s[spike] = np.nan
    flag[spike] = "removed_spike"

    # fill only short gaps that were missing in the raw data (removed values stay removed)
    na = s.isna()
    gap_len = run_lengths(na).where(na, 0)
    inside = s.ffill().notna() & s.bfill().notna()
    fill = (flag == "missing") & (gap_len <= C.INTERP_MAX_GAP) & inside
    s = s.where(~fill, s.interpolate(limit_area="inside"))
    flag[fill] = "interpolated"
    note(f"[{loc}] short gaps filled (<= {C.INTERP_MAX_GAP} h)", fill.sum(),
         "linear interpolation, hourly series only (daily means use measured hours only)")
    long_gap = (flag == "missing")
    note(f"[{loc}] hours left missing (long gaps)", long_gap.sum(),
         f"not filled; longest gap {int(gap_len.max())} h")

    out = pd.DataFrame({"location_id": loc, "pm25": s.round(2), "flag": flag, "n_raw": n_raw})
    out.index.name = "ts_utc"
    return out.reset_index()


def daily(hourly):
    h = hourly.copy()
    h["date_local"] = h.ts_utc.dt.tz_convert(C.LOCAL_TZ).dt.date
    h["measured"] = h.pm25.where(h.flag == "ok")  # interpolated hours never count towards a daily mean
    d = (h.groupby(["location_id", "date_local"])
          .agg(pm25=("measured", "mean"), n_hours=("measured", "count"), pm25_max=("measured", "max"))
          .reset_index())
    few = d.n_hours < C.DAILY_MIN_HOURS
    note(f"Days with < {C.DAILY_MIN_HOURS} measured hours", few.sum(), "no daily mean (unknown, not 'clean')")
    d.loc[few, ["pm25", "pm25_max"]] = np.nan
    return d


def main():
    raw = load_raw()
    stations = (raw.groupby("location_id")
                   .agg(name=("location", "first"), lat=("lat", "first"), lon=("lon", "first"))
                   .reset_index())
    df = basic_fixes(raw)
    hourly = to_hourly(df)
    hourly = pd.concat([clean_station(g) for _, g in hourly.groupby("location_id")], ignore_index=True)
    hourly["ts_local"] = hourly.ts_utc.dt.tz_convert(C.LOCAL_TZ)
    d = daily(hourly)

    loc_ts = hourly.ts_utc.dt.tz_convert(C.LOCAL_TZ)
    cov = (hourly.assign(year=loc_ts.dt.year, month=loc_ts.dt.month)
                 .loc[lambda x: x.flag == "ok"]
                 .pivot_table(index=["location_id", "year"], columns="month", values="pm25",
                              aggfunc="count", fill_value=0))

    hourly.to_csv(C.PROCESSED / "pm25_hourly.csv", index=False)
    d.to_csv(C.PROCESSED / "pm25_daily.csv", index=False)
    stations.to_csv(C.PROCESSED / "stations.csv", index=False)
    cov.to_csv(C.REPORTS / "coverage.csv")

    lines = ["# Cleaning log", "", "Generated by `src/clean.py`. Thresholds are in `src/config.py`.", "",
             "| Step | Rows / hours | What we did |", "|---|---:|---|"]
    lines += [f"| {a} | {b:,} | {c} |" for a, b, c in log]
    lines += ["", "## Measured hours per month", "", "```", cov.to_string(), "```"]
    (C.REPORTS / "cleaning_log.md").write_text("\n".join(lines))
    pd.DataFrame(log, columns=["step", "affected", "action"]).to_csv(C.REPORTS / "cleaning_log.csv", index=False)
    print(f"\nflags: {hourly.flag.value_counts().to_dict()}")
    print("-> data/processed/, reports/cleaning_log.md")


if __name__ == "__main__":
    main()
