# Power BI build guide

The dashboard is generated from code (`python/powerbi_project.py`) and opens ready to use:
- the data: 16 CSVs in `data/processed/`, aggregated, with no borrower-level data;
- a star schema with 16 relationships;
- 55 DAX measures in `measures.dax`;
- a validated color theme in `theme.json`;
- the Power BI project, `SBA_Credit_Risk.pbip`, with all four report pages.

What is left: open it, click Refresh, apply the theme, check the numbers in Part D and take the screenshots (Part E). Parts B and C also describe how to rebuild everything by hand.

> **Chart rules used throughout:**
> - The visual title states the finding.
> - Keep at most 4–5 visuals per page, and use theme colors in their fixed order.
> - Highlight one bar and leave the rest gray.
> - Use one y-axis per chart. No pies, gauges or dual axes.
> - Label values selectively, not on every point.

---

## Part A — Open the prepared project (try this first, about 5 minutes)
1. Open Power BI Desktop. If it asks, enable **File > Options > Preview features > Power BI Project (.pbip) save option**, then restart.
2. **File > Open**, then select `powerbi/SBA_Credit_Risk.pbip`.
3. If your repository is not at `D:\loans_data analyst\sba-credit-risk-analysis`, open **Transform data > Manage parameters > DataFolder** and set it to `<your repo>\data\processed\`, keeping the trailing backslash. Then **Close & Apply**.
4. **Home > Refresh**. In **Model view**, check for 15 tables and 16 relationships, each one-to-many and single direction, running from a `Dim…` table to a fact table.
5. **View > Themes > Browse for themes**, then select `powerbi/theme.json`.
6. **File > Save**. Continue with Part C.

**If the project does not open:** copy the error message into the chat for Claude, then use Part B. For a generic "Failed to load the report", turn on **File > Options and settings > Options > Diagnostics > Enable tracing**, open the project again, and tell Claude; the trace log shows the cause.

The report folder uses Power BI's PBIR format: a `definition` folder of small JSON files, checked against Microsoft's published schemas, with Power BI's built-in CY24SU10 base theme in `StaticResources`. The project's own colors still come from `theme.json` (step 5).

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

2. **Model view**: create these relationships, many-to-one, single direction:
   - `LoanRisk` to `DimFiscalYear`, `DimSector`, `DimSizeBand`, `DimLoanType`, `DimProgramGroup` and `DimFranchise`, on `FundingFY`, `SectorCode`, `SizeOrder`, `Facility`, `ProgramGroup` and `FranchiseTag`;
   - `CohortCurve` to `DimFiscalYear`, `DimSector`, `DimSizeBand` and `DimLoanType`;
   - `SubsectorRisk` to `DimFiscalYear`, `DimSector`, `DimSubsector`, `DimSizeBand` and `DimLoanType`;
   - `WindowSensitivity[Sector]` to `DimSector[Sector]`.
3. **Sort by column**: `DimSizeBand[SizeBand]` by `SizeOrder`, `DimProgramGroup[ProgramGroup]` by `GroupOrder`, `DimFiscalYear[FYLabel]` by `FundingFY`, `AdjustedRates[Comparison]` by `ComparisonOrder`, and `ValidationSummary[Area]` by `AreaOrder`.
4. In the fact and summary tables, hide every column except `CohortCurve[MonthsSinceFunding]`, `WindowSensitivity[WindowMonths]`, `AdjustedRates[Comparison]`, `[LoanType]` and `[Note]`, `DateConventions[FundingFY]`, `Audit[Decision]` and `ValidationSummary[Area]`. The Data pane then shows measures plus the fields charts put on an axis, and slicers always use the `Dim…` tables.
5. Create the measures in `measures.dax`. Each block names its home table and format.
6. Apply `theme.json`.

---

## Part C — Build the pages (canvas 1280 × 720)

**All four pages are in the report file**, written by `python/powerbi_project.py --pages 1 2 3 4` from the tables below. Open the project, click **Refresh**, apply the theme (Part A, step 5) and check the pages against Part D. Close the project in Power BI Desktop before the script runs again, or Desktop overwrites the files when it saves.

Put the slicers in one row at the top of each page. All charts on a page respond to the same slicers.

### Page 1 — Executive overview
| # | Visual | Fields | Title / settings |
|---|---|---|---|
| 1–4 | Card × 4 | `[Loans]` · `[Approved]` (display units: billions) · `[Rate 36m]` · `[Gross Charge-offs]` (display units: millions) | Labels: "Eligible loans", "Approved", "36-month charge-off rate", "Gross charged off (36 months)" |
| 5 | Line chart | X: `DimFiscalYear[FYLabel]`; Y: `[Rate 36m]` and `[Status-only Rate]` | "With equal follow-up, FY2023 is the worst cohort". Legend names "36-month rate" and "Current status". Data labels off; the tooltip gives the values |
| 6 | Bar chart | Y: `DimSector[Sector]`; X: `[Rate 36m]`. Visual filter: `[Rankable]` is 1; sort descending | "Transportation has the highest early charge-off rate". Bars > Color > fx > Field value > `[Frequency Highlight Color]`. Analytics: constant line from `[Portfolio Rate 36m]`, labeled "Portfolio" |
| 7 | Bar chart | Y: `DimSector[Sector]`; X: `[Gross Charge-offs]`. Visual filter: Top N 10 by `[Gross Charge-offs]`. Tooltips: `[Share of Gross]`, `[Share of Approvals]`, `[Dollars Observed to Expected]` | "Construction lost $126M, twice its share of lending". Color fx: `[Dollars Highlight Color]` (construction blue, the rest gray). Data labels off; the values are in the tooltip |
| 8 | Bar chart | Y: `DimProgramGroup[ProgramGroup]`; X: `[Loans]` | "SBA Express and Preferred Lenders make up 85% of loans" |

Slicers, all dropdowns: `DimSizeBand[SizeBand]`, `DimLoanType[Facility]`, `DimFranchise[FranchiseTag]` and `DimFiscalYear[FYLabel]`, headed "Size band", "Loan type", "Franchise tag" and "Funding year".

Layout in the file: slicers across the top, then the four cards; chart 6 fills the left half; chart 7 is top right; charts 5 and 8 share the bottom right.

### Page 2 — Credit risk and cohorts
| # | Visual | Fields | Title / settings |
|---|---|---|---|
| 1 | Line chart | X: `CohortCurve[MonthsSinceFunding]` (continuous); Y: `[Cohort Cumulative Rate]`; Legend: `DimFiscalYear[FYLabel]` | "Loans funded in FY2023 charged off fastest in their first three years". Visual filter: FY2014, FY2021, FY2022 and FY2023, so at most four lines. X-axis 0–60 |
| 2 | Bar chart | Y: `DimSector[Sector]`; X: `[Observed to Expected]`. Visual filter: `[Rankable]` is 1 | "Transportation and wholesale trade charge off about 40% more than similar loans". Analytics: constant line at 1.0, labeled "Same as similar loans". Tooltips: the 95% interval (`[Observed to Expected Lower]`, `[Observed to Expected Upper]`), charge-offs and expected. Error bars are not in the file; add them under Analytics > Error bars if wanted |
| 3 | Matrix | Rows: `DimSector[Sector]`; Columns: `DimFiscalYear[FYLabel]`; Values: `[Observed to Expected]` | "Transportation and wholesale trade exceed their benchmark in every year". Cell background: diverging scale, minimum blue `#257de0`, center **1.0** gray `#efefef`, maximum red `#ec4647`. Filter out Utilities, Mining, Public administration and Management of companies (too small to rank) |
| 4 | Table | `DimSubsector[Subsector]`, `[Subsector Loans]`, `[Subsector Rate 36m]`, `[Subsector Observed to Expected]`, `[Subsector Excess]`, `[Subsector Gross]`, `[Subsector Dollars Observed to Expected]`. Visual filter: `[Subsector Loans]` ≥ 200; sort by Excess, descending | Title from `[Subsector Table Title]`, so it stays true for any sector; by default "Within transportation and warehousing, truck transportation holds 72% of the excess charge-offs". With Construction selected, building construction shows dollars at 1.91 times similar loans |

Slicers, all dropdowns: `DimSector[Sector]` (single select, default *Transportation and warehousing*, headed "Sector (subsector table)"), `DimSizeBand[SizeBand]` and `DimLoanType[Facility]`. The sector slicer drives only chart 4: charts 1, 2 and 3 have their interaction with it set to None (Format > Edit interactions), so they always show every sector.

Layout in the file: slicers across the top; the matrix (3) and the sector chart (2) in the top row, both tall enough to show all 16 sectors without scrolling; the cohort curves (1) and the subsector table (4) in the bottom row. The observation-window chart is on page 4 with the other robustness checks. Tooltip text for the ratio: "Observed ÷ expected. Expected = what loans with the same funding year, size band and loan type charged off. 1.0 = same as similar loans."

### Page 3 — Loan type, size and program
| # | Visual | Fields | Title / settings |
|---|---|---|---|
| 1 | Clustered column | X: `AdjustedRates[Comparison]`; Y: `[Adjusted Rate]`; Legend: `AdjustedRates[LoanType]` | "Most of the revolving-loan gap is associated with SBA Express and loan mix". Data labels on (one number per bar) |
| 2 | 100% stacked bar | Y: `DimLoanType[Facility]`; X: `[Loans]`; Legend: `DimProgramGroup[ProgramGroup]` | "97% of revolving lines are SBA Express loans" |
| 3 | Clustered column | X: `DimSizeBand[SizeBand]`; Y: `[Rate 36m]` and `[Rate 48m]` | "Smaller loans charge off far more often; the gap narrows with longer follow-up" |
| 4 | Clustered bar | Y: `DimFranchise[FranchiseTag]`; X: `[Rate 36m]` and `[Benchmark Rate]` | "Franchise loans look average but run 42% above their benchmark" |
| 5 | Text box | The two recommendations from `reports/memo.md`: transportation (starting with trucking) for frequency, construction for charged-off balances; restaurants as the largest pool | Heading "Recommendations" |

No slicers on this page. Layout in the file: charts 1 and 2 in the top row; charts 3 and 4 and the text box in the bottom row. Legend titles are hidden on every chart.

### Page 4 — Methodology and data quality (optional)
| # | Visual | Fields | Title / settings |
|---|---|---|---|
| 1 | Bar chart | Y: `Audit[Decision]`; X: `[Record Count]`. Exclude `16 Eligible` | "From 949,395 records to 490,984 eligible loans" |
| 2 | Line chart | X: `DateConventions[FundingFY]`; Y: `[Share Dated First of Month]` and `[Share Dated Month-end]` | "Disbursement dates were recorded three different ways" |
| 3 | Card | `[Validation Status]` | Shows "228 of 228 checks pass" |
| 4 | Text box | Definitions: 36-month window, observed/expected, the ranking rule (1,000 loans and 20 expected), gross ≠ loss | Source: SBA 7(a) FOIA data as of 2026-09-30 |
| 5 | Line chart | X: `WindowSensitivity[WindowMonths]` (categorical); Y: `[Window Rate]`; Legend: `DimSector[Sector]`, filtered to Transportation and warehousing and Wholesale trade | "Transportation stays first at every observation window" (moved here from page 2) |

No slicers on this page. Layout in the file: the population funnel (1) and the date conventions (2, FY2010 onward) in the top row; the window chart (5) bottom left; the validation card (3) and the definitions (4) bottom right.

---

## Part D — Numbers to check before taking screenshots
| Where | Filter | Expected |
|---|---|---|
| Page 1 cards | none | 490,984 loans · $224.76bn approved · 1.79% · $917.30M |
| Page 1 | Loan type = Revolver | 141,979 loans · 3,633 charge-offs · 2.56% |
| Page 1, chart 6 | none | Transportation and warehousing 3.27%; portfolio line 1.79% |
| Page 1, chart 7 | none | Accommodation and food services $145.6M (longest bar), then Construction $126.4M (blue). Construction tooltip: share of gross 13.8%, share of approvals 6.8%, dollars observed to expected 1.40 |
| Page 2, chart 1 | — | FY2023 at month 36 = 2.96%; FY2014 at month 36 = 1.48% |
| Page 2, chart 2 | none | Transportation 1.41 (CI 1.32–1.50); Wholesale trade 1.41 |
| Page 2, chart 4 | Sector = Transportation | Truck transportation: 22,528 loans · 3.38% · O/E 1.38 · excess 210 |
| Page 2, chart 4 | Sector = Construction | Construction of buildings: dollars observed to expected 1.91; Specialty trade contractors $78.5M, 1.23 |
| Page 2, chart 4 | Sector = Accommodation and food services | Food services and drinking places: gross $133.5M, dollars observed to expected 1.18 |
| Page 3, chart 1 | — | 2.56% / 1.47% · 2.63% / 1.83% · 2.45% / 2.07% · 2.41% / 2.04% |
| Page 4, chart 2 | — | FY2018 month-end 94.6%; FY2015 first-of-month 59.7% |

## Part E — Screenshots and saving
1. Turn off any slicer selections. Then, for each page, use **File > Export > Export to PDF** or the Windows Snipping Tool at full window size.
2. Save the images as `images/dashboard_1_overview.png`, `images/dashboard_2_cohorts.png`, `images/dashboard_3_drivers.png` and `images/dashboard_4_methodology.png`. Then uncomment the screenshot block in the README's "Dashboard" section.
3. **File > Save**. The `.pbip` folders are text and diff well in git. Optionally, **File > Save as** a `.pbix` too; it is small because the data is aggregated.
