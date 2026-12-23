"""Generate the Power BI artifacts from one definition (project Phase 6).

Writes
    powerbi/measures.dax                              every DAX measure, ready to paste
    powerbi/SBA_Credit_Risk.pbip                      the Power BI Project:
    powerbi/SBA_Credit_Risk.SemanticModel/            tables, relationships and measures in TMDL
    powerbi/SBA_Credit_Risk.Report/definition/        the report in the PBIR format: ten pages, a drill-through
                                                      page and a tooltip page, and the visuals of the
                                                      pages named with --pages
    data/processed/powerbi_*.csv                      parameter tables for the Explore and what-if pages
    powerbi/SBA_Credit_Risk.Report/StaticResources/   the base theme and the custom theme (theme.json)

The semantic model is regenerated on every run. The report is patched, not regenerated: only
the pages named with --pages get their visuals rewritten, so changes saved in Power BI Desktop
to other pages survive. The page list, tab names and custom theme are brought up to date on every
run. The visuals follow powerbi/BUILD_GUIDE.md part C. The report uses the PBIR format, whose JSON
schemas Microsoft publishes, with Power BI's built-in CY24SU10 base theme and powerbi/theme.json
registered on top of it. Before writing anything, the script checks that every column and measure
referenced by a measure, relationship, sort setting or visual exists in the model.

Usage, from the project root, after build.py and robustness.py:
    .venv\\Scripts\\python.exe -I python\\powerbi_project.py                         model and measures only
    .venv\\Scripts\\python.exe -I python\\powerbi_project.py --pages 0 1 2 3 4 5 6 7 8 9 10 11
                                                                          also write every page's visuals
Page keys, in tab order: 0 Home, 1 Overview, 2 Credit risk, 3 Loan mix, 5 Geography, 6 Explore,
7 Risk model, 8 Forecast, 9 What-if, 4 Methodology; hidden: 10 Sector detail (drill-through),
11 Sector trend (tooltip). Run after build.py, robustness.py, risk_model.py and forecast.py.
Close the project in Power BI Desktop first, or Desktop will overwrite these files when it saves.
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import zlib
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
OUT = ROOT / "powerbi"
NAME = "SBA_Credit_Risk"
SERVICE_BUILD = OUT / "build" / "service"   # the cloud copy for the Power BI service (gitignored)
DATA_FOLDER = str(PROCESSED) + "\\"

# table, csv file, description, hidden columns, sort-by {column: sort column}
TABLES = [
    ("LoanRisk", "loan_risk.csv", "Main fact table: eligible loans aggregated by funding FY, sector, size band, loan type, "
     "franchise tag and program group. Counts and sums only.",
     {"FundingFY", "SectorCode", "Sector", "SizeOrder", "SizeBand", "Facility", "FranchiseTag", "ProgramGroup"}, {}),
    ("CohortCurve", "cohort_curve.csv", "Cumulative charge-offs by month of loan life for each cohort cell; each "
     "funding year stops where its follow-up ends.",
     {"FundingFY", "SectorCode", "Sector", "SizeOrder", "SizeBand", "Facility"}, {}),
    ("SubsectorRisk", "subsector_risk.csv", "Three-digit NAICS subsector drill-down.",
     {"FundingFY", "SectorCode", "Sector", "SubsectorCode", "Subsector", "SizeOrder", "SizeBand", "Facility"}, {}),
    ("AdjustedRates", "adjusted_rates.csv", "Revolving vs term loans: raw and standardized 36-month rates (Phase 5).",
     {"ComparisonOrder"}, {"Comparison": "ComparisonOrder"}),
    ("WindowSensitivity", "window_sensitivity.csv", "Sector rates at 35/36/37/48-month windows, FY2014-FY2022 cohorts.",
     set(), {}),
    ("DateConventions", "date_conventions.csv", "How first-disbursement dates were recorded, by funding year.", set(), {}),
    ("Audit", "audit.csv", "Population funnel: records removed by each eligibility rule.", set(), {}),
    ("ValidationSummary", "validation_summary.csv", "Validation checks passed, by area.", {"AreaOrder"},
     {"Area": "AreaOrder"}),
    ("DimFiscalYear", "dim_fiscal_year.csv", "Funding fiscal years FY2014-FY2023.", set(), {"FYLabel": "FundingFY"}),
    ("DimSector", "dim_sector.csv", "NAICS sectors.", set(), {}),
    ("DimSizeBand", "dim_size_band.csv", "Approved-amount size bands.", {"SizeOrder"}, {"SizeBand": "SizeOrder"}),
    ("DimLoanType", "dim_loan_type.csv", "Revolving line or term loan.", set(), {}),
    ("DimProgramGroup", "dim_program_group.csv", "Program groups (decision D-014).", {"GroupOrder"},
     {"ProgramGroup": "GroupOrder"}),
    ("DimFranchise", "dim_franchise.csv", "Franchise code or name present.", set(), {}),
    ("DimSubsector", "dim_subsector.csv", "Three-digit NAICS subsectors.", set(), {}),
    ("StateRisk", "state_risk.csv", "Eligible loans by state, funding FY, sector, size band and loan type, with the "
     "charge-offs expected from loans of the same funding year, size band, loan type and sector (the geography "
     "benchmark).", {"FundingFY", "SectorCode", "SizeOrder", "Facility"}, {}),
    ("ModelPerformance", "model_performance.csv", "Risk model results by funding year: AUC of the logistic model, the "
     "boosted benchmark, the model without state and the baseline, and observed against predicted rates (D-020).",
     set(), {}),
    ("ModelCalibration", "model_calibration.csv", "Risk deciles of the FY2022-FY2023 loans: observed rate, and the model "
     "rate as fitted and level matched, for each model (D-020).", set(), {}),
    ("ModelDrivers", "model_drivers.csv", "Odds ratio of every feature level against its reference level, and each "
     "feature's permutation importance (D-020).", set(), {}),
    ("ModelSummary", "model_summary.csv", "Pooled FY2022-FY2023 test results for each model (D-020).", set(), {}),
    ("ForecastCohorts", "forecast_cohorts.csv", "36-month charge-off rate by funding cohort: actual to FY2023, projected "
     "and indicative for FY2024-FY2026, with back-tested ranges and the prime rate at funding (D-021).", set(), {}),
    ("WhatIfBase", "whatif_base.csv", "One year of lending like FY2024-FY2026, by sector, size band and program (SBA "
     "Express or standard), with expected rates and balances per charge-off, for the what-if page.",
     {"SectorCode", "SizeOrder"}, {}),
    ("SectorMetric", "powerbi_sector_metric.csv", "Choices for the sector comparison on the Explore page.",
     {"MetricOrder"}, {"Metric": "MetricOrder"}),
    ("WhatIfSector", "powerbi_whatif_sector.csv", "Sector choices for the what-if lending lever (not related to the "
     "model, so choosing one filters nothing).", {"SectorOrder"}, {"Sector": "SectorOrder"}),
    ("LendingChange", "powerbi_lending_change.csv", "What-if lever: change in the chosen sector's lending.",
     {"Change", "Order"}, {"Label": "Order"}),
    ("RateShock", "powerbi_rate_shock.csv", "What-if lever: shock to every expected charge-off rate.",
     {"Shock", "Order"}, {"Label": "Order"}),
    ("ExpressShift", "powerbi_express_shift.csv", "What-if lever: share of loans moved between SBA Express and standard "
     "programs.", {"Shift", "Order"}, {"Label": "Order"}),
]

# Columns that Power BI should read as geography, so a map visual places them without guessing.
DATA_CATEGORY = {("StateRisk", "State"): "StateOrProvince"}

# Fact and summary tables show only these columns; every other column is hidden, so the Data
# pane offers measures plus the few columns that visuals put on an axis or in a legend.
VISIBLE = {
    "LoanRisk": set(),
    "CohortCurve": {"MonthsSinceFunding"},
    "SubsectorRisk": set(),
    "AdjustedRates": {"Comparison", "LoanType", "Note"},
    "WindowSensitivity": {"WindowMonths"},
    "DateConventions": {"FundingFY"},
    "Audit": {"Decision"},
    "ValidationSummary": {"Area"},
    "StateRisk": {"State"},
    "ModelPerformance": {"FundingFY"},
    "ModelCalibration": {"Decile", "Model"},
    "ModelDrivers": {"Feature", "Level"},
    "ModelSummary": {"Model"},
    "ForecastCohorts": {"FundingFY", "Status", "References", "Method", "MethodShort", "MonthsObserved"},
    "WhatIfBase": set(),
    "SectorMetric": {"Metric"},
    "WhatIfSector": {"Sector"},
    "LendingChange": {"Label"},
    "RateShock": {"Label"},
    "ExpressShift": {"Label"},
}

RELATIONSHIPS = [  # many-side table, column, one-side table, column (single direction)
    ("LoanRisk", "FundingFY", "DimFiscalYear", "FundingFY"),
    ("LoanRisk", "SectorCode", "DimSector", "SectorCode"),
    ("LoanRisk", "SizeOrder", "DimSizeBand", "SizeOrder"),
    ("LoanRisk", "Facility", "DimLoanType", "Facility"),
    ("LoanRisk", "ProgramGroup", "DimProgramGroup", "ProgramGroup"),
    ("LoanRisk", "FranchiseTag", "DimFranchise", "FranchiseTag"),
    ("CohortCurve", "FundingFY", "DimFiscalYear", "FundingFY"),
    ("CohortCurve", "SectorCode", "DimSector", "SectorCode"),
    ("CohortCurve", "SizeOrder", "DimSizeBand", "SizeOrder"),
    ("CohortCurve", "Facility", "DimLoanType", "Facility"),
    ("SubsectorRisk", "FundingFY", "DimFiscalYear", "FundingFY"),
    ("SubsectorRisk", "SectorCode", "DimSector", "SectorCode"),
    ("SubsectorRisk", "SubsectorCode", "DimSubsector", "SubsectorCode"),
    ("SubsectorRisk", "SizeOrder", "DimSizeBand", "SizeOrder"),
    ("SubsectorRisk", "Facility", "DimLoanType", "Facility"),
    ("WindowSensitivity", "Sector", "DimSector", "Sector"),
    ("StateRisk", "FundingFY", "DimFiscalYear", "FundingFY"),
    ("StateRisk", "SectorCode", "DimSector", "SectorCode"),
    ("StateRisk", "SizeOrder", "DimSizeBand", "SizeOrder"),
    ("StateRisk", "Facility", "DimLoanType", "Facility"),
    ("WhatIfBase", "SectorCode", "DimSector", "SectorCode"),
    ("WhatIfBase", "SizeOrder", "DimSizeBand", "SizeOrder"),
]

RANK = """IF (
    [Rankable] = 1,
    RANKX (
        FILTER ( ALLSELECTED ( DimSector[Sector] ), [Rankable] = 1 ),
        [Rate 36m],
        ,
        DESC,
        DENSE
    )
)"""

# home table, name, expression, format string, display folder, description
MEASURES = [
    ("LoanRisk", "Loans", "SUM ( LoanRisk[LoanCount] )", "#,0", "Portfolio", "Eligible loans, first funded FY2014-FY2023."),
    ("LoanRisk", "Approved", "SUM ( LoanRisk[ApprovedUSD] )", "\\$#,0", "Portfolio", "Approved amount in dollars."),
    ("LoanRisk", "Guaranteed", "SUM ( LoanRisk[GuaranteedUSD] )", "\\$#,0", "Portfolio", "SBA-guaranteed amount."),
    ("LoanRisk", "Guarantee Share", "DIVIDE ( [Guaranteed], [Approved] )", "0.0%", "Portfolio", "Guaranteed share of approvals."),
    ("LoanRisk", "Express Share", "DIVIDE ( CALCULATE ( [Loans], DimProgramGroup[ProgramGroup] = \"SBA Express\" ), [Loans] )",
     "0.0%", "Portfolio", "Share of loans made under SBA Express."),
    ("LoanRisk", "Charge-offs 12m", "SUM ( LoanRisk[Events12] )", "#,0", "Charge-offs", "Charged off within 12 months of first disbursement."),
    ("LoanRisk", "Charge-offs 24m", "SUM ( LoanRisk[Events24] )", "#,0", "Charge-offs", "Charged off within 24 months."),
    ("LoanRisk", "Charge-offs 36m", "SUM ( LoanRisk[Events36] )", "#,0", "Charge-offs", "Charged off within 36 months (the headline measure)."),
    ("LoanRisk", "Rate 12m", "DIVIDE ( [Charge-offs 12m], [Loans] )", "0.00%", "Charge-offs", "12-month charge-off rate."),
    ("LoanRisk", "Rate 24m", "DIVIDE ( [Charge-offs 24m], [Loans] )", "0.00%", "Charge-offs", "24-month charge-off rate."),
    ("LoanRisk", "Rate 36m", "DIVIDE ( [Charge-offs 36m], [Loans] )", "0.00%", "Charge-offs", "36-month charge-off rate."),
    ("LoanRisk", "Rate 48m", "DIVIDE ( SUM ( LoanRisk[Events48] ), SUM ( LoanRisk[Loans48] ) )", "0.00%", "Charge-offs",
     "48-month charge-off rate; FY2014-FY2022 loans only, the cohorts observed for 48 months."),
    ("LoanRisk", "Status-only Rate", "DIVIDE ( SUM ( LoanRisk[EverChargedOff] ), [Loans] )", "0.00%", "Charge-offs",
     "Share charged off at any time before the snapshot. Unequal follow-up: shown only to contrast with the 36-month rate."),
    ("LoanRisk", "Portfolio Rate 36m", "CALCULATE ( [Rate 36m], ALL ( DimSector ) )", "0.00%", "Charge-offs",
     "36-month rate across all sectors (other slicers still apply); use as a reference line. ALL rather than "
     "ALLSELECTED, so a visual filter on sectors does not change it."),
    ("LoanRisk", "Gross Charge-offs", "SUM ( LoanRisk[Gross36USD] )", "\\$#,0", "Dollars",
     "Gross balance charged off within 36 months (guaranteed and unguaranteed; not realized loss)."),
    ("LoanRisk", "Gross to Approved", "DIVIDE ( [Gross Charge-offs], [Approved] )", "0.000%", "Dollars", "Gross charged off per dollar approved."),
    ("LoanRisk", "Average Charged Balance", "DIVIDE ( [Gross Charge-offs], [Charge-offs 36m] )", "\\$#,0", "Dollars",
     "Average gross balance per 36-month charge-off."),
    ("LoanRisk", "Share of Gross", "DIVIDE ( [Gross Charge-offs], CALCULATE ( [Gross Charge-offs], ALL ( DimSector ) ) )",
     "0.0%", "Dollars", "Sector share of all gross charge-offs (other slicers still apply). ALL rather than ALLSELECTED, "
     "so a Top N filter on sectors does not turn it into a share of the top N."),
    ("LoanRisk", "Share of Approvals", "DIVIDE ( [Approved], CALCULATE ( [Approved], ALL ( DimSector ) ) )",
     "0.0%", "Dollars", "Sector share of all approvals (other slicers still apply)."),
    ("LoanRisk", "Concentration Index", "DIVIDE ( [Share of Gross], [Share of Approvals] )", "0.00", "Dollars",
     "Share of gross charge-offs divided by share of approvals; above 1 means more charged off than its share of lending."),
    ("LoanRisk", "Expected Charge-offs", "SUM ( LoanRisk[Expected36] )", "#,0.0", "Benchmark",
     "Charge-offs expected if each loan behaved like loans with the same funding year, size band and loan type."),
    ("LoanRisk", "Observed to Expected", "DIVIDE ( [Charge-offs 36m], [Expected Charge-offs] )", "0.00", "Benchmark",
     "1.00 = as often as similar loans; 1.40 = 40% more often."),
    ("LoanRisk", "Excess Charge-offs", "[Charge-offs 36m] - [Expected Charge-offs]", "#,0", "Benchmark",
     "Observed minus expected 36-month charge-offs."),
    ("LoanRisk", "Benchmark Rate", "DIVIDE ( [Expected Charge-offs], [Loans] )", "0.00%", "Benchmark",
     "Rate expected from the loan mix."),
    ("LoanRisk", "Expected Excl Sector", "SUM ( LoanRisk[Expected36ExclSector] )", "#,0.0", "Benchmark",
     "Expected charge-offs with the loan's own sector left out of its peer cells."),
    ("LoanRisk", "Observed to Expected Excl Sector", "DIVIDE ( [Charge-offs 36m], [Expected Excl Sector] )", "0.00",
     "Benchmark", "Observed to expected with the sector left out of its own benchmark."),
    ("LoanRisk", "Expected Gross Charge-offs", "SUM ( LoanRisk[ExpectedGross36USD] )", "\\$#,0", "Benchmark",
     "Gross charged off within 36 months if each loan lost what loans with the same funding year, size band and loan "
     "type lose per approved dollar (decision D-017)."),
    ("LoanRisk", "Dollars Observed to Expected", "DIVIDE ( [Gross Charge-offs], [Expected Gross Charge-offs] )", "0.00",
     "Benchmark", "1.00 = lost as many dollars as similar loans; 1.40 = 40% more. Holds the loan mix constant."),
    ("LoanRisk", "Excess Gross Charge-offs", "[Gross Charge-offs] - [Expected Gross Charge-offs]", "\\$#,0", "Benchmark",
     "Charged-off dollars above (or, if negative, below) what similar loans would have lost."),
    ("LoanRisk", "Rankable", "IF ( [Loans] >= 1000 && [Expected Charge-offs] >= 20, 1, 0 )", "0", "Benchmark",
     "1 when a group is large enough to rank (1,000 loans and 20 expected charge-offs)."),
    ("LoanRisk", "Rate Rank", RANK, "0", "Benchmark", "Rank of the 36-month rate among rankable sectors."),
    ("LoanRisk", "Observed to Expected Lower",
     "VAR o = [Charge-offs 36m]\nVAR e = [Expected Charge-offs]\nRETURN\n    IF ( e > 0, IF ( o > 0, DIVIDE ( CHISQ.INV ( 0.025, 2 * o ) / 2, e ), 0 ) )",
     "0.00", "Benchmark", "Lower bound of the exact 95% Poisson interval for observed to expected (error bars)."),
    ("LoanRisk", "Observed to Expected Upper",
     "VAR o = [Charge-offs 36m]\nVAR e = [Expected Charge-offs]\nRETURN\n    IF ( e > 0, DIVIDE ( CHISQ.INV ( 0.975, 2 * ( o + 1 ) ) / 2, e ) )",
     "0.00", "Benchmark", "Upper bound of the exact 95% Poisson interval for observed to expected (error bars)."),
    ("LoanRisk", "Frequency Highlight Color",
     "IF ( SELECTEDVALUE ( DimSector[Sector] ) = \"Transportation and warehousing\", \"#257de0\", \"#c9ced3\" )",
     None, "Formatting", "Bar color for the frequency ranking: the focus sector in the first theme color, the rest gray."),
    ("LoanRisk", "Dollars Highlight Color",
     "IF ( SELECTEDVALUE ( DimSector[Sector] ) = \"Construction\", \"#257de0\", \"#c9ced3\" )",
     None, "Formatting", "Bar color for the dollar ranking: construction, the balance-review sector (decision D-017), "
     "in the first theme color, the rest gray."),
    ("LoanRisk", "Loans Context",
     "VAR FirstYear = MIN ( DimFiscalYear[FundingFY] )\nVAR LastYear = MAX ( DimFiscalYear[FundingFY] )\nRETURN\n"
     "    IF (\n        LastYear <> FirstYear,\n        \"First funded FY\" & FirstYear & \"–FY\" & LastYear,\n"
     "        \"First funded in FY\" & FirstYear\n    )",
     None, "Context", "Caption under the loans card: the funding years in the current selection."),
    ("LoanRisk", "Approved Context",
     "IF ( [Loans] > 0, \"Average loan \" & FORMAT ( DIVIDE ( [Approved], [Loans] ) / 1000, \"$#,0\" ) & \"K\", \"\" )",
     None, "Context", "Caption under the approved card: the average approved amount."),
    ("LoanRisk", "Rate Context",
     "VAR FirstYear = MIN ( DimFiscalYear[FundingFY] )\nVAR LastYear = MAX ( DimFiscalYear[FundingFY] )\n"
     "VAR FirstRate = CALCULATE ( [Rate 36m], DimFiscalYear[FundingFY] = FirstYear )\n"
     "VAR LastRate = CALCULATE ( [Rate 36m], DimFiscalYear[FundingFY] = LastYear )\nRETURN\n"
     "    IF (\n        LastYear <> FirstYear,\n"
     "        \"FY\" & FirstYear & \" \" & FORMAT ( FirstRate, \"0.00%\" ) & \"  →  FY\" & LastYear & \" \" & FORMAT ( LastRate, \"0.00%\" ),\n"
     "        \"\"\n    )",
     None, "Context", "Caption under the rate card: the rate of the first and last funding years in the selection."),
    ("LoanRisk", "Gross Context",
     "IF ( [Approved] > 0, FORMAT ( [Gross to Approved], \"0.00%\" ) & \" of approved dollars\", \"\" )",
     None, "Context", "Caption under the gross card: gross charged off per approved dollar."),
    ("CohortCurve", "Cohort Cumulative Rate",
     "IF (\n    HASONEVALUE ( CohortCurve[MonthsSinceFunding] ),\n    DIVIDE ( SUM ( CohortCurve[CumEvents] ), SUM ( CohortCurve[LoanCount] ) )\n)",
     "0.00%", "Cohorts", "Share of the selected loans charged off by this month of loan life; put MonthsSinceFunding on the axis."),
    ("SubsectorRisk", "Subsector Loans", "SUM ( SubsectorRisk[LoanCount] )", "#,0", "Subsectors", "Loans in the subsector."),
    ("SubsectorRisk", "Subsector Charge-offs", "SUM ( SubsectorRisk[Events36] )", "#,0", "Subsectors", "36-month charge-offs."),
    ("SubsectorRisk", "Subsector Rate 36m", "DIVIDE ( [Subsector Charge-offs], [Subsector Loans] )", "0.00%", "Subsectors", "36-month rate."),
    ("SubsectorRisk", "Subsector Expected", "SUM ( SubsectorRisk[Expected36] )", "#,0.0", "Subsectors", "Expected charge-offs."),
    ("SubsectorRisk", "Subsector Observed to Expected", "DIVIDE ( [Subsector Charge-offs], [Subsector Expected] )", "0.00",
     "Subsectors", "Observed to expected."),
    ("SubsectorRisk", "Subsector Excess", "[Subsector Charge-offs] - [Subsector Expected]", "#,0", "Subsectors", "Excess charge-offs."),
    ("SubsectorRisk", "Subsector Gross", "SUM ( SubsectorRisk[Gross36USD] )", "\\$#,0", "Subsectors", "Gross charged off within 36 months."),
    ("SubsectorRisk", "Subsector Expected Gross", "SUM ( SubsectorRisk[ExpectedGross36USD] )", "\\$#,0", "Subsectors",
     "Gross charged off that similar loans would have lost (same funding year, size band and loan type)."),
    ("SubsectorRisk", "Subsector Dollars Observed to Expected", "DIVIDE ( [Subsector Gross], [Subsector Expected Gross] )",
     "0.00", "Subsectors", "Charged-off dollars relative to similar loans; 1.00 = the same."),
    ("SubsectorRisk", "Subsector Table Title",
     "VAR SectorName = SELECTEDVALUE ( DimSector[Sector] )\n"
     "VAR TotalExcess = CALCULATE ( [Subsector Excess], REMOVEFILTERS ( DimSubsector ) )\n"
     "VAR TopRow =\n"
     "    TOPN (\n"
     "        1,\n"
     "        FILTER ( VALUES ( DimSubsector[Subsector] ), NOT ISBLANK ( [Subsector Excess] ) ),\n"
     "        [Subsector Excess], DESC\n"
     "    )\n"
     "VAR TopName = MAXX ( TopRow, DimSubsector[Subsector] )\n"
     "VAR TopExcess = CALCULATE ( [Subsector Excess], TopRow )\n"
     "RETURN\n"
     "    IF (\n"
     "        ISBLANK ( SectorName ) || NOT ( TotalExcess > 0 ),\n"
     "        \"Subsectors ranked by excess charge-offs\",\n"
     "        \"Within \" & LOWER ( SectorName ) & \", \" & LOWER ( TopName ) & \" holds \"\n"
     "            & FORMAT ( DIVIDE ( TopExcess, TotalExcess ), \"0%\" ) & \" of the excess charge-offs\"\n"
     "    )",
     None, "Subsectors", "Title for the subsector table: the subsector holding the largest share of the selected "
     "sector's excess charge-offs, so the title stays true when the sector slicer changes."),
    ("AdjustedRates", "Adjusted Rate",
     "IF (\n    HASONEVALUE ( AdjustedRates[Comparison] ) && HASONEVALUE ( AdjustedRates[LoanType] ),\n    SUM ( AdjustedRates[Rate36] )\n)",
     "0.00%", "Phase 5", "36-month rate for one comparison and loan type."),
    ("WindowSensitivity", "Window Rate", "DIVIDE ( SUM ( WindowSensitivity[ChargeOffs] ), SUM ( WindowSensitivity[LoanCount] ) )",
     "0.00%", "Phase 5", "Charge-off rate within the selected window (FY2014-FY2022 cohorts)."),
    ("WindowSensitivity", "Window Observed to Expected",
     "DIVIDE ( SUM ( WindowSensitivity[ChargeOffs] ), SUM ( WindowSensitivity[Expected] ) )", "0.00", "Phase 5",
     "Observed to expected within the selected window."),
    ("DateConventions", "Share Dated First of Month",
     "DIVIDE ( SUM ( DateConventions[FirstOfMonth] ), SUM ( DateConventions[DatedRecords] ) )",
     "0.0%", "Data quality", "Share of first-disbursement dates on the 1st of a month."),
    ("DateConventions", "Share Dated Month-end",
     "DIVIDE ( SUM ( DateConventions[MonthEnd] ), SUM ( DateConventions[DatedRecords] ) )",
     "0.0%", "Data quality", "Share of first-disbursement dates on the last day of a month."),
    ("Audit", "Record Count", "SUM ( Audit[Records] )", "#,0", "Data quality",
     "Records removed by each eligibility rule (the last row holds the eligible loans)."),
    ("StateRisk", "State Loans", "SUM ( StateRisk[LoanCount] )", "#,0", "Geography", "Loans in the state."),
    ("StateRisk", "State Charge-offs", "SUM ( StateRisk[Events36] )", "#,0", "Geography", "36-month charge-offs."),
    ("StateRisk", "State Rate 36m", "DIVIDE ( [State Charge-offs], [State Loans] )", "0.00%", "Geography",
     "36-month charge-off rate."),
    ("StateRisk", "State Expected", "SUM ( StateRisk[ExpectedGeo36] )", "#,0.0", "Geography",
     "Charge-offs expected if each loan behaved like loans with the same funding year, size band, loan type and sector."),
    ("StateRisk", "State Observed to Expected", "DIVIDE ( [State Charge-offs], [State Expected] )", "0.00", "Geography",
     "1.00 = as often as similar loans in the same sector; 1.50 = 50% more often."),
    ("StateRisk", "State Excess", "[State Charge-offs] - [State Expected]", "#,0", "Geography",
     "Observed minus expected 36-month charge-offs."),
    ("StateRisk", "State Lower",
     "VAR o = [State Charge-offs]\nVAR e = [State Expected]\nRETURN\n    IF ( e > 0, IF ( o > 0, DIVIDE ( CHISQ.INV ( 0.025, 2 * o ) / 2, e ), 0 ) )",
     "0.00", "Geography", "Lower bound of the exact 95% Poisson interval for the state's observed to expected."),
    ("StateRisk", "State Upper",
     "VAR o = [State Charge-offs]\nVAR e = [State Expected]\nRETURN\n    IF ( e > 0, DIVIDE ( CHISQ.INV ( 0.975, 2 * ( o + 1 ) ) / 2, e ) )",
     "0.00", "Geography", "Upper bound of the exact 95% Poisson interval for the state's observed to expected."),
    ("StateRisk", "State Highlight Color",
     "VAR Lower = [State Lower]\nVAR Upper = [State Upper]\nRETURN\n    SWITCH (\n        TRUE (),\n"
     "        NOT ISBLANK ( Lower ) && Lower > 1, \"#ec4647\",\n        NOT ISBLANK ( Upper ) && Upper < 1, \"#257de0\",\n"
     "        \"#c9ced3\"\n    )",
     None, "Formatting", "Column color for the state ranking: red when the 95% interval is above 1, blue when it is "
     "below 1, gray when the state cannot be told apart from similar loans."),
    ('LoanRisk', 'Selected Metric', 'SELECTEDVALUE ( SectorMetric[Metric], "Frequency vs similar loans" )', None, 'Explore', 'The comparison chosen on the Explore page.'),
    ('LoanRisk', 'Sector Metric', 'SWITCH (\n    [Selected Metric],\n    "Frequency vs similar loans", [Observed to Expected],\n    "Dollars vs similar loans", [Dollars Observed to Expected],\n    "Rate vs portfolio", DIVIDE ( [Rate 36m], [Portfolio Rate 36m] ),\n    "Dollar share vs lending share", [Concentration Index]\n)', '0.00', 'Explore', 'The chosen comparison as a ratio; 1.00 means the same as the comparison point.'),
    ('LoanRisk', 'Sector Metric Color', 'IF ( [Sector Metric] >= 1, "#ec4647", "#257de0" )', None, 'Formatting', 'Bar colour on the Explore page: red at or above parity, blue below.'),
    ('LoanRisk', 'Sector Metric Title', 'SWITCH (\n    [Selected Metric],\n    "Frequency vs similar loans", "Charge-off frequency against similar loans (1.00 = the same)",\n    "Dollars vs similar loans", "Dollars charged off against similar loans (1.00 = the same)",\n    "Rate vs portfolio", "36-month rate against the portfolio rate (1.00 = the same)",\n    "Dollar share vs lending share", "Share of charged-off dollars against share of lending (1.00 = equal)"\n)', None, 'Explore', "Title of the Explore page's sector chart, following the chosen comparison."),
    ('LoanRisk', 'Drill Sector', 'SELECTEDVALUE ( DimSector[Sector], "All sectors" )', None, 'Explore', 'The sector in view, as a heading on the drill-through and tooltip pages.'),
    ('ForecastCohorts', 'Actual Rate', 'CALCULATE ( MAX ( ForecastCohorts[Rate] ), ForecastCohorts[Status] = "Actual" )', '0.00%', 'Forecast', 'Actual 36-month charge-off rate (FY2014-FY2023).'),
    ('ForecastCohorts', 'Projected Rate', 'CALCULATE (\n    MAX ( ForecastCohorts[Rate] ),\n    ForecastCohorts[Status] = "Projected",\n    ForecastCohorts[References] = "All earlier cohorts"\n)', '0.00%', 'Forecast', 'Projected 36-month rate (FY2024-FY2025), by the method that back-tested best.'),
    ('ForecastCohorts', 'Indicative Rate', 'CALCULATE (\n    MAX ( ForecastCohorts[Rate] ),\n    ForecastCohorts[Status] = "Indicative",\n    ForecastCohorts[References] = "All earlier cohorts"\n)', '0.00%', 'Forecast', 'Indicative FY2026 estimate from its loan mix.'),
    ('ForecastCohorts', 'Range Low', 'CALCULATE (\n    MAX ( ForecastCohorts[Low] ),\n    ForecastCohorts[Status] IN { "Projected", "Indicative" },\n    ForecastCohorts[References] = "All earlier cohorts"\n)', '0.00%', 'Forecast', 'Low end of the back-tested range.'),
    ('ForecastCohorts', 'Range High', 'CALCULATE (\n    MAX ( ForecastCohorts[High] ),\n    ForecastCohorts[Status] IN { "Projected", "Indicative" },\n    ForecastCohorts[References] = "All earlier cohorts"\n)', '0.00%', 'Forecast', 'High end of the back-tested range.'),
    ('ForecastCohorts', 'Forecast Rate', 'MAX ( ForecastCohorts[Rate] )', '0.00%', 'Forecast', '36-month rate of the row in view (table use).'),
    ('ForecastCohorts', 'Forecast Range', 'IF (\n    NOT ISBLANK ( MAX ( ForecastCohorts[Low] ) ),\n    FORMAT ( MAX ( ForecastCohorts[Low] ), "0.00%" ) & "–" & FORMAT ( MAX ( ForecastCohorts[High] ), "0.00%" )\n)', None, 'Forecast', 'Back-tested range as text (table use).'),
    ('ForecastCohorts', 'Prime at Funding', 'DIVIDE ( MAX ( ForecastCohorts[PrimeAtFunding] ), 100 )', '0.00%', 'Forecast', "Average bank prime rate on the cohort's funding dates (Federal Reserve H.15 via FRED)."),
    ('ForecastCohorts', 'Cohort Prime Rate', 'CALCULATE (\n    [Prime at Funding],\n    TREATAS ( VALUES ( DimFiscalYear[FundingFY] ), ForecastCohorts[FundingFY] )\n)', '0.00%', 'Forecast', 'Prime rate at funding for the funding year in view, for charts on DimFiscalYear (tooltips).'),
    ('ModelPerformance', 'Logistic AUC', 'MAX ( ModelPerformance[AUC] )', '0.00', 'Risk model', 'AUC of the logistic model (training years: each held out in turn).'),
    ('ModelPerformance', 'Boosted AUC', 'MAX ( ModelPerformance[BoostedAUC] )', '0.00', 'Risk model', 'AUC of the gradient-boosted benchmark.'),
    ('ModelPerformance', 'AUC Without State', 'MAX ( ModelPerformance[NoStateAUC] )', '0.00', 'Risk model', 'AUC of the logistic model without state (fair-lending check).'),
    ('ModelPerformance', 'Baseline Model AUC', 'MAX ( ModelPerformance[BaselineAUC] )', '0.00', 'Risk model', 'AUC of a baseline with only size, loan type and program.'),
    ('ModelPerformance', 'Observed to Model', 'MAX ( ModelPerformance[ObservedToPredicted] )', '0.00', 'Risk model', "Observed rate divided by the logistic model's mean prediction."),
    ('ModelSummary', 'Headline AUC', 'CALCULATE ( MAX ( ModelSummary[AUC] ), ModelSummary[Role] = "headline" )', '0.000', 'Risk model', 'FY2022-FY2023 AUC of the headline model.'),
    ('ModelSummary', 'Headline AUC Context', 'VAR Lower = CALCULATE ( MAX ( ModelSummary[AUCLower] ), ModelSummary[Role] = "headline" )\nVAR Upper = CALCULATE ( MAX ( ModelSummary[AUCUpper] ), ModelSummary[Role] = "headline" )\nRETURN\n    "Logistic regression · 95% CI " & FORMAT ( Lower, "0.00" ) & "–" & FORMAT ( Upper, "0.00" )', None, 'Risk model', 'Caption under the headline AUC.'),
    ('ModelSummary', 'Top Decile Capture', 'CALCULATE ( MAX ( ModelSummary[TopDecileCapture] ), ModelSummary[Role] = "headline" )', '0%', 'Risk model', 'Share of FY2022-FY2023 charge-offs among the riskiest tenth of loans.'),
    ('ModelSummary', 'Top Decile Context', '"of FY2022–FY2023 charge-offs"', None, 'Risk model', 'Caption under the top-decile card.'),
    ('ModelSummary', 'Benchmark AUC', 'CALCULATE ( MAX ( ModelSummary[AUC] ), ModelSummary[Model] = "Gradient boosting" )', '0.000', 'Risk model', 'FY2022-FY2023 AUC of the boosted benchmark.'),
    ('ModelSummary', 'Benchmark Context', 'VAR Logistic = CALCULATE ( MAX ( ModelSummary[AUC] ), ModelSummary[Model] = "Logistic regression" )\nRETURN\n    FORMAT ( [Benchmark AUC] - Logistic, "+0.000;-0.000" ) & " against logistic regression"', None, 'Risk model', 'Caption under the benchmark card.'),
    ('ModelSummary', 'No State AUC', 'CALCULATE ( MAX ( ModelSummary[AUC] ), ModelSummary[Model] = "Logistic regression without state" )', '0.000', 'Risk model', 'FY2022-FY2023 AUC without state.'),
    ('ModelSummary', 'No State Context', 'VAR Logistic = CALCULATE ( MAX ( ModelSummary[AUC] ), ModelSummary[Model] = "Logistic regression" )\nRETURN\n    FORMAT ( [No State AUC] - Logistic, "+0.000;-0.000" ) & " without state"', None, 'Risk model', 'Caption under the fair-lending card.'),
    ('ModelCalibration', 'Calibration Observed', 'MAX ( ModelCalibration[ObservedRate] )', '0.00%', 'Risk model', 'Observed 36-month rate in the risk decile.'),
    ('ModelCalibration', 'Calibration Predicted', 'MAX ( ModelCalibration[PredictedRate] )', '0.00%', 'Risk model', 'Mean predicted rate in the risk decile, model as fitted.'),
    ('ModelCalibration', 'Calibration Level Matched', 'MAX ( ModelCalibration[LevelAdjustedRate] )', '0.00%', 'Risk model', 'Mean predicted rate after matching the FY2022-FY2023 level.'),
    ('ModelDrivers', 'Feature Importance', 'MAX ( ModelDrivers[GroupImportance] )', '0.000', 'Risk model', 'AUC lost on FY2022-FY2023 when the feature is shuffled.'),
    ('ModelDrivers', 'Odds Ratio', 'MAX ( ModelDrivers[OddsRatio] )', '0.00', 'Risk model', "Odds of a charge-off at this level against the feature's reference level; an association, not an effect."),
    ('ModelDrivers', 'Odds Ratio Interval', 'IF (\n    NOT ISBLANK ( MAX ( ModelDrivers[Lower] ) ),\n    FORMAT ( MAX ( ModelDrivers[Lower] ), "0.00" ) & "–" & FORMAT ( MAX ( ModelDrivers[Upper] ), "0.00" )\n)', None, 'Risk model', '95% interval of the odds ratio.'),
    ('ModelDrivers', 'Driver Training Loans', 'SUM ( ModelDrivers[TrainingLoans] )', '#,0', 'Risk model', 'Training loans at this level.'),
    ('WhatIfBase', 'Lending Change Value', 'SELECTEDVALUE ( LendingChange[Change], 0 )', '0%', 'What-if', "Chosen change in the sector's lending."),
    ('WhatIfBase', 'Rate Shock Value', 'SELECTEDVALUE ( RateShock[Shock], 0 )', '0%', 'What-if', 'Chosen shock to every expected charge-off rate.'),
    ('WhatIfBase', 'Express Shift Value', 'SELECTEDVALUE ( ExpressShift[Shift], 0 )', '0%', 'What-if', 'Chosen shift: above 0 moves SBA Express loans to standard programs, below 0 the other way.'),
    ('WhatIfBase', 'What-if Sector', 'SELECTEDVALUE ( WhatIfSector[Sector], "All sectors" )', None, 'What-if', 'Sector whose lending changes; All sectors changes all of them.'),
    ('WhatIfBase', 'Base Loans', 'SUMX ( WhatIfBase, WhatIfBase[ExpressLoans] + WhatIfBase[StandardLoans] )', '#,0', 'What-if', 'Loans in one year of lending like FY2024-FY2026.'),
    ('WhatIfBase', 'Base Expected Charge-offs', 'SUMX (\n    WhatIfBase,\n    WhatIfBase[ExpressLoans] * WhatIfBase[ExpressRate] + WhatIfBase[StandardLoans] * WhatIfBase[StandardRate]\n)', '#,0', 'What-if', 'Expected 36-month charge-offs of the base year.'),
    ('WhatIfBase', 'Base Expected Gross Charge-offs', 'SUMX (\n    WhatIfBase,\n    WhatIfBase[ExpressLoans] * WhatIfBase[ExpressRate] * WhatIfBase[ExpressGrossPerChargeOffUSD]\n        + WhatIfBase[StandardLoans] * WhatIfBase[StandardRate] * WhatIfBase[StandardGrossPerChargeOffUSD]\n)', '\\$#,0', 'What-if', 'Expected gross charge-offs of the base year: gross balances before recoveries, including the guaranteed portion; not expected loss.'),
    ('WhatIfBase', 'Base Rate', 'DIVIDE ( [Base Expected Charge-offs], [Base Loans] )', '0.00%', 'What-if', 'Expected 36-month charge-off rate of the base year.'),
    ('WhatIfBase', 'Scenario Loans', 'VAR Growth = [Lending Change Value]\nVAR Shock = [Rate Shock Value]\nVAR Shift = [Express Shift Value]\nVAR Target = [What-if Sector]\nRETURN\n    SUMX (\n        WhatIfBase,\n        VAR Grow = IF ( Target = "All sectors" || RELATED ( DimSector[Sector] ) = Target, 1 + Growth, 1 )\n        VAR ToStandard = IF ( Shift > 0 && WhatIfBase[StandardLoans] > 0, Shift, 0 )\n        VAR ToExpress = IF ( Shift < 0 && WhatIfBase[ExpressLoans] > 0, - Shift, 0 )\n        VAR ExpressN = WhatIfBase[ExpressLoans] * ( 1 - ToStandard ) + WhatIfBase[StandardLoans] * ToExpress\n        VAR StandardN = WhatIfBase[StandardLoans] * ( 1 - ToExpress ) + WhatIfBase[ExpressLoans] * ToStandard\n        RETURN\n            Grow * ( ExpressN + StandardN )\n    )', '#,0', 'What-if', 'Loans after the lending lever (the shift lever moves loans, it does not add them).'),
    ('WhatIfBase', 'Scenario Expected Charge-offs', 'VAR Growth = [Lending Change Value]\nVAR Shock = [Rate Shock Value]\nVAR Shift = [Express Shift Value]\nVAR Target = [What-if Sector]\nRETURN\n    SUMX (\n        WhatIfBase,\n        VAR Grow = IF ( Target = "All sectors" || RELATED ( DimSector[Sector] ) = Target, 1 + Growth, 1 )\n        VAR ToStandard = IF ( Shift > 0 && WhatIfBase[StandardLoans] > 0, Shift, 0 )\n        VAR ToExpress = IF ( Shift < 0 && WhatIfBase[ExpressLoans] > 0, - Shift, 0 )\n        VAR ExpressN = WhatIfBase[ExpressLoans] * ( 1 - ToStandard ) + WhatIfBase[StandardLoans] * ToExpress\n        VAR StandardN = WhatIfBase[StandardLoans] * ( 1 - ToExpress ) + WhatIfBase[ExpressLoans] * ToStandard\n        RETURN\n            Grow * ( 1 + Shock ) * ( ExpressN * WhatIfBase[ExpressRate] + StandardN * WhatIfBase[StandardRate] )\n    )', '#,0', 'What-if', 'Expected 36-month charge-offs after all three levers.'),
    ('WhatIfBase', 'Scenario Expected Gross Charge-offs', 'VAR Growth = [Lending Change Value]\nVAR Shock = [Rate Shock Value]\nVAR Shift = [Express Shift Value]\nVAR Target = [What-if Sector]\nRETURN\n    SUMX (\n        WhatIfBase,\n        VAR Grow = IF ( Target = "All sectors" || RELATED ( DimSector[Sector] ) = Target, 1 + Growth, 1 )\n        VAR ToStandard = IF ( Shift > 0 && WhatIfBase[StandardLoans] > 0, Shift, 0 )\n        VAR ToExpress = IF ( Shift < 0 && WhatIfBase[ExpressLoans] > 0, - Shift, 0 )\n        VAR ExpressN = WhatIfBase[ExpressLoans] * ( 1 - ToStandard ) + WhatIfBase[StandardLoans] * ToExpress\n        VAR StandardN = WhatIfBase[StandardLoans] * ( 1 - ToExpress ) + WhatIfBase[ExpressLoans] * ToStandard\n        RETURN\n            Grow * ( 1 + Shock )\n                * ( ExpressN * WhatIfBase[ExpressRate] * WhatIfBase[ExpressGrossPerChargeOffUSD]\n                    + StandardN * WhatIfBase[StandardRate] * WhatIfBase[StandardGrossPerChargeOffUSD] )\n    )', '\\$#,0', 'What-if', 'Expected gross charge-offs after all three levers; not expected loss.'),
    ('WhatIfBase', 'Scenario Rate', 'DIVIDE ( [Scenario Expected Charge-offs], [Scenario Loans] )', '0.00%', 'What-if', 'Expected 36-month charge-off rate after the levers.'),
    ('WhatIfBase', 'Change in Expected Gross Charge-offs', '[Scenario Expected Gross Charge-offs] - [Base Expected Gross Charge-offs]', '+\\$#,0;-\\$#,0;\\$0', 'What-if', 'Scenario minus base expected gross charge-offs.'),
    ('WhatIfBase', 'Scenario Charge-offs Context', '"Base: " & FORMAT ( [Base Expected Charge-offs], "#,0" ) & " a year"', None, 'What-if', 'Caption under the scenario charge-offs card.'),
    ('WhatIfBase', 'Scenario Rate Context', '"Base: " & FORMAT ( [Base Rate], "0.00%" )', None, 'What-if', 'Caption under the scenario rate card.'),
    ('WhatIfBase', 'Scenario Gross Context', '"Base: " & FORMAT ( DIVIDE ( [Base Expected Gross Charge-offs], 1000000 ), "$#,0.0" ) & "M a year"', None, 'What-if', 'Caption under the scenario gross card.'),
    ('WhatIfBase', 'Change Context', 'FORMAT ( DIVIDE ( [Change in Expected Gross Charge-offs], [Base Expected Gross Charge-offs] ), "+0.0%;-0.0%;0.0%" ) & " against the base"', None, 'What-if', 'Caption under the change card.'),
    ("ValidationSummary", "Checks Passed", "SUM ( ValidationSummary[Passed] )", "#,0", "Data quality", "Validation checks passed."),
    ("ValidationSummary", "Checks Total", "SUM ( ValidationSummary[Checks] )", "#,0", "Data quality", "Validation checks run."),
    ("ValidationSummary", "Validation Status",
     "FORMAT ( [Checks Passed], \"#,0\" ) & \" of \" & FORMAT ( [Checks Total], \"#,0\" ) & \" checks pass\"", None,
     "Data quality", "Card text for the methodology page."),
]

# Report pages: key -> (page name in the report folder, tab name, header title, header subtitle).
# Tab names are short because the page navigator in every header shows them as buttons. Keys 1-4
# are the original pages; Home (0) and Geography (5) were added in the design pass.
PAGES = {
    0: ("ReportSection0", "Home", "SBA 7(a) loan credit risk",
        "Loans first funded FY2014–FY2023  ·  data as of 2026-09-30"),
    1: ("ReportSection1", "Overview", "Executive overview",
        "Portfolio size, early charge-offs, where dollars concentrate"),
    2: ("ReportSection2", "Credit risk", "Credit risk and cohorts",
        "Sectors against loans of the same year, size and loan type"),
    3: ("ReportSection3", "Loan mix", "Loan type, size and program",
        "Revolving vs term, loan size, franchises, recommendations"),
    5: ("ReportSection5", "Geography", "Geography",
        "States against similar loans in the same sector"),
    6: ("ReportSection6", "Explore", "Explore the drivers",
        "Switch the sector comparison or break the dollars down"),
    7: ("ReportSection7", "Risk model", "Risk model",
        "Charge-off odds from fields known at approval"),
    8: ("ReportSection8", "Forecast", "Forecast",
        "FY2024–FY2026 cohorts projected to 36 months"),
    9: ("ReportSection9", "What-if", "What-if scenarios",
        "Change lending, shock rates, shift SBA Express volume"),
    4: ("ReportSection4", "Methodology", "Methodology and data quality",
        "From raw records to eligible loans, robustness, validation"),
    10: ("ReportSection10", "Sector detail", "Sector detail",
         "Right-click any sector bar, then choose Drill through"),
    11: ("ReportSection11", "Sector trend", "Sector trend", ""),
}
PAGE_ORDER = [0, 1, 2, 3, 5, 6, 7, 8, 9, 4, 10, 11]
# Pages with a special use: hidden from the page list and the navigator. The drill-through page is
# bound to DimSector[Sector] through a page filter; the tooltip page is a small canvas that sector
# charts show when a bar is hovered.
DRILL, TOOLTIP = 10, 11
PAGE_OPTIONS = {DRILL: {"type": "Drillthrough", "field": ("DimSector", "Sector")},
                TOOLTIP: {"type": "Tooltip", "width": 320, "height": 240}}
THEME_FILE = "SBA_Credit_Risk_theme.json"   # powerbi/theme.json, registered in the report


# ------------------------------------------------------------------ report visuals
# Each visual is a small spec that _visual() turns into a PBIR visual.json.
# Fields are (kind, table, name, display name or None); positions are (x, y, width, height)
# on the 1280 x 720 canvas. Every field a visual uses is recorded in _USED and checked against
# the model before anything is written. Object and property names follow Power BI's report
# theme schema (reportThemeSchema-2.160.json), which lists them for every visual type.
GRAY = "#666666"
NAVY, NAVY_2, ACCENT = "#16243b", "#22344f", "#257de0"
_USED: list[tuple[str, str, str]] = []


def _lit(value) -> dict:
    """A formatting literal as Power BI stores it: 'text', true/false, 12L (integer), 1.5D (decimal)."""
    if isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, int):
        text = f"{value}L"
    elif isinstance(value, float):
        text = f"{int(value)}D" if value.is_integer() else f"{value}D"
    else:
        text = "'" + str(value).replace("'", "''") + "'"
    return {"expr": {"Literal": {"Value": text}}}


def _ref(kind: str, table: str, name: str, source: str | None = None) -> dict:
    """A column or measure reference, by table name or by a query's source alias."""
    _USED.append((kind, table, name))
    return {kind: {"Expression": {"SourceRef": {"Source": source} if source else {"Entity": table}}, "Property": name}}


def _quoted(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def _color(hex_color: str) -> dict:
    return {"solid": {"color": _lit(hex_color)}}


def _container(background: str | None) -> dict:
    """Container formatting without the theme's white card: a solid `background` color, or none."""
    fill = ({"show": _lit(True), "color": _color(background), "transparency": _lit(0.0)} if background
            else {"show": _lit(False)})
    return {"background": [{"properties": fill}], "border": [{"properties": {"show": _lit(False)}}]}


def _axes(margin: int | None = None, value_units: float | None = None, category: dict | None = None,
          category_width: float | None = None) -> dict:
    """Axis titles off (the visual title says what is plotted). margin: the share of the visual's width
    that category labels may use, so long sector names are not cut; value_units: 1e3 shows thousands;
    category_width: the smallest bar thickness before the chart scrolls."""
    cat = {"showAxisTitle": _lit(False)}
    if margin:
        cat["maxMarginFactor"] = _lit(margin)
    if category_width:
        cat["preferredCategoryWidth"] = _lit(float(category_width))
    cat.update(category or {})
    val = {"showAxisTitle": _lit(False)}
    if value_units:
        val["labelDisplayUnits"] = _lit(float(value_units))
    return {"categoryAxis": [{"properties": cat}], "valueAxis": [{"properties": val}]}


def _slicer(table: str, column: str, label: str, pos: tuple, single: bool = False, default: str | None = None) -> dict:
    objects = {"data": [{"properties": {"mode": _lit("Dropdown")}}]}
    if single:
        objects["selection"] = [{"properties": {"singleSelect": _lit(True)}}]
    if default is not None:   # the value selected when the report opens
        objects["general"] = [{"properties": {"filter": {"filter": {
            "Version": 2, "From": [{"Name": "d", "Entity": table, "Type": 0}],
            "Where": [{"Condition": {"In": {"Expressions": [_ref("Column", table, column, source="d")],
                                            "Values": [[{"Literal": {"Value": _quoted(default)}}]]}}}]}}}}]
    # Header plus dropdown are about 52 px tall and are not clipped at the tile's inner padding (8 px by
    # default), so they ran past the tile's edge at 58 px. Slicers are 64 px with 4 px top and bottom padding.
    return {"type": "slicer", "pos": pos, "roles": {"Values": [("Column", table, column, label)]}, "objects": objects,
            "container": {"padding": [{"properties": {"top": _lit(4.0), "bottom": _lit(4.0)}}]}}


def _card(measure: str, label: str, pos: tuple, units: float | None = None, decimals: int | None = None,
          table: str = "LoanRisk", font: float = 22.0) -> dict:
    labels = {"fontSize": _lit(font)}
    if units is not None:
        labels["labelDisplayUnits"] = _lit(float(units))   # 1 = none, 1e6 = millions, 1e9 = billions
    if decimals is not None:
        labels["labelPrecision"] = _lit(decimals)
    # A card centres its value and label and clips them at its inner padding (8 px by default). At 76 px
    # that cut the label's descenders, so cards have no top or bottom padding; the text does not move.
    return {"type": "card", "pos": pos, "roles": {"Values": [("Measure", table, measure, label)]},
            "objects": {"labels": [{"properties": labels}],
                        "categoryLabels": [{"properties": {"fontSize": _lit(10.0)}}]},
            "container": {"padding": [{"properties": {"top": _lit(0.0), "bottom": _lit(0.0)}}]}}


def _caption(measure: str, pos: tuple, table: str = "LoanRisk") -> dict:
    """A one-line text measure under a KPI card, without a box: the card's context."""
    return {"type": "card", "pos": pos, "roles": {"Values": [("Measure", table, measure, None)]},
            "objects": {"labels": [{"properties": {"fontSize": _lit(10.0), "color": _color("#4b5563"),
                                                   "fontFamily": _lit("Segoe UI")}}],
                        "categoryLabels": [{"properties": {"show": _lit(False)}}]},
            "container": {**_container(None), "padding": [{"properties": {
                "top": _lit(0.0), "bottom": _lit(0.0), "left": _lit(4.0), "right": _lit(4.0)}}]}}


def _name_card(measure: str, pos: tuple, font: float = 20.0, table: str = "LoanRisk") -> dict:
    """A text measure shown large, without a box or label: a dynamic heading such as the sector name."""
    return {"type": "card", "pos": pos, "roles": {"Values": [("Measure", table, measure, None)]},
            "objects": {"labels": [{"properties": {"fontSize": _lit(font), "color": _color("#111827")}}],
                        "categoryLabels": [{"properties": {"show": _lit(False)}}]},
            "container": {**_container(None), "padding": [{"properties": {"top": _lit(0.0), "bottom": _lit(0.0)}}]}}


def _tooltip_page(key: int) -> dict:
    """Container formatting that makes a visual show a report page as its tooltip."""
    return {"visualTooltip": [{"properties": {"show": _lit(True), "type": _lit("Canvas"),
                                              "section": _lit(PAGES[key][0])}}]}


def _series_styles(table: str, styles: dict) -> dict:
    """Per-series colour, line style, markers and width for a line chart, keyed by measure."""
    objects = {}
    fills = [{"properties": {"fill": _color(s["color"])}, "selector": {"metadata": f"{table}.{m}"}}
             for m, s in styles.items() if "color" in s]
    if fills:
        objects["dataPoint"] = fills
    objects["lineStyles"] = [{"properties": {"lineStyle": _lit(s.get("line", "solid")),
                                             "showMarker": _lit(s.get("marker", False)),
                                             "strokeWidth": _lit(float(s.get("width", 2)))},
                              "selector": {"metadata": f"{table}.{m}"}} for m, s in styles.items()]
    return objects


def _reference_line(value_expr: dict, label: str, index: int, vertical: str = "above") -> dict:
    """Analytics > Constant line on the value axis, labeled with its name and value. On horizontal bar
    charts the label goes at the bottom (vertical="under"), where the bars, sorted largest first, are short."""
    return {"properties": {"show": _lit(True), "displayName": _lit(label), "value": {"expr": value_expr},
                           "lineColor": _color(GRAY), "style": _lit("dashed"),
                           "dataLabelShow": _lit(True), "dataLabelText": _lit("ValueAndName"),
                           "dataLabelColor": _color("#4b5563"), "dataLabelHorizontalPosition": _lit("right"),
                           "dataLabelVerticalPosition": _lit(vertical)},
            "selector": {"id": str(index)}}


def _bar(category: tuple, measure: str, title: str, pos: tuple, color_measure: str | None = None,
         tooltips: tuple = (), filters: tuple = (), reference: tuple | None = None, constant: tuple | None = None,
         margin: int | None = None, value_units: float | None = None, category_width: float | None = None,
         table: str = "LoanRisk", kind: str = "clusteredBarChart", tooltip_page: int | None = None,
         title_measure: tuple | None = None) -> dict:
    """A ranked bar chart (kind clusteredColumnChart: columns), sorted by the measure, largest first."""
    roles = {"Category": [("Column", *category, None)], "Y": [("Measure", table, measure, None)]}
    if tooltips:
        roles["Tooltips"] = [("Measure", table, m, None) for m in tooltips]
    objects = _axes(margin, value_units, category_width=category_width)
    if color_measure:   # Bars > Color > fx > Field value
        objects["dataPoint"] = [{
            "properties": {"fill": {"solid": {"color": {"expr": _ref("Measure", table, color_measure)}}}},
            "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}]}}]
    lines = []
    label_at = "under" if kind == "clusteredBarChart" else "above"
    if reference:       # value from a measure
        lines.append(_reference_line(_ref("Measure", table, reference[0]), reference[1], len(lines), label_at))
    if constant:        # fixed value
        lines.append(_reference_line({"Literal": {"Value": f"{float(constant[0])}D"}}, constant[1], len(lines),
                                     label_at))
    if lines:
        objects["y1AxisReferenceLine"] = lines
    spec = {"type": kind, "pos": pos, "title": title, "roles": roles,
            "sort": ("Measure", table, measure, 2), "objects": objects, "filters": list(filters)}
    if tooltip_page is not None:
        spec["container"] = _tooltip_page(tooltip_page)
    if title_measure:
        spec["title_measure"] = title_measure
    return spec


def _line(category: tuple, measures: list[tuple[str, str | None]], title: str, pos: tuple, table: str = "LoanRisk",
          series: tuple | None = None, x_range: tuple | None = None, categorical: bool = False,
          filters: tuple = (), tooltips: tuple = (), styles: dict | None = None) -> dict:
    """A line chart. tooltips: (table, measure) pairs; styles: per-measure colour, line and markers."""
    roles = {"Category": [("Column", *category, None)], "Y": [("Measure", table, m, label) for m, label in measures]}
    if tooltips:
        roles["Tooltips"] = [("Measure", t, m, None) for t, m in tooltips]
    if series:          # one line per value, named in the legend
        roles["Series"] = [("Column", *series, None)]
    axis = {}
    if x_range:         # a continuous axis from start to end
        axis = {"axisType": _lit("Scalar"), "start": _lit(float(x_range[0])), "end": _lit(float(x_range[1]))}
    if categorical:     # evenly spaced categories, even for numbers
        axis = {"axisType": _lit("Categorical")}
    objects = _axes(category=axis)
    objects["legend"] = [{"properties": {"show": _lit(True), "position": _lit("Top"), "showTitle": _lit(False)}}]
    if styles:
        objects.update(_series_styles(table, styles))
    return {"type": "lineChart", "pos": pos, "title": title, "roles": roles,
            "sort": ("Column", category[0], category[1], 1), "objects": objects, "filters": list(filters)}


def _columns(kind: str, category: tuple, measures: list[tuple[str, str | None]], title: str, pos: tuple,
             table: str = "LoanRisk", series: tuple | None = None, labels: bool = False, legend: bool = True,
             margin: int | None = None, filters: tuple = (), label_units: float | None = None,
             sort: tuple | None = None, category_width: float | None = None) -> dict:
    """Clustered or stacked column/bar chart; kind is the Power BI visual type. Sorted by the category
    unless `sort` names a field: (kind, table, name, 1 ascending or 2 descending)."""
    roles = {"Category": [("Column", *category, None)], "Y": [("Measure", table, m, label) for m, label in measures]}
    if series:
        roles["Series"] = [("Column", *series, None)]
    objects = _axes(margin, category_width=category_width)
    objects["legend"] = [{"properties": {"show": _lit(legend), "position": _lit("Top"), "showTitle": _lit(False)}}]
    if labels:
        objects["labels"] = [{"properties": {"show": _lit(True)}}]
        if label_units:   # 1 = exact values, no K or M
            objects["labels"][0]["properties"]["labelDisplayUnits"] = _lit(float(label_units))
    return {"type": kind, "pos": pos, "title": title, "roles": roles,
            "sort": sort or ("Column", category[0], category[1], 1), "objects": objects, "filters": list(filters)}


def _state(properties: dict) -> list[dict]:
    """Button formatting as Power BI reads it: on/off switches ("show") apply to every state and are read
    only without a selector; text and colours are read per state, so they go on the default state, with a
    global copy as a fallback."""
    switches = {k: v for k, v in properties.items() if k == "show"}
    styles = {k: v for k, v in properties.items() if k != "show"}
    entries = [{"properties": {**switches, **styles}}]
    if styles:
        entries.append({"properties": styles, "selector": {"id": "default"}})
    return entries


def _decomp(measure: tuple, explain_by: list[tuple], title: str, pos: tuple, open_by: tuple | None = None,
            units: float | None = None) -> dict:
    """A decomposition tree: the measure to analyze, split level by level by the explain-by fields.
    Role names (Analyze, ExplainBy) are those of Power BI Desktop's decomposition tree.
    open_by (table, column): the first split, saved as opened, so the tree does not open as a single bar.
    units: values in thousands (1e3) or millions (1e6), one decimal place."""
    objects = {"analysis": [{"properties": {"aiEnabled": _lit(False)}}]}
    if units:
        objects["dataLabels"] = [{"properties": {"dataLabelDisplayUnits": _lit(float(units)),
                                                 "dataLabelPrecision": _lit(1)}}]
    spec = {"type": "decompositionTreeVisual", "pos": pos, "title": title,
            "roles": {"Analyze": [("Measure", *measure, None)],
                      "ExplainBy": [("Column", t, c, None) for t, c in explain_by]},
            "objects": objects}
    if open_by:
        # The expansion state as Power BI Desktop saves it (Microsoft's AI sample reports): each level is a
        # split field, collapsed and pinned; the root opens into the first level without a flag, and
        # root.children lists the bars opened further (none here). A toggled root reads as closed: the
        # service showed only the total when the root had "isToggled": true. Users can still split more.
        table, column = open_by
        spec["expansion"] = [{"roles": ["ExplainBy"],
                              "levels": [{"queryRefs": [f"{table}.{column}"],
                                          "isCollapsed": True,
                                          "identityKeys": [_ref("Column", table, column)],
                                          "isPinned": True}],
                              "root": {"children": []}}]
        spec["active"] = {(table, column)}   # Desktop marks each field in use as a level "active" in the query
    return spec


def _back_button(pos: tuple) -> dict:
    """The Back button a drill-through page needs: returns to the page the user came from."""
    return {"type": "actionButton", "pos": pos, "roles": {},
            "objects": {"icon": _state({"show": _lit(False)}),
                        "text": _state({"show": _lit(True), "text": _lit("←  Back"), "fontColor": _color("#1d5fb0"),
                                        "fontSize": _lit(10.0), "bold": _lit(True),
                                        "horizontalAlignment": _lit("center")}),
                        "fill": _state({"show": _lit(True), "fillColor": _color("#eaf2fd"), "transparency": _lit(0.0)}),
                        "outline": _state({"show": _lit(False)}),
                        "shape": _state({"tileShape": _lit("rectangleRounded")})},
            "container": {**_container(None), "visualLink": [{"properties": {"show": _lit(True),
                                                                             "type": _lit("Back")}}]}}


TEXT_STYLES = {
    "heading": {"fontWeight": "bold", "fontSize": "13pt", "color": "#111827"},
    "body": {"fontSize": "10pt", "color": "#1f2937"},
    "note": {"fontSize": "9pt", "color": GRAY},
    "caption": {"fontSize": "9pt", "color": "#6b7280"},
    "lead_q": {"fontWeight": "bold", "fontSize": "16pt", "color": "#111827"},
    "lead": {"fontSize": "12pt", "color": "#1f2937"},
    "tile_label": {"fontWeight": "bold", "fontSize": "9pt", "color": ACCENT},
    "tile_number": {"fontWeight": "bold", "fontSize": "28pt", "color": "#111827"},
    "band_title": {"fontWeight": "bold", "fontSize": "14pt", "color": "#ffffff"},
    "band_sub": {"fontSize": "9pt", "color": "#b9c6d8"},
}


def _textbox(paragraphs: list[tuple[str, str]], pos: tuple, background: str | None = "theme") -> dict:
    """Static text. paragraphs: (text, style) with a style from TEXT_STYLES. background: "theme" keeps
    the theme's white card; a color or None replaces it."""
    spec = {"type": "textbox", "pos": pos, "roles": {},
            "objects": {"general": [{"properties": {"paragraphs": [
                {"textRuns": [{"value": text, "textStyle": TEXT_STYLES[style]}]} for text, style in paragraphs]}}]}}
    if background != "theme":
        spec["container"] = _container(background)
    return spec


def _matrix(rows: tuple, columns: tuple, measure: str, title: str, pos: tuple, filters: tuple = (),
            scale: tuple | None = None) -> dict:
    """A matrix; scale = ((value, color) for min, center and max) shades the cell backgrounds."""
    roles = {"Rows": [("Column", *rows, None)], "Columns": [("Column", *columns, None)],
             "Values": [("Measure", "LoanRisk", measure, None)]}
    objects = {"subTotals": [{"properties": {"rowSubtotals": _lit(False), "columnSubtotals": _lit(False)}}]}
    if scale:
        objects["values"] = [{
            "properties": {"backColor": {"solid": {"color": {"expr": {"FillRule": {
                "Input": _ref("Measure", "LoanRisk", measure), "FillRule": _gradient(scale)}}}}}},
            "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}], "metadata": f"LoanRisk.{measure}"}}]
    return {"type": "pivotTable", "pos": pos, "title": title, "roles": roles,
            "sort": ("Measure", "LoanRisk", measure, 2), "objects": objects, "filters": list(filters)}


def _gradient(scale: tuple) -> dict:
    """A diverging color scale: ((value, color) for min, center and max)."""
    rule = {key: {"color": {"Literal": {"Value": _quoted(color)}}, "value": {"Literal": {"Value": f"{float(v)}D"}}}
            for key, (v, color) in zip(("min", "mid", "max"), scale)}
    rule["nullColoringStrategy"] = {"strategy": {"Literal": {"Value": "'asZero'"}}}
    return {"linearGradient3": rule}


def _table(columns: list[tuple], title: str, pos: tuple, sort: tuple, filters: tuple = (),
           title_measure: tuple | None = None) -> dict:
    spec = {"type": "tableEx", "pos": pos, "title": title, "roles": {"Values": list(columns)}, "sort": sort,
            "objects": {"total": [{"properties": {"totals": _lit(False)}}]}, "filters": list(filters)}
    if title_measure:   # title text from a measure, so it follows the slicers
        spec["title_measure"] = title_measure
    return spec


def _button(label: str, target: int, pos: tuple) -> dict:
    """A button that opens another page (its key in PAGES)."""
    return {"type": "actionButton", "pos": pos, "roles": {},
            "objects": {"icon": _state({"show": _lit(False)}),
                        "text": _state({"show": _lit(True), "text": _lit(label), "fontColor": _color("#1d5fb0"),
                                        "fontSize": _lit(10.0), "bold": _lit(True),
                                        "horizontalAlignment": _lit("left"), "leftMargin": _lit(12.0)}),
                        "fill": _state({"show": _lit(True), "fillColor": _color("#eaf2fd"), "transparency": _lit(0.0)}),
                        "outline": _state({"show": _lit(False)}),
                        "shape": _state({"tileShape": _lit("rectangleRounded")})},
            "container": {**_container(None), "visualLink": [{"properties": {
                "show": _lit(True), "type": _lit("PageNavigation"), "navigationSection": _lit(PAGES[target][0])}}]}}


def _header(key: int) -> list[dict]:
    """The dark band across the top of every page: page title and subtitle, then page buttons."""
    _, _, title, subtitle = PAGES[key]
    band = _textbox([(title, "band_title"), (subtitle, "band_sub")], (0, 0, 420, 52), background=NAVY)
    band["container"]["padding"] = [{"properties": {"top": _lit(2.0), "bottom": _lit(0.0), "left": _lit(12.0),
                                                    "right": _lit(8.0)}}]   # tight, so the band never scrolls
    states = lambda default, selected: [{"properties": default, "selector": {"id": "default"}},   # noqa: E731
                                        {"properties": selected, "selector": {"id": "selected"}}]
    nav = {"type": "pageNavigator", "pos": (420, 0, 860, 52), "roles": {}, "container": _container(NAVY),
           "objects": {"shape": [{"properties": {"tileShape": _lit("rectangleRounded")}}],
                       "fill": states({"show": _lit(True), "fillColor": _color(NAVY_2), "transparency": _lit(0.0)},
                                      {"show": _lit(True), "fillColor": _color(ACCENT), "transparency": _lit(0.0)}),
                       "text": states({"fontColor": _color("#d6deea"), "fontSize": _lit(8.5)},
                                      {"fontColor": _color("#ffffff"), "fontSize": _lit(8.5), "bold": _lit(True)}),
                       "outline": [{"properties": {"show": _lit(False)}}],
                       # drill-through and tooltip pages are reached from charts, not from the tabs
                       "pages": [{"properties": {"showHiddenPages": _lit(False), "showTooltipPages": _lit(False)}},
                                 *[{"properties": {"showPage": _lit(False)}, "selector": {"id": PAGES[k][0]}}
                                   for k in (DRILL, TOOLTIP)]]}}
    return [band, nav]


def _measure_cmp(measure: str, value: int, kind: int = 0, table: str = "LoanRisk") -> dict:
    """Visual filter: a measure compared with a whole number ('Advanced'). kind 0 is =, 2 is >=."""
    return {"type": "Advanced", "expression": _ref("Measure", table, measure),
            "filter": {"Version": 2, "From": [{"Name": "m", "Entity": table, "Type": 0}],
                       "Where": [{"Condition": {"Comparison": {
                           "ComparisonKind": kind, "Left": _ref("Measure", table, measure, source="m"),
                           "Right": {"Literal": {"Value": f"{value}L"}}}}}]}}


def _column_cmp(table: str, column: str, value: int, kind: int = 2) -> dict:
    """Visual filter: a whole-number column compared with a value ('Advanced'). kind 2 is >=."""
    return {"type": "Advanced", "expression": _ref("Column", table, column),
            "filter": {"Version": 2, "From": [{"Name": "c", "Entity": table, "Type": 0}],
                       "Where": [{"Condition": {"Comparison": {
                           "ComparisonKind": kind, "Left": _ref("Column", table, column, source="c"),
                           "Right": {"Literal": {"Value": f"{value}L"}}}}}]}}


def _in(table: str, column: str, values: list[str], invert: bool = False) -> dict:
    """Visual filter: a column is one of the values, or with invert is none of them ('Categorical')."""
    condition = {"In": {"Expressions": [_ref("Column", table, column, source="d")],
                        "Values": [[{"Literal": {"Value": _quoted(v)}}] for v in values]}}
    if invert:
        condition = {"Not": {"Expression": condition}}
    result = {"type": "Categorical", "expression": _ref("Column", table, column),
              "filter": {"Version": 2, "From": [{"Name": "d", "Entity": table, "Type": 0}],
                         "Where": [{"Condition": condition}]}}
    if invert:
        result["objects"] = {"general": [{"properties": {"isInvertedSelectionMode": _lit(True)}}]}
    return result


def _top_n(table: str, column: str, measure: str, n: int, measure_table: str = "LoanRisk") -> dict:
    """Visual filter: top n values of a column by a measure (filter type 'TopN')."""
    sources = [{"Name": "d", "Entity": table, "Type": 0}]
    if measure_table != table:
        sources.append({"Name": "l", "Entity": measure_table, "Type": 0})
    sub = {"Version": 2,
           "From": sources,
           "Select": [{**_ref("Column", table, column, source="d"), "Name": "field"}],
           "OrderBy": [{"Direction": 2, "Expression": _ref("Measure", measure_table, measure,
                                                          source="l" if measure_table != table else "d")}],
           "Top": n}
    return {"type": "TopN", "expression": _ref("Column", table, column),
            "filter": {"Version": 2,
                       "From": [{"Name": "subquery", "Expression": {"Subquery": {"Query": sub}}, "Type": 2},
                                {"Name": "d", "Entity": table, "Type": 0}],
                       "Where": [{"Condition": {"In": {
                           "Expressions": [_ref("Column", table, column, source="d")],
                           "Table": {"SourceRef": {"Source": "subquery"}}}}}]}}


SMALL_SECTORS = ["Utilities", "Mining, oil and gas", "Public administration", "Management of companies"]
X4, W4 = (10, 327, 644, 961), 302   # four equal columns
KPIS = [("Loans", "Eligible loans", 1, None, "Loans Context"),
        ("Approved", "Approved", 1e9, 2, "Approved Context"),
        ("Rate 36m", "36-month charge-off rate", None, None, "Rate Context"),
        ("Gross Charge-offs", "Gross charged off (36 months)", 1e6, 2, "Gross Context")]


def _kpis(y: int, card: int = 76, caption: int = 30) -> list[dict]:
    """Four KPI cards with a context line under each. Under a slicer row the cards are 73 px and the
    captions 27 px, so the 64 px slicers fit without moving the charts."""
    cards = [_card(m, label, (x, y, W4, card), units=u, decimals=d) for x, (m, label, u, d, _) in zip(X4, KPIS)]
    captions = [_caption(context, (x, y + card, W4, caption)) for x, (*_, context) in zip(X4, KPIS)]
    return cards + captions


WINDOW_CHART = _line(("WindowSensitivity", "WindowMonths"), [("Window Rate", None)],
                     "Transportation stays first at every observation window", (0, 0, 400, 300),
                     table="WindowSensitivity", series=("DimSector", "Sector"), categorical=True,
                     filters=(_in("DimSector", "Sector", ["Transportation and warehousing", "Wholesale trade"]),))

RECOMMENDATIONS = [
    ("Recommendations", "heading"),
    ("1. Frequency review: transportation, starting with trucking. It charges off 41% more often than similar "
     "loans, in every funding year. Trucking holds 210 of the 290 excess charge-offs, and the rest of the sector "
     "is also elevated (1.50 times similar loans).", "body"),
    ("2. Balance review: construction. It has the most excess charged-off dollars of any sector: $36.0M above "
     "similar loans (1.40×), on 6.8% of approved dollars.", "body"),
    ("Restaurants hold the largest pool of charged-off dollars ($133.5M), but 85% of it is what similar loans "
     "would have lost.", "body"),
    ("From the decision memo, reports/memo.md. Associations, not causes.", "note"),
]

DEFINITIONS = [
    ("Definitions", "heading"),
    ("36-month charge-off: an SBA charge-off recorded within 36 months of first disbursement. Every loan gets "
     "the same follow-up, so older and newer cohorts compare fairly.", "body"),
    ("Observed ÷ expected (O/E): charge-offs divided by those expected if each loan behaved like loans with the "
     "same funding year, size band and loan type. 1.00 means the same as similar loans.", "body"),
    ("Dollar O/E: the same comparison for gross dollars charged off, using each peer group's dollars charged off "
     "per approved dollar.", "body"),
    ("Ranking rule: only sectors with at least 1,000 loans and 20 expected charge-offs are ranked.", "body"),
    ("Gross charged off is the balance at charge-off, guaranteed and unguaranteed portions together. It is not "
     "a realized loss.", "body"),
    ("Source: SBA 7(a) FOIA data as of 2026-09-30; 490,984 loans first disbursed FY2014–FY2023.", "note"),
]

HOME_TILES = [  # label, headline number, sentence, button text, page key
    ("FREQUENCY", "1.41×", "Transportation charges off 41% more often than similar loans, in every funding year. "
     "Trucking holds 210 of the 290 excess charge-offs.", "Credit risk page", 2),
    ("DOLLARS", "$36M", "Construction has the most excess charged-off dollars of any sector: $36M above similar "
     "loans (1.40×). Its loans charge off about as often as similar loans; the balances are larger.", "Overview page", 1),
    ("COHORTS", "2.0×", "Loans funded in FY2023 charged off twice as often in their first three years as FY2014 "
     "loans: 2.96% vs 1.48%.", "Credit risk page", 2),
    ("SBA EXPRESS", "65%", "About 65% of the gap between revolving lines and term loans is associated with SBA "
     "Express and loan mix (1.09 points falls to 0.38). Revolving lines still run 1.19× term loans.", "Loan mix page", 3),
]

GEO_NOTE = [
    ("How to read this page", "heading"),
    ("Each state's 36-month charge-offs against those expected from loans of the same funding year, size band, loan "
     "type and sector. Red: 95% interval above 1.0; blue: below; gray: not distinguishable.", "body"),
    ("Florida (1.57), Texas (1.55) and California (1.41) rank highest; every New England state is below its benchmark "
     "(Massachusetts 0.72).", "body"),
    ("States with under 1,000 loans in the selection are left out. Associations, not causes.", "note"),
]

DIVERGING = ((0.4, "#257de0"), (1.0, "#efefef"), (1.6, "#ec4647"))


def _facts() -> dict:
    """Figures the new pages' titles and notes quote, read from risk_model.py and forecast.py outputs."""
    try:
        perf = pd.read_csv(PROCESSED / "model_performance.csv").set_index("FundingFY")
        summ = pd.read_csv(PROCESSED / "model_summary.csv").set_index("Model")
        fc = pd.read_csv(PROCESSED / "forecast_cohorts.csv")
        wb = pd.read_csv(PROCESSED / "whatif_base.csv")
    except FileNotFoundError as error:
        raise SystemExit(f"{error.filename} is missing: run risk_model.py and forecast.py first.")
    ref = fc[fc.References.isin(["All earlier cohorts", ""]) | fc.References.isna()]
    rate = {r.FundingFY: r.Rate for r in ref[ref.Status.isin(["Actual", "Projected", "Indicative"])].itertuples()}
    loans = (wb.ExpressLoans + wb.StandardLoans).sum()
    charge_offs = (wb.ExpressLoans * wb.ExpressRate + wb.StandardLoans * wb.StandardRate).sum()
    gross = (wb.ExpressLoans * wb.ExpressRate * wb.ExpressGrossPerChargeOffUSD
             + wb.StandardLoans * wb.StandardRate * wb.StandardGrossPerChargeOffUSD).sum()
    prime = fc.groupby("FundingFY").PrimeAtFunding.max()
    lr = pd.read_csv(PROCESSED / "loan_risk.csv")
    band2 = lr[lr.SizeOrder == 2].assign(express=lambda d: d.ProgramGroup == "SBA Express").groupby("express")
    band2 = band2.Events36.sum() / band2.LoanCount.sum()
    return {"band2_express": band2[True], "band2_standard": band2[False],"auc22": perf.loc[2022, "AUC"], "auc23": perf.loc[2023, "AUC"],
            "gap": summ.loc["Logistic regression", "ObservedToPredicted"] - 1, "rate": rate,
            "prime_low": prime.min(), "prime_low_fy": int(prime[prime == prime.min()].index.max()),
            "prime_high": prime.max(),
            "prime_high_fy": int(prime.idxmax()), "wb_loans": loans, "wb_rate": charge_offs / loans,
            "wb_charge_offs": charge_offs, "wb_gross": gross}


FACTS = _facts()
X5, W5 = (10, 263, 516, 769, 1022), 241   # five equal columns
MODEL_KPIS = [  # measure, label, display units, decimals, context measure, table
    ("Headline AUC", "AUC on FY2022–FY2023 (out of time)", None, 3, "Headline AUC Context", "ModelSummary"),
    ("Top Decile Capture", "Charge-offs in the riskiest tenth", None, None, "Top Decile Context", "ModelSummary"),
    ("Benchmark AUC", "Gradient boosting (benchmark)", None, 3, "Benchmark Context", "ModelSummary"),
    ("No State AUC", "Without state (fair-lending check)", None, 3, "No State Context", "ModelSummary")]
WHATIF_KPIS = [
    ("Scenario Expected Charge-offs", "Expected charge-offs, one year of lending", 1, 0, "Scenario Charge-offs Context",
     "WhatIfBase"),
    ("Scenario Rate", "Expected 36-month charge-off rate", None, None, "Scenario Rate Context", "WhatIfBase"),
    ("Scenario Expected Gross Charge-offs", "Expected gross charge-offs", 1e6, 1, "Scenario Gross Context",
     "WhatIfBase"),
    ("Change in Expected Gross Charge-offs", "Change in expected gross charge-offs", 1e6, 1, "Change Context",
     "WhatIfBase")]
DRILL_KPIS = [("Loans", "Eligible loans", 1, None), ("Rate 36m", "36-month charge-off rate", None, None),
              ("Observed to Expected", "Frequency vs similar loans", None, None),
              ("Dollars Observed to Expected", "Dollars vs similar loans", None, None),
              ("Excess Gross Charge-offs", "Dollars above similar loans", 1e6, 1)]


def _kpi_row(items: list[tuple], y: int, card: int = 76, caption: int = 30) -> list[dict]:
    """Four KPI cards with a context line under each: (measure, label, units, decimals, context, table)."""
    cards = [_card(m, label, (x, y, W4, card), units=u, decimals=d, table=tb)
             for x, (m, label, u, d, _, tb) in zip(X4, items)]
    return cards + [_caption(ctx, (x, y + card, W4, caption), table=tb) for x, (*_, ctx, tb) in zip(X4, items)]


EXPLORE_HELP = [
    ("How to explore", "heading"),
    ("Pick a comparison above the bars. Hover over a sector to see its 36-month rate by funding year; right-click it "
     "and choose Drill through, then Sector detail.", "body"),
    ("The tree splits the dollars charged off within 36 months. It shows where the dollars are, not whether a group "
     "runs above similar loans.", "note"),
]
MODEL_NOTE = [
    ("Reading the model", "heading"),
    ("Associations, not effects: an odds ratio of 2.0 means double the odds of a charge-off compared with the "
     "reference level, holding the other fields constant.", "body"),
    ("For portfolio monitoring and forecasting, not loan approvals. Details: reports/risk_model.md.", "note"),
]
FORECAST_NOTE = [
    ("How the projections work", "heading"),
    ("Chain ladder (FY2024): older cohorts show how much of their 36-month charge-offs had appeared by the same "
     "age, and the cohort's charge-offs so far are scaled up by that.", "body"),
    ("Bornhuetter–Ferguson, BF (FY2025): charge-offs so far, plus a prior estimate for the rest: the risk model's "
     "rate for the cohort's loan mix at recent cohorts' level.", "body"),
    ("Ranges are the spread of back-test errors. FY2026 is indicative. Details: reports/forecast.md.", "note"),
]
WHATIF_NOTE = [
    ("How the what-if works", "heading"),
    (f"Base: one year of lending like FY2024–FY2026 ({FACTS['wb_loans']:,.0f} loans) at the forecast's expected "
     f"36-month rates: {FACTS['wb_rate']:.2%}, or {FACTS['wb_charge_offs']:,.0f} charge-offs.", "body"),
    ("Expected gross charge-offs = expected charge-offs × the average balance charged off (FY2014–FY2023, by "
     "sector, size band and program). They are gross balances before recoveries, including the SBA-guaranteed "
     "portion: not expected loss.", "body"),
    ("The sector lever scales that sector's lending. The shift lever moves loans between SBA Express and standard "
     "programs within the same sector and size band, at the other program's rate. At the same size, standard loans "
     f"have charged off more often ({FACTS['band2_standard']:.1%} against {FACTS['band2_express']:.1%} at "
     "$50K–$150K), so moving volume to standard raises the expected rate; Express looks riskier overall only "
     "because its loans are smaller. The chart leaves out the four smallest sectors; the totals include them.", "note"),
]

# BUILD_GUIDE.md part C. Every page ends with its header band and page buttons (_header), so the
# indices of the content visuals, used by PAGE_INTERACTIONS, do not depend on the header.
PAGE_VISUALS = {
    0: [   # Home
        _textbox([("Where should a small-business lender look first?", "lead_q"),
                  ("Transportation loans charge off 41% more often than similar loans. Construction has the most "
                   "excess charged-off dollars of any sector: $36M more than similar loans lost.", "lead"),
                  ("490,984 SBA 7(a) loans first funded FY2014–FY2023, each followed for the same 36 months and "
                   "compared with loans of the same funding year, size band and loan type.", "caption")],
                 (10, 60, 1253, 88)),
        *_kpis(156),
        *[_textbox([(label, "tile_label"), (number, "tile_number"), (text, "body")], (x, 268, W4, 244))
          for x, (label, number, text, _, _) in zip(X4, HOME_TILES)],
        *[_button(f"{button}  →", target, (x, 518, W4, 36)) for x, (*_, button, target) in zip(X4, HOME_TILES)],
        _textbox([("How it was built", "heading"),
                  ("A Python and SQLite pipeline from the SBA's public FOIA files: 15 exclusion rules, each logged; "
                   "peer benchmarks with 95% intervals; 59 robustness tests; 241 automated validation checks; a risk "
                   "model tested out of time; and a back-tested forecast of the FY2024–FY2026 cohorts. The "
                   "recommendations and their limits are in the decision memo (reports/memo.md).", "body"),
                  ("All findings are associations, not causes. Gross charged off is the balance at charge-off, not a "
                   "realized loss.", "caption")],
                 (10, 562, 1253, 150)),
    ],
    1: [   # Overview
        _slicer("DimSizeBand", "SizeBand", "Size band", (10, 58, W4, 64)),
        _slicer("DimLoanType", "Facility", "Loan type", (327, 58, W4, 64)),
        _slicer("DimFranchise", "FranchiseTag", "Franchise tag", (644, 58, W4, 64)),
        _slicer("DimFiscalYear", "FYLabel", "Funding year", (961, 58, W4, 64)),
        *_kpis(128, card=73, caption=27),
        _bar(("DimSector", "Sector"), "Rate 36m", "Transportation has the highest early charge-off rate",
             (10, 234, 622, 478), color_measure="Frequency Highlight Color",
             filters=(_measure_cmp("Rankable", 1),), reference=("Portfolio Rate 36m", "Portfolio"), margin=40,
             tooltip_page=TOOLTIP),
        _bar(("DimSector", "Sector"), "Gross Charge-offs", "Construction lost $126M, twice its share of lending",
             (642, 234, 621, 264), color_measure="Dollars Highlight Color",
             tooltips=("Share of Gross", "Share of Approvals", "Dollars Observed to Expected"),
             filters=(_top_n("DimSector", "Sector", "Gross Charge-offs", 8),), margin=40),
        _line(("DimFiscalYear", "FYLabel"), [("Rate 36m", "36-month rate"), ("Status-only Rate", "Current status")],
              "With equal follow-up, FY2023 is the worst cohort", (642, 506, 306, 206),
              tooltips=(("ForecastCohorts", "Cohort Prime Rate"),)),
        _bar(("DimProgramGroup", "ProgramGroup"), "Loans", "SBA Express and Preferred Lenders make up 85% of loans",
             (957, 506, 306, 206), margin=62, value_units=1e3),
    ],
    2: [   # Credit risk
        _slicer("DimSector", "Sector", "Sector (subsector table)", (10, 58, 410, 64), single=True,
                default="Transportation and warehousing"),
        _slicer("DimSizeBand", "SizeBand", "Size band", (435, 58, 410, 64)),
        _slicer("DimLoanType", "Facility", "Loan type", (860, 58, 403, 64)),
        _matrix(("DimSector", "Sector"), ("DimFiscalYear", "FYLabel"), "Observed to Expected",
                "Transportation and wholesale trade exceed their benchmark in every year", (10, 128, 800, 418),
                filters=(_in("DimSector", "Sector", SMALL_SECTORS, invert=True),), scale=DIVERGING),
        _bar(("DimSector", "Sector"), "Observed to Expected",
             "Transportation and wholesale: 1.4× similar loans", (820, 128, 443, 418),
             tooltips=("Observed to Expected Lower", "Observed to Expected Upper", "Charge-offs 36m",
                       "Expected Charge-offs"),
             filters=(_measure_cmp("Rankable", 1),), constant=(1.0, "Same as similar loans"), margin=45,
             category_width=12),
        _line(("CohortCurve", "MonthsSinceFunding"), [("Cohort Cumulative Rate", None)],
              "FY2023 loans charged off fastest in their first three years", (10, 554, 500, 158),
              table="CohortCurve", series=("DimFiscalYear", "FYLabel"), x_range=(0, 60),
              filters=(_in("DimFiscalYear", "FYLabel", ["FY2014", "FY2021", "FY2022", "FY2023"]),)),
        _table([("Column", "DimSubsector", "Subsector", "Subsector"),
                ("Measure", "SubsectorRisk", "Subsector Loans", "Loans"),
                ("Measure", "SubsectorRisk", "Subsector Rate 36m", "Rate"),
                ("Measure", "SubsectorRisk", "Subsector Observed to Expected", "O/E"),
                ("Measure", "SubsectorRisk", "Subsector Excess", "Excess"),
                ("Measure", "SubsectorRisk", "Subsector Gross", "Gross charged off"),
                ("Measure", "SubsectorRisk", "Subsector Dollars Observed to Expected", "Dollar O/E")],
               "Subsectors ranked by excess charge-offs", (520, 554, 743, 158),
               sort=("Measure", "SubsectorRisk", "Subsector Excess", 2),
               filters=(_measure_cmp("Subsector Loans", 200, kind=2, table="SubsectorRisk"),),
               title_measure=("SubsectorRisk", "Subsector Table Title")),
    ],
    3: [   # Loan mix
        _columns("clusteredColumnChart", ("AdjustedRates", "Comparison"), [("Adjusted Rate", None)],
                 "Most of the revolving-loan gap is associated with SBA Express and loan mix", (10, 60, 620, 320),
                 table="AdjustedRates", series=("AdjustedRates", "LoanType"), labels=True),
        _columns("hundredPercentStackedBarChart", ("DimLoanType", "Facility"), [("Loans", None)],
                 "97% of revolving lines are SBA Express loans", (640, 60, 623, 320),
                 series=("DimProgramGroup", "ProgramGroup")),
        _columns("clusteredColumnChart", ("DimSizeBand", "SizeBand"), [("Rate 36m", "36 months"), ("Rate 48m", "48 months")],
                 "Smaller loans charge off far more often; the gap narrows with longer follow-up", (10, 388, 410, 324)),
        _columns("clusteredBarChart", ("DimFranchise", "FranchiseTag"),
                 [("Rate 36m", "36-month rate"), ("Benchmark Rate", "Similar loans")],
                 "Franchise loans look average but run 42% above their benchmark", (430, 388, 410, 324)),
        _textbox(RECOMMENDATIONS, (850, 388, 413, 324)),
    ],
    4: [   # Methodology
        _columns("clusteredBarChart", ("Audit", "Decision"), [("Record Count", "Records removed")],
                 "From 949,395 records to 490,984 eligible loans", (10, 60, 620, 320), table="Audit",
                 legend=False, labels=True, margin=45, label_units=1,
                 filters=(_in("Audit", "Decision", ["16 Eligible"], invert=True),)),
        _line(("DateConventions", "FundingFY"),
              [("Share Dated First of Month", "Dated the 1st"), ("Share Dated Month-end", "Dated the last day")],
              "Disbursement dates were recorded three different ways", (640, 60, 623, 320), table="DateConventions",
              categorical=True, filters=(_column_cmp("DateConventions", "FundingFY", 2010),)),
        {**WINDOW_CHART, "pos": (10, 388, 500, 324)},
        _card("Validation Status", "Automated validation checks (reports/validation.md)", (520, 388, 743, 90),
              table="ValidationSummary", font=24.0),
        _textbox(DEFINITIONS, (520, 486, 743, 226)),
    ],
    5: [   # Geography
        _slicer("DimSector", "Sector", "Sector", (10, 58, W4, 64)),
        _slicer("DimFiscalYear", "FYLabel", "Funding year", (327, 58, W4, 64)),
        _slicer("DimSizeBand", "SizeBand", "Size band", (644, 58, W4, 64)),
        _slicer("DimLoanType", "Facility", "Loan type", (961, 58, W4, 64)),
        _bar(("StateRisk", "State"), "State Observed to Expected",
             "Florida, Texas and California run 41–57% above similar loans",
             (10, 128, 1253, 324), color_measure="State Highlight Color", table="StateRisk", kind="clusteredColumnChart",
             tooltips=("State Loans", "State Rate 36m", "State Lower", "State Upper", "State Charge-offs",
                       "State Expected"),
             filters=(_measure_cmp("State Loans", 1000, kind=2, table="StateRisk"),),
             constant=(1.0, "Same as similar loans"), category_width=8),
        _table([("Column", "StateRisk", "State", "State"), ("Measure", "StateRisk", "State Loans", "Loans"),
                ("Measure", "StateRisk", "State Rate 36m", "Rate"),
                ("Measure", "StateRisk", "State Observed to Expected", "O/E"),
                ("Measure", "StateRisk", "State Excess", "Excess")],
               "States with 1,000+ loans, ranked against similar loans", (10, 460, 620, 252),
               sort=("Measure", "StateRisk", "State Observed to Expected", 2),
               filters=(_measure_cmp("State Loans", 1000, kind=2, table="StateRisk"),)),
        _textbox(GEO_NOTE, (640, 460, 623, 252)),
    ],
}
PAGE_VISUALS.update({
    6: [   # Explore
        _slicer("SectorMetric", "Metric", "Compare sectors by", (10, 58, 410, 64), single=True,
                default="Frequency vs similar loans"),
        _bar(("DimSector", "Sector"), "Sector Metric", "Sectors compared", (10, 128, 620, 584),
             color_measure="Sector Metric Color", filters=(_measure_cmp("Rankable", 1),),
             constant=(1.0, "Parity"), margin=40, tooltip_page=TOOLTIP, title_measure=("LoanRisk", "Sector Metric Title")),
        _decomp(("LoanRisk", "Gross Charge-offs"),
                [("DimSector", "Sector"), ("DimSizeBand", "SizeBand"), ("DimLoanType", "Facility"),
                 ("DimProgramGroup", "ProgramGroup"), ("DimFranchise", "FranchiseTag"), ("DimFiscalYear", "FYLabel")],
                "The $917M charged off, by sector: select + to split further",
                (640, 58, 623, 522), open_by=("DimSector", "Sector"), units=1e6),
        _textbox(EXPLORE_HELP, (640, 588, 623, 124)),
    ],
    7: [   # Risk model
        *_kpi_row(MODEL_KPIS, 60),
        _line(("ModelPerformance", "FundingFY"),
              [("Logistic AUC", "Logistic regression"), ("Boosted AUC", "Gradient boosting"),
               ("AUC Without State", "Without state"), ("Baseline Model AUC", "Baseline")],
              f"Out of time the model keeps ranking loans: AUC {FACTS['auc22']:.2f} (FY2022) and "
              f"{FACTS['auc23']:.2f} (FY2023)", (10, 172, 620, 288), table="ModelPerformance", categorical=True,
              tooltips=(("ModelPerformance", "Observed to Model"),),
              styles={"Logistic AUC": {"color": ACCENT, "marker": True, "width": 3},
                      "Boosted AUC": {"color": "#f47230", "line": "dashed", "marker": True},
                      "AUC Without State": {"color": "#6b7280", "line": "dotted"},
                      "Baseline Model AUC": {"color": "#c9ced3"}}),
        _line(("ModelCalibration", "Decile"),
              [("Calibration Observed", "Observed"), ("Calibration Predicted", "Model as fitted"),
               ("Calibration Level Matched", "Level matched")],
              f"Riskier deciles charge off more; FY2022–FY2023 ran {FACTS['gap']:.0%} above the model's level",
              (640, 172, 623, 288), table="ModelCalibration", categorical=True,
              filters=(_in("ModelCalibration", "Model", ["Logistic regression"]),),
              styles={"Calibration Observed": {"color": ACCENT, "marker": True, "width": 3},
                      "Calibration Predicted": {"color": "#f47230", "marker": True},
                      "Calibration Level Matched": {"color": "#6b7280", "line": "dashed"}}),
        _bar(("ModelDrivers", "Feature"), "Feature Importance", "Size and pricing carry most of the ranking power",
             (10, 468, 380, 244), table="ModelDrivers", margin=40,
             filters=(_top_n("ModelDrivers", "Feature", "Feature Importance", 7, measure_table="ModelDrivers"),)),
        _table([("Column", "ModelDrivers", "Feature", "Feature"), ("Column", "ModelDrivers", "Level", "Level"),
                ("Measure", "ModelDrivers", "Odds Ratio", "Odds ratio"),
                ("Measure", "ModelDrivers", "Odds Ratio Interval", "95% CI"),
                ("Measure", "ModelDrivers", "Driver Training Loans", "Loans")],
               "Associations with the odds of a charge-off, against each feature's reference level",
               (400, 468, 560, 244), sort=("Measure", "ModelDrivers", "Odds Ratio", 2),
               filters=(_in("ModelDrivers", "Reference", ["No"]), _column_cmp("ModelDrivers", "TrainingLoans", 500))),
        _textbox(MODEL_NOTE, (970, 468, 293, 244)),
    ],
    8: [   # Forecast
        _line(("ForecastCohorts", "FundingFY"),
              [("Actual Rate", "Actual"), ("Projected Rate", "Projected"), ("Indicative Rate", "Indicative"),
               ("Range Low", "Range low"), ("Range High", "Range high")],
              f"FY2024 loans are on course for about {FACTS['rate'][2024]:.1%} charged off within three years",
              (10, 60, 700, 380), table="ForecastCohorts", categorical=True,
              styles={"Actual Rate": {"color": ACCENT, "marker": True, "width": 3},
                      "Projected Rate": {"color": "#f47230", "line": "dashed", "marker": True, "width": 3},
                      "Indicative Rate": {"color": "#6b7280", "line": "dotted", "marker": True},
                      "Range Low": {"color": "#c9ced3", "line": "dotted"},
                      "Range High": {"color": "#c9ced3", "line": "dotted"}}),
        _line(("ForecastCohorts", "FundingFY"), [("Prime at Funding", "Prime rate at funding")],
              f"Prime rate when each cohort was funded: {FACTS['prime_low']:.2f}% in FY{FACTS['prime_low_fy']}, "
              f"{FACTS['prime_high']:.1f}% in FY{FACTS['prime_high_fy']}", (10, 448, 700, 264),
              table="ForecastCohorts", categorical=True,
              styles={"Prime at Funding": {"color": "#6b7280", "marker": True}}),
        _table([("Column", "ForecastCohorts", "FundingFY", "Cohort"), ("Column", "ForecastCohorts", "Status", "Status"),
                ("Column", "ForecastCohorts", "MethodShort", "Method"),
                ("Measure", "ForecastCohorts", "Forecast Rate", "36-month rate"),
                ("Measure", "ForecastCohorts", "Forecast Range", "Range")],
               "Projections by method, with back-tested ranges", (720, 60, 543, 380),
               sort=("Column", "ForecastCohorts", "FundingFY", 1),
               filters=(_column_cmp("ForecastCohorts", "FundingFY", 2024),
                        _in("ForecastCohorts", "References", ["All earlier cohorts"]))),
        _textbox(FORECAST_NOTE, (720, 448, 543, 264)),
    ],
    9: [   # What-if
        _slicer("WhatIfSector", "Sector", "Sector to change", (10, 58, W4, 64), single=True, default="All sectors"),
        _slicer("LendingChange", "Label", "Change in its lending", (327, 58, W4, 64), single=True, default="No change"),
        _slicer("RateShock", "Label", "Charge-off rate shock", (644, 58, W4, 64), single=True, default="No shock"),
        _slicer("ExpressShift", "Label", "SBA Express and standard loans", (961, 58, W4, 64), single=True,
                default="No shift"),
        *_kpi_row(WHATIF_KPIS, 128, card=73, caption=27),
        _columns("clusteredBarChart", ("DimSector", "Sector"),
                 [("Base Expected Gross Charge-offs", "Base"), ("Scenario Expected Gross Charge-offs", "Scenario")],
                 "Expected gross charge-offs by sector, one year of lending: base and scenario", (10, 234, 840, 478),
                 table="WhatIfBase", margin=40, sort=("Measure", "WhatIfBase", "Scenario Expected Gross Charge-offs", 2),
                 filters=(_in("DimSector", "Sector", SMALL_SECTORS, invert=True),)),
        _textbox(WHATIF_NOTE, (860, 234, 403, 478)),
    ],
    DRILL: [   # Sector detail (drill-through)
        _name_card("Drill Sector", (10, 60, 1113, 48)),
        _back_button((1133, 60, 130, 48)),
        *[_card(m, label, (x, 116, W5, 76), units=u, decimals=d) for x, (m, label, u, d) in zip(X5, DRILL_KPIS)],
        _line(("DimFiscalYear", "FYLabel"), [("Observed to Expected", "Frequency"),
                                             ("Dollars Observed to Expected", "Dollars")],
              "Against similar loans, by funding year (1.00 = the same)", (10, 200, 620, 248)),
        _columns("clusteredColumnChart", ("DimSizeBand", "SizeBand"),
                 [("Rate 36m", "This sector"), ("Benchmark Rate", "Similar loans")],
                 "36-month charge-off rate by loan size, against similar loans", (640, 200, 623, 248)),
        _table([("Column", "DimSubsector", "Subsector", "Subsector"),
                ("Measure", "SubsectorRisk", "Subsector Loans", "Loans"),
                ("Measure", "SubsectorRisk", "Subsector Rate 36m", "Rate"),
                ("Measure", "SubsectorRisk", "Subsector Observed to Expected", "O/E"),
                ("Measure", "SubsectorRisk", "Subsector Excess", "Excess"),
                ("Measure", "SubsectorRisk", "Subsector Gross", "Gross charged off"),
                ("Measure", "SubsectorRisk", "Subsector Dollars Observed to Expected", "Dollar O/E")],
               "Subsectors ranked by excess charge-offs", (10, 456, 1253, 256),
               sort=("Measure", "SubsectorRisk", "Subsector Excess", 2),
               filters=(_measure_cmp("Subsector Loans", 200, kind=2, table="SubsectorRisk"),),
               title_measure=("SubsectorRisk", "Subsector Table Title")),
    ],
    TOOLTIP: [   # Sector trend (report-page tooltip, 320 x 240)
        _name_card("Drill Sector", (6, 4, 308, 34), font=12.0),
        _line(("DimFiscalYear", "FYLabel"), [("Rate 36m", "This sector"), ("Portfolio Rate 36m", "Portfolio")], "",
              (4, 40, 312, 196),
              styles={"Rate 36m": {"color": ACCENT, "marker": True}, "Portfolio Rate 36m": {"color": "#9ca3af",
                                                                                         "line": "dashed"}}),
    ],
})
for _key in PAGE_VISUALS:
    if PAGE_OPTIONS.get(_key, {}).get("type") != "Tooltip":   # the tooltip canvas has no header
        PAGE_VISUALS[_key] = PAGE_VISUALS[_key] + _header(_key)

# How a selection in one visual flows to another (page.json visualInteractions), by visual index.
# On the credit risk page the sector slicer drives only the subsector table; the matrix, the sector
# ranking and the cohort curves always show every sector.
PAGE_INTERACTIONS = {2: [(0, target, "NoFilter") for target in (3, 4, 5)]}


# PBIR (enhanced report format) schema versions; all published before this Power BI Desktop
# build (2.161). Files are checked against these schemas before they are committed.
SCHEMAS = "https://developer.microsoft.com/json-schemas/fabric/item/report/"
PBIR = {
    "definitionProperties": SCHEMAS + "definitionProperties/2.0.0/schema.json",
    "version": SCHEMAS + "definition/versionMetadata/1.0.0/schema.json",
    "report": SCHEMAS + "definition/report/3.3.0/schema.json",
    "pages": SCHEMAS + "definition/pagesMetadata/1.1.0/schema.json",
    "page": SCHEMAS + "definition/page/2.1.0/schema.json",
    "visual": SCHEMAS + "definition/visualContainer/2.13.0/schema.json",
}
BASE_THEME = "CY24SU10"   # a built-in Power BI base theme; its file ships in StaticResources


def _visual_name(page: int, index: int) -> str:
    return hashlib.md5(f"{NAME}-page{page}-visual{index}".encode()).hexdigest()[:20]


def _visual(page: int, index: int, spec: dict) -> tuple[str, dict]:
    """One visual.json in the PBIR format: fields are bound by role in query.queryState."""
    name = _visual_name(page, index)
    x, y, width, height = spec["pos"]
    z = 1000 * (index + 1)
    query_state = {}
    for role, fields in spec["roles"].items():
        projections = []
        for kind, table, field, label in fields:
            projection = {"field": _ref(kind, table, field), "queryRef": f"{table}.{field}", "nativeQueryRef": field}
            if label:
                projection["displayName"] = label
            # "active" marks the shown level of a drillable axis. Only axis-like roles take it: in a
            # table's Values role it would leave every other column as a hidden drill level.
            if kind == "Column" and (role in ("Category", "Rows", "Columns", "Series") or spec["type"] == "slicer"
                                     or (table, field) in spec.get("active", ())):
                projection["active"] = True
            projections.append(projection)
        query_state[role] = {"projections": projections}
    query = {"queryState": query_state}
    if "sort" in spec:
        kind, table, field, direction = spec["sort"]   # direction 1 = ascending, 2 = descending
        query["sortDefinition"] = {"sort": [{"field": _ref(kind, table, field),
                                             "direction": "Ascending" if direction == 1 else "Descending"}],
                                   "isDefaultSort": False}
    visual = {"visualType": spec["type"]}
    if query_state:   # a text box has no data
        visual["query"] = query
    if spec.get("expansion"):   # levels saved as opened, such as a decomposition tree's first split
        visual["expansionStates"] = spec["expansion"]
    if spec.get("objects"):
        visual["objects"] = spec["objects"]
    if spec.get("title"):
        text = ({"expr": _ref("Measure", *spec["title_measure"])} if spec.get("title_measure")
                else _lit(spec["title"]))
        container = {"title": [{"properties": {"show": _lit(True), "text": text, "titleWrap": _lit(True)}}]}
    else:   # cards, slicers, text and buttons: no title bar
        container = {"title": [{"properties": {"show": _lit(False)}}]}
    container.update(spec.get("container", {}))   # background, border and page links set by the builders
    visual["visualContainerObjects"] = container
    visual["drillFilterOtherVisuals"] = True
    doc = {"$schema": PBIR["visual"], "name": name,
           "position": {"x": x, "y": y, "z": z, "height": height, "width": width, "tabOrder": z},
           "visual": visual}
    if spec.get("filters"):
        doc["filterConfig"] = {"filters": [
            {"name": "Filter" + hashlib.md5(f"{name}-filter{i}".encode()).hexdigest()[:16],
             "field": f["expression"], "type": f["type"], "filter": f["filter"], "howCreated": "User",
             **({"objects": f["objects"]} if "objects" in f else {})}
            for i, f in enumerate(spec["filters"])]}
    return name, doc


def quote(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) else "'" + name.replace("'", "''") + "'"


def column_types(csv_name: str) -> dict[str, tuple[str, str]]:
    """Column -> (TMDL dataType, Power Query type) inferred from the CSV."""
    df = pd.read_csv(PROCESSED / csv_name)
    types = {}
    for col, dtype in df.dtypes.items():
        values = df[col].dropna()
        if pd.api.types.is_bool_dtype(dtype):
            types[col] = ("boolean", "type logical")
        elif pd.api.types.is_integer_dtype(dtype) or (
                pd.api.types.is_float_dtype(dtype) and len(values) and (values % 1 == 0).all()
                and not col.endswith("USD") and col not in {"Rate36", "Lower", "Upper", "Expected", "Expected36"}):
            types[col] = ("int64", "Int64.Type")
        elif pd.api.types.is_float_dtype(dtype):
            types[col] = ("decimal", "Currency.Type") if col.endswith("USD") else ("double", "type number")
        else:
            types[col] = ("string", "type text")
    return types


def check(schema: dict[str, dict]) -> None:
    errors = []
    for table, name, expression, *_ in MEASURES:
        for t, c in re.findall(r"(\w+)\[([^\]]+)\]", expression):
            if t not in schema or c not in schema[t]:
                errors.append(f"measure {name}: {t}[{c}] not found")
    for many, mcol, one, ocol in RELATIONSHIPS:
        for t, c in ((many, mcol), (one, ocol)):
            if c not in schema.get(t, {}):
                errors.append(f"relationship {many}.{mcol} -> {one}.{ocol}: {t}.{c} not found")
    for table, _, _, hidden, sort_by in TABLES:
        for c in list(hidden) + list(sort_by) + list(sort_by.values()) + list(VISIBLE.get(table, ())):
            if c not in schema[table]:
                errors.append(f"table {table}: column {c} not found")
    for t, c in DATA_CATEGORY:
        if c not in schema.get(t, {}):
            errors.append(f"data category: {t}[{c}] not found")
    names = [m[1] for m in MEASURES]
    if len({n.lower() for n in names}) != len(names):
        errors.append("duplicate measure names (Power BI names are not case-sensitive)")
    # Power BI refuses a measure named like a column ("a column with the same name already
    # exists"). Names are compared without case, and across all tables, so [Name] is never ambiguous.
    columns = {c.lower(): t for t, cols in schema.items() for c in cols}
    tables = {t.lower() for t in schema}
    for home, name, *_ in MEASURES:
        if name.lower() in columns:
            errors.append(f"measure [{name}] ({home}) has the same name as column {columns[name.lower()]}[{name}]")
        if name.lower() in tables:
            errors.append(f"measure [{name}] ({home}) has the same name as a table")
    # A bare [Name] in a measure must be another measure (Table[Column] is checked above).
    measure_names = {n.lower() for n in names}
    for _, name, expression, *_ in MEASURES:
        for table, ref in re.findall(r"(\w*)\[([^\]]+)\]", expression):
            if not table and ref.lower() not in measure_names:
                errors.append(f"measure {name}: [{ref}] is not a measure")
    errors += check_data(schema)
    errors += check_visuals(schema)
    if errors:
        raise SystemExit("Power BI definition errors:\n  " + "\n  ".join(errors))


def check_data(schema: dict[str, dict]) -> list[str]:
    """Rules Power BI enforces on load or refresh: relationship columns share a data type and the
    one side has unique, non-blank keys; a sort-by column has exactly one sort value per value."""
    data = {t: pd.read_csv(PROCESSED / csv_name, dtype=str, keep_default_na=False) for t, csv_name, *_ in TABLES}
    errors = []
    for many, mcol, one, ocol in RELATIONSHIPS:
        if schema[many][mcol][0] != schema[one][ocol][0]:
            errors.append(f"relationship {many}.{mcol} ({schema[many][mcol][0]}) -> {one}.{ocol} "
                          f"({schema[one][ocol][0]}): data types differ")
        keys = data[one][ocol]
        if keys.duplicated().any() or (keys == "").any():
            errors.append(f"relationship one side {one}.{ocol} has duplicate or blank keys")
        missing = set(data[many][mcol]) - set(keys)
        if missing:
            errors.append(f"relationship {many}.{mcol}: {len(missing)} values missing from {one}.{ocol}")
    for table, _, _, _, sort_by in TABLES:
        for col, by in sort_by.items():
            if (data[table].groupby(col)[by].nunique() > 1).any():
                errors.append(f"table {table}: {col} has more than one {by} value, so it cannot be sorted by it")
    return errors


def check_visuals(schema: dict[str, dict]) -> list[str]:
    """Every field a visual uses must exist in the model (a measure under its home table), and
    visuals must sit inside the canvas without overlapping."""
    home = {m[1]: m[0] for m in MEASURES}
    used = list(_USED)
    for specs in PAGE_VISUALS.values():
        for spec in specs:
            used += [(kind, table, field) for fields in spec["roles"].values() for kind, table, field, _ in fields]
            if "sort" in spec:
                used.append(spec["sort"][:3])
            if "title_measure" in spec:
                used.append(("Measure", *spec["title_measure"]))
    errors = []
    for kind, table, field in sorted(set(used)):
        if kind == "Measure" and home.get(field) != table:
            errors.append(f"visual measure {table}[{field}] not found (home table: {home.get(field)})")
        if kind == "Column" and field not in schema.get(table, {}):
            errors.append(f"visual column {table}[{field}] not found")
    for page, specs in PAGE_VISUALS.items():
        boxes = [spec["pos"] for spec in specs]
        for i, (x, y, w, h) in enumerate(boxes):
            if x < 0 or y < 0 or x + w > 1280 or y + h > 720:
                errors.append(f"page {page} visual {i + 1} is outside the 1280 x 720 canvas")
            for j, (x2, y2, w2, h2) in enumerate(boxes[:i]):
                if x < x2 + w2 and x2 < x + w and y < y2 + h2 and y2 < y + h:
                    errors.append(f"page {page}: visuals {j + 1} and {i + 1} overlap")
    return errors


def write_measures_dax() -> None:
    lines = ["// DAX measures for the SBA credit-risk dashboard. Generated by python/powerbi_project.py.",
             "// In Power BI Desktop: select the home table, then Modeling > New measure, and paste one block at a time.",
             "// Set each measure's format as listed in its 'Format' comment.", ""]
    table = None
    for home, name, expression, fmt, folder, description in MEASURES:
        if home != table:
            table = home
            lines += [f"// ===== Home table: {home} =====", ""]
        lines.append(f"// {description}")
        if fmt:
            lines.append(f"// Format: {fmt}    Display folder: {folder}")
        lines.append(f"{name} =")
        lines += expression.split("\n")
        lines.append("")
    (OUT / "measures.dax").write_text("\n".join(lines), encoding="utf-8")


def _embedded_source(csv_name: str, cols: dict[str, tuple[str, str]]) -> list[str]:
    """Power Query lines that rebuild a table from rows embedded in the model, as Power BI's Enter data does:
    the CSV's rows as JSON, deflated and Base64-encoded, cut into lines. The service can refresh such a
    table with no gateway and no credentials."""
    with (PROCESSED / csv_name).open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    header, data = rows[0], rows[1:]
    if header != list(cols):
        raise SystemExit(f"{csv_name}: columns changed since the schema was read")
    payload = json.dumps([[v if v != "" else None for v in r] for r in data], separators=(",", ":"),
                         ensure_ascii=False).encode("utf-8")
    packer = zlib.compressobj(9, zlib.DEFLATED, -15)   # raw deflate, what Compression.Deflate reads
    packed = base64.b64encode(packer.compress(payload) + packer.flush()).decode("ascii")
    chunks = [packed[i:i + 4000] for i in range(0, len(packed), 4000)] or [""]
    text_type = "let _t = ((type nullable text) meta [Serialized.Text = true]) in type table ["
    text_type += ", ".join(f'#"{c}" = _t' for c in cols) + "]"
    typed = ", ".join(f'{{"{c}", {m}}}' for c, (_, m) in cols.items())
    lines = ["				let", "				    Packed = Text.Combine({"]
    lines += [f'				        "{chunk}"' + ("," if i < len(chunks) - 1 else "") for i, chunk in enumerate(chunks)]
    lines += ["				    }),",
              "				    Rows = Json.Document(Binary.Decompress(Binary.FromText(Packed, BinaryEncoding.Base64), "
              "Compression.Deflate)),",
              f"				    Source = Table.FromRows(Rows, {text_type}),",
              f'				    Typed = Table.TransformColumnTypes(Source, {{{typed}}}, "en-US")',
              "				in", "				    Typed"]
    return lines


def write_semantic_model(schema: dict[str, dict], root: Path | None = None, embedded: bool = False) -> None:
    """Write the TMDL. By default the tables read the CSVs in data/processed through the DataFolder
    parameter (Power BI Desktop); with embedded=True their rows travel inside the model (Power BI service)."""
    root = root or OUT / f"{NAME}.SemanticModel"
    if (root / "definition").exists():   # rewrite the TMDL; keep what Desktop adds (diagramLayout.json, .pbi)
        shutil.rmtree(root / "definition")
    (root / "definition" / "tables").mkdir(parents=True)
    (root / "definition.pbism").write_text(json.dumps({"version": "4.0", "settings": {}}, indent=2), encoding="utf-8")
    (root / "definition" / "database.tmdl").write_text("database\n\tcompatibilityLevel: 1567\n", encoding="utf-8")
    model = ["model Model", "\tculture: en-US", "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
             "\tdiscourageImplicitMeasures", "\tsourceQueryCulture: en-US", ""]
    model += [f"ref table {quote(t[0])}" for t in TABLES]
    (root / "definition" / "model.tmdl").write_text("\n".join(model) + "\n", encoding="utf-8")
    if not embedded:
        (root / "definition" / "expressions.tmdl").write_text(
            f'expression DataFolder = "{DATA_FOLDER}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n'
            "\tannotation PBI_ResultType = Text\n", encoding="utf-8")
    rel = []
    for many, mcol, one, ocol in RELATIONSHIPS:
        rel += [f"relationship {many}_{mcol}_{one}", f"\tfromColumn: {quote(many)}.{quote(mcol)}",
                f"\ttoColumn: {quote(one)}.{quote(ocol)}", ""]
    (root / "definition" / "relationships.tmdl").write_text("\n".join(rel), encoding="utf-8")

    for table, csv_name, description, hidden, sort_by in TABLES:
        cols = schema[table]
        if table in VISIBLE:
            hidden = set(cols) - VISIBLE[table]
        out = [f"/// {description}", f"table {quote(table)}", ""]
        for home, name, expression, fmt, folder, desc in MEASURES:
            if home != table:
                continue
            out.append(f"\t/// {desc}")
            if "\n" in expression:
                out.append(f"\tmeasure {quote(name)} =")
                out += ["\t\t\t" + line for line in expression.split("\n")]
            else:
                out.append(f"\tmeasure {quote(name)} = {expression}")
            if fmt:
                out.append(f"\t\tformatString: {fmt}")
            out += [f"\t\tdisplayFolder: {folder}", ""]
        for col, (dtype, _) in cols.items():
            out.append(f"\tcolumn {quote(col)}")
            out.append(f"\t\tdataType: {dtype}")
            if (table, col) in DATA_CATEGORY:
                out.append(f"\t\tdataCategory: {DATA_CATEGORY[(table, col)]}")
            if col in hidden:
                out.append("\t\tisHidden")
            out.append("\t\tsummarizeBy: none")
            out.append(f"\t\tsourceColumn: {col}")
            if col in sort_by:
                out.append(f"\t\tsortByColumn: {quote(sort_by[col])}")
            out.append("")
        typed = ", ".join(f'{{"{c}", {m}}}' for c, (_, m) in cols.items())
        if embedded:
            out += [f"\tpartition {quote(table)} = m", "\t\tmode: import", "\t\tsource =",
                    *_embedded_source(csv_name, cols), ""]
            (root / "definition" / "tables" / f"{table}.tmdl").write_text("\n".join(out), encoding="utf-8")
            continue
        out += [f"\tpartition {quote(table)} = m", "\t\tmode: import", "\t\tsource =",
                "\t\t\t\tlet",
                f'\t\t\t\t    Source = Csv.Document(File.Contents(DataFolder & "{csv_name}"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),',
                "\t\t\t\t    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),",
                f"\t\t\t\t    Typed = Table.TransformColumnTypes(Promoted, {{{typed}}})",
                "\t\t\t\tin", "\t\t\t\t    Typed", ""]
        (root / "definition" / "tables" / f"{table}.tmdl").write_text("\n".join(out), encoding="utf-8")


def write_service_build(schema: dict[str, dict]) -> Path:
    """The cloud copy of the project for the Power BI service: the same semantic model with its rows embedded,
    and the same report. python/deploy_service.py publishes it; the copy is rebuilt on every run."""
    if SERVICE_BUILD.exists():
        shutil.rmtree(SERVICE_BUILD)
    model = SERVICE_BUILD / f"{NAME}.SemanticModel"
    model.mkdir(parents=True)
    write_semantic_model(schema, model, embedded=True)
    shutil.copytree(OUT / f"{NAME}.Report", SERVICE_BUILD / f"{NAME}.Report", ignore=shutil.ignore_patterns(".pbi"))
    return SERVICE_BUILD


def _page_binding(key: int, opts: dict) -> dict:
    """page.json settings for a drill-through or tooltip page: its use, hidden in view mode, its size, and a
    binding. A drill-through page's field is a page filter, and the binding's parameter points at it by name,
    as Power BI Desktop stores it."""
    name = PAGES[key][0]
    digest = lambda tag: hashlib.md5(f"{NAME}-{name}-{tag}".encode()).hexdigest()   # noqa: E731
    out = {"type": opts["type"], "visibility": "HiddenInViewMode",
           "width": opts.get("width", 1280), "height": opts.get("height", 720)}
    binding = {"name": digest("binding")[:20], "type": opts["type"], "referenceScope": "Default"}
    if "field" in opts:
        table, column = opts["field"]
        field = {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": column}}
        filter_name = "Filter" + digest("filter")[:16]
        out["filterConfig"] = {"filters": [{"name": filter_name, "field": field, "type": "Categorical",
                                            "howCreated": "User"}]}
        binding["parameters"] = [{"name": digest("parameter")[:20], "boundFilter": filter_name, "fieldExpr": field}]
    if opts["type"] == "Tooltip":
        out["displayOption"] = "ActualSize"
    out["pageBinding"] = binding
    return out


def write_parameter_tables() -> None:
    """Small tables that exist only for the report: the sector comparison choices on the Explore page and
    the three what-if levers. Written to data/processed with the other tables the model loads."""
    pd.DataFrame([("Frequency vs similar loans", 1, "Observed ÷ expected charge-offs"),
                  ("Dollars vs similar loans", 2, "Charged-off dollars ÷ dollars similar loans lost"),
                  ("Rate vs portfolio", 3, "36-month rate ÷ portfolio rate"),
                  ("Dollar share vs lending share", 4, "Share of charged-off dollars ÷ share of approvals")],
                 columns=["Metric", "MetricOrder", "Description"]).to_csv(
        PROCESSED / "powerbi_sector_metric.csv", index=False, lineterminator="\n")
    sectors = sorted(pd.read_csv(PROCESSED / "dim_sector.csv").Sector)
    pd.DataFrame({"Sector": ["All sectors", *sectors], "SectorOrder": range(len(sectors) + 1)}).to_csv(
        PROCESSED / "powerbi_whatif_sector.csv", index=False, lineterminator="\n")

    def lever(file: str, column: str, values: list[float], label) -> None:
        values = [round(v, 2) for v in values]
        pd.DataFrame({"Label": [label(v) for v in values], column: values, "Order": range(len(values))}).to_csv(
            PROCESSED / file, index=False, lineterminator="\n")
    signed = lambda v, zero: zero if v == 0 else f"{v:+.0%}".replace("-", "−")   # noqa: E731
    steps = [i / 10 for i in range(-5, 11)]
    lever("powerbi_lending_change.csv", "Change", steps, lambda v: signed(v, "No change"))
    lever("powerbi_rate_shock.csv", "Shock", steps, lambda v: signed(v, "No shock"))
    lever("powerbi_express_shift.csv", "Shift", [i / 4 for i in range(-4, 5)],
          lambda v: "No shift" if v == 0 else (f"Move {v:.0%} of Express to standard" if v > 0
                                               else f"Move {-v:.0%} of standard to Express"))


def _write_json(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_report(pages: list[int]) -> int:
    """Write the report in the PBIR format. The page list, page names and the registered theme are
    brought up to date on every run, keeping anything else Power BI Desktop saved in report.json and
    page.json. The visuals of the pages named in `pages` are replaced; other pages keep theirs."""
    root = OUT / f"{NAME}.Report"
    theme = root / "StaticResources" / "SharedResources" / "BaseThemes" / f"{BASE_THEME}.json"
    if not theme.exists():
        raise SystemExit(f"Base theme missing: {theme.relative_to(ROOT)}. It is Power BI's built-in {BASE_THEME} "
                         "theme, which every saved report carries; restore it from git.")
    legacy = root / "report.json"
    if legacy.exists():   # the earlier legacy-format report; a report folder holds one format only
        legacy.unlink()
    _write_json(root / "definition.pbir", {
        "$schema": PBIR["definitionProperties"], "version": "4.0",
        "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}})
    definition = root / "definition"
    if not (definition / "version.json").exists():
        _write_json(definition / "version.json", {"$schema": PBIR["version"], "version": "2.0.0"})

    # The custom theme (powerbi/theme.json) travels inside the report as a registered resource, on
    # top of the base theme, so the report opens styled with no manual import.
    registered = root / "StaticResources" / "RegisteredResources" / THEME_FILE
    registered.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(OUT / "theme.json", registered)
    at_import = {"visual": "2.13.0", "page": "2.1.0", "report": "3.3.0"}
    report_json = definition / "report.json"
    report = json.loads(report_json.read_text(encoding="utf-8")) if report_json.exists() else {
        "$schema": PBIR["report"],
        "settings": {"useStylableVisualContainerHeader": True, "defaultDrillFilterOtherVisuals": True,
                     "allowChangeFilterTypes": True, "useEnhancedTooltips": True,
                     "useDefaultAggregateDisplayName": True}}
    report["themeCollection"] = {
        "baseTheme": {"name": BASE_THEME, "reportVersionAtImport": at_import, "type": "SharedResources"},
        "customTheme": {"name": THEME_FILE, "reportVersionAtImport": at_import, "type": "RegisteredResources"}}
    packages = [pkg for pkg in report.get("resourcePackages", [])
                if pkg.get("name") not in ("SharedResources", "RegisteredResources")]
    packages = [{"name": "SharedResources", "type": "SharedResources", "items": [
                    {"name": BASE_THEME, "path": f"BaseThemes/{BASE_THEME}.json", "type": "BaseTheme"}]},
                {"name": "RegisteredResources", "type": "RegisteredResources", "items": [
                    {"name": THEME_FILE, "path": THEME_FILE, "type": "CustomTheme"}]}] + packages
    report["resourcePackages"] = packages
    # Desktop adds keys from newer report schemas when it saves; drop those the declared schema does not allow.
    report.pop("linguisticSchemaSyncVersion", None)
    _write_json(report_json, {"$schema": PBIR["report"], **{k: v for k, v in report.items() if k != "$schema"}})

    # Pages: order, the page that opens first (Home) and the tab names shown in the page navigator.
    _write_json(definition / "pages" / "pages.json", {
        "$schema": PBIR["pages"], "pageOrder": [PAGES[key][0] for key in PAGE_ORDER],
        "activePageName": PAGES[PAGE_ORDER[0]][0]})
    for key in PAGE_ORDER:
        page_name, display = PAGES[key][:2]
        page_json = definition / "pages" / page_name / "page.json"
        page_doc = json.loads(page_json.read_text(encoding="utf-8")) if page_json.exists() else {
            "$schema": PBIR["page"], "name": page_name, "displayOption": "FitToPage", "height": 720, "width": 1280}
        page_doc["displayName"] = display
        if key in PAGE_OPTIONS:   # drill-through and tooltip pages
            page_doc.update(_page_binding(key, PAGE_OPTIONS[key]))
        _write_json(page_json, {"$schema": PBIR["page"], "name": page_name, "displayName": display,
                                **{k: v for k, v in page_doc.items() if k not in ("$schema", "name", "displayName")}})
    written = 0
    for page in pages:
        page_dir = definition / "pages" / PAGES[page][0]
        if (page_dir / "visuals").exists():
            shutil.rmtree(page_dir / "visuals")
        for i, spec in enumerate(PAGE_VISUALS[page]):
            name, doc = _visual(page, i, spec)
            _write_json(page_dir / "visuals" / name / "visual.json", doc)
            written += 1
        page_doc = json.loads((page_dir / "page.json").read_text(encoding="utf-8"))
        interactions = [{"source": _visual_name(page, s), "target": _visual_name(page, t), "type": kind}
                        for s, t, kind in PAGE_INTERACTIONS.get(page, [])]
        if interactions:
            page_doc["visualInteractions"] = interactions
        else:
            page_doc.pop("visualInteractions", None)
        _write_json(page_dir / "page.json", page_doc)
    if not (OUT / f"{NAME}.pbip").exists():
        _write_json(OUT / f"{NAME}.pbip", {"version": "1.0", "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
                                           "settings": {"enableAutoRecovery": True}})
    return written


def open_in_desktop() -> list[int]:
    """Process ids of Power BI Desktop windows that have this project open (Windows only).
    Desktop never re-reads a project while it is open, so changes appear only after a reopen."""
    if os.name != "nt":
        return []
    query = ("Get-CimInstance Win32_Process -Filter \"Name='PBIDesktop.exe'\" | "
             "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", query], capture_output=True, text=True,
                             timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    target = str((OUT / f"{NAME}.pbip").resolve()).lower()
    return [int(line.split("\t")[0]) for line in out.splitlines()
            if "\t" in line and target in line.lower() and line.split("\t")[0].isdigit()]


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate the Power BI model and report pages.")
    parser.add_argument("--service-build", action="store_true",
                        help="also write the cloud copy (rows embedded in the model) for python/deploy_service.py")
    parser.add_argument("--pages", type=int, nargs="*", default=[], choices=sorted(PAGE_VISUALS),
                        help="report pages whose visuals to (re)write; other pages are left as they are")
    args = parser.parse_args()
    write_parameter_tables()
    schema = {table: column_types(csv_name) for table, csv_name, *_ in TABLES}
    check(schema)
    OUT.mkdir(exist_ok=True)
    write_measures_dax()
    write_semantic_model(schema)
    written = write_report(args.pages)
    if args.service_build:
        print(f"wrote the cloud copy in {write_service_build(schema).relative_to(ROOT)}")
    print(f"{len(TABLES)} tables, {len(RELATIONSHIPS)} relationships, {len(MEASURES)} measures; "
          f"wrote powerbi/measures.dax and the SemanticModel; report pages written: {args.pages or 'none'} "
          f"({written} visuals)")
    running = open_in_desktop()
    if running:
        print(f"WARNING: Power BI Desktop (process {', '.join(map(str, running))}) has this project open and is "
              "still showing the old version; it never re-reads the files while open. Close it and choose "
              "'Don't save' (saving would overwrite these files), then open the .pbip again and click Refresh.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
