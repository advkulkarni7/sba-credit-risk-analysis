"""Download the SBA 7(a) FOIA files used by this project and verify their checksums.

The SBA publishes these files quarterly and replaces them, so the URLs below work
only while the September 30, 2026 release is online. The SHA-256 values in
data/raw_manifest.json identify the exact files this analysis was built on.

Usage, from the project root:
    .venv\\Scripts\\python.exe python\\download_data.py           download missing files, then verify
    .venv\\Scripts\\python.exe python\\download_data.py --verify  verify files already in data/raw
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
MANIFEST = ROOT / "data" / "raw_manifest.json"
BASE_URL = "https://data.sba.gov/sites/default/files/uploaded_resources/"
FILES = [
    "FOIA_7a_FY2010_FY2019_asof_260930.csv",
    "FOIA_7a_FY2020_Present_asof_260930.csv",
    "7a_504_foia_data_dictionary.xlsx",
]
CHUNK = 1 << 20


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def download(name: str) -> None:
    target = RAW_DIR / name
    partial = target.with_name(target.name + ".part")
    request = urllib.request.Request(
        BASE_URL + name, headers={"User-Agent": "sba-credit-risk-analysis/1.0"}
    )
    with urllib.request.urlopen(request, timeout=60) as response, partial.open("wb") as out:
        while block := response.read(CHUNK):
            out.write(block)
    partial.replace(target)


def main() -> int:
    parser = argparse.ArgumentParser(description="Download and verify the SBA 7(a) FOIA files.")
    parser.add_argument("--verify", action="store_true", help="only verify files already downloaded")
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    failures = 0
    for name in FILES:
        path = RAW_DIR / name
        if not path.exists():
            if args.verify:
                print(f"MISSING     {name}")
                failures += 1
                continue
            print(f"Downloading {name} ...", flush=True)
            download(name)
        actual = sha256(path)
        expected = manifest.get("files", {}).get(name, {}).get("sha256")
        if expected is None:
            status = "UNVERIFIED"
        elif actual == expected:
            status = "OK"
        else:
            status = "MISMATCH"
            failures += 1
        print(f"{status:<11} {name}  {path.stat().st_size:,} bytes  sha256={actual}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
