# Almaty Air: smog, seasons and weather (2020–2025)

CSS 330 final project — *From Raw Data to Data Story*.

**Question.** How do the heating season and the weather drive PM2.5 in central Almaty, and does a weather-aware
model predict daily PM2.5 better than the calendar alone?
**Audience.** The Almaty city ecology / air-monitoring team.
**Why now.** In autumn 2026 the city's largest heat plant (TPP-2) is being converted from coal to gas
(heat from the new gas boiler house since 31 Oct 2026; full connection planned by 25 Dec 2026). Judging such a change
needs a baseline of how smog depends on season and weather — that baseline is what this project builds.
It does **not** estimate the effect of the conversion: there are no post-conversion data from this monitor.

## Data sources

| Source | What | Access | License / terms |
|---|---|---|---|
| [OpenAQ archive](https://openaq-data-archive.s3.amazonaws.com), location 8876 "Almaty" (provider AirNow, US Embassy monitor, reference grade) | raw hourly PM2.5, 9 Apr 2020 – 14 Nov 2025 | public S3, no key | US Public Domain (per [OpenAQ location page](https://explore.openaq.org/locations/8876)); attribution to OpenAQ required by [OpenAQ terms](https://docs.openaq.org/about/terms) |
| [Open-Meteo historical API](https://open-meteo.com/en/docs/historical-weather-api), `models=era5` | hourly ERA5 reanalysis weather: temperature, humidity, wind, precipitation, snowfall, mixing-layer height | free, no key | Open-Meteo terms; ERA5 © Copernicus Climate Change Service |
| Samruk-Energy and Government of Kazakhstan press releases | TPP-2 milestones (`data/external/events.csv`) | manual | cited per row |

Fixed snapshot: all data up to **30 Nov 2025** (`src/config.py`), so every run gives the same numbers. No personal data.

## How to run

```bash
uv venv && source .venv/bin/activate && uv pip install -r requirements.txt   # Python 3.13, pinned versions
./run_all.sh                # download -> clean -> merge -> model -> Power BI tables  (~1 min after first download)
jupyter lab notebooks/      # notebooks for the defence
streamlit run app/app.py    # optional interactive app, http://localhost:8501
```

## Notebooks (one per team member)

| Notebook | Content |
|---|---|
| `01_data_cleaning.ipynb` | raw files; every data problem shown and fixed; clock-shift and spike sensitivity; weather gap |
| `02_analysis.ipynb` | summary stats, pivot tables, correlations, regression with HAC errors, tests, season comparison, findings |
| `03_model.ipynb` | daily model vs seasonal baseline, validation fold → test fold, block bootstrap, importance, limits |

## Pipeline (`src/`)

| Step | Script | Output |
|---|---|---|
| Download PM2.5 | `download_openaq.py` | `data/raw/openaq/8876/*.csv.gz` (unchanged) |
| Download weather | `download_weather.py` | `data/raw/weather/open_meteo_hourly.json` (+ exact query) |
| Clean | `clean.py` | `pm25_hourly.csv`, `pm25_daily.csv`, `reports/cleaning_log.md/.csv` |
| Merge | `build_dataset.py` | `analysis_hourly.csv`, `daily_weather.csv`, `dashboard_daily.csv`, `seasons.csv` |
| Model | `model.py` | `reports/model_metrics.csv`, `model_selection.md`, `model_summary.json`, `models/daily_gbm.joblib` |
| Power BI tables | `export_powerbi.py` | `powerbi/data/*.csv` |

## What was wrong with the raw data

- **29.7 % of hours missing**; longest gap 145 days (May–Sep 2022).
- **57 negative** values (→ missing) and **84 zeros** (kept, counted).
- **Two UTC offsets** in one column (+06:00 until 9 Mar 2024, then +05:00) → everything converted to UTC.
- **11 isolated one-hour jumps** flagged by a rolling-median/MAD filter and removed (changes 8 daily means; overall median unchanged).
- **Clock uncertainty:** the winter peak hour moves from 18–19 h (2020–21) to 14–16 h (2022–25). Timestamps are kept
  as published; a ±6 h error would change daily means by 3–4 µg/m³ and flip the WHO label on 5–8 % of days.
  No hour-of-day conclusions are drawn.
- **Weather:** mixing-layer height is missing for Jan–Jun 2024 in the ERA5 data served by Open-Meteo.
- Daily means use **measured hours only** and need ≥ 18 of 24; otherwise the day is unknown (never "clean").

## Main findings (one monitor, days with ≥ 18 measured hours)

1. Heating-season median **32 µg/m³ vs 11** off-season (×2.9); **86 %** of measured heating-season days exceed the WHO
   daily guideline of 15 µg/m³ (off-season 21 %).
2. Colder days and a shallower mixing layer go with more smog (Spearman ρ −0.58 and −0.66). Regression with HAC errors:
   +1 °C ≈ −5.6 % PM2.5 (association, not cause).
3. No clear weekend/weekday difference (p = 0.33) — traffic contribution was not assessed.
4. Wind: positive raw correlation, no clear effect once temperature etc. are held fixed — no conclusion.
5. Only two winters are well measured (Dec–Feb medians 36 and 45 µg/m³): **no trend claim**.
6. Model (test Oct 2024 – Nov 2025, used once): daily MAE **10.2 vs 11.1** for the seasonal baseline, better in 11 of 14
   months, but the 95 % block-bootstrap interval of the gain (−0.5 to +2.5 µg/m³) **includes zero** — a modest,
   not conclusive improvement.

## Limits
One monitor; ~13-month test period; reanalysis weather (grid cell, mixing-height gap); clock uncertainty; associations,
not causes; nothing about the 2026 TPP-2 conversion yet.

## Deliverables status
- [x] Reproducible code + notebooks
- [ ] Power BI dashboard — build following [`powerbi/README.md`](powerbi/README.md) (Windows or app.powerbi.com), save `.pbix` + demo video
- [ ] Report (3–5 pages) and slides
- [x] Code on GitHub: https://github.com/Aldibek/almaty-air (private — add the instructor as a collaborator or make it public before submission)
