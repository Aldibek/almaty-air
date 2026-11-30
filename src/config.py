"""Project settings: paths, data snapshot, cleaning thresholds, model folds."""
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
EXTERNAL = ROOT / "data" / "external"
PROCESSED = ROOT / "data" / "processed"
REPORTS = ROOT / "reports"
MODELS = ROOT / "models"

# Almaty city centre (weather grid point)
LAT, LON = 43.25, 76.93

# Fixed data snapshot so every run gives the same numbers.
# The US Embassy monitor (OpenAQ location 8876) reports from 2020-04-09 to 2025-11-14.
START = date(2020, 1, 1)
END = date(2025, 11, 30)
STATIONS = [8876]

WEATHER_MODEL = "era5"  # Open-Meteo archive, ERA5 reanalysis only (not the default "best match" blend)

LOCAL_TZ = "Asia/Almaty"  # tz database knows the switch UTC+6 -> UTC+5 on 2024-03-01

# --- cleaning thresholds (each one is reported in reports/cleaning_log.md) ---
PM25_MAX = 1000          # µg/m³; above this is a sensor error, not air
STUCK_HOURS = 12         # same non-zero value for >= this many hours -> sensor stuck
HAMPEL_WINDOW = 3        # hours on each side for the spike filter
HAMPEL_K = 6             # spike if |x - rolling median| > K * MAD ...
SPIKE_MIN_JUMP = 100     # ... and the jump is at least this many µg/m³
INTERP_MAX_GAP = 3       # fill gaps of up to this many hours (hourly series only)
DAILY_MIN_HOURS = 18     # a day gets a daily mean only with >= 18 MEASURED hours (75 %)

# Timestamps are kept as published. Notebook 01 shows how daily results change if they were shifted.
PM25_TIME_SHIFT_HOURS = 0

# Almaty official heating season is roughly 15 Oct - 15 Apr
HEATING_START = (10, 15)
HEATING_END = (4, 15)

WHO_24H = 15  # WHO 2021 guideline, daily mean PM2.5, µg/m³

# --- model folds (by time; the test fold is used once, at the end) ---
VALID_START, VALID_END = date(2023, 10, 1), date(2024, 9, 30)   # choose model options here
TEST_START, TEST_END = date(2024, 10, 1), date(2025, 11, 30)    # final, untouched evaluation

for p in (RAW, EXTERNAL, PROCESSED, REPORTS, MODELS):
    p.mkdir(parents=True, exist_ok=True)
