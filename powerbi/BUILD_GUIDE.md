# Power BI build guide

The dashboard is generated from code (`python/powerbi_project.py`) and opens ready to use:
- the data: CSVs in `data/processed/`, aggregated, with no borrower-level data;
- a star schema and the model and forecast results: 27 tables, 22 relationships;
- 119 DAX measures in `measures.dax`;
- a validated color theme in `theme.json`, built into the report;
- the Power BI project, `SBA_Credit_Risk.pbip`, with ten report pages, a drill-through page and a tooltip page.

What is left: open it, click Refresh, check the numbers in Part D and take the screenshots (Part E). Parts B and C also describe how to rebuild everything by hand.

> **Chart rules used throughout:**
> - The visual title states the finding.
> - Keep at most 4–5 charts per page, and use theme colors in their fixed order.
> - Highlight one bar and leave the rest gray.
> - Use one y-axis per chart. No pies, gauges or dual axes.
> - Label values selectively, not on every point.

---

## Online — Publish to the Power BI service (no Power BI Desktop)
1. From the project root: `.venv\Scripts\python.exe -I python\deploy_service.py --workspace "My workspace"` (add `--dry-run` first to check the build without signing in).
2. A browser window opens: sign in with a work or school account that can open app.powerbi.com.
3. The script builds the cloud copy (`powerbi/build/service/`, the same model with its rows embedded in the Power Query code, so no gateway or data source credentials are needed), creates or updates the semantic model and the report in the workspace through the Fabric REST API, refreshes the model and prints the report's address.
4. Run it again after any change; it updates the same items. For page and layout changes add `--report-only`: it updates the report against the model already online, with no upload of the model and no refresh. A standard licence allows eight refreshes of a model a day, API refreshes included. `--check-data` shows the model's row count and latest refresh. Review and edit in the browser; **File > Export > PDF** in the service gives the screenshots.

A free licence can publish only to My workspace and cannot share. A Pro licence or a Fabric trial adds shared workspaces and Publish to web.

## Part A — Open the prepared project in Power BI Desktop (optional)
1. Open Power BI Desktop. If it asks, enable **File > Options > Preview features > Power BI Project (.pbip) save option**, then restart.
2. **File > Open**, then select `powerbi/SBA_Credit_Risk.pbip`.
3. If your repository is not at `D:\loans_data analyst\sba-credit-risk-analysis`, open **Transform data > Manage parameters > DataFolder** and set it to `<your repo>\data\processed\`, keeping the trailing backslash. Then **Close & Apply**.
4. **Home > Refresh**. In **Model view**, check for 27 tables and 22 relationships, each one-to-many and single direction, running from a `Dim…` table to a fact table. The risk model, forecast and parameter tables stand alone, except `WhatIfBase`, which relates to `DimSector` and `DimSizeBand`.
5. The theme is already applied: **View > Themes** shows *SBA Credit Risk* as the current theme. **File > Save**. Continue with Part C.

**If the project does not open:** note the error message, then use Part B. For a generic "Failed to load the report", turn on **File > Options and settings > Options > Diagnostics > Enable tracing** and open the project again; the trace log shows the cause.

The report folder uses Power BI's PBIR format: a `definition` folder of small JSON files, checked against Microsoft's published schemas. Formatting names and choices are also checked against Power BI's report theme schema. `StaticResources` holds Power BI's built-in CY24SU10 base theme and, registered on top of it, a copy of `theme.json`, which the script refreshes on every run.

## Part B — Build the model by hand (fallback, about 20 minutes)
1. **Get data > Text/CSV** for each file below, choose **Transform data**, rename the query and check its types.

   | File in `data/processed/` | Table name | Types to check |
   |---|---|---|
   | `loan_risk.csv` | LoanRisk | `*USD` fixed decimal; `Expected*` decimal; counts whole number; codes text |
   | `cohort_curve.csv` | CohortCurve | `MonthsSinceFunding`, `LoanCount`, `CumEvents` whole number |
   | `subsector_risk.csv` | SubsectorRisk | `SubsectorCode` and `SectorCode` **text** |
   | `adjusted_rates.csv` | AdjustedRates | `Rate36`, `Lower`, `Upper` decimal |
   | `window_sensitivity.csv` | WindowSensitivity | `Rate`, `Expected` decimal; `IsRankable` true/false |
   | `date_conventions.csv` | DateConventions | all whole numbers |
   | `audit.csv` | Audit | — |
   | `validation_summary.csv` | ValidationSummary | — |
   | `dim_fiscal_year.csv` | DimFiscalYear | `FundingFY` whole number |
   | `dim_sector.csv` | DimSector | `SectorCode` **text** (values like `48-49`) |
   | `dim_size_band.csv` | DimSizeBand | — |
   | `dim_loan_type.csv` | DimLoanType | — |
   | `dim_program_group.csv` | DimProgramGroup | — |
   | `dim_franchise.csv` | DimFranchise | — |
   | `dim_subsector.csv` | DimSubsector | `SubsectorCode` **text** |
   | `state_risk.csv` | StateRisk | `SectorCode` **text**; `ExpectedGeo36` decimal; set `State` to data category *State or Province* |

2. **Model view**: create these relationships, many-to-one, single direction:
   - `LoanRisk` to `DimFiscalYear`, `DimSector`, `DimSizeBand`, `DimLoanType`, `DimProgramGroup` and `DimFranchise`, on `FundingFY`, `SectorCode`, `SizeOrder`, `Facility`, `ProgramGroup` and `FranchiseTag`;
   - `CohortCurve` to `DimFiscalYear`, `DimSector`, `DimSizeBand` and `DimLoanType`;
   - `SubsectorRisk` to `DimFiscalYear`, `DimSector`, `DimSubsector`, `DimSizeBand` and `DimLoanType`;
   - `StateRisk` to `DimFiscalYear`, `DimSector`, `DimSizeBand` and `DimLoanType`;
   - `WindowSensitivity[Sector]` to `DimSector[Sector]`.
3. **Sort by column**: `DimSizeBand[SizeBand]` by `SizeOrder`, `DimProgramGroup[ProgramGroup]` by `GroupOrder`, `DimFiscalYear[FYLabel]` by `FundingFY`, `AdjustedRates[Comparison]` by `ComparisonOrder`, and `ValidationSummary[Area]` by `AreaOrder`.
4. In the fact and summary tables, hide every column except `CohortCurve[MonthsSinceFunding]`, `WindowSensitivity[WindowMonths]`, `AdjustedRates[Comparison]`, `[LoanType]` and `[Note]`, `DateConventions[FundingFY]`, `Audit[Decision]`, `ValidationSummary[Area]` and `StateRisk[State]`. The Data pane then shows measures plus the fields charts put on an axis, and slicers always use the `Dim…` tables.
5. Create the measures in `measures.dax`. Each block names its home table and format.
6. **View > Themes > Browse for themes**, then select `powerbi/theme.json`.
7. The risk model, forecast and what-if tables load the same way: `model_performance.csv`, `model_calibration.csv`, `model_drivers.csv`, `model_summary.csv` (from `python/risk_model.py`), `forecast_cohorts.csv` and `whatif_base.csv` (from `python/forecast.py`), and the five `powerbi_*.csv` parameter tables that `python/powerbi_project.py` writes. Relate `WhatIfBase[SectorCode]` to `DimSector` and `WhatIfBase[SizeOrder]` to `DimSizeBand`; leave the parameter tables unrelated.

---

## Part C — Build the pages (canvas 1280 × 720)

**All twelve pages are in the report file**, written by `python/powerbi_project.py --pages 0 1 2 3 4 5 6 7 8 9 10 11` from the tables below. Open the project, click **Refresh** and check the pages against Part D. Close the project in Power BI Desktop before the script runs again, or Desktop overwrites the files when it saves.

Tabs, in order, with the key each one has in `--pages`: Home (0), Overview (1), Credit risk (2), Loan mix (3), Geography (5), Explore (6), Risk model (7), Forecast (8), What-if (9), Methodology (4). Two more pages are hidden from the tabs: Sector detail (10), a drill-through page, and Sector trend (11), a tooltip page. The report opens on Home.

**Every page but the tooltip page starts with the same header band**, 52 px tall and dark navy (`#16243b`): a text box with the page title (15 pt, bold, white) and a one-line subtitle on the left (420 px), and a page navigator on the right (860 px), with one button per tab and the current page in blue (`#257de0`). Everything else sits below it on a light gray page (`#f3f5f8`), in white cards with a thin border, as the theme sets.

Put the slicers in one row under the header. All charts on a page respond to the same slicers.

### Home (`--pages 0`)
| # | Visual | Fields | Title / settings |
|---|---|---|---|
| 1 | Text box | — | The question ("Where should a small-business lender look first?"), the two-sentence answer, and the population in one line |
| 2–5 | Card × 4, each with a caption | As on the Overview page | Captions from `[Loans Context]`, `[Approved Context]`, `[Rate Context]` and `[Gross Context]` |
| 6–9 | Text box × 4 | — | One finding each, with a large number: frequency 1.41× (transportation), dollars $36M excess (construction), cohorts 2.0× (FY2023 vs FY2014), SBA Express 65% of the revolving-line gap |
| 10–13 | Button × 4 | — | Under each finding: Action > Page navigation to the page with the evidence |
| 14 | Text box | — | "How it was built": the pipeline, the checks, and the memo |

No slicers on this page.

### Overview (`--pages 1`)
| # | Visual | Fields | Title / settings |
|---|---|---|---|
| 1–4 | Card × 4 | `[Loans]` · `[Approved]` (display units: billions) · `[Rate 36m]` · `[Gross Charge-offs]` (display units: millions) | Labels: "Eligible loans", "Approved", "36-month charge-off rate", "Gross charged off (36 months)". Under each card, a caption card (no label, no background) showing a text measure: `[Loans Context]` (funding years in the selection), `[Approved Context]` (average loan), `[Rate Context]` (first and last funding year's rates) and `[Gross Context]` (gross charged off per approved dollar) |
| 5 | Line chart | X: `DimFiscalYear[FYLabel]`; Y: `[Rate 36m]` and `[Status-only Rate]` | "With equal follow-up, FY2023 is the worst cohort". Legend names "36-month rate" and "Current status". Data labels off; the tooltip gives the values |
| 6 | Bar chart | Y: `DimSector[Sector]`; X: `[Rate 36m]`. Visual filter: `[Rankable]` is 1; sort descending | "Transportation has the highest early charge-off rate". Bars > Color > fx > Field value > `[Frequency Highlight Color]`. Analytics: constant line from `[Portfolio Rate 36m]`, labeled "Portfolio" |
| 7 | Bar chart | Y: `DimSector[Sector]`; X: `[Gross Charge-offs]`. Visual filter: Top N 10 by `[Gross Charge-offs]`. Tooltips: `[Share of Gross]`, `[Share of Approvals]`, `[Dollars Observed to Expected]` | "Construction lost $126M, twice its share of lending". Color fx: `[Dollars Highlight Color]` (construction blue, the rest gray). Data labels off; the values are in the tooltip |
| 8 | Bar chart | Y: `DimProgramGroup[ProgramGroup]`; X: `[Loans]` | "Two programs hold 85% of loans" |

Slicers, all dropdowns: `DimSizeBand[SizeBand]`, `DimLoanType[Facility]`, `DimFranchise[FranchiseTag]` and `DimFiscalYear[FYLabel]`, headed "Size band", "Loan type", "Franchise tag" and "Funding year".

Layout in the file: slicers under the header, then the four cards and their captions; chart 6 fills the left half; chart 7 is top right; charts 5 and 8 share the bottom right.

### Credit risk (`--pages 2`)
| # | Visual | Fields | Title / settings |
|---|---|---|---|
| 1 | Line chart | X: `CohortCurve[MonthsSinceFunding]` (continuous); Y: `[Cohort Cumulative Rate]`; Legend: `DimFiscalYear[FYLabel]` | "Loans funded in FY2023 charged off fastest in their first three years". Visual filter: FY2014, FY2021, FY2022 and FY2023, so at most four lines. X-axis 0–60 |
| 2 | Bar chart | Y: `DimSector[Sector]`; X: `[Observed to Expected]`. Visual filter: `[Rankable]` is 1 | "Transportation and wholesale trade: about 1.4× similar loans". Analytics: constant line at 1.0, labeled "Same as similar loans". Tooltips: the 95% interval (`[Observed to Expected Lower]`, `[Observed to Expected Upper]`), charge-offs and expected. Error bars are not in the file; add them under Analytics > Error bars if wanted |
| 3 | Matrix | Rows: `DimSector[Sector]`; Columns: `DimFiscalYear[FYLabel]`; Values: `[Observed to Expected]` | "Transportation and wholesale trade exceed their benchmark in every year". Cell background: diverging scale, minimum blue `#257de0`, center **1.0** gray `#efefef`, maximum red `#ec4647`. Filter out Utilities, Mining, Public administration and Management of companies (too small to rank) |
| 4 | Table | `DimSubsector[Subsector]`, `[Subsector Loans]`, `[Subsector Rate 36m]`, `[Subsector Observed to Expected]`, `[Subsector Excess]`, `[Subsector Gross]`, `[Subsector Dollars Observed to Expected]`. Visual filter: `[Subsector Loans]` ≥ 200; sort by Excess, descending | Title from `[Subsector Table Title]`, so it stays true for any sector; by default "Within transportation and warehousing, truck transportation holds 72% of the excess charge-offs". With Construction selected, building construction shows dollars at 1.91 times similar loans |

Slicers, all dropdowns: `DimSector[Sector]` (single select, default *Transportation and warehousing*, headed "Sector (subsector table)"), `DimSizeBand[SizeBand]` and `DimLoanType[Facility]`. The sector slicer drives only chart 4: charts 1, 2 and 3 have their interaction with it set to None (Format > Edit interactions), so they always show every sector.

Layout in the file: slicers under the header; the matrix (3) and the sector chart (2) in the top row, both tall enough to show all 16 sectors without scrolling; the cohort curves (1) and the subsector table (4) in the bottom row. The observation-window chart is on the Methodology page with the other robustness checks. Tooltip text for the ratio: "Observed ÷ expected. Expected = what loans with the same funding year, size band and loan type charged off. 1.0 = same as similar loans."

### Loan mix (`--pages 3`): loan type, size and program
| # | Visual | Fields | Title / settings |
|---|---|---|---|
| 1 | Clustered column | X: `AdjustedRates[Comparison]`; Y: `[Adjusted Rate]`; Legend: `AdjustedRates[LoanType]` | "Most of the revolving-loan gap is associated with SBA Express and loan mix". Data labels on (one number per bar) |
| 2 | 100% stacked bar | Y: `DimLoanType[Facility]`; X: `[Loans]`; Legend: `DimProgramGroup[ProgramGroup]` | "97% of revolving lines are SBA Express loans" |
| 3 | Clustered column | X: `DimSizeBand[SizeBand]`; Y: `[Rate 36m]` and `[Rate 48m]` | "Smaller loans charge off far more often; the gap narrows with longer follow-up" |
| 4 | Clustered bar | Y: `DimFranchise[FranchiseTag]`; X: `[Rate 36m]` and `[Benchmark Rate]` | "Franchise loans look average but run 42% above their benchmark" |
| 5 | Text box | The two recommendations from `reports/memo.md`: transportation (starting with trucking) for frequency, construction for charged-off balances; restaurants as the largest pool | Heading "Recommendations" |

No slicers on this page. Layout in the file: charts 1 and 2 in the top row; charts 3 and 4 and the text box in the bottom row. Legend titles are hidden on every chart.

### Geography (`--pages 5`): states with an industry control
| # | Visual | Fields | Title / settings |
|---|---|---|---|
| 1 | Column chart | X: `StateRisk[State]`; Y: `[State Observed to Expected]`. Visual filter: `[State Loans]` ≥ 1,000; sort descending | "Florida, Texas and California run 41–57% above similar loans; New England runs below". Columns > Color > fx > Field value > `[State Highlight Color]`: red when the 95% interval is above 1, blue when below, gray otherwise. Analytics: constant line at 1.0, labeled "Same as similar loans". Tooltips: loans, rate, the 95% interval (`[State Lower]`, `[State Upper]`), charge-offs and expected |
| 2 | Table | `StateRisk[State]`, `[State Loans]`, `[State Rate 36m]`, `[State Observed to Expected]`, `[State Excess]`. Visual filter: `[State Loans]` ≥ 1,000; sort by O/E, descending | "States with 1,000+ loans, ranked against similar loans" |
| 3 | Text box | How to read the page: the benchmark, the colors, the leaders and New England, the states left out | Heading "How to read this page" |

Slicers, all dropdowns: `DimSector[Sector]`, `DimFiscalYear[FYLabel]`, `DimSizeBand[SizeBand]` and `DimLoanType[Facility]`. Expected charge-offs here also hold the sector constant (`ExpectedGeo36`: funding year × size band × loan type × sector), as in `reports/findings.md` section 8.

Why a ranked column chart and not a map: Power BI Desktop still lists the shape map visual under preview features, so anyone opening the file would have to switch it on first. The map and filled map visuals look places up through Bing or Azure Maps, an online service. `StateRisk[State]` has the *State or Province* data category, so a map can be added in a few clicks if wanted.

### Explore (`--pages 6`)
| # | Visual | Fields | Title / settings |
|---|---|---|---|
| 1 | Slicer (metric switch) | `SectorMetric[Metric]`, single select, default "Frequency vs similar loans" | Headed "Compare sectors by". The table is not related to anything; the choice only feeds `[Selected Metric]` |
| 2 | Bar chart | Y: `DimSector[Sector]`; X: `[Sector Metric]`. Visual filter: `[Rankable]` is 1; sort descending | Title from `[Sector Metric Title]`. Color fx: `[Sector Metric Color]` (red at or above 1, blue below). Constant line at 1.0, "Parity". Tooltip: report page Sector trend |
| 3 | Decomposition tree | Analyze: `[Gross Charge-offs]`; Explain by: `DimSector[Sector]`, `DimSizeBand[SizeBand]`, `DimLoanType[Facility]`, `DimProgramGroup[ProgramGroup]`, `DimFranchise[FranchiseTag]`, `DimFiscalYear[FYLabel]` | "The $917M charged off: select + to split by sector, size or year". Values in millions with one decimal (Format > Data labels > Display units). AI splits off |
| 4 | Text box | — | How to explore: hover, drill through, and what the tree does and does not show |

The four comparisons are ratios, so one format and one parity line fit them all: frequency vs similar loans (`[Observed to Expected]`), dollars vs similar loans (`[Dollars Observed to Expected]`), rate vs portfolio, and dollar share vs lending share (`[Concentration Index]`).

### Risk model (`--pages 7`)
| # | Visual | Fields | Title / settings |
|---|---|---|---|
| 1–4 | Card × 4, each with a caption | `[Headline AUC]`, `[Top Decile Capture]`, `[Benchmark AUC]`, `[No State AUC]` (home table ModelSummary); captions from the matching `…Context` measures | AUC on FY2022–FY2023 out of time; share of charge-offs in the riskiest tenth; the boosted benchmark; the fair-lending check without state |
| 5 | Line chart | X: `ModelPerformance[FundingFY]` (categorical); Y: `[Logistic AUC]`, `[Boosted AUC]`, `[AUC Without State]`, `[Baseline Model AUC]`; tooltip `[Observed to Model]` | Title states FY2022 and FY2023 AUC. Training years are each held out in turn |
| 6 | Line chart | X: `ModelCalibration[Decile]`; Y: `[Calibration Observed]`, `[Calibration Predicted]`, `[Calibration Level Matched]`. Visual filter: Model = Logistic regression | Title states how far FY2022–FY2023 ran above the model's level |
| 7 | Bar chart | Y: `ModelDrivers[Feature]`; X: `[Feature Importance]` | "Size and pricing carry most of the ranking power" |
| 8 | Table | `ModelDrivers[Feature]`, `[Level]`, `[Odds Ratio]`, `[Odds Ratio Interval]`, `[Driver Training Loans]`. Filters: Reference = No, TrainingLoans ≥ 500; sort by odds ratio | Associations with the odds of a charge-off against each feature's reference level |
| 9 | Text box | — | Associations, not effects; for monitoring and forecasting, not approvals |

### Forecast (`--pages 8`)
| # | Visual | Fields | Title / settings |
|---|---|---|---|
| 1 | Line chart | X: `ForecastCohorts[FundingFY]` (categorical); Y: `[Actual Rate]`, `[Projected Rate]`, `[Indicative Rate]`, `[Range Low]`, `[Range High]` | Title states FY2024's projection. Actual solid blue, projected dashed orange, indicative dotted gray, ranges dotted light gray |
| 2 | Line chart | X: `ForecastCohorts[FundingFY]`; Y: `[Prime at Funding]` | Prime rate context, aligned with chart 1's cohorts |
| 3 | Table | `ForecastCohorts[FundingFY]`, `[Status]`, `[Method]`, `[Forecast Rate]`, `[Forecast Range]`. Filters: FundingFY ≥ 2024, References = All earlier cohorts | Every method for FY2024–FY2026; the projection, the alternatives and the indicative estimate |
| 4 | Text box | — | Chain ladder and Bornhuetter–Ferguson in plain English |

### What-if (`--pages 9`)
| # | Visual | Fields | Title / settings |
|---|---|---|---|
| 1–4 | Slicer × 4, single select | `WhatIfSector[Sector]` (default All sectors), `LendingChange[Label]` (No change), `RateShock[Label]` (No shock), `ExpressShift[Label]` (No shift) | None of the four tables is related to the model; the measures read the choices |
| 5–8 | Card × 4, each with a caption | `[Scenario Expected Charge-offs]`, `[Scenario Rate]`, `[Scenario Expected Gross Charge-offs]`, `[Change in Expected Gross Charge-offs]`; captions show the base | Labeled "expected gross charge-offs", never "expected loss", as on the methodology page |
| 9 | Clustered bar | Y: `DimSector[Sector]`; X: `[Base Expected Gross Charge-offs]`, `[Scenario Expected Gross Charge-offs]`; sorted by scenario | One year of lending, base and scenario |
| 10 | Text box | — | The base, the formula, and why shifting volume to standard programs raises the expected rate |

The base (`WhatIfBase`, from `python/forecast.py`) is one year of lending like FY2024–FY2026, by sector, size band and program, at the forecast's expected 36-month rates (each cohort's risk-model probability times its level in the forecast). Expected gross charge-offs are expected charge-offs times the average balance charged off within 36 months in FY2014–FY2023, by sector, size band and program (by size band and program where a cell has under 30 charge-offs).

### Sector detail (`--pages 10`, drill-through, hidden)
Drill-through field: `DimSector[Sector]` (a page filter, with the page binding pointing at it). Right-click any sector bar and choose **Drill through > Sector detail**.

| # | Visual | Fields | Title / settings |
|---|---|---|---|
| 1 | Card | `[Drill Sector]`, large, no label | The sector's name as the heading |
| 2 | Button | Action: Back | "← Back" |
| 3–7 | Card × 5 | `[Loans]`, `[Rate 36m]`, `[Observed to Expected]`, `[Dollars Observed to Expected]`, `[Excess Gross Charge-offs]` | — |
| 8 | Line chart | X: `DimFiscalYear[FYLabel]`; Y: `[Observed to Expected]`, `[Dollars Observed to Expected]` | Against similar loans, by funding year |
| 9 | Clustered column | X: `DimSizeBand[SizeBand]`; Y: `[Rate 36m]`, `[Benchmark Rate]` | 36-month rate by loan size, against similar loans |
| 10 | Table | As the Credit risk page's subsector table | Title from `[Subsector Table Title]` |

### Sector trend (`--pages 11`, tooltip, hidden, 320 × 240)
A card with `[Drill Sector]` and a line chart of `[Rate 36m]` against `[Portfolio Rate 36m]` by funding year. It is the tooltip (Format > Tooltips > Report page) of the Overview's sector ranking and the Explore page's sector chart. The Overview's cohort chart also shows the prime rate at funding in its tooltip (`[Cohort Prime Rate]`).

### Methodology (`--pages 4`): methodology and data quality
| # | Visual | Fields | Title / settings |
|---|---|---|---|
| 1 | Bar chart | Y: `Audit[Decision]`; X: `[Record Count]`. Exclude `16 Eligible` | "From 949,395 records to 490,984 eligible loans" |
| 2 | Line chart | X: `DateConventions[FundingFY]`; Y: `[Share Dated First of Month]` and `[Share Dated Month-end]` | "Disbursement dates were recorded three different ways" |
| 3 | Card | `[Validation Status]` | Shows "241 of 241 checks pass" |
| 4 | Text box | Definitions: 36-month window, observed/expected, the ranking rule (1,000 loans and 20 expected), gross ≠ loss | Source: SBA 7(a) FOIA data as of 2026-09-30 |
| 5 | Line chart | X: `WindowSensitivity[WindowMonths]` (categorical); Y: `[Window Rate]`; Legend: `DimSector[Sector]`, filtered to Transportation and warehousing and Wholesale trade | "Transportation stays first at every observation window" |

No slicers on this page. Layout in the file: the population funnel (1) and the date conventions (2, FY2010 onward) in the top row; the window chart (5) bottom left; the validation card (3) and the definitions (4) bottom right.

---

## Part D — Numbers to check before taking screenshots
| Where | Filter | Expected |
|---|---|---|
| Home and Overview cards | none | 490,984 loans · $224.76bn approved · 1.79% · $917.30M |
| Home and Overview captions | none | "First funded FY2014–FY2023" · "Average loan $458K" · "FY2014 1.48%  →  FY2023 2.96%" · "0.41% of approved dollars" |
| Home buttons | — | Each opens the page named on it |
| Overview | Loan type = Revolver | 141,979 loans · 3,633 charge-offs · 2.56% |
| Overview, chart 6 | none | Transportation and warehousing 3.27%; portfolio line 1.79% |
| Overview, chart 7 | none | Accommodation and food services $145.6M (longest bar), then Construction $126.4M (blue). Construction tooltip: share of gross 13.8%, share of approvals 6.8%, dollars observed to expected 1.40 |
| Credit risk, chart 1 | — | FY2023 at month 36 = 2.96%; FY2014 at month 36 = 1.48% |
| Credit risk, chart 2 | none | Transportation 1.41 (CI 1.32–1.50); Wholesale trade 1.41 |
| Credit risk, chart 4 | Sector = Transportation | Truck transportation: 22,528 loans · 3.38% · O/E 1.38 · excess 210 |
| Credit risk, chart 4 | Sector = Construction | Construction of buildings: dollars observed to expected 1.91; Specialty trade contractors $78.5M, 1.23 |
| Credit risk, chart 4 | Sector = Accommodation and food services | Food services and drinking places: gross $133.5M, dollars observed to expected 1.18 |
| Loan mix, chart 1 | — | 2.56% / 1.47% · 2.63% / 1.83% · 2.45% / 2.07% · 2.41% / 2.04% |
| Geography, chart 1 | none | 49 states. Florida 1.57, Texas 1.55, California 1.41 (red); Massachusetts 0.72 (blue); Colorado 1.01 (gray) |
| Geography, table | none | First row Florida: 28,804 loans · 2.77% · O/E 1.57 · excess 290 |
| Methodology, chart 2 | — | FY2018 month-end 94.6%; FY2015 first-of-month 59.7% |
| Explore, chart | Frequency vs similar loans | Transportation and warehousing 1.41 first, wholesale trade 1.41; agriculture 0.38 last |
| Explore, chart | Dollars vs similar loans | Transportation 1.46, construction 1.40, wholesale trade 1.32 |
| Sector detail | Drill through on Construction | 55,355 loans · 2.07% · frequency 0.97 · dollars 1.40 · $36.0M above similar loans |
| Risk model cards | — | 0.771 · 34% · 0.768 · 0.767 |
| Risk model, chart 5 | — | FY2022 0.78, FY2023 0.76 (logistic); boosted 0.77 and 0.76 |
| Forecast table | — | FY2024 chain ladder 2.34% (2.01%–3.00%); FY2025 Bornhuetter–Ferguson with the risk-model prior 2.48% (1.90%–5.11%); FY2026 indicative 2.30% (1.03%–2.92%) |
| What-if cards | All defaults | 1,270 expected charge-offs · 2.38% · $150.9M · $0.0M |
| What-if | Construction, +100% | $172.7M expected gross charge-offs, +$21.8M (+14.4%) |
| What-if | Rate shock +20% | $181.0M, +20.0% |
| What-if | Move 100% of Express to standard | 3.44% expected rate; $195.3M, +29.4% |

## Part E — Screenshots and saving
1. Turn off any slicer selections. Then, for each page, use **File > Export > Export to PDF** or the Windows Snipping Tool at full window size.
2. The easiest route: **File > Export > Export to PDF** (online: **Export > PDF**), then convert the PDF's pages into `images/dashboard_*.png` (one per tab) and build the animated walkthrough for the README. Then uncomment the screenshot block in the README's "Dashboard" section.
3. **File > Save**. The `.pbip` folders are text and diff well in git. Optionally, **File > Save as** a `.pbix` too; it is small because the data is aggregated.
