"""Download the bank prime loan rate (Federal Reserve H.15, FRED series DPRIME) into data/external/.

Used as context for the cohort and forecast charts and, as a spread over prime at approval, in the
risk model (decision D-020). The file is small public data, so it is kept in the repository;
data/external/manifest.json records its SHA-256 so a rerun can tell whether FRED revised it.

Usage, from the project root:
    .venv\\Scripts\\python.exe -I python\\download_prime.py            download if missing, then verify
    .venv\\Scripts\\python.exe -I python\\download_prime.py --refresh  download again and update the manifest
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import subprocess
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL = ROOT / "data" / "external"
FILE = EXTERNAL / "prime_rate_daily.csv"
MANIFEST = EXTERNAL / "manifest.json"
URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DPRIME&cosd=2010-01-01&coed=2026-12-31"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download() -> None:
    EXTERNAL.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(URL, headers={"User-Agent": "sba-credit-risk-analysis/1.0"})
    for attempt in range(1, 3):   # FRED is sometimes slow to answer
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                data = response.read()
            break
        except (TimeoutError, OSError) as error:
            print(f"attempt {attempt} failed ({error})")
    else:   # on some networks Python's client stalls on FRED while curl answers at once
        result = subprocess.run(["curl", "-sS", "-m", "120", "-A", "sba-credit-risk-analysis/1.0", URL],
                                capture_output=True, check=False)
        if result.returncode != 0:
            raise SystemExit(f"FRED did not answer: {result.stderr.decode(errors='replace')}")
        data = result.stdout
    rows = list(csv.reader(data.decode("utf-8").splitlines()))
    if len(rows) < 100 or rows[0][1] != "DPRIME":
        raise SystemExit(f"Unexpected response from FRED: {rows[:2]}")
    FILE.write_bytes(data)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--refresh", action="store_true", help="download again and update the manifest")
    args = parser.parse_args()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    entry = manifest.get(FILE.name)
    if args.refresh or not FILE.exists():
        download()
        entry = None
    if entry is None:
        manifest[FILE.name] = {"source": URL, "series": "DPRIME (Bank Prime Loan Rate, Federal Reserve H.15, via FRED)",
                               "retrieved": dt.date.today().isoformat(), "sha256": sha256(FILE)}
        MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        status = "recorded"
    else:
        status = "verified" if sha256(FILE) == entry["sha256"] else "CHANGED (run with --refresh to accept)"
    rows = list(csv.reader(FILE.read_text(encoding="utf-8").splitlines()))[1:]
    values = [(d, v) for d, v in rows if v not in ("", ".")]
    print(f"{status}: {FILE.relative_to(ROOT)}  {len(values)} daily values, {values[0][0]} to {values[-1][0]}, "
          f"latest {values[-1][1]}%")
    return 0 if not status.startswith("CHANGED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
