# Data provenance

| Item | Value |
|---|---|
| Publisher | U.S. Small Business Administration (SBA) |
| Dataset | 7(a) & 504 FOIA, https://data.sba.gov/dataset/7a-504-foia |
| Release used | Data as of September 30, 2026 (file suffix `asof_260930`) |
| Update cycle | Quarterly; each release replaces the previous files on the site |
| Downloaded | 2026-12-22 04:20 UTC |

## Files

| File | Records | Bytes | SHA-256 | Server last modified |
|---|---|---|---|---|
| FOIA_7a_FY2010_FY2019_asof_260930.csv | 545,751 | 255,300,948 | `39aa32b71fb5dbb4bfb178c9b3d597c92bb6903622027c2f8360d13e57d0abb2` | 2026-10-30 15:44 GMT |
| FOIA_7a_FY2020_Present_asof_260930.csv | 403,644 | 188,484,797 | `b56194df6da2c22c318fcfc9f8f087152bc54e2be391c4cc70316514c37ef8e6` | 2026-10-30 15:45 GMT |
| 7a_504_foia_data_dictionary.xlsx | 2 sheets (7(a), 504) | 24,529 | `777ba97a6f92e325f79905610816cb59d41f1971cd964c54dc30ef02730a3941` | 2026-07-21 17:17 GMT |

`python/download_data.py --verify` checks local files against these hashes, which are stored in `data/raw_manifest.json`.

## Format notes
- Both CSVs are UTF-8 without a BOM, with LF line endings and 42 quoted columns in the same order. The FY2010–FY2019 file covers approvals in FY2010–FY2019, and the FY2020–Present file covers FY2020–FY2026, so the two files never overlap.
- The files have 2 and 11 more physical lines than records, because some `FranchiseName` and `BorrName` values contain line breaks. Always read them with a CSV parser; never count or split by lines.
- The files include borrower names and addresses. The raw files and the database built from them are excluded from version control, and only aggregated results are published.

## External data: bank prime rate

| Item | Value |
|---|---|
| Series | Bank Prime Loan Rate, daily (Federal Reserve statistical release H.15), FRED series `DPRIME` |
| Source | https://fred.stlouisfed.org/graph/fredgraph.csv?id=DPRIME&cosd=2010-01-01&coed=2026-12-31 |
| File | `data/external/prime_rate_daily.csv` (4,284 daily values, 2010-01-04 to 2026-12-14), kept in the repository |
| Retrieved | 2026-12-22; SHA-256 in `data/external/manifest.json` |
| Used for | the spread over prime at approval in the risk model (D-020), and the prime-rate context of the cohort and forecast charts (D-021) |

`python/download_prime.py` downloads the file if it is missing and verifies it against the manifest; `--refresh` downloads it again. Days without a published value (holidays) carry the previous value forward.
