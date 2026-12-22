"""Phase 4: run the analysis queries, add confidence intervals, draw charts and write the findings.

Runs every SQL file in sql/queries/ against database/risk.sqlite and saves each result to
reports/analysis/<query>.csv. It adds 95% intervals: Wilson for rates, exact Poisson for
observed/expected ratios. It then checks the results against the validated totals, draws
the charts in images/ and writes reports/findings.md.

Usage, from the project root, after build.py:
    .venv\\Scripts\\python.exe -I python\\analyze.py
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))  # project modules (also under -I)
import charts  # noqa: E402
from common import (ANALYSIS, IMAGES, REPORTS, ROOT, connect, md_table, num, pct,  # noqa: E402
                    poisson_ratio_ci, ratio, usd_b, usd_m, wilson)

QUERIES = ROOT / "sql" / "queries"
FINDINGS = REPORTS / "findings.md"
TRANSPORT = "Transportation and warehousing"
ACCOMMODATION = "Accommodation and food services"


def run_queries(db) -> dict[str, pd.DataFrame]:
    return {p.stem: pd.read_sql_query(p.read_text(encoding="utf-8"), db) for p in sorted(QUERIES.glob("q*.sql"))}


def add_intervals(q: dict[str, pd.DataFrame]) -> None:
    def rate_ci(df: pd.DataFrame) -> None:
        ci = [wilson(e, n) for e, n in zip(df.chargeoffs_36m, df.loans)]
        df["rate_low"], df["rate_high"] = [c[0] for c in ci], [c[1] for c in ci]

    def oe_ci(df: pd.DataFrame) -> None:
        ci = [poisson_ratio_ci(o, e) for o, e in zip(df.chargeoffs_36m, df.expected_36m)]
        df["oe_low"], df["oe_high"] = [c[0] for c in ci], [c[1] for c in ci]

    for name in ("q02_funding_cohorts", "q07_loan_size"):
        rate_ci(q[name])
    for name in ("q03_sector_frequency", "q06_subsectors", "q09_franchise", "q10_states"):
        rate_ci(q[name])
        oe_ci(q[name])


def reconcile(q: dict[str, pd.DataFrame]) -> int:
    """Every analysis table must add back to the validated totals."""
    k = q["q01_portfolio_kpis"].iloc[0]
    checks = {
        "portfolio loans": (k.loans, 490_984),
        "portfolio 36-month charge-offs": (k.chargeoffs_36m, 8_775),
        "portfolio gross (USD)": (round(k.gross_36m_usd, 2), 917_295_439.61),
        "cohort loans": (q["q02_funding_cohorts"].loans.sum(), 490_984),
        "cohort charge-offs": (q["q02_funding_cohorts"].chargeoffs_36m.sum(), 8_775),
        "cohort 48-month loans": (q["q02_funding_cohorts"].loans_48m.sum(), 442_449),
        "sector loans": (q["q03_sector_frequency"].loans.sum(), 490_984),
        "sector expected charge-offs": (round(q["q03_sector_frequency"].expected_36m.sum(), 6), 8_775),
        "sector gross (USD)": (round(q["q04_sector_dollars"].gross_36m_usd.sum(), 2), 917_295_439.61),
        "sector-year charge-offs": (q["q05_sector_by_year"].chargeoffs_36m.sum(), 8_775),
        "subsector loans": (q["q06_subsectors"].loans.sum(), 490_984),
        "size-band loans": (q["q07_loan_size"].loans.sum(), 490_984),
        "loan-type loans": (q["q08_loan_type_program"].loans.sum(), 490_984),
        "franchise loans": (q["q09_franchise"].loans.sum(), 490_984),
        "state loans": (q["q10_states"].loans.sum(), 490_984),
        "geography expected charge-offs": (round(q["q10_states"].expected_36m.sum(), 6), 8_775),
        "transportation-by-year charge-offs": (q["q13_transport_by_year"].chargeoffs_36m.sum(), 1_003),
        "transportation excluding trucking charge-offs": (
            q["q06_subsectors"].query("sector_code == '48-49' and subsector_code != '484'").chargeoffs_36m.sum(), 242),
        "sector expected gross (USD), equal to actual": (round(q["q04_sector_dollars"].expected_gross_36m_usd.sum(), 2),
                                                         917_295_439.61),
    }
    failed = {name: v for name, v in checks.items() if abs(float(v[0]) - float(v[1])) > 1e-6}
    if failed:
        raise SystemExit(f"Analysis does not reconcile with the validated totals: {failed}")
    return len(checks)


def row(df: pd.DataFrame, column: str, value) -> pd.Series:
    return df[df[column] == value].iloc[0]


def ci(low: float, high: float, fmt) -> str:
    return f"{fmt(low)}–{fmt(high)}"


def write_findings(q: dict[str, pd.DataFrame], median_loan: float, n_checks: int) -> None:
    k = q["q01_portfolio_kpis"].iloc[0]
    c, f, d = q["q02_funding_cohorts"], q["q03_sector_frequency"], q["q04_sector_dollars"]
    s, z, lt = q["q06_subsectors"], q["q07_loan_size"], q["q08_loan_type_program"]
    fr, st, tm, ty = q["q09_franchise"], q["q10_states"], q["q11_chargeoff_timing"], q["q13_transport_by_year"]
    years_above = q["q05_sector_by_year"].groupby("sector").years_above_benchmark.first()

    t, w, con = row(f, "sector", TRANSPORT), row(f, "sector", "Wholesale trade"), row(f, "sector", "Construction")
    a, cd, td = row(d, "sector", ACCOMMODATION), row(d, "sector", "Construction"), row(d, "sector", TRANSPORT)
    truck, transit = row(s, "subsector_code", "484"), row(s, "subsector_code", "485")
    rest, hotel = row(s, "subsector_code", "722"), row(s, "subsector_code", "721")
    buildings = row(s, "subsector_code", "236")
    others_t = s[(s.sector_code == "48-49") & (s.subsector_code != "484")]
    other_o, other_e = others_t.chargeoffs_36m.sum(), others_t.expected_36m.sum()
    other_lo, other_hi = poisson_ratio_ci(other_o, other_e)
    fy = c.set_index("funding_fy")
    trucks = ty[ty.segment.str.startswith("Truck")].set_index("funding_fy")
    others = ty[~ty.segment.str.startswith("Truck")].set_index("funding_fy")
    worst48 = fy.rate_48m.idxmax()
    rev, term = lt[lt.facility == "Revolver"], lt[lt.facility == "Term"]
    rev_rate = rev.chargeoffs_36m.sum() / rev.loans.sum()
    term_rate = term.chargeoffs_36m.sum() / term.loans.sum()
    tag, notag = row(fr, "franchise_tag", "Tag present"), row(fr, "franchise_tag", "No tag")
    small, large = row(z, "size_order", 1), row(z, "size_order", 5)
    ma = row(st, "state", "MA")
    rankable = f[f.rankable == 1].sort_values("rate_36m", ascending=False)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    md: list[str] = []
    add = md.append
    add("# Findings: where early charge-offs and charged-off dollars concentrate\n")
    add(f"Generated by `python/analyze.py` on {stamp} from the validated database ({n_checks} reconciliation "
        "checks against the validated totals passed). Unless stated otherwise, figures are recorded SBA charge-offs "
        "within 36 months of first disbursement for the 490,984 loans first funded in FY2014–FY2023. Query files are "
        "in `sql/queries/`, full results in `reports/analysis/`, charts in `images/`.\n")
    add("**How to read the benchmark.** *Expected* charge-offs give each loan the 36-month rate of loans with the "
        "same funding year, size band and loan type (decision D-006). An observed/expected ratio (O/E) of 1.0 means "
        "a group charged off exactly as often as similar loans; 1.40 means 40% more often. Sector rankings include "
        "only sectors with at least 1,000 loans and 20 expected charge-offs. Intervals are 95%: Wilson for rates, "
        "exact Poisson for O/E.\n")

    add("## 1. The portfolio\n")
    add(md_table(["Measure", "Value"], [
        ["Eligible loans", num(k.loans)],
        ["Approved amount", usd_b(k.approved_usd)],
        ["SBA-guaranteed share of approvals", pct(k.guaranteed_share, 1)],
        ["Mean / median loan", f"${k.mean_loan_usd:,.0f} / ${median_loan:,.0f}"],
        ["Charge-offs within 12 / 24 / 36 months", f"{num(k.chargeoffs_12m)} / {num(k.chargeoffs_24m)} / {num(k.chargeoffs_36m)}"],
        ["36-month charge-off rate", pct(k.rate_36m)],
        ["Gross charged off within 36 months", usd_m(k.gross_36m_usd)],
        ["Gross charged off ÷ approved", pct(k.gross_to_approval, 3)],
        ["Average charged-off balance", f"${k.avg_charged_balance_usd:,.0f}"],
        ["Charge-offs recorded at any time so far", num(k.chargeoffs_ever)],
    ]))
    add(f"\nThe 36-month window captures {pct(k.chargeoffs_36m / k.chargeoffs_ever, 0)} of the "
        f"{num(k.chargeoffs_ever)} charge-offs recorded so far for these loans, so it measures *early* risk.\n")

    add("## 2. Equal follow-up reverses the cohort story\n")
    add("![Cohort curves](../images/cohort_curves.png)\n")
    add("![Cohort reversal](../images/cohort_reversal.png)\n")
    add(md_table(["Funding FY", "Loans", "12 months", "24 months", "36 months (95% CI)", "48 months", "Status only"], [
        [f"FY{y}", num(r.loans), pct(r.rate_12m), pct(r.rate_24m), f"{pct(r.rate_36m)} ({ci(r.rate_low, r.rate_high, pct)})",
         pct(r.rate_48m) if pd.notna(r.rate_48m) else "not yet observed", pct(r.rate_status_only)]
        for y, r in fy.iterrows()]))
    add(f"""
- **Current status is misleading.** It ranks FY2014 ({pct(fy.rate_status_only[2014])}) as riskier than FY2023 \
({pct(fy.rate_status_only[2023])}), because older loans have had longer to fail. Over the same 36 months, FY2023 \
loans charged off at {pct(fy.rate_36m[2023])}, {fy.rate_36m[2023] / fy.rate_36m[2014]:.1f} times FY2014's {pct(fy.rate_36m[2014])}.
- **FY2023 is the worst cohort at 24 and 36 months.** Its curve is the steepest from about month 18.
- **FY2022 is already deteriorating.** It has the highest 48-month rate of the cohorts that can be measured at \
48 months ({pct(fy.rate_48m[worst48])} for FY{worst48}).
- **FY2020 and FY2021 are the lowest** ({pct(fy.rate_36m[2020])} and {pct(fy.rate_36m[2021])}). These loans were \
funded during the pandemic, when the SBA paid several months of principal and interest on many 7(a) loans. That \
context is plausible but not tested here.
""")

    add("## 3. Frequency: which sectors charge off most often\n")
    add("![Sector frequency](../images/sector_frequency.png)\n")
    add("![Sector observed vs expected](../images/sector_observed_expected.png)\n")
    add(md_table(["Rank", "Sector", "Loans", "36-month rate (95% CI)", "Expected", "O/E (95% CI)", "O/E, sector left out",
                  "Excess", "Years above benchmark"], [
        [int(r.rate_rank), r.sector, num(r.loans), f"{pct(r.rate_36m)} ({ci(r.rate_low, r.rate_high, pct)})",
         num(r.expected_36m, 1), f"{ratio(r.observed_to_expected)} ({ci(r.oe_low, r.oe_high, ratio)})",
         ratio(r.observed_to_expected_excl_sector), num(r.excess_chargeoffs, 0), f"{int(years_above[r.sector])} of 10"]
        for _, r in rankable.iterrows()]))
    add(f"""
- **Transportation and warehousing is first on both measures.** It has the highest rate ({pct(t.rate_36m)}) and \
charged off {num(t.chargeoffs_36m)} times against {num(t.expected_36m, 0)} expected, an O/E of \
{ratio(t.observed_to_expected)} (95% CI {ci(t.oe_low, t.oe_high, ratio)}). With transportation left out of its \
own peer cells the ratio is {ratio(t.observed_to_expected_excl_sector)}. It exceeds its benchmark in all 10 funding years.
- **Wholesale trade is a close second** relative to similar loans: O/E {ratio(w.observed_to_expected)} \
({ci(w.oe_low, w.oe_high, ratio)}), above benchmark in {int(years_above['Wholesale trade'])} of 10 years. Its raw \
rate is lower ({pct(w.rate_36m)}), and it has about half transportation's excess charge-offs ({num(w.excess_chargeoffs)} \
vs {num(t.excess_chargeoffs)}).
- **Construction's high raw rate ({pct(con.rate_36m)}, third) is what its loan mix predicts.** It has many small \
loans and revolving lines, and its O/E is {ratio(con.observed_to_expected)}. Its dollars tell a different story \
(section 5).
- **Health care, manufacturing, finance and agriculture charge off well below similar loans** (O/E 0.38–0.74).
""")

    add("## 4. Inside transportation: trucking, and a recent deterioration\n")
    transport_subs = s[(s.sector_code == "48-49") & (s.loans >= 200)].sort_values("excess_chargeoffs", ascending=False)
    add(md_table(["Subsector", "Loans", "36-month rate", "O/E (95% CI)", "Excess", "Share of sector gross"], [
        [f"{r.subsector_code} {r.subsector}", num(r.loans), pct(r.rate_36m),
         f"{ratio(r.observed_to_expected)} ({ci(r.oe_low, r.oe_high, ratio)})", num(r.excess_chargeoffs, 0),
         pct(r.share_of_sector_gross, 0)] for _, r in transport_subs.iterrows()]))
    add("\n" + md_table(["Funding FY", "Trucking loans", "Trucking rate", "Trucking O/E", "Other transportation rate",
                         "Other O/E"], [
        [f"FY{y}", num(trucks.loans[y]), pct(trucks.rate_36m[y]), ratio(trucks.observed_to_expected[y]),
         pct(others.rate_36m[y]), ratio(others.observed_to_expected[y])] for y in trucks.index]))
    add(f"""
- **Truck transportation (NAICS 484) holds most of the excess.** It accounts for {num(truck.excess_chargeoffs)} of \
the {num(t.excess_chargeoffs)} excess charge-offs ({pct(truck.excess_chargeoffs / t.excess_chargeoffs, 0)}) and \
{pct(truck.share_of_sector_gross, 0)} of the sector's charged-off dollars, largely because it makes up \
{pct(truck.loans / t.loans, 0)} of the sector's loans. Its O/E is {ratio(truck.observed_to_expected)}.
- **Trucking deteriorated sharply in recent cohorts.** Loans funded in FY2023 charged off at \
{pct(trucks.rate_36m[2023])} within 36 months (O/E {ratio(trucks.observed_to_expected[2023])}) and FY2022 at \
{pct(trucks.rate_36m[2022])}, against {pct(trucks.rate_36m[2020])}–{pct(trucks.rate_36m[2021])} for FY2020–FY2021. \
This fits the 2022–2023 freight downturn; that link is context, not tested here.
- **The rest of transportation is also above benchmark.** Outside trucking, the sector charged off {num(other_o)} \
times against {num(other_e, 0)} expected, an O/E of {ratio(other_o / other_e)} ({ci(other_lo, other_hi, ratio)}). \
Transit and ground passenger transport (485) is small ({num(transit.loans)} loans) but charges off at \
{pct(transit.rate_36m)}, O/E {ratio(transit.observed_to_expected)} ({ci(transit.oe_low, transit.oe_high, ratio)}).
""")

    add("## 5. Dollars: where charged-off balances concentrate\n")
    add("![Sector dollars](../images/sector_dollars.png)\n")
    add("*Dollar O/E* compares the gross charged off with the dollars expected if each loan lost what loans with the "
        "same funding year, size band and loan type lose per approved dollar (decision D-017). It holds the loan mix "
        "constant, as the frequency O/E does for counts.\n")
    add(md_table(["Rank", "Sector", "Gross charged off", "Share of gross", "Share of approvals", "Concentration index",
                  "Expected from similar loans", "Dollar O/E", "Average charged-off balance"], [
        [int(r.gross_rank), r.sector, usd_m(r.gross_36m_usd), pct(r.share_of_gross, 1), pct(r.share_of_approvals, 1),
         ratio(r.concentration_index), usd_m(r.expected_gross_36m_usd), ratio(r.dollar_observed_to_expected),
         f"${r.avg_charged_balance_usd:,.0f}"]
        for _, r in d.head(10).iterrows()]))
    subs_shown = [row(s, "subsector_code", code) for code in ("722", "721", "238", "236", "237")]
    add("\n" + md_table(["Subsector", "Loans", "O/E", "Gross charged off", "Share of all charged-off dollars",
                         "Share of all approvals", "Dollar O/E"], [
        [f"{r.subsector_code} {r.subsector}", num(r.loans), ratio(r.observed_to_expected), usd_m(r.gross_36m_usd),
         pct(r.share_of_gross, 1), pct(r.share_of_approvals, 1), ratio(r.dollar_observed_to_expected)]
        for r in subs_shown]))
    add(f"""
- **Accommodation and food services has the largest charged-off balance:** {usd_m(a.gross_36m_usd)}, \
{pct(a.share_of_gross, 1)} of the total, against {pct(a.share_of_approvals, 1)} of approvals (concentration index \
{ratio(a.concentration_index)}). It lost {ratio(a.dollar_observed_to_expected)} times the dollars expected from similar \
loans, in line with its loan mix.
- **Restaurants hold almost all of it.** Food services and drinking places (722) account for \
{usd_m(rest.gross_36m_usd)} ({pct(rest.share_of_sector_gross, 0)} of the sector) from {num(rest.chargeoffs_36m)} \
charge-offs, more than any other subsector. On their own, restaurants lost {pct(rest.share_of_gross, 1)} of \
charged-off dollars on {pct(rest.share_of_approvals, 1)} of approvals, which is mostly what their loan mix of many \
small loans predicts: {usd_m(rest.expected_gross_36m_usd)} ({pct(rest.expected_gross_36m_usd / rest.gross_36m_usd, 0)}) \
is what similar loans would have lost, a dollar O/E of {ratio(rest.dollar_observed_to_expected)}. Hotels (721) rarely \
charge off early (O/E {ratio(hotel.observed_to_expected)}).
- **Construction loses more than its lending and its loan mix predict.** It lost {usd_m(cd.gross_36m_usd)}, \
{pct(cd.share_of_gross, 1)} of charged-off dollars, on {pct(cd.share_of_approvals, 1)} of approvals (concentration \
index {ratio(cd.concentration_index)}), and {ratio(cd.dollar_observed_to_expected)} times the \
{usd_m(cd.expected_gross_36m_usd)} that similar loans would have lost. Its loans charge off about as often as similar \
loans (O/E {ratio(con.observed_to_expected)}), so the excess is in the size of the balances. Construction of \
buildings (236) is the most elevated ({ratio(buildings.dollar_observed_to_expected)}). Robustness section 4 tests the \
result ten ways.
- **Transportation's concentration index ({ratio(td.concentration_index)}) is the highest**, on a smaller base. Its \
dollar O/E ({ratio(td.dollar_observed_to_expected)}) matches its frequency result.
""")

    add("## 6. Loan size, loan type and franchise (raw rates; Phase 5 adjusts)\n")
    add(md_table(["Size band", "Loans", "36-month rate", "48-month rate", "Average charged-off balance",
                  "Revolving share", "SBA Express share", "Collateral share"], [
        [r.size_band, num(r.loans), pct(r.rate_36m), pct(r.rate_48m), f"${r.avg_charged_balance_usd:,.0f}",
         pct(r.revolving_share, 0), pct(r.express_share, 0), pct(r.collateral_share, 0)] for _, r in z.iterrows()]))
    add("\n" + md_table(["Loan type", "Program group", "Loans", "Share of loan type", "36-month rate"], [
        [r.facility, r.program_group, num(r.loans), pct(r.share_of_loan_type, 1), pct(r.rate_36m)]
        for _, r in lt.iterrows()]))
    add("\n" + md_table(["Franchise tag", "Loans", "36-month rate", "Benchmark rate", "O/E (95% CI)", "Term-loan share",
                         "Average loan"], [
        [r.franchise_tag, num(r.loans), pct(r.rate_36m), pct(r.benchmark_rate),
         f"{ratio(r.observed_to_expected)} ({ci(r.oe_low, r.oe_high, ratio)})", pct(r.term_share, 0),
         f"${r.avg_loan_usd:,.0f}"] for _, r in fr.iterrows()]))
    add(f"""
- **Smaller loans charge off far more often.** Loans up to $50K run at {pct(small.rate_36m)} against \
{pct(large.rate_36m)} above $1M at 36 months ({small.rate_36m / large.rate_36m:.1f}×). Over 48 months the gap \
narrows to {small.rate_48m / large.rate_48m:.1f}× ({pct(small.rate_48m)} vs {pct(large.rate_48m)}), which is \
consistent with large loans taking longer to reach charge-off (section 7).
- **Revolving lines charge off more often than term loans** ({pct(rev_rate)} vs {pct(term_rate)}), but \
{pct(row(rev, 'program_group', 'SBA Express').share_of_loan_type, 1)} of revolving lines are SBA Express loans. \
Phase 5 measures how much of the gap is associated with program and loan mix.
- **Franchise loans look average but are not.** Their raw rate matches untagged loans ({pct(tag.rate_36m)} vs \
{pct(notag.rate_36m)}). Because they are mostly large term loans, similar loans charge off at only \
{pct(tag.benchmark_rate)}, so franchise loans run {ratio(tag.observed_to_expected)} times their benchmark.
""")

    add("## 7. Charge-off timing: what a 36-month window can and cannot see\n")
    add(md_table(["Loan type", "Size band", "Charge-offs to date", "Within 36 months", "Within 60 months", "Mean month"], [
        [r.facility, r.size_band, num(r.chargeoffs_to_date), pct(r.share_within_36m, 0), pct(r.share_within_60m, 0),
         num(r.mean_month, 0)] for _, r in tm.iterrows()]))
    big_term = tm[(tm.facility == "Term") & (tm.size_order == 5)].iloc[0]
    small_term = tm[(tm.facility == "Term") & (tm.size_order == 1)].iloc[0]
    add(f"""
For FY2014–FY2019 loans, which have at least 84 months of follow-up, only {pct(big_term.share_within_36m, 0)} of \
charge-offs on term loans above $1M happened within 36 months, against {pct(small_term.share_within_36m, 0)} for term \
loans up to $50K. Large, mostly collateralized loans take years longer to reach charge-off. A 36-month window \
therefore understates their eventual risk, and the size gap above is partly timing (decision D-003).
""")

    add("## 8. Geography with an industry control (optional extension)\n")
    states = st[st.rankable == 1].sort_values("observed_to_expected", ascending=False)
    ne = st[st.new_england == 1].sort_values("loans", ascending=False)
    add("Expected charge-offs here also hold the sector constant (funding FY × size band × loan type × sector), so a "
        "state's ratio is not driven by its industry mix.\n")
    add(md_table(["State", "Loans", "36-month rate", "O/E (95% CI)"], [
        [r.state, num(r.loans), pct(r.rate_36m), f"{ratio(r.observed_to_expected)} ({ci(r.oe_low, r.oe_high, ratio)})"]
        for _, r in pd.concat([states.head(5), states.tail(5)]).iterrows()]))
    add("\n" + md_table(["New England", "Loans", "Charge-offs", "36-month rate", "O/E (95% CI)"], [
        [r.state, num(r.loans), num(r.chargeoffs_36m), pct(r.rate_36m),
         f"{ratio(r.observed_to_expected)} ({ci(r.oe_low, r.oe_high, ratio)})"] for _, r in ne.iterrows()]))
    add(f"""
Large Sun Belt states (Florida, Texas, California) charge off 40–57% more than similar loans. Every New England \
state sits below its benchmark. Massachusetts loans charge off {pct(1 - ma.observed_to_expected, 0)} less often \
than similar loans nationally: O/E {ratio(ma.observed_to_expected)} ({ci(ma.oe_low, ma.oe_high, ratio)}). Its raw \
rate ({pct(ma.rate_36m)}) is not significantly below the national rate, but once industry mix is held constant the \
difference is clear.
""")

    add("## 9. Recommendations\n")
    add("Reviewed and accepted on 2026-12-22 (decision log D-016 and D-017). The robustness tests are in "
        "`reports/robustness.md`.\n")
    add(f"""1. **Frequency review: transportation and warehousing, starting with truck transportation.** It has the \
highest early charge-off rate ({pct(t.rate_36m)}) and the highest O/E ({ratio(t.observed_to_expected)}; \
{ratio(t.observed_to_expected_excl_sector)} with the sector left out), above benchmark in every funding year. \
Trucking comes first because it holds most of the excess ({num(truck.excess_chargeoffs)} of \
{num(t.excess_chargeoffs)} charge-offs), and its FY2023 cohort charged off at {pct(trucks.rate_36m[2023])}. The rest \
of the sector is also elevated (O/E {ratio(other_o / other_e)}). Runner-up: wholesale trade (O/E \
{ratio(w.observed_to_expected)}).
2. **Balance review: construction.** It lost {usd_m(cd.gross_36m_usd)} within 36 months, {pct(cd.share_of_gross, 1)} \
of charged-off dollars on {pct(cd.share_of_approvals, 1)} of approved dollars, and \
{ratio(cd.dollar_observed_to_expected)} times what similar loans would have lost. Restaurants hold the largest pool \
({usd_m(rest.gross_36m_usd)}), but {pct(rest.expected_gross_36m_usd / rest.gross_36m_usd, 0)} of it is what similar \
loans would have lost, so it mostly reflects how much is lent to restaurants.
""")
    FINDINGS.write_text("\n".join(md), encoding="utf-8")


def main() -> int:
    ANALYSIS.mkdir(parents=True, exist_ok=True)
    IMAGES.mkdir(parents=True, exist_ok=True)
    db = connect()
    q = run_queries(db)
    median_loan = pd.read_sql_query("SELECT amount_cents FROM loans", db).amount_cents.median() / 100
    curves = pd.read_sql_query(
        "SELECT FundingFY AS fy, MonthsSinceFunding AS m, 1.0 * SUM(CumEvents) / SUM(LoanCount) AS rate "
        "FROM CohortCurve GROUP BY FundingFY, MonthsSinceFunding", db)
    db.close()
    add_intervals(q)
    n_checks = reconcile(q)
    for name, df in q.items():
        df.to_csv(ANALYSIS / f"{name}.csv", index=False, lineterminator="\n")
    days = pd.read_csv(REPORTS / "profile" / "disbursement_day_by_funding_fy.csv")
    k = q["q01_portfolio_kpis"].iloc[0]
    charts.cohort_curves(curves, IMAGES / "cohort_curves.png")
    charts.fy_reversal(q["q02_funding_cohorts"], IMAGES / "cohort_reversal.png")
    charts.sector_frequency(q["q03_sector_frequency"], k.rate_36m, IMAGES / "sector_frequency.png")
    charts.sector_oe(q["q03_sector_frequency"], IMAGES / "sector_observed_expected.png")
    charts.sector_dollars(q["q04_sector_dollars"], IMAGES / "sector_dollars.png")
    charts.date_conventions(days, IMAGES / "date_conventions.png")
    write_findings(q, median_loan, n_checks)
    print(f"{len(q)} queries run, {n_checks} reconciliation checks passed; wrote reports/findings.md, "
          f"reports/analysis/*.csv and 6 charts in images/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
