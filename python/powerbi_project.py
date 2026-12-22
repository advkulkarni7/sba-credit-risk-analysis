"""Generate the Power BI artifacts from one definition (project Phase 6).

Writes
    powerbi/measures.dax                              every DAX measure, ready to paste
    powerbi/SBA_Credit_Risk.pbip                      an attempted Power BI Project:
    powerbi/SBA_Credit_Risk.SemanticModel/            tables, relationships and measures in TMDL
    powerbi/SBA_Credit_Risk.Report/                   four empty report pages

The project has not been opened in Power BI Desktop (that is not possible from this
environment). powerbi/BUILD_GUIDE.md describes a manual route that needs only the CSVs and
measures.dax. Before writing anything, this script checks that every column referenced by a
measure, relationship or sort setting exists in the CSV it comes from.

Usage, from the project root, after build.py and robustness.py:
    .venv\\Scripts\\python.exe -I python\\powerbi_project.py
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
OUT = ROOT / "powerbi"
NAME = "SBA_Credit_Risk"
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
]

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
    ("LoanRisk", "Portfolio Rate 36m", "CALCULATE ( [Rate 36m], ALLSELECTED ( DimSector ) )", "0.00%", "Charge-offs",
     "36-month rate across all sectors in the current filter; use as a reference line."),
    ("LoanRisk", "Gross Charge-offs", "SUM ( LoanRisk[Gross36USD] )", "\\$#,0", "Dollars",
     "Gross balance charged off within 36 months (guaranteed and unguaranteed; not realized loss)."),
    ("LoanRisk", "Gross to Approved", "DIVIDE ( [Gross Charge-offs], [Approved] )", "0.000%", "Dollars", "Gross charged off per dollar approved."),
    ("LoanRisk", "Average Charged Balance", "DIVIDE ( [Gross Charge-offs], [Charge-offs 36m] )", "\\$#,0", "Dollars",
     "Average gross balance per 36-month charge-off."),
    ("LoanRisk", "Share of Gross", "DIVIDE ( [Gross Charge-offs], CALCULATE ( [Gross Charge-offs], ALLSELECTED ( DimSector ) ) )",
     "0.0%", "Dollars", "Sector share of gross charge-offs in the current filter."),
    ("LoanRisk", "Share of Approvals", "DIVIDE ( [Approved], CALCULATE ( [Approved], ALLSELECTED ( DimSector ) ) )",
     "0.0%", "Dollars", "Sector share of approvals in the current filter."),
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
    ("AdjustedRates", "Adjusted Rate",
     "IF (\n    HASONEVALUE ( AdjustedRates[Comparison] ) && HASONEVALUE ( AdjustedRates[LoanType] ),\n    SUM ( AdjustedRates[Rate36] )\n)",
     "0.00%", "Phase 5", "36-month rate for one comparison and loan type."),
    ("WindowSensitivity", "Window Rate", "DIVIDE ( SUM ( WindowSensitivity[ChargeOffs] ), SUM ( WindowSensitivity[LoanCount] ) )",
     "0.00%", "Phase 5", "Charge-off rate within the selected window (FY2014-FY2022 cohorts)."),
    ("WindowSensitivity", "Window Observed to Expected",
     "DIVIDE ( SUM ( WindowSensitivity[ChargeOffs] ), SUM ( WindowSensitivity[Expected] ) )", "0.00", "Phase 5",
     "Observed to expected within the selected window."),
    ("DateConventions", "Share Dated First of Month", "DIVIDE ( SUM ( DateConventions[FirstOfMonth] ), SUM ( DateConventions[Loans] ) )",
     "0.0%", "Data quality", "Share of first-disbursement dates on the 1st of a month."),
    ("DateConventions", "Share Dated Month-end", "DIVIDE ( SUM ( DateConventions[MonthEnd] ), SUM ( DateConventions[Loans] ) )",
     "0.0%", "Data quality", "Share of first-disbursement dates on the last day of a month."),
    ("Audit", "Records", "SUM ( Audit[Records] )", "#,0", "Data quality", "Records removed by each eligibility rule."),
    ("ValidationSummary", "Checks Passed", "SUM ( ValidationSummary[Passed] )", "#,0", "Data quality", "Validation checks passed."),
    ("ValidationSummary", "Checks Total", "SUM ( ValidationSummary[Checks] )", "#,0", "Data quality", "Validation checks run."),
    ("ValidationSummary", "Validation Status",
     "FORMAT ( [Checks Passed], \"#,0\" ) & \" of \" & FORMAT ( [Checks Total], \"#,0\" ) & \" checks pass\"", None,
     "Data quality", "Card text for the methodology page."),
]

PAGES = ["Executive overview", "Credit risk and cohorts", "Loan type, size and program", "Methodology and data quality"]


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
        for c in list(hidden) + list(sort_by) + list(sort_by.values()):
            if c not in schema[table]:
                errors.append(f"table {table}: column {c} not found")
    names = [m[1] for m in MEASURES]
    if len(names) != len(set(names)):
        errors.append("duplicate measure names")
    if errors:
        raise SystemExit("Power BI definition errors:\n  " + "\n  ".join(errors))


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


def write_semantic_model(schema: dict[str, dict]) -> None:
    root = OUT / f"{NAME}.SemanticModel"
    if root.exists():
        shutil.rmtree(root)
    (root / "definition" / "tables").mkdir(parents=True)
    (root / "definition.pbism").write_text(json.dumps({"version": "4.0", "settings": {}}, indent=2), encoding="utf-8")
    (root / "definition" / "database.tmdl").write_text("database\n\tcompatibilityLevel: 1567\n", encoding="utf-8")
    model = ["model Model", "\tculture: en-US", "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
             "\tdiscourageImplicitMeasures", "\tsourceQueryCulture: en-US", ""]
    model += [f"ref table {quote(t[0])}" for t in TABLES]
    (root / "definition" / "model.tmdl").write_text("\n".join(model) + "\n", encoding="utf-8")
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
            if col in hidden:
                out.append("\t\tisHidden")
            out.append("\t\tsummarizeBy: none")
            out.append(f"\t\tsourceColumn: {col}")
            if col in sort_by:
                out.append(f"\t\tsortByColumn: {quote(sort_by[col])}")
            out.append("")
        typed = ", ".join(f'{{"{c}", {m}}}' for c, (_, m) in cols.items())
        out += [f"\tpartition {quote(table)} = m", "\t\tmode: import", "\t\tsource =",
                "\t\t\t\tlet",
                f'\t\t\t\t    Source = Csv.Document(File.Contents(DataFolder & "{csv_name}"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),',
                "\t\t\t\t    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),",
                f"\t\t\t\t    Typed = Table.TransformColumnTypes(Promoted, {{{typed}}})",
                "\t\t\t\tin", "\t\t\t\t    Typed", ""]
        (root / "definition" / "tables" / f"{table}.tmdl").write_text("\n".join(out), encoding="utf-8")


def write_report() -> None:
    root = OUT / f"{NAME}.Report"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    (root / "definition.pbir").write_text(json.dumps(
        {"version": "4.0", "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}}, indent=2), encoding="utf-8")
    sections = [{"config": "{}", "displayName": page, "displayOption": 1, "filters": "[]", "height": 720.0,
                 "name": f"ReportSection{i + 1}", "ordinal": i, "visualContainers": [], "width": 1280.0}
                for i, page in enumerate(PAGES)]
    report = {"config": json.dumps({"version": "5.55", "activeSectionIndex": 0}), "layoutOptimization": 0,
              "resourcePackages": [], "sections": sections}
    (root / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (OUT / f"{NAME}.pbip").write_text(json.dumps(
        {"version": "1.0", "artifacts": [{"report": {"path": f"{NAME}.Report"}}], "settings": {"enableAutoRecovery": True}},
        indent=2), encoding="utf-8")


def main() -> int:
    schema = {table: column_types(csv_name) for table, csv_name, *_ in TABLES}
    check(schema)
    OUT.mkdir(exist_ok=True)
    write_measures_dax()
    write_semantic_model(schema)
    write_report()
    print(f"{len(TABLES)} tables, {len(RELATIONSHIPS)} relationships, {len(MEASURES)} measures; "
          f"wrote powerbi/measures.dax and powerbi/{NAME}.pbip (+ SemanticModel, Report)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
