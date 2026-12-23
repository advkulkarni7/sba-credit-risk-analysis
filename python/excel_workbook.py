"""Build the Excel reconciliation workbook (project Phase 7).

Writes reports/sba_reconciliation.xlsx. The LoanRisk reporting table becomes an Excel table
on 'Source Data', and every number on the other sheets is a formula over named ranges of
that table (SUMIFS, COUNTIFS, INDEX/MATCH). The 'Validation' sheet reconciles the Excel
results with the validated SQL pipeline, and leaves cells for the Power BI values.

Colors: blue text = hardcoded inputs (validated SQL values, ranking thresholds);
black = formulas; yellow fill = cells for you to fill in.

Usage, from the project root, after build.py:
    .venv\\Scripts\\python.exe -I python\\excel_workbook.py
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.comments import Comment
from openpyxl.formatting.rule import ColorScaleRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.table import Table, TableStyleInfo

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
OUT = ROOT / "reports" / "sba_reconciliation.xlsx"

FONT = "Arial"
BLUE = "0000FF"
HEADER_FILL = PatternFill("solid", fgColor="F2F2F2")
INPUT_FILL = PatternFill("solid", fgColor="FFFF00")
THIN = Side(style="thin", color="C2C2C2")
COUNT, USD, PCT, RATIO, FY = "#,##0", "$#,##0", "0.00%", "0.00", '"FY"0'
TRANSPORT, ACCOMMODATION = "Transportation and warehousing", "Accommodation and food services"
CONSTRUCTION = "Construction"


def style_header(ws, row: int, ncols: int, start: int = 1) -> None:
    for c in range(start, start + ncols):
        cell = ws.cell(row=row, column=c)
        cell.font = Font(name=FONT, bold=True)
        cell.fill = HEADER_FILL
        cell.border = Border(bottom=THIN)
        cell.alignment = Alignment(wrap_text=True, vertical="bottom")


def title(ws, text: str, subtitle: str) -> None:
    ws["A1"] = text
    ws["A1"].font = Font(name=FONT, bold=True, size=14)
    ws["A2"] = subtitle
    ws["A2"].font = Font(name=FONT, italic=True, color="666666")


def widths(ws, values: dict[str, float]) -> None:
    for col, w in values.items():
        ws.column_dimensions[col].width = w


def tidy_chart(chart) -> None:
    chart.roundedCorners = False
    if chart.legend is not None:
        chart.legend.overlay = False
    if chart.title is not None:
        chart.title.overlay = False
    chart.x_axis.delete = False
    chart.y_axis.delete = False


def validation_result() -> str:
    """The pass count from reports/validation.md, e.g. '241 of 241 checks passed'."""
    match = re.search(r"\*\*(\d+ of \d+ checks passed)", (ROOT / "reports" / "validation.md").read_text(encoding="utf-8"))
    return match.group(1) if match else "all checks passed"


def git_user() -> str:
    """The comment author: the git user name of whoever builds the workbook."""
    try:
        name = subprocess.run(["git", "config", "user.name"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except OSError:
        name = ""
    return name or "SBA credit risk analysis"


def main() -> int:
    lr = pd.read_csv(PROCESSED / "loan_risk.csv")
    sectors = pd.read_csv(PROCESSED / "dim_sector.csv")
    bands = pd.read_csv(PROCESSED / "dim_size_band.csv").sort_values("SizeOrder")
    n = len(lr)
    last = n + 1

    wb = Workbook()
    wb._named_styles["Normal"].font = Font(name=FONT, size=10)

    # ---------------------------------------------------------------- Source Data
    src = wb.active
    src.title = "Source Data"
    src.append(list(lr.columns))
    for row in lr.itertuples(index=False):
        src.append(list(row))
    src.add_table(Table(displayName="LoanRisk", ref=f"A1:{get_column_letter(len(lr.columns))}{last}",
                        tableStyleInfo=TableStyleInfo(name="TableStyleLight1", showRowStripes=True)))
    formats = {"ApprovedUSD": USD, "GuaranteedUSD": USD, "Gross36USD": USD, "Expected36": "0.000",
               "Expected36ExclSector": "0.000"}
    for i, col in enumerate(lr.columns, start=1):
        letter = get_column_letter(i)
        wb.defined_names[f"LR_{col}"] = DefinedName(f"LR_{col}", attr_text=f"'Source Data'!${letter}$2:${letter}${last}")
        if col in formats:
            for r in range(2, last + 1):
                src.cell(row=r, column=i).number_format = formats[col]
        src.column_dimensions[letter].width = max(12, len(col) + 2)
    src.column_dimensions["C"].width = 34
    src.freeze_panes = "A2"

    # ---------------------------------------------------------------- Overview
    ov = wb.create_sheet("Overview", 0)
    title(ov, "SBA 7(a) small-business loan risk: reconciliation workbook",
          "Loans first funded FY2014–FY2023; charge-offs recorded within 36 months of first disbursement. "
          "Every value below is a formula over the 'Source Data' table.")
    style_header(ov, 4, 3)
    ov["A4"], ov["B4"], ov["C4"] = "Measure", "Value", "How it is calculated"
    kpis = [
        ("Eligible loans", "=SUM(LR_LoanCount)", COUNT, "Sum of LoanCount"),
        ("Approved amount ($)", "=SUM(LR_ApprovedUSD)", USD, "Sum of ApprovedUSD"),
        ("SBA-guaranteed share of approvals", "=IFERROR(SUM(LR_GuaranteedUSD)/B6,0)", PCT, "Guaranteed ÷ approved"),
        ("Charge-offs within 36 months", "=SUM(LR_Events36)", COUNT, "Sum of Events36"),
        ("36-month charge-off rate", "=IFERROR(B8/B5,0)", PCT, "Charge-offs ÷ loans (never an average of rates)"),
        ("Gross charged off within 36 months ($)", "=SUM(LR_Gross36USD)", USD, "Guaranteed and unguaranteed balances; not realized loss"),
        ("Gross charged off ÷ approved", "=IFERROR(B10/B6,0)", "0.000%", "Gross ÷ approved"),
        ("Average charged-off balance ($)", "=IFERROR(B10/B8,0)", USD, "Gross ÷ charge-offs"),
        ("Expected charge-offs (peer benchmark)", "=SUM(LR_Expected36)", "#,##0.0", "Loans with the same funding year, size band and loan type"),
        ("Observed ÷ expected, whole portfolio", "=IFERROR(B8/B13,0)", RATIO, "1.00 by construction"),
        ("Highest 36-month rate among rankable sectors", "=INDEX('Industry Analysis'!A8:A27,MATCH(1,'Industry Analysis'!H8:H27,0))", None,
         "INDEX/MATCH on the sector ranking"),
        ("Largest gross charged-off balance", "=INDEX('Industry Analysis'!A8:A27,MATCH(MAX('Industry Analysis'!I8:I27),'Industry Analysis'!I8:I27,0))",
         None, "INDEX/MATCH on the largest gross value"),
        ("Validation", "=Validation!A3", None, "Excel vs the validated SQL pipeline"),
    ]
    for i, (label, formula, fmt, how) in enumerate(kpis, start=5):
        ov.cell(row=i, column=1, value=label)
        cell = ov.cell(row=i, column=2, value=formula)
        if fmt:
            cell.number_format = fmt
        ov.cell(row=i, column=3, value=how).font = Font(name=FONT, color="666666")
    notes = [
        "Colors: blue text = hardcoded input (validated SQL values, thresholds); black = formula; yellow fill = enter a value.",
        "Source: data/processed/loan_risk.csv, built by python/build.py from the SBA 7(a) FOIA release as of 2026-09-30.",
        "To refresh: rerun python/excel_workbook.py after rebuilding the pipeline. To explore: Insert > PivotTable from table LoanRisk.",
    ]
    for i, text in enumerate(notes, start=20):
        ov.cell(row=i, column=1, value=text).font = Font(name=FONT, italic=True, color="666666")
    widths(ov, {"A": 44, "B": 30, "C": 62})

    # ---------------------------------------------------------------- Industry Analysis
    ia = wb.create_sheet("Industry Analysis", 1)
    title(ia, "Industry analysis", "36-month charge-offs by NAICS sector. Rank = order of the 36-month rate among sectors that meet both thresholds.")
    ia["A4"], ia["B4"] = "Minimum loans to rank", 1000
    ia["A5"], ia["B5"] = "Minimum expected charge-offs to rank", 20
    for ref in ("B4", "B5"):
        ia[ref].font = Font(name=FONT, color=BLUE)
        ia[ref].number_format = COUNT
    ia["C4"] = "Display rule from the project plan, not a significance test"
    ia["C4"].font = Font(name=FONT, italic=True, color="666666")
    headers = ["Sector", "Loans", "Charge-offs 36m", "36-month rate", "Expected charge-offs", "Observed ÷ expected",
               "Rankable", "Rate rank", "Gross charged off ($)", "Share of gross", "Approved ($)", "Share of approvals",
               "Concentration index"]
    for c, h in enumerate(headers, start=1):
        ia.cell(row=7, column=c, value=h)
    style_header(ia, 7, len(headers))
    first, end = 8, 8 + len(sectors) - 1
    for i, sector in enumerate(sectors.Sector, start=first):
        r = i
        ia.cell(row=r, column=1, value=sector)
        cells = {
            2: (f"=SUMIFS(LR_LoanCount,LR_Sector,$A{r})", COUNT),
            3: (f"=SUMIFS(LR_Events36,LR_Sector,$A{r})", COUNT),
            4: (f"=IFERROR(C{r}/B{r},0)", PCT),
            5: (f"=SUMIFS(LR_Expected36,LR_Sector,$A{r})", "#,##0.0"),
            6: (f"=IFERROR(C{r}/E{r},0)", RATIO),
            7: (f'=IF(AND(B{r}>=$B$4,E{r}>=$B$5),"Yes","No")', None),
            8: (f'=IF(G{r}="Yes",COUNTIFS($G${first}:$G${end},"Yes",$D${first}:$D${end},">"&D{r})+1,"")', "0"),
            9: (f"=SUMIFS(LR_Gross36USD,LR_Sector,$A{r})", USD),
            10: (f"=IFERROR(I{r}/SUM($I${first}:$I${end}),0)", "0.0%"),
            11: (f"=SUMIFS(LR_ApprovedUSD,LR_Sector,$A{r})", USD),
            12: (f"=IFERROR(K{r}/SUM($K${first}:$K${end}),0)", "0.0%"),
            13: (f"=IFERROR(J{r}/L{r},0)", RATIO),
        }
        for c, (formula, fmt) in cells.items():
            cell = ia.cell(row=r, column=c, value=formula)
            if fmt:
                cell.number_format = fmt
    tot = end + 1
    ia.cell(row=tot, column=1, value="All sectors").font = Font(name=FONT, bold=True)
    for c, (formula, fmt) in {2: (f"=SUM(B{first}:B{end})", COUNT), 3: (f"=SUM(C{first}:C{end})", COUNT),
                              4: (f"=IFERROR(C{tot}/B{tot},0)", PCT), 5: (f"=SUM(E{first}:E{end})", "#,##0.0"),
                              6: (f"=IFERROR(C{tot}/E{tot},0)", RATIO), 9: (f"=SUM(I{first}:I{end})", USD),
                              10: (f"=SUM(J{first}:J{end})", "0.0%"), 11: (f"=SUM(K{first}:K{end})", USD),
                              12: (f"=SUM(L{first}:L{end})", "0.0%")}.items():
        cell = ia.cell(row=tot, column=c, value=formula)
        cell.number_format = fmt
        cell.font = Font(name=FONT, bold=True)
        cell.border = Border(top=THIN)
    ia.conditional_formatting.add(f"F{first}:F{end}", ColorScaleRule(
        start_type="num", start_value=0.4, start_color="257DE0", mid_type="num", mid_value=1, mid_color="EFEFEF",
        end_type="num", end_value=1.6, end_color="EC4647"))
    ia.conditional_formatting.add(f"A{first}:M{end}", FormulaRule(
        formula=[f'OR($A{first}="{TRANSPORT}",$A{first}="{CONSTRUCTION}")'], font=Font(name=FONT, bold=True)))
    ia["A30"] = ("Bold rows: the frequency review sector (transportation, decision D-016) and the balance review "
                 "sector (construction, decision D-017).")
    ia["A30"].font = Font(name=FONT, italic=True, color="666666")
    widths(ia, {"A": 36, **{get_column_letter(c): 15 for c in range(2, 14)}})
    ia.freeze_panes = "B8"
    chart = BarChart()
    chart.type = "bar"
    chart.title = "36-month charge-off rate by sector"
    chart.y_axis.title = "36-month rate"
    chart.y_axis.numFmt = "0.0%"
    chart.add_data(Reference(ia, min_col=4, min_row=7, max_row=end), titles_from_data=True)
    chart.set_categories(Reference(ia, min_col=1, min_row=first, max_row=end))
    chart.series[0].graphicalProperties.solidFill = "257DE0"
    chart.series[0].graphicalProperties.line.noFill = True
    chart.legend = None
    chart.height, chart.width = 11, 18
    tidy_chart(chart)
    ia.add_chart(chart, "O7")

    # ---------------------------------------------------------------- Annual Analysis
    an = wb.create_sheet("Annual Analysis", 2)
    title(an, "Annual analysis", "Funding cohorts with equal follow-up. 48-month rates exist only for cohorts funded by "
          "FY2022, so they reflect follow-up that has actually happened.")
    headers = ["Funding FY", "Loans", "Charge-offs 12m", "Charge-offs 24m", "Charge-offs 36m", "12-month rate",
               "24-month rate", "36-month rate", "Change vs prior FY (points)", "Status-only rate", "48-month rate",
               "Gross charged off ($)"]
    for c, h in enumerate(headers, start=1):
        an.cell(row=4, column=c, value=h)
    style_header(an, 4, len(headers))
    years = list(range(2014, 2024))
    for i, fy in enumerate(years, start=5):
        r = i
        an.cell(row=r, column=1, value=fy).number_format = FY
        an.cell(row=r, column=1).font = Font(name=FONT, color=BLUE)
        cells = {
            2: (f"=SUMIFS(LR_LoanCount,LR_FundingFY,$A{r})", COUNT),
            3: (f"=SUMIFS(LR_Events12,LR_FundingFY,$A{r})", COUNT),
            4: (f"=SUMIFS(LR_Events24,LR_FundingFY,$A{r})", COUNT),
            5: (f"=SUMIFS(LR_Events36,LR_FundingFY,$A{r})", COUNT),
            6: (f"=IFERROR(C{r}/$B{r},0)", PCT),
            7: (f"=IFERROR(D{r}/$B{r},0)", PCT),
            8: (f"=IFERROR(E{r}/$B{r},0)", PCT),
            9: (f'=IF(ROW()=5,"",(H{r}-H{r - 1})*100)' if r > 5 else '=""', "+0.00;-0.00;0.00"),
            10: (f"=IFERROR(SUMIFS(LR_EverChargedOff,LR_FundingFY,$A{r})/$B{r},0)", PCT),
            11: (f'=IF(SUMIFS(LR_Loans48,LR_FundingFY,$A{r})=0,"not yet observed",'
                 f'SUMIFS(LR_Events48,LR_FundingFY,$A{r})/SUMIFS(LR_Loans48,LR_FundingFY,$A{r}))', PCT),
            12: (f"=SUMIFS(LR_Gross36USD,LR_FundingFY,$A{r})", USD),
        }
        for c, (formula, fmt) in cells.items():
            cell = an.cell(row=r, column=c, value=formula)
            cell.number_format = fmt
    widths(an, {"A": 12, **{get_column_letter(c): 15 for c in range(2, 13)}})
    an.freeze_panes = "B5"
    line = LineChart()
    line.title = "36-month vs status-only charge-off rate by funding year"
    line.y_axis.title = "Charge-off rate"
    line.y_axis.numFmt = "0%"
    line.add_data(Reference(an, min_col=8, min_row=4, max_row=4 + len(years)), titles_from_data=True)
    line.add_data(Reference(an, min_col=10, min_row=4, max_row=4 + len(years)), titles_from_data=True)
    line.set_categories(Reference(an, min_col=1, min_row=5, max_row=4 + len(years)))
    for s, color in zip(line.series, ("257DE0", "F47230")):
        s.graphicalProperties.line.solidFill = color
        s.graphicalProperties.line.width = 22000
        s.smooth = False
    line.height, line.width = 9, 18
    tidy_chart(line)
    an.add_chart(line, "A18")

    # ---------------------------------------------------------------- Loan Size
    ls = wb.create_sheet("Loan Size", 3)
    title(ls, "Loan size and loan type", "Raw rates. robustness.md compares sizes within program groups.")
    headers = ["Size band", "Loans", "Charge-offs 36m", "36-month rate", "Loans with 48 months", "Charge-offs 48m",
               "48-month rate", "Gross charged off ($)", "Average charged-off balance ($)", "Revolving: 36-month rate",
               "Term: 36-month rate"]
    for c, h in enumerate(headers, start=1):
        ls.cell(row=4, column=c, value=h)
    style_header(ls, 4, len(headers))
    for i, band in enumerate(bands.SizeBand, start=5):
        r = i
        ls.cell(row=r, column=1, value=band)
        rev = f'IFERROR(SUMIFS(LR_Events36,LR_SizeBand,$A{r},LR_Facility,"{{f}}")/SUMIFS(LR_LoanCount,LR_SizeBand,$A{r},LR_Facility,"{{f}}"),0)'
        cells = {
            2: (f"=SUMIFS(LR_LoanCount,LR_SizeBand,$A{r})", COUNT),
            3: (f"=SUMIFS(LR_Events36,LR_SizeBand,$A{r})", COUNT),
            4: (f"=IFERROR(C{r}/B{r},0)", PCT),
            5: (f"=SUMIFS(LR_Loans48,LR_SizeBand,$A{r})", COUNT),
            6: (f"=SUMIFS(LR_Events48,LR_SizeBand,$A{r})", COUNT),
            7: (f"=IFERROR(F{r}/E{r},0)", PCT),
            8: (f"=SUMIFS(LR_Gross36USD,LR_SizeBand,$A{r})", USD),
            9: (f"=IFERROR(H{r}/C{r},0)", USD),
            10: ("=" + rev.format(f="Revolver"), PCT),
            11: ("=" + rev.format(f="Term"), PCT),
        }
        for c, (formula, fmt) in cells.items():
            ls.cell(row=r, column=c, value=formula).number_format = fmt
    ls["A12"] = "Program mix of each loan type"
    ls["A12"].font = Font(name=FONT, bold=True)
    for c, h in enumerate(["Program group", "Revolving lines", "Share of revolving", "Term loans", "Share of term"], start=1):
        ls.cell(row=13, column=c, value=h)
    style_header(ls, 13, 5)
    groups = pd.read_csv(PROCESSED / "dim_program_group.csv").sort_values("GroupOrder").ProgramGroup
    g_first, g_last = 14, 14 + len(groups) - 1
    for i, group in enumerate(groups, start=g_first):
        ls.cell(row=i, column=1, value=group)
        ls.cell(row=i, column=2, value=f'=SUMIFS(LR_LoanCount,LR_Facility,"Revolver",LR_ProgramGroup,$A{i})').number_format = COUNT
        ls.cell(row=i, column=3, value=f"=IFERROR(B{i}/SUM($B${g_first}:$B${g_last}),0)").number_format = "0.00%"
        ls.cell(row=i, column=4, value=f'=SUMIFS(LR_LoanCount,LR_Facility,"Term",LR_ProgramGroup,$A{i})').number_format = COUNT
        ls.cell(row=i, column=5, value=f"=IFERROR(D{i}/SUM($D${g_first}:$D${g_last}),0)").number_format = "0.00%"
    widths(ls, {"A": 28, **{get_column_letter(c): 16 for c in range(2, 12)}})

    # ---------------------------------------------------------------- Validation
    va = wb.create_sheet("Validation", 4)
    title(va, "Validation: Excel vs the SQL pipeline (and Power BI)", "")
    checks = [  # metric, validated SQL value, Excel formula, tolerance, number format, source check
        ("Eligible loans", 490984, "=SUM(LR_LoanCount)", 0, COUNT, "validation.md B16"),
        ("Approved amount ($)", 224756951543.00, "=SUM(LR_ApprovedUSD)", 0.01, USD, "validation.md C14"),
        ("SBA-guaranteed amount ($)", 168364237826.87, "=SUM(LR_GuaranteedUSD)", 0.01, USD, "validation.md C15"),
        ("Charge-offs within 12 months", 373, "=SUM(LR_Events12)", 0, COUNT, "validation.md D01"),
        ("Charge-offs within 24 months", 3426, "=SUM(LR_Events24)", 0, COUNT, "validation.md D02"),
        ("Charge-offs within 36 months", 8775, "=SUM(LR_Events36)", 0, COUNT, "validation.md D03"),
        ("36-month charge-off rate", 8775 / 490984, "=SUM(LR_Events36)/SUM(LR_LoanCount)", 1e-9, "0.0000%", "8,775 ÷ 490,984"),
        ("Gross charged off within 36 months ($)", 917295439.61, "=SUM(LR_Gross36USD)", 0.01, USD, "validation.md D05"),
        ("Expected charge-offs (sum of peer rates)", 8775, "=SUM(LR_Expected36)", 1e-6, "#,##0.000", "validation.md R05"),
        ("Loans with 48 months of follow-up (FY2014–FY2022)", 442449, "=SUM(LR_Loans48)", 0, COUNT, "validation.md R31"),
        ("Transportation: loans", 30627, f'=SUMIFS(LR_LoanCount,LR_Sector,"{TRANSPORT}")', 0, COUNT, "validation.md E03"),
        ("Transportation: charge-offs within 36 months", 1003, f'=SUMIFS(LR_Events36,LR_Sector,"{TRANSPORT}")', 0, COUNT, "validation.md E04"),
        ("Transportation: expected charge-offs", 713.0095792257132, f'=SUMIFS(LR_Expected36,LR_Sector,"{TRANSPORT}")', 1e-6, "#,##0.000", "validation.md E05"),
        ("Accommodation and food: gross charged off ($)", 145635121.41, f'=SUMIFS(LR_Gross36USD,LR_Sector,"{ACCOMMODATION}")', 0.01, USD, "findings.md section 5"),
        ("Revolving lines: loans", 141979, '=SUMIFS(LR_LoanCount,LR_Facility,"Revolver")', 0, COUNT, "validation.md C16"),
        ("Revolving lines: charge-offs within 36 months", 3633, '=SUMIFS(LR_Events36,LR_Facility,"Revolver")', 0, COUNT, "validation.md F16"),
        ("FY2014: 36-month rate", 671 / 45332, "=SUMIFS(LR_Events36,LR_FundingFY,2014)/SUMIFS(LR_LoanCount,LR_FundingFY,2014)", 1e-9, "0.0000%", "671 ÷ 45,332"),
        ("FY2023: 36-month rate", 1437 / 48535, "=SUMIFS(LR_Events36,LR_FundingFY,2023)/SUMIFS(LR_LoanCount,LR_FundingFY,2023)", 1e-9, "0.0000%", "1,437 ÷ 48,535"),
        ("Franchise-tagged loans", 57470, '=SUMIFS(LR_LoanCount,LR_FranchiseTag,"Tag present")', 0, COUNT, "validation.md C21"),
        ("SBA Express share of revolving lines", 137445 / 141979,
         '=SUMIFS(LR_LoanCount,LR_Facility,"Revolver",LR_ProgramGroup,"SBA Express")/SUMIFS(LR_LoanCount,LR_Facility,"Revolver")',
         1e-9, "0.00%", "findings.md section 6"),
    ]
    headers = ["Metric", "SQL pipeline (validated)", "Excel (formula)", "Difference", "Tolerance", "Excel result",
               "Power BI (enter value)", "Power BI difference", "Power BI result", "Source of SQL value"]
    for c, h in enumerate(headers, start=1):
        va.cell(row=5, column=c, value=h)
    style_header(va, 5, len(headers))
    v_first = 6
    v_last = v_first + len(checks) - 1
    for i, (metric, sql_value, formula, tol, fmt, source) in enumerate(checks, start=v_first):
        va.cell(row=i, column=1, value=metric)
        b = va.cell(row=i, column=2, value=sql_value)
        b.font, b.number_format = Font(name=FONT, color=BLUE), fmt
        va.cell(row=i, column=3, value=formula).number_format = fmt
        va.cell(row=i, column=4, value=f"=C{i}-B{i}").number_format = "0.000000"
        e = va.cell(row=i, column=5, value=tol)
        e.font, e.number_format = Font(name=FONT, color=BLUE), "0.0E+00"
        va.cell(row=i, column=6, value=f'=IF(ABS(D{i})<=E{i},"Match","Check")')
        g = va.cell(row=i, column=7)
        g.fill, g.number_format = INPUT_FILL, fmt
        va.cell(row=i, column=8, value=f'=IF(G{i}="","",G{i}-B{i})').number_format = "0.000000"
        va.cell(row=i, column=9, value=f'=IF(G{i}="","",IF(ABS(H{i})<=MAX(E{i},0.00005*ABS(B{i})),"Match","Check"))')
        va.cell(row=i, column=10, value=source).font = Font(name=FONT, color="666666")
    va["A3"] = (f'=COUNTIF(F{v_first}:F{v_last},"Match")&" of {len(checks)} Excel values match the SQL pipeline; "'
                f'&COUNTIF(I{v_first}:I{v_last},"Match")&" of {len(checks)} Power BI values entered and matching"')
    va["A3"].font = Font(name=FONT, bold=True)
    va["B4"].comment = Comment(f"Hardcoded from the validated SQL pipeline (reports/validation.md: {validation_result()}). "
                               "Column J names the check.", git_user())
    va["G4"] = "Yellow: type the value Power BI shows (BUILD_GUIDE.md part D). Rates as decimals, e.g. 0.0179."
    va["G4"].font = Font(name=FONT, italic=True, color="666666")
    for col, rule_text, color in (("F", "Match", "C6EFCE"), ("F", "Check", "FFC7CE"), ("I", "Match", "C6EFCE"), ("I", "Check", "FFC7CE")):
        va.conditional_formatting.add(f"{col}{v_first}:{col}{v_last}", FormulaRule(
            formula=[f'{col}{v_first}="{rule_text}"'], fill=PatternFill("solid", fgColor=color)))
    widths(va, {"A": 48, "B": 22, "C": 22, "D": 14, "E": 11, "F": 13, "G": 22, "H": 18, "I": 15, "J": 26})
    va.freeze_panes = "B6"

    # ---------------------------------------------------------------- Data Dictionary
    dd = wb.create_sheet("Data Dictionary", 5)
    title(dd, "Data dictionary", "Columns of the LoanRisk table and the measures used in this workbook")
    rows = [
        ("FundingFY", "Federal fiscal year of first disbursement (October–September)."),
        ("SectorCode / Sector", "Two-digit NAICS sector (31-33, 44-45 and 48-49 span several codes) and its short name."),
        ("SizeOrder / SizeBand", "Approved-amount band: up to $50K; $50K–$150K; $150K–$350K; $350K–$1M; above $1M (upper bounds inclusive)."),
        ("Facility", "Revolver (revolving line of credit) or Term."),
        ("FranchiseTag", "Tag present when a franchise code or name is recorded."),
        ("ProgramGroup", "Five groups of the 30 SBA processing methods (decision D-014)."),
        ("LoanCount", "Eligible loans in the cell."),
        ("ApprovedUSD / GuaranteedUSD", "Approved and SBA-guaranteed amounts, in dollars."),
        ("Events12 / Events24 / Events36", "Loans with a recorded SBA charge-off within 12, 24 or 36 months of first disbursement."),
        ("Gross36USD", "Gross balance charged off within 36 months (guaranteed and unguaranteed portions; not a realized loss)."),
        ("Expected36", "Sum of peer rates: what the cell's loans would charge off at the 36-month rate of loans with the same funding FY, size band and loan type."),
        ("Expected36ExclSector", "The same benchmark with the loan's own sector left out of its peer cells."),
        ("EverChargedOff", "Charged off at any time before the snapshot (unequal follow-up: contrast only)."),
        ("Loans48 / Events48", "Loans funded by 2022-09-30 (48 months observed) and their charge-offs within 48 months."),
        ("ExpectedGross36USD", "Gross charged off within 36 months if each loan lost what loans with the same funding FY, size band and loan type lose per approved dollar (decision D-017). Gross36USD ÷ ExpectedGross36USD is the dollar observed ÷ expected."),
        ("36-month rate", "Sum of Events36 ÷ sum of LoanCount, recomputed at every level. Never average pre-computed rates."),
        ("Observed ÷ expected", "Charge-offs ÷ expected charge-offs. 1.00 = as often as similar loans; 1.40 = 40% more often."),
        ("Concentration index", "Share of gross charge-offs ÷ share of approvals. Above 1 = more charged off than its share of lending."),
        ("Rankable", "At least 1,000 loans and 20 expected charge-offs (thresholds on 'Industry Analysis')."),
    ]
    style_header(dd, 4, 2)
    dd["A4"], dd["B4"] = "Column or measure", "Definition"
    for i, (name, text) in enumerate(rows, start=5):
        dd.cell(row=i, column=1, value=name).font = Font(name=FONT, bold=True)
        dd.cell(row=i, column=2, value=text).alignment = Alignment(wrap_text=True, vertical="top")
    widths(dd, {"A": 32, "B": 110})

    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)
    print(f"wrote {OUT.relative_to(ROOT)}: {n:,} source rows, {len(checks)} reconciliation checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
