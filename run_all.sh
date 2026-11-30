#!/usr/bin/env bash
# Full pipeline, start to finish (fixed data snapshot, see src/config.py). Usage: ./run_all.sh
set -euo pipefail
cd "$(dirname "$0")/src"
python download_openaq.py
python download_weather.py
python clean.py
python build_dataset.py
python model.py
python export_powerbi.py
