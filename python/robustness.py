"""Phase 5: the SBA Express investigation, size within programs, and robustness tests.

1. Revolving lines vs term loans: raw rates, rates within SBA Express, direct
   standardization (decision D-006) and a stratified Mantel-Haenszel risk ratio.
2. Loan size within program groups: is the size gradient a program effect?
3. Observation windows of 35, 36, 37 and 48 months on the FY2014-FY2022 cohorts, all of
   which have at least 48 months of follow-up.
4. A robustness matrix: each headline finding re-tested under alternative assumptions.

Writes reports/robustness.md, reports/analysis/p5_*.csv, data/processed/adjusted_rates.csv and
data/processed/window_sensitivity.csv (for Power BI), plus two charts in images/.

Usage, from the project root, after build.py:
    .venv\\Scripts\\python.exe -I python\\robustness.py
"""
from __future__ import annotations

import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm, spearmanr

sys.path.insert(0, str(Path(__file__).resolve().parent))
import charts  # noqa: E402
from common import (ANALYSIS, IMAGES, PROCESSED, REPORTS, Z95, connect, md_table, num, pct,  # noqa: E402
                    poisson_ratio_ci, ratio, usd_m, wilson)

TRANSPORT = "Transportation and warehousing"
ACCOMMODATION = "Accommodation and food services"
OUT_MD = REPORTS / "robustness.md"
MIN_STRATUM = 30   # loans of each type a stratum needs to enter a standardized comparison


# ------------------------------------------------------------------ data
def load() -> pd.DataFrame:
    db = connect()
    df = pd.read_sql_query(
        """SELECT l.loan_id, l.fy, l.band, l.facility, l.program_group, l.sector, l.sector_code,
                  l.subsector_code, l.status, l.co36, l.chargeoff_month, l.has48, l.co48,
                  l.amount_cents, l.gross_cents, l.gross36_cents, l.duplicate_rank,
                  e.exp_industry
           FROM loans AS l JOIN loan_expected AS e ON e.loan_id = l.loan_id""", db)
    db.close()
    return df


# ------------------------------------------------------------------ statistics
def stratified(df: pd.DataFrame, exposure: str, exposed, unexposed, strata: list[str], outcome: str = "co36",
               min_n: int = MIN_STRATUM) -> dict:
    """Direct standardization and the Mantel-Haenszel risk ratio of exposed vs unexposed.

    Only strata with at least `min_n` loans of each kind enter (common support). The standard
    population is all loans of both kinds in those strata.
    """
    d = df[df[exposure].isin([exposed, unexposed])]
    g = d.groupby(strata + [exposure])[outcome].agg(["sum", "count"]).unstack(exposure).fillna(0)
    a, n1 = g[("sum", exposed)], g[("count", exposed)]
    b, n0 = g[("sum", unexposed)], g[("count", unexposed)]
    keep = (n1 >= min_n) & (n0 >= min_n)
    a, n1, b, n0 = a[keep], n1[keep], b[keep], n0[keep]
    big_n = n1 + n0
    w = big_n / big_n.sum()
    r1, r0 = a / n1, b / n0
    adj1, adj0 = float((w * r1).sum()), float((w * r0).sum())
    se1 = math.sqrt(float((w ** 2 * r1 * (1 - r1) / n1).sum()))
    se0 = math.sqrt(float((w ** 2 * r0 * (1 - r0) / n0).sum()))
    r_sum, s_sum = float((a * n0 / big_n).sum()), float((b * n1 / big_n).sum())
    rr = r_sum / s_sum
    var = float(((n1 * n0 * (a + b) - a * b * big_n) / big_n ** 2).sum()) / (r_sum * s_sum)  # Greenland-Robins
    half = Z95 * math.sqrt(var)
    return {
        "strata_used": int(keep.sum()), "strata_total": int(len(keep)),
        "coverage_exposed": float(n1.sum() / (d[exposure] == exposed).sum()),
        "coverage_unexposed": float(n0.sum() / (d[exposure] == unexposed).sum()),
        "adj_exposed": adj1, "adj_unexposed": adj0,
        "adj_exposed_ci": (adj1 - Z95 * se1, adj1 + Z95 * se1),
        "adj_unexposed_ci": (adj0 - Z95 * se0, adj0 + Z95 * se0),
        "mh_rr": rr, "mh_rr_ci": (math.exp(math.log(rr) - half), math.exp(math.log(rr) + half)),
    }


def raw_compare(df: pd.DataFrame, exposure: str, exposed, unexposed, outcome: str = "co36") -> dict:
    x1, n1 = df.loc[df[exposure] == exposed, outcome].sum(), (df[exposure] == exposed).sum()
    x0, n0 = df.loc[df[exposure] == unexposed, outcome].sum(), (df[exposure] == unexposed).sum()
    p1, p0 = x1 / n1, x0 / n0
    pooled = (x1 + x0) / (n1 + n0)
    z = (p1 - p0) / math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n0))
    se_log_rr = math.sqrt(1 / x1 - 1 / n1 + 1 / x0 - 1 / n0)
    rr = p1 / p0
    return {"rate_exposed": p1, "rate_unexposed": p0, "n_exposed": int(n1), "n_unexposed": int(n0),
            "events_exposed": int(x1), "events_unexposed": int(x0), "rr": rr,
            "rr_ci": (rr * math.exp(-Z95 * se_log_rr), rr * math.exp(Z95 * se_log_rr)),
            "diff": p1 - p0, "z": z, "p_value": 2 * norm.sf(abs(z))}


def sector_table(d: pd.DataFrame, outcome: str = "co36", bench: tuple = ("fy", "band", "facility"),
                 min_loans: int = 1000, gross: str = "gross36_cents") -> pd.DataFrame:
    expected = d.groupby(list(bench))[outcome].transform("mean")
    t = (d.assign(ev=d[outcome], exp=expected)
          .groupby("sector")
          .agg(loans=("ev", "size"), events=("ev", "sum"), expected=("exp", "sum"), gross=(gross, "sum")))
    t["rate"] = t.events / t.loans
    t["oe"] = t.events / t.expected
    t["rankable"] = (t.loans >= min_loans) & (t.expected >= 20)
    t["rate_rank"] = t.rate.where(t.rankable).rank(ascending=False, method="min")
    return t


# ------------------------------------------------------------------ analyses
def express_investigation(df: pd.DataFrame) -> dict:
    express = df[df.program_group == "SBA Express"]
    out = {
        "raw_all": raw_compare(df, "facility", "Revolver", "Term"),
        "raw_express": raw_compare(express, "facility", "Revolver", "Term"),
        "adj_express": stratified(express, "facility", "Revolver", "Term", ["fy", "band"]),
        "adj_all": stratified(df, "facility", "Revolver", "Term", ["fy", "band", "program_group"]),
    }
    d48 = df[df.has48 == 1]
    e48 = d48[d48.program_group == "SBA Express"]
    out["raw_all_48"] = raw_compare(d48, "facility", "Revolver", "Term", "co48")
    out["raw_express_48"] = raw_compare(e48, "facility", "Revolver", "Term", "co48")
    out["adj_express_48"] = stratified(e48, "facility", "Revolver", "Term", ["fy", "band"], "co48")
    comp = (df.groupby(["facility", "program_group"]).size().rename("loans").reset_index())
    comp["share_of_loan_type"] = comp.loans / comp.groupby("facility").loans.transform("sum")
    small = df[df.band == 1]
    out["composition"] = comp
    out["express_share_small"] = float((small.program_group == "SBA Express").mean())
    return out


def size_within_programs(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for group, strata in (("SBA Express", ["fy", "facility"]), ("Preferred Lenders", ["fy"])):
        d = df[df.program_group == group]
        rates = d.groupby("band").co36.agg(["sum", "count"])
        bands = [b for b in rates.index if rates.loc[b, "count"] >= 1000]
        low, high = min(bands), max(bands)
        res = stratified(d[d.band.isin([low, high])].assign(size=lambda x: np.where(x.band == low, "small", "large")),
                         "size", "small", "large", strata)
        for b in bands:
            rows.append({"program_group": group, "band": b, "loans": int(rates.loc[b, "count"]),
                         "chargeoffs_36m": int(rates.loc[b, "sum"]), "rate_36m": rates.loc[b, "sum"] / rates.loc[b, "count"],
                         "compared_bands": f"{low} vs {high}", "mh_rr_smallest_vs_largest": res["mh_rr"],
                         "mh_rr_low": res["mh_rr_ci"][0], "mh_rr_high": res["mh_rr_ci"][1]})
    return pd.DataFrame(rows)


def window_sensitivity(df: pd.DataFrame) -> pd.DataFrame:
    base = df[df.has48 == 1].copy()   # FY2014-FY2022: every loan observed for at least 48 months
    rows = []
    for k in (35, 36, 37, 48):
        base[f"w{k}"] = (base.chargeoff_month <= k).astype(int)
        t = sector_table(base, f"w{k}")
        for sector, r in t.iterrows():
            lo, hi = poisson_ratio_ci(r.events, r.expected)
            rows.append({"window_months": k, "sector": sector, "loans": int(r.loans), "chargeoffs": int(r.events),
                         "rate": r.rate, "expected": r.expected, "observed_to_expected": r.oe, "oe_low": lo,
                         "oe_high": hi, "rankable": bool(r.rankable),
                         "rate_rank": None if pd.isna(r.rate_rank) else int(r.rate_rank)})
    return pd.DataFrame(rows)


def robustness_matrix(df: pd.DataFrame) -> pd.DataFrame:
    rows = []

    def record(test: str, finding: str, holds: bool, detail: str) -> None:
        rows.append({"test": test, "finding": finding, "holds": "Holds" if holds else "Changes", "detail": detail})

    def frequency(test: str, d: pd.DataFrame, outcome: str = "co36", bench=("fy", "band", "facility"),
                  min_loans: int = 1000) -> None:
        t = sector_table(d, outcome, bench, min_loans)
        ranked = t[t.rankable].sort_values("rate", ascending=False)
        top = ranked.index[0]
        tr = t.loc[TRANSPORT]
        record(test, "F1 Transportation has the highest early charge-off rate", top == TRANSPORT,
               f"first: {top} ({pct(ranked.rate.iloc[0])}); transportation {pct(tr.rate)}, rank {int(tr.rate_rank)}")
        lo, hi = poisson_ratio_ci(tr.events, tr.expected)
        record(test, "F2 Transportation charges off more than similar loans", lo > 1,
               f"O/E {ratio(tr.oe)} (95% CI {ratio(lo)}–{ratio(hi)})")

    def dollars(test: str, d: pd.DataFrame, gross_col: str = "gross36_cents") -> None:
        g = d.groupby("sector")[gross_col].sum().sort_values(ascending=False)
        record(test, "F3 Accommodation and food services has the largest charged-off balance", g.index[0] == ACCOMMODATION,
               f"first: {g.index[0]} ({usd_m(g.iloc[0] / 100)}); second: {g.index[1]} ({usd_m(g.iloc[1] / 100)})")

    def cohorts(test: str, d: pd.DataFrame) -> None:
        r = d.groupby("fy").co36.mean()
        record(test, "F4 FY2023 has the highest 36-month rate", r.idxmax() == 2023,
               f"highest: FY{r.idxmax()} ({pct(r.max())}); FY2014 {pct(r.get(2014, float('nan')))}")

    def size(test: str, d: pd.DataFrame, outcome: str = "co36") -> None:
        r = d.groupby("band")[outcome].mean()
        monotone = all(r.iloc[i] > r.iloc[i + 1] for i in range(len(r) - 1))
        record(test, "F5 Smaller loans charge off more often", monotone,
               f"up to $50K {pct(r.iloc[0])} vs above $1M {pct(r.iloc[-1])} ({r.iloc[0] / r.iloc[-1]:.1f}×)")

    frequency("Base case (36 months, FY2014–FY2023)", df)
    dollars("Base case (36 months, FY2014–FY2023)", df)
    cohorts("Base case (36 months, FY2014–FY2023)", df)
    size("Base case (36 months, FY2014–FY2023)", df)
    ex = express_investigation(df)
    raw_gap = ex["raw_all"]["diff"]
    adj_gap = ex["adj_express"]["adj_exposed"] - ex["adj_express"]["adj_unexposed"]
    record("Base case (36 months, FY2014–FY2023)", "F6 Most of the revolving-loan gap is program and loan mix",
           adj_gap < 0.5 * raw_gap,
           f"raw gap {pct(raw_gap)} → {pct(adj_gap)} within SBA Express at the same funding year and size "
           f"({pct(1 - adj_gap / raw_gap, 0)} explained)")

    window_base = df[df.has48 == 1].copy()
    for k in (35, 36, 37, 48):
        window_base[f"w{k}"] = (window_base.chargeoff_month <= k).astype(int)
        label = f"{k}-month window (FY2014–FY2022)"
        frequency(label, window_base, f"w{k}")
        size(label, window_base, f"w{k}")

    no_pandemic = df[~df.fy.isin([2020, 2021])]
    for fn in (frequency, dollars, cohorts, size):
        fn("Drop FY2020–FY2021 cohorts", no_pandemic)

    unique = df[df.duplicate_rank == 1]
    for fn in (frequency, dollars, cohorts, size):
        fn("Drop exact duplicate rows (D-011)", unique)

    flagged = (df.co36 == 1) & (df.gross_cents > df.amount_cents)
    dollars("Exclude 36-month charge-offs above approval (D-013)", df.assign(g=np.where(flagged, 0, df.gross36_cents)), "g")
    dollars("Cap charge-offs at the approved amount (D-013)",
            df.assign(g=np.where(flagged, df.amount_cents, df.gross36_cents)), "g")

    frequency("Ranking threshold 500 loans", df, min_loans=500)
    frequency("Ranking threshold 2,000 loans", df, min_loans=2000)
    frequency("Benchmark adds program group (FY × size × loan type × program)", df,
              bench=("fy", "band", "facility", "program_group"))
    frequency("FY2023 cohort only (recorded dates are true dates)", df[df.fy == 2023])

    deciles = pd.qcut(df.amount_cents.rank(method="first"), 10, labels=False)
    r = df.groupby(deciles).co36.mean()
    rho = spearmanr(range(10), r.values).statistic
    record("Size measured in deciles instead of five bands", "F5 Smaller loans charge off more often",
           rho <= -0.9 and r.iloc[0] == r.max(),
           f"lowest decile {pct(r.iloc[0])}, highest decile {pct(r.iloc[-1])}, Spearman ρ {rho:.2f}")
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ outputs
def adjusted_rates_table(ex: dict) -> pd.DataFrame:
    def ci(x, n):
        return wilson(x, n)
    rows = []
    for label, key in (("All loans, raw", "raw_all"), ("SBA Express only, raw", "raw_express")):
        r = ex[key]
        for group, rate, x, n in (("Revolving lines", r["rate_exposed"], r["events_exposed"], r["n_exposed"]),
                                  ("Term loans", r["rate_unexposed"], r["events_unexposed"], r["n_unexposed"])):
            lo, hi = ci(x, n)
            rows.append({"Comparison": label, "LoanType": group, "Rate36": rate, "Lower": lo, "Upper": hi, "Loans": n})
    for label, key, note in (
            ("SBA Express, same funding year and size", "adj_express", "Direct standardization over funding FY x size band"),
            ("All programs, same funding year, size and program", "adj_all",
             "Direct standardization over funding FY x size band x program group")):
        r = ex[key]
        for group, rate, (lo, hi) in (("Revolving lines", r["adj_exposed"], r["adj_exposed_ci"]),
                                      ("Term loans", r["adj_unexposed"], r["adj_unexposed_ci"])):
            rows.append({"Comparison": label, "LoanType": group, "Rate36": rate, "Lower": lo, "Upper": hi,
                         "Loans": None, "Note": note})
    out = pd.DataFrame(rows)
    out.insert(0, "ComparisonOrder", out.Comparison.map({c: i + 1 for i, c in enumerate(dict.fromkeys(out.Comparison))}))
    return out


def write_report(ex: dict, size_df: pd.DataFrame, windows: pd.DataFrame, matrix: pd.DataFrame) -> None:
    ra, re_, ae, aa = ex["raw_all"], ex["raw_express"], ex["adj_express"], ex["adj_all"]
    ra48, re48, ae48 = ex["raw_all_48"], ex["raw_express_48"], ex["adj_express_48"]
    comp = ex["composition"]
    rev_express = comp[(comp.facility == "Revolver") & (comp.program_group == "SBA Express")].share_of_loan_type.iloc[0]
    term_express = comp[(comp.facility == "Term") & (comp.program_group == "SBA Express")].share_of_loan_type.iloc[0]
    raw_gap, express_gap = ra["diff"], re_["diff"]
    adj_gap = ae["adj_exposed"] - ae["adj_unexposed"]
    adj_all_gap = aa["adj_exposed"] - aa["adj_unexposed"]
    tw = windows[windows.sector == TRANSPORT].set_index("window_months")
    held = (matrix.holds == "Holds").sum()
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    md: list[str] = []
    add = md.append
    add("# Robustness: does the revolving-loan gap survive, and do the findings hold?\n")
    add(f"Generated by `python/robustness.py` on {stamp}. Rates are 36-month charge-off rates for loans first funded "
        "in FY2014–FY2023 unless stated. Comparisons that hold other factors constant use direct standardization and a "
        "stratified Mantel–Haenszel risk ratio (decision D-006). A stratum enters only if it has at least "
        f"{MIN_STRATUM} loans of each kind being compared. Conclusions are **PROVISIONAL** (decision log D-018, D-019).\n")

    add("## 1. Revolving lines vs term loans: the SBA Express question\n")
    add("![Revolving vs term](../images/revolver_adjusted.png)\n")
    add(md_table(["Comparison", "Revolving lines", "Term loans", "Gap (points)", "Risk ratio (95% CI)"], [
        ["All loans, raw", pct(ra["rate_exposed"]), pct(ra["rate_unexposed"]), f"{100 * raw_gap:.2f}",
         f"{ra['rr']:.2f} ({ra['rr_ci'][0]:.2f}–{ra['rr_ci'][1]:.2f})"],
        ["SBA Express only, raw", pct(re_["rate_exposed"]), pct(re_["rate_unexposed"]), f"{100 * express_gap:.2f}",
         f"{re_['rr']:.2f} ({re_['rr_ci'][0]:.2f}–{re_['rr_ci'][1]:.2f})"],
        ["SBA Express, same funding year and size", pct(ae["adj_exposed"]), pct(ae["adj_unexposed"]),
         f"{100 * adj_gap:.2f}", f"{ae['mh_rr']:.2f} ({ae['mh_rr_ci'][0]:.2f}–{ae['mh_rr_ci'][1]:.2f})"],
        ["All programs, same funding year, size and program", pct(aa["adj_exposed"]), pct(aa["adj_unexposed"]),
         f"{100 * adj_all_gap:.2f}", f"{aa['mh_rr']:.2f} ({aa['mh_rr_ci'][0]:.2f}–{aa['mh_rr_ci'][1]:.2f})"],
    ]))
    add(f"""
- **SBA Express dominates revolving credit.** It accounts for {pct(rev_express, 1)} of revolving lines but only \
{pct(term_express, 1)} of term loans, and for {pct(ex['express_share_small'], 1)} of loans up to $50K. The raw \
comparison is therefore largely Express against everything else.
- **Most of the raw gap is program and loan mix.** The raw gap is {100 * raw_gap:.2f} points (risk ratio \
{ra['rr']:.2f}, z = {ra['z']:.1f}). It falls to {100 * express_gap:.2f} within SBA Express, and to \
{100 * adj_gap:.2f} points once Express revolving and term loans are compared at the same funding year and size \
(risk ratio {ae['mh_rr']:.2f}, 95% CI {ae['mh_rr_ci'][0]:.2f}–{ae['mh_rr_ci'][1]:.2f}). Program, funding year \
and size therefore account for about {pct(1 - adj_gap / raw_gap, 0)} of the raw gap.
- **A smaller revolving effect remains.** Its interval excludes 1, so within SBA Express, revolving lines still \
charge off about {pct(ae['mh_rr'] - 1, 0)} more often than comparable term loans.
- **Coverage.** The standardized comparison covers {pct(ae['coverage_exposed'], 1)} of Express revolving lines and \
{pct(ae['coverage_unexposed'], 1)} of Express term loans ({ae['strata_used']} of {ae['strata_total']} funding-year × \
size strata). Across all programs it covers {pct(aa['coverage_exposed'], 1)} and {pct(aa['coverage_unexposed'], 1)}.
- **The same pattern holds over 48 months (FY2014–FY2022).** The raw gap is {100 * ra48['diff']:.2f} points, \
{100 * re48['diff']:.2f} within Express, and {100 * (ae48['adj_exposed'] - ae48['adj_unexposed']):.2f} adjusted \
(risk ratio {ae48['mh_rr']:.2f}, {ae48['mh_rr_ci'][0]:.2f}–{ae48['mh_rr_ci'][1]:.2f}). The result is not an \
artifact of revolving lines being charged off sooner.
""")

    add("## 2. Loan size within program groups\n")
    add(md_table(["Program group", "Size band", "Loans", "36-month rate"], [
        [r.program_group, int(r.band), num(r.loans), pct(r.rate_36m)] for _, r in size_df.iterrows()]))
    for group in size_df.program_group.unique():
        g = size_df[size_df.program_group == group].iloc[0]
        add(f"\n- **{group}:** smallest vs largest band compared in the same funding year"
            + (" and loan type" if group == "SBA Express" else "")
            + f" (bands {g.compared_bands}): Mantel–Haenszel risk ratio {g.mh_rr_smallest_vs_largest:.2f} "
              f"({g.mh_rr_low:.2f}–{g.mh_rr_high:.2f}).")
    add("\nThe size gradient survives inside both large programs, so it is not just a program effect. Part of it "
        "is timing: large loans take longer to reach charge-off (findings section 7).\n")

    add("## 3. Observation windows (FY2014–FY2022 cohorts)\n")
    add("![Window sensitivity](../images/window_sensitivity.png)\n")
    top = windows[windows.rankable].sort_values(["window_months", "rate"], ascending=[True, False])
    add(md_table(["Window", "Transportation rate", "Transportation rank", "Transportation O/E (95% CI)",
                  "Second-ranked sector"], [
        [f"{k} months", pct(tw.loc[k, "rate"]), int(tw.loc[k, "rate_rank"]),
         f"{ratio(tw.loc[k, 'observed_to_expected'])} ({ratio(tw.loc[k, 'oe_low'])}–{ratio(tw.loc[k, 'oe_high'])})",
         f"{top[top.window_months == k].iloc[1].sector} ({pct(top[top.window_months == k].iloc[1].rate)})"]
        for k in (35, 36, 37, 48)]))
    add("\nA ±1-month window bounds the effect of the date-recording conventions (decision D-012); 48 months shows "
        "the ranking is not an artifact of a short window.\n")

    add("## 4. Robustness matrix\n")
    add(f"**{held} of {len(matrix)} test results hold.**\n")
    add(md_table(["Test", "Finding", "Result", "Detail"], [[r.test, r.finding, r.holds, r.detail]
                                                         for _, r in matrix.iterrows()]))
    changed = matrix[matrix.holds != "Holds"]
    if len(changed):
        add("\n**Results that change:**\n")
        for _, r in changed.iterrows():
            add(f"- {r.test}: {r.finding}. {r.detail}.")
    add("")
    OUT_MD.write_text("\n".join(md), encoding="utf-8")


def main() -> int:
    df = load()
    if len(df) != 490_984 or int(df.co36.sum()) != 8_775:
        raise SystemExit("loans table does not match the validated totals; rebuild first")
    ex = express_investigation(df)
    if ex["raw_all"]["events_exposed"] != 3_633 or ex["raw_all"]["events_unexposed"] != 5_142:
        raise SystemExit("revolving/term counts do not match the validated figures")
    size_df = size_within_programs(df)
    windows = window_sensitivity(df)
    base36 = windows[(windows.window_months == 36) & (windows.sector == TRANSPORT)].iloc[0]
    matrix = robustness_matrix(df)

    ANALYSIS.mkdir(parents=True, exist_ok=True)
    adjusted = adjusted_rates_table(ex)
    adjusted.to_csv(PROCESSED / "adjusted_rates.csv", index=False, lineterminator="\n")
    windows.rename(columns={"window_months": "WindowMonths", "sector": "Sector", "loans": "LoanCount",
                            "chargeoffs": "ChargeOffs", "rate": "Rate", "expected": "Expected",
                            "observed_to_expected": "ObservedToExpected", "oe_low": "OELower", "oe_high": "OEUpper",
                            "rankable": "Rankable", "rate_rank": "RateRank"}).to_csv(
        PROCESSED / "window_sensitivity.csv", index=False, lineterminator="\n")
    ex["composition"].to_csv(ANALYSIS / "p5_express_composition.csv", index=False, lineterminator="\n")
    size_df.to_csv(ANALYSIS / "p5_size_within_program.csv", index=False, lineterminator="\n")
    matrix.to_csv(ANALYSIS / "p5_robustness_matrix.csv", index=False, lineterminator="\n")
    summary = []
    for key in ("raw_all", "raw_express", "raw_all_48", "raw_express_48"):
        r = ex[key]
        summary.append({"comparison": key, "revolver_rate": r["rate_exposed"], "term_rate": r["rate_unexposed"],
                        "risk_ratio": r["rr"], "rr_low": r["rr_ci"][0], "rr_high": r["rr_ci"][1], "z": r["z"]})
    for key in ("adj_express", "adj_all", "adj_express_48"):
        r = ex[key]
        summary.append({"comparison": key, "revolver_rate": r["adj_exposed"], "term_rate": r["adj_unexposed"],
                        "risk_ratio": r["mh_rr"], "rr_low": r["mh_rr_ci"][0], "rr_high": r["mh_rr_ci"][1],
                        "coverage_revolver": r["coverage_exposed"], "coverage_term": r["coverage_unexposed"]})
    pd.DataFrame(summary).to_csv(ANALYSIS / "p5_revolver_vs_term.csv", index=False, lineterminator="\n")

    chart_rows = pd.DataFrame([
        {"comparison": "All loans\n(raw)", "revolver_rate": ex["raw_all"]["rate_exposed"], "term_rate": ex["raw_all"]["rate_unexposed"]},
        {"comparison": "SBA Express only\n(raw)", "revolver_rate": ex["raw_express"]["rate_exposed"], "term_rate": ex["raw_express"]["rate_unexposed"]},
        {"comparison": "SBA Express, same\nfunding year and size", "revolver_rate": ex["adj_express"]["adj_exposed"], "term_rate": ex["adj_express"]["adj_unexposed"]},
    ])
    charts.revolver_adjusted(chart_rows, IMAGES / "revolver_adjusted.png")
    top_two = (windows[(windows.window_months == 36) & windows.rankable]
               .sort_values("rate", ascending=False).sector.head(2).tolist())
    by_window = windows.groupby("window_months")[["chargeoffs", "loans"]].sum()
    portfolio = (by_window.chargeoffs / by_window.loans).to_dict()
    charts.window_sensitivity(windows.rename(columns={"window_months": "window"}), IMAGES / "window_sensitivity.png",
                              top_two, portfolio)
    write_report(ex, size_df, windows, matrix)
    print(f"transportation FY2014-22 36-month rate {base36.rate:.4f}; "
          f"{(matrix.holds == 'Holds').sum()} of {len(matrix)} robustness results hold; wrote reports/robustness.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
