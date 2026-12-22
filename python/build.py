"""Build the SQLite analysis database from the raw SBA 7(a) FOIA files (project Phase 2).

1. Load both CSVs into the table `raw`. Values are trimmed and blanks stored as NULL
   (decision D-010). Each record keeps its file number, its record number within that file
   and a hash of the complete source row, which identifies exact duplicates (D-011).
   Borrower names, street addresses, cities and ZIP codes are never loaded (D-007).
2. Run the SQL scripts in sql/ in order: reference tables, screening, cohorts, benchmarks
   and reporting tables.
3. Export the reporting tables to data/processed/.

Uses only the Python standard library. Usage, from the project root:
    .venv\\Scripts\\python.exe -I python\\build.py
"""
from __future__ import annotations

import csv
import hashlib
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
DB = ROOT / "database" / "risk.sqlite"
SQL = ROOT / "sql"
OUT = ROOT / "data" / "processed"

FILES = [
    (1, "FOIA_7a_FY2010_FY2019_asof_260930.csv", 545_751),
    (2, "FOIA_7a_FY2020_Present_asof_260930.csv", 403_644),
]
NOT_LOADED = {"BorrName", "BorrStreet", "BorrCity", "BorrZip"}
SCRIPTS = ["00_reference.sql", "01_screen.sql", "02_cohorts.sql", "03_benchmarks.sql", "04_reporting.sql",
           "05_powerbi.sql"]
EXPORTS = [  # table, file, sort order (fixed so that rebuilds produce identical files)
    ("Audit", "audit.csv", "Decision"),
    ("ProgramGroups", "program_groups.csv", "GroupOrder, AllRecords DESC, ProcessingMethod"),
    ("LoanRisk", "loan_risk.csv", "FundingFY, SectorCode, SizeOrder, Facility, FranchiseTag, ProgramGroup"),
    ("SubsectorRisk", "subsector_risk.csv", "FundingFY, SectorCode, SubsectorCode, SizeOrder, Facility"),
    ("StateRisk", "state_risk.csv", "State, FundingFY, SectorCode, SizeOrder, Facility"),
    ("CohortCurve", "cohort_curve.csv", "FundingFY, SectorCode, SizeOrder, Facility, MonthsSinceFunding"),
    ("DateConventions", "date_conventions.csv", "FundingFY"),
    ("DimFiscalYear", "dim_fiscal_year.csv", "FundingFY"),
    ("DimSector", "dim_sector.csv", "SectorCode"),
    ("DimSizeBand", "dim_size_band.csv", "SizeOrder"),
    ("DimLoanType", "dim_loan_type.csv", "Facility"),
    ("DimProgramGroup", "dim_program_group.csv", "GroupOrder"),
    ("DimFranchise", "dim_franchise.csv", "FranchiseTag"),
    ("DimSubsector", "dim_subsector.csv", "SubsectorCode"),
]
BATCH = 50_000


def load_raw(db: sqlite3.Connection) -> None:
    header: list[str] | None = None
    keep: list[int] = []
    insert = ""
    for file_id, name, expected in FILES:
        started = time.time()
        records = 0
        with (RAW / name).open(newline="", encoding="utf-8") as handle:
            reader = csv.reader(handle)
            this_header = next(reader)
            if header is None:
                header = this_header
                keep = [i for i, column in enumerate(header) if column not in NOT_LOADED]
                columns = ", ".join(f'"{header[i]}" TEXT' for i in keep)
                db.execute(
                    "CREATE TABLE raw (src INTEGER NOT NULL, rec INTEGER NOT NULL, "
                    f"row_hash TEXT NOT NULL, {columns}, PRIMARY KEY (src, rec))"
                )
                insert = f"INSERT INTO raw VALUES ({', '.join(['?'] * (len(keep) + 3))})"
            elif this_header != header:
                raise SystemExit(f"{name}: the header differs from the first file")
            batch = []
            for records, row in enumerate(reader, start=1):
                if len(row) != len(header):
                    raise SystemExit(f"{name}: record {records} has {len(row)} fields, expected {len(header)}")
                # hash of the complete, untouched source row, including the fields not loaded
                digest = hashlib.blake2b("\x1f".join(row).encode("utf-8"), digest_size=8).hexdigest()
                batch.append((file_id, records, digest, *[(row[i].strip() or None) for i in keep]))
                if len(batch) >= BATCH:
                    db.executemany(insert, batch)
                    batch.clear()
            if batch:
                db.executemany(insert, batch)
        db.commit()
        if records != expected:
            raise SystemExit(f"{name}: loaded {records:,} records, expected {expected:,}")
        print(f"  load {name}: {records:,} records ({time.time() - started:.0f}s)", flush=True)


def run_scripts(db: sqlite3.Connection) -> None:
    for script in SCRIPTS:
        started = time.time()
        db.executescript((SQL / script).read_text(encoding="utf-8"))
        print(f"  sql  {script} ({time.time() - started:.1f}s)", flush=True)


def export(db: sqlite3.Connection) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for table, filename, order in EXPORTS:
        cursor = db.execute(f"SELECT * FROM {table} ORDER BY {order}")
        count = 0
        with (OUT / filename).open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow([d[0] for d in cursor.description])
            for row in cursor:
                writer.writerow(row)
                count += 1
        print(f"  csv  data/processed/{filename}: {count:,} rows", flush=True)


def main() -> int:
    started = time.time()
    DB.parent.mkdir(parents=True, exist_ok=True)
    if DB.exists():
        DB.unlink()  # always rebuild from scratch
    db = sqlite3.connect(DB)
    for pragma in ("journal_mode = OFF", "synchronous = OFF", "temp_store = MEMORY", "cache_size = -400000"):
        db.execute(f"PRAGMA {pragma}")
    print(f"Building {DB.relative_to(ROOT)} with SQLite {sqlite3.sqlite_version}")
    load_raw(db)
    run_scripts(db)
    export(db)

    def one(query: str):
        return db.execute(query).fetchone()[0]

    print(
        f"records={one('SELECT COUNT(*) FROM raw'):,}  eligible={one('SELECT COUNT(*) FROM loans'):,}  "
        f"charge-offs 12/24/36m={one('SELECT SUM(co12) FROM loans'):,}/{one('SELECT SUM(co24) FROM loans'):,}/"
        f"{one('SELECT SUM(co36) FROM loans'):,}  gross36=${one('SELECT SUM(gross36_cents) FROM loans') / 100:,.2f}"
    )
    db.close()
    print(f"Done in {time.time() - started:.0f}s; database size {DB.stat().st_size / 1e6:,.0f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
