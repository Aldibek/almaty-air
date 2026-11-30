"""Download raw hourly measurements from the public OpenAQ archive (no key needed).

Archive layout: s3://openaq-data-archive/records/csv.gz/locationid=ID/year=YYYY/month=MM/*.csv.gz
Files are saved unchanged to data/raw/openaq/<location_id>/ ; already downloaded files are skipped.
"""
import re
from concurrent.futures import ThreadPoolExecutor

import requests

from config import END, RAW, START, STATIONS

BUCKET = "https://openaq-data-archive.s3.amazonaws.com"


def list_keys(session, prefix):
    keys, token = [], None
    while True:
        params = {"list-type": "2", "prefix": prefix}
        if token:
            params["continuation-token"] = token
        xml = session.get(BUCKET, params=params, timeout=60).text
        keys += re.findall(r"<Key>([^<]+)</Key>", xml)
        m = re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", xml)
        if not m:
            return keys
        token = m.group(1)


def fetch(session, key, out_dir):
    dest = out_dir / key.rsplit("/", 1)[-1]
    if dest.exists() and dest.stat().st_size > 0:
        return 0
    r = session.get(f"{BUCKET}/{key}", timeout=60)
    r.raise_for_status()
    dest.write_bytes(r.content)
    return 1


def main():
    s = requests.Session()
    for loc in STATIONS:
        out = RAW / "openaq" / str(loc)
        out.mkdir(parents=True, exist_ok=True)
        keys = []
        for y in range(START.year, END.year + 1):
            keys += list_keys(s, f"records/csv.gz/locationid={loc}/year={y}/")
        with ThreadPoolExecutor(16) as ex:
            keys = [k for k in keys if k.rsplit("-", 1)[-1][:8] <= END.strftime("%Y%m%d")]  # fixed snapshot
            new = sum(ex.map(lambda k: fetch(s, k, out), keys))
        print(f"location {loc}: {len(keys)} daily files in archive, {new} newly downloaded")


if __name__ == "__main__":
    main()
