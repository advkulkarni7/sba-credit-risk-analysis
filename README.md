# Small Business Lending Risk: Which Industries Are Costing Lenders the Most?

Credit-risk analysis of 949,395 SBA 7(a) loan records from the U.S. Small Business Administration's FOIA data (release as of September 30, 2026). The project uses Python, SQL (SQLite), Power BI and Excel.

> **Status: work in progress.** The data profile and the SQLite pipeline are built and validated: 193 of 193 checks pass. Findings, the dashboard and recommendations come next.

## Repository layout
| Path | Contents |
|---|---|
| `python/` | Download, profiling and pipeline build scripts |
| `sql/` | Pipeline SQL: reference tables, screening rules, cohorts, benchmarks and reporting tables |
| `data/processed/` | Aggregated outputs for Power BI and Excel (no borrower-level data) |
| `reports/data_profile.md` | Raw data profile: formats, codes, consistency checks, date conventions |
| `reports/validation.md` | Pipeline validation: 193 checks against source counts, an independent Python implementation and reference figures |
| `docs/decision_log.md` | Analytical decisions, the alternatives considered, and their limits |
| `docs/data_provenance.md` | Source files, checksums and download details |

## Reproduce
Requires Python 3.11 or newer (developed on 3.13.3). The pipeline itself needs only the standard library.

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe python\download_data.py
.venv\Scripts\python.exe -I python\profile_raw.py
.venv\Scripts\python.exe -I python\build.py
.venv\Scripts\python.exe -I python\validate.py
```

`build.py` rebuilds `database/risk.sqlite` (about 0.9 GB) from scratch in under a minute, then writes the reporting tables to `data/processed/`. `validate.py` runs the checks in `sql/99_checks.sql` and writes `reports/validation.md`.

The raw files are not stored in this repository. The SBA replaces them every quarter, so `download_data.py` works only while the September 30, 2026 release is online. The checksums in `data/raw_manifest.json` identify the exact files used.
