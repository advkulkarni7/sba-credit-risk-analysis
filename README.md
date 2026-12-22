# Small Business Lending Risk: Which Industries Are Costing Lenders the Most?

Credit-risk analysis of 949,395 SBA 7(a) loan records from the U.S. Small Business Administration's FOIA data (release as of September 30, 2026). The project uses Python, SQL (SQLite), Power BI and Excel.

> **Status: work in progress.** Phase 1 (data profiling) is complete. The analysis pipeline, findings, dashboard and recommendations come next.

## Repository layout
| Path | Contents |
|---|---|
| `python/` | Download and profiling scripts (pipeline coming in Phase 2) |
| `sql/` | Analysis SQL (Phase 2) |
| `reports/data_profile.md` | Raw data profile: formats, codes, consistency checks, date conventions |
| `docs/decision_log.md` | Analytical decisions, the alternatives considered, and their limits |
| `docs/data_provenance.md` | Source files, checksums and download details |

## Reproduce
Requires Python 3.11 or newer (developed on 3.13.3).

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe python\download_data.py
.venv\Scripts\python.exe -I python\profile_raw.py
```

The raw files are not stored in this repository. The SBA replaces them every quarter, so `download_data.py` works only while the September 30, 2026 release is online. The checksums in `data/raw_manifest.json` identify the exact files used.
