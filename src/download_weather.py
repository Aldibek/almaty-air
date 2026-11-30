"""Download hourly weather for Almaty from the Open-Meteo historical archive (ERA5 reanalysis, no key).

Times are requested in UTC (timezone=GMT) so they join cleanly with PM2.5.
Saved unchanged as JSON in data/raw/weather/.
"""
import json

import requests

from config import END, LAT, LON, RAW, START, WEATHER_MODEL

VARS = [
    "temperature_2m",
    "relative_humidity_2m",
    "wind_speed_10m",
    "precipitation",
    "snowfall",
    "boundary_layer_height",  # low mixing layer = inversion = smog trapped
]


def main():
    r = requests.get(
        "https://archive-api.open-meteo.com/v1/archive",
        params={
            "latitude": LAT,
            "longitude": LON,
            "start_date": START.isoformat(),
            "end_date": END.isoformat(),
            "hourly": ",".join(VARS),
            "timezone": "GMT",
            "models": WEATHER_MODEL,
        },
        timeout=300,
    )
    r.raise_for_status()
    out = RAW / "weather"
    out.mkdir(parents=True, exist_ok=True)
    data = r.json()
    data["request"] = {"url": r.url, "model": WEATHER_MODEL}  # keep the exact query with the data
    (out / "open_meteo_hourly.json").write_text(json.dumps(data))
    print(f"weather: {len(r.json()['hourly']['time'])} hours -> {out}")


if __name__ == "__main__":
    main()
