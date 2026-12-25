# Small Business Lending Risk: Which Industries Are Costing Lenders the Most?

**Project page:** [advkulkarni7.github.io/sba-credit-risk-analysis](https://advkulkarni7.github.io/sba-credit-risk-analysis/) · [Watch the 1-minute video](https://advkulkarni7.github.io/sba-credit-risk-analysis/#video)

A credit-risk analysis of **949,395 SBA 7(a) loan records**. It covers **490,984 loans first funded in FY2014–FY2023** (**$224.8B approved**) and asks where a lender should look first: at sectors where loans **fail most often**, or at sectors that **lose the most dollars relative to what is lent**.

**Python · SQL (SQLite) · Power BI / DAX · Excel · statistics (Wilson and Poisson intervals, standardization, Mantel–Haenszel)**

![Cohort curves](images/cohort_curves.png)

## Key findings
| | Finding | Evidence |
|---|---|---|
| 1 | **Transportation charges off 41% more often than similar loans.** Trucking holds most of the excess. | 3.27% within 36 months vs 1.79% for the portfolio. Observed ÷ expected 1.41 (95% CI 1.32–1.50), above benchmark in all 10 funding years. Trucking holds 210 of the 290 excess charge-offs, and the rest of the sector is also elevated (1.50). Trucking's FY2023 cohort charged off at 7.0%. |
| 2 | **Construction has the most excess charged-off dollars of any sector.** Its loans fail about as often as similar loans, but the balances are larger. | $36.0M above what similar loans would have lost: $126.4M charged off within 36 months against $90.4M expected (1.40 times, 95% CI 1.22–1.58), above benchmark in every funding year. That is 13.8% of the $917.3M charged off, on 6.8% of approved dollars. Restaurants are the largest pool ($133.5M), but 85% of that is what similar loans would have lost. |
| 3 | **Recent loans are failing faster, which a status snapshot hides.** | Over the same 36 months, FY2023 loans charged off twice as often as FY2014 loans (2.96% vs 1.48%). Judged by current status, FY2014 looks worse. |
| 4 | **"Revolving lines are riskier" is mostly associated with SBA Express and loan mix.** | Raw gap 1.09 points; 0.38 points among SBA Express loans of the same funding year and size (risk ratio 1.19, 1.12–1.26). |

All 59 robustness test results hold. The recommendations are in the [decision memo](reports/memo.md).

## The business question
A commercial lender wants to grow small-business lending without taking on avoidable credit risk. The risk team needs two answers:
- which sector to review for **frequent early charge-offs**, an underwriting question;
- which to review for **charged-off balances out of proportion to its lending**, a loss-severity question.

## Approach
```mermaid
flowchart LR
    A["SBA 7(a) FOIA CSVs<br/>949,395 records"] --> B["Python ingestion<br/>trim, NULLs, row hash"]
    B --> C["SQLite screening rules<br/>490,984 eligible loans"]
    C --> D["Cohorts and<br/>36-month flags"]
    D --> E["Peer benchmarks<br/>observed ÷ expected"]
    E --> F["SQL analysis and<br/>Python statistics"]
    F --> G["Power BI dashboard"]
    F --> H["Excel reconciliation"]
    F --> I["Decision memo"]
```
1. **An equal observation window.** A loan counts as charged off only if the charge-off falls within **36 months of first disbursement**. Every loan gets the same follow-up, so older and newer cohorts are compared fairly.
2. **A defensible population.**
   - 15 exclusion rules, applied in order, from 949,395 records to 490,984 eligible loans; each exclusion is logged in `data/processed/audit.csv`.
   - EXEMPT loans (disbursed, with their status withheld) stay in the denominator.
3. **Like-for-like benchmarks.** Each loan's expected risk comes from loans with the same funding year, size band and loan type. A group's observed ÷ expected ratio shows whether it fails more often than its loan mix predicts. The same peer groups give each loan its expected charged-off dollars, so dollar losses are compared like for like too. The variable under study is never part of its own benchmark.
4. **Robustness.** Each headline finding was re-tested against:
   - 35-, 37- and 48-month windows;
   - dropping the pandemic cohorts or exact duplicates;
   - excluding or capping charge-offs that exceed their approved amount;
   - different ranking thresholds;
   - a benchmark that also includes the SBA program, or leaves the sector out of its own peer groups.

## Findings in charts
| | |
|---|---|
| ![Sector frequency](images/sector_frequency.png) | ![Observed vs expected](images/sector_observed_expected.png) |
| ![Sector dollars](images/sector_dollars.png) | ![Cohort reversal](images/cohort_reversal.png) |
| ![Revolving vs term](images/revolver_adjusted.png) | ![Window sensitivity](images/window_sensitivity.png) |

The full write-ups, with tables and intervals, are [findings](reports/findings.md) and [robustness](reports/robustness.md).

## Looking ahead: risk model and forecast
- **A risk model built only from what is known at approval ranks loans well on years it never saw.** Fitted on FY2014–FY2019, it reaches AUC 0.78 on FY2022 and 0.76 on FY2023 loans, against 0.72 and 0.69 for size, loan type and program alone; the riskiest tenth of loans holds 34% of the charge-offs. Gradient-boosted trees do no better (0.768 vs 0.771), and dropping state costs only 0.004. Loan size and pricing (spread over prime) carry most of the signal. [Report](reports/risk_model.md).
- **The cohorts still maturing are projected with back-tested ranges.** FY2024 is on course for 2.34% charged off within 36 months (range 2.01%–3.00%, chain ladder) and FY2025 for 2.48% (1.90%–5.11%, Bornhuetter–Ferguson with a risk-model prior); FY2026 is indicative at about 2.3%. Each method was chosen by re-running it on every earlier cohort from the same age. [Report](reports/forecast.md).
- The level moves with conditions after approval (FY2023 ran 1.75 times the model's prediction), which is why the forecast calibrates to recent cohorts rather than trusting the model's average.

## Dashboard
The Power BI report has ten pages: a home page with the four headline findings; executive overview; credit risk and cohorts; loan type, size and program; geography with an industry control; an Explore page with a metric switch and a decomposition tree; the risk model; the forecast with prime-rate context; a what-if page (lending by sector, a charge-off rate shock, and a shift between SBA Express and standard loans, shown in expected gross charge-offs); and methodology and data quality. Every sector bar drills through to a sector detail page and shows a mini-chart tooltip. Each page has a header with buttons to the others.

- `powerbi/` holds the model: 27 tables (a star schema plus the model, forecast and what-if tables), 119 DAX measures and a validated theme built into the report.
- The model and all pages are generated from Python (`python/powerbi_project.py`) in Power BI's PBIR format and checked against Microsoft's published schemas.
- [`powerbi/BUILD_GUIDE.md`](powerbi/BUILD_GUIDE.md) gives the page-by-page build.

![Dashboard walkthrough](images/dashboard_walkthrough.gif)

![Home](images/dashboard_01_home.png)

**Home.** The four headline findings. Each card links to the page with the detail.

![Overview](images/dashboard_02_overview.png)

**Overview.** Portfolio size, then charge-off rates and charged-off dollars by sector, cohort and program.

![Credit risk](images/dashboard_03_credit_risk.png)

**Credit risk.** Each sector against loans of the same year, size and type. Transportation and wholesale trade run about 1.4 times their benchmark.

![Loan mix](images/dashboard_04_loan_mix.png)

**Loan mix.** Revolving lines against term loans, loan size and franchise loans, with the two recommendations.

![Geography](images/dashboard_05_geography.png)

**Geography.** States against similar loans in the same sector. Florida, Texas and California run highest.

![Explore](images/dashboard_06_explore.png)

**Explore.** Switch how sectors are compared, or break the $917M charged off down by sector, size, loan type or year.

![Risk model](images/dashboard_07_risk_model.png)

**Risk model.** Logistic regression on fields known at approval, tested on later loans: AUC 0.77 on FY2022 and FY2023.

![Forecast](images/dashboard_08_forecast.png)

**Forecast.** 36-month charge-off rates projected for the FY2024 to FY2026 cohorts, with back-tested ranges.

![What-if](images/dashboard_09_whatif.png)

**What-if.** Change one sector's lending, shock the charge-off rate or move SBA Express volume, and see the expected gross charge-offs.

![Methodology](images/dashboard_10_methodology.png)

**Methodology.** How 949,395 records became 490,984 eligible loans, the data issues found and the 241 validation checks.

## Data quality and validation
- **Two independent implementations agree.** A Python profiler (`python/profile_raw.py`) and the SQL pipeline reproduce the same population, events and dollars to the cent. The dollar benchmark is computed in both SQL and pandas, and they agree to the cent.
- **241 automated checks pass** (`reports/validation.md`). They cover source counts, every exclusion rule, totals, benchmarks (including expected dollars), rules that must hold (anniversary days, leap days, size-band boundaries), the Power BI star schema and the forecast population.
- **Issues the data dictionary does not mention**, each with a logged decision in [`docs/decision_log.md`](docs/decision_log.md):
  - `Program` is padded (`' 7A'`), so an untrimmed comparison matches no rows.
  - `LoanStatus` uses `P I F` instead of `PIF`.
  - Revolving status is stored as Y/N, not 0/1.
  - There are 1,532 exact duplicate rows.
  - 1,661 charge-offs exceed their approved amount.
  - First-disbursement dates were recorded **three different ways** over the years.

  ![Date conventions](images/date_conventions.png)
- An Excel workbook ([`reports/sba_reconciliation.xlsx`](reports/sba_reconciliation.xlsx)) recomputes 20 key figures with formulas and matches the pipeline on all of them.

## Repository
| Path | Contents |
|---|---|
| `python/` | `download_data.py`, `profile_raw.py`, `build.py`, `validate.py`, `analyze.py`, `robustness.py`, `powerbi_project.py`, `excel_workbook.py` |
| `sql/` | Pipeline (`00`–`05`), validation (`99_checks.sql`), and 13 analysis queries in `sql/queries/` |
| `data/processed/` | Aggregated outputs for Power BI and Excel (no borrower-level data) |
| `reports/` | Data profile, validation, findings, robustness, memo, Excel workbook |
| `docs/` | Decision log, data provenance, case study |
| `powerbi/` | Theme, DAX measures, Power BI project, build guide |
| `images/` | Charts |

## Reproduce
Requires Python 3.11 or newer (developed on 3.13.3). The pipeline itself needs only the standard library.
```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe python\download_data.py
.venv\Scripts\python.exe -I python\profile_raw.py
.venv\Scripts\python.exe -I python\build.py
.venv\Scripts\python.exe -I python\validate.py
.venv\Scripts\python.exe -I python\analyze.py
.venv\Scripts\python.exe -I python\robustness.py
.venv\Scripts\python.exe -I python\download_prime.py
.venv\Scripts\python.exe -I python\risk_model.py
.venv\Scripts\python.exe -I python\forecast.py
.venv\Scripts\python.exe -I python\powerbi_project.py --pages 0 1 2 3 4 5 6 7 8 9 10 11
.venv\Scripts\python.exe -I python\deploy_service.py --workspace "My workspace"
```
The last step publishes the dashboard to the Power BI service with no Power BI Desktop: the model travels with its data embedded, so the service refreshes it with no gateway or credentials. Sign in with a work or school account when the browser opens.
`build.py` rebuilds `database/risk.sqlite` (about 0.9 GB) in about a minute. The raw files are not stored in this repository. The SBA replaces them every quarter, so the checksums in `data/raw_manifest.json` identify the exact release used.

## Limitations
- **What is measured:** recorded SBA charge-offs, not defaults or realized losses. Gross balances include the guaranteed portion.
- **Timing:** a 36-month window captures early risk. Large, secured loans are charged off later, so their risk is understated.
- **Missing data:** no credit scores, financial statements or collateral values. Benchmarks control only for funding year, size, loan type and program.
- **Coverage:** SBA-guaranteed loans only, and approved loans only (declined applications are not in the data).
- **Causation:** findings are associations, not causes.
