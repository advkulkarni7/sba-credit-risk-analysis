"""Forecast of 36-month charge-off rates for the FY2024-FY2026 funding cohorts (project Phase 11,
decision D-021, accepted).

As of the 2026-09-30 snapshot, FY2024 loans have 24-35 months of follow-up, FY2025 loans 12-23 and
FY2026 loans 0-11. The projections:
- FY2024 and FY2025: how the earlier cohorts developed month by month. A loan group observed for a
  months is projected with the earlier cohorts' development from month a to month 36, by chain
  ladder (observed charge-offs times the cohorts' factor) and by Bornhuetter-Ferguson (observed
  charge-offs plus the share of development still to come, at the earlier cohorts' average rate).
  Each method is back-tested on every earlier cohort, from the same point in its life, and the
  method with the smaller back-test errors is used. Ranges come from those back-test errors.
- FY2026: too few charge-offs to develop. It is estimated from its loan mix with the risk model
  (python/risk_model.py), at the level of recent cohorts, with a wide range. Indicative only.
Every projection is run with and without the FY2020-FY2021 cohorts among the reference cohorts,
because pandemic relief changed how those cohorts developed.

Writes reports/forecast.md; data/processed/forecast_cohorts.csv, forecast_backtest.csv,
forecast_development.csv and prime_rate_monthly.csv; images/forecast.png.

Usage, from the project root, after build.py and risk_model.py:
    .venv\\Scripts\\python.exe -I python\\forecast.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import charts  # noqa: E402
import risk_model as rm  # noqa: E402
from common import IMAGES, PROCESSED, REPORTS, connect, md_table, num, pct, ratio  # noqa: E402

SNAPSHOT_YEAR = 2026            # the 2026-09-30 snapshot; September 30 is a month-end
FIRST_FY, LAST_COMPLETE = 2014, 2023
PANDEMIC = (2020, 2021)
REFERENCE_SETS = {"All earlier cohorts": (), "Without FY2020–FY2021": PANDEMIC}
OUT_MD = REPORTS / "forecast.md"
STAGES = {"24–35 months observed (as FY2024 now)": 2, "12–23 months observed (as FY2025 now)": 1}
METHOD_TEXT = {"Chain ladder": "chain ladder", "Bornhuetter-Ferguson": "Bornhuetter–Ferguson (long-run prior)",
               "Bornhuetter-Ferguson, risk-model prior": "Bornhuetter–Ferguson with the risk-model prior"}


# ------------------------------------------------------------------ data
def load() -> tuple[pd.DataFrame, pd.DataFrame]:
    with connect() as con:
        old = pd.read_sql_query("SELECT loan_id, fy, funding_year, funding_month, chargeoff_month, co36, funded "
                                "FROM loans", con)
        new = pd.read_sql_query("SELECT loan_id, fy, funding_year, funding_month, chargeoff_month, "
                                "months_observed, funded FROM recent_loans", con)
    return old, new


def age_at(d: pd.DataFrame, snapshot_year: int) -> np.ndarray:
    """Whole months from first disbursement to September 30 of the snapshot year."""
    return ((snapshot_year * 12 + 9) - (d.funding_year * 12 + d.funding_month)).to_numpy()


def development(old: pd.DataFrame, years) -> tuple[np.ndarray, int]:
    """Charge-offs by month of life (0-36), summed over the reference cohorts, and their loan count."""
    ref = old[old.fy.isin(years)]
    month = ref.chargeoff_month.fillna(999).to_numpy()
    counts = np.array([(month <= m).sum() for m in range(37)], dtype=float)
    return counts, len(ref)


def project(ages: np.ndarray, month: np.ndarray, dev: np.ndarray, ref_loans: int, method: str) -> float:
    """Projected charge-offs by month 36 for loans of the given ages.

    Chain ladder: each age group's observed charge-offs times dev[36] / dev[age].
    Bornhuetter-Ferguson: observed charge-offs plus loans x the reference rate x the share of the
    36-month development still to come, (dev[36] - dev[age]) / dev[36].
    """
    total = 0.0
    prior = dev[36] / ref_loans
    for a in np.unique(ages):
        group = ages == a
        observed = float((month[group] <= a).sum())
        if a >= 36:
            total += float((month[group] <= 36).sum())
        elif method == "Chain ladder":
            total += observed * dev[36] / dev[a] if dev[a] > 0 else np.nan
        else:
            total += observed + group.sum() * prior * (dev[36] - dev[a]) / dev[36]
    return total


# ------------------------------------------------------------------ back-tests
def backtests(old: pd.DataFrame) -> pd.DataFrame:
    """Re-project each complete cohort from where FY2024 and FY2025 stand now, using only cohorts
    that were complete at that earlier snapshot, and compare with what it actually reached."""
    rows = []
    month_all = old.chargeoff_month.fillna(999)
    for stage, lag in STAGES.items():
        for target in range(FIRST_FY + 1, LAST_COMPLETE + 1):
            snapshot = target + lag
            refs_all = [y for y in range(FIRST_FY, snapshot - 2)]   # complete 36 months by the snapshot
            t = old[old.fy == target]
            ages = age_at(t, snapshot)
            month = month_all[t.index].to_numpy()
            actual = t.co36.mean()
            for ref_name, excluded in REFERENCE_SETS.items():
                refs = [y for y in refs_all if y not in excluded]
                if not refs:
                    continue
                dev, n = development(old, refs)
                for method in ("Chain ladder", "Bornhuetter-Ferguson"):
                    proj = project(ages, month, dev, n, method) / len(t)
                    rows.append({"Stage": stage, "TargetFY": target, "SnapshotFY": snapshot,
                                 "References": ref_name, "ReferenceCohorts": f"FY{refs[0]}–FY{refs[-1]}"
                                 if len(refs) > 1 else f"FY{refs[0]}", "Method": method,
                                 "Projected": proj, "Actual": actual, "ActualToProjected": actual / proj})
    return pd.DataFrame(rows)


MODEL_PRIOR = "Bornhuetter-Ferguson, risk-model prior"
FIRST_MODEL_TARGET = 2018   # the first back-test with at least three complete cohorts to fit the model on


class ModelPrior:
    """The risk model (D-020) refitted on a chosen set of complete cohorts, scoring any loans.

    Each back-test refits it on the cohorts that were complete at that back-test's date only, so the
    prior uses no information the forecaster would not have had."""

    def __init__(self, d_old: pd.DataFrame, f_old: pd.DataFrame, train_years):
        self.train = d_old.fy.isin(train_years).to_numpy()
        counts = d_old.loc[self.train, "state"].value_counts()
        self.states = set(counts[counts >= rm.MIN_STATE_LOANS].index)
        fo = self._group(f_old, d_old)
        self.design = rm.Design(fo[self.train], list(rm.FEATURES))
        self.beta = rm.fit(self.design.matrix(fo[self.train]), d_old.co36.to_numpy()[self.train]).params

    def _group(self, f: pd.DataFrame, d: pd.DataFrame) -> pd.DataFrame:
        g = f.copy()
        g["State"] = d.state.where(d.state.isin(self.states), "Other states").to_numpy()
        return g

    def score(self, f: pd.DataFrame, d: pd.DataFrame) -> np.ndarray:
        return rm.predict(self.beta, self.design.matrix(self._group(f, d)))


def model_inputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Loan-level model features for the complete and the recent cohorts, indexed by loan_id."""
    prime = rm.load_prime()
    d_old = rm.load("loans", "co36").set_index("loan_id", drop=False)
    d_new = rm.load("recent_loans", "months_observed").set_index("loan_id", drop=False)
    every_state = set(d_old.state.dropna()) | set(d_new.state.dropna())
    return d_old, rm.features(d_old, prime, every_state), d_new, rm.features(d_new, prime, every_state)


def bf_loans(observed: float, prior: np.ndarray, ages: np.ndarray, dev: np.ndarray) -> float:
    """Bornhuetter-Ferguson with a prior probability for each loan: observed charge-offs plus each loan's
    prior times the share of 36-month development still to come at its age."""
    still = (dev[36] - dev[np.minimum(ages, 36)]) / dev[36]
    return observed + float((prior * still).sum())


def recent_level(old: pd.DataFrame, d_old: pd.DataFrame, p_old: np.ndarray, snapshot: int, refs: list[int],
                 excluded: tuple, dev: np.ndarray, n: int) -> tuple[float, list[int]]:
    """Average of rate / model rate over the three most recent cohorts usable at the snapshot: complete
    cohorts as observed, and the cohort with 24-35 months observed as projected by chain ladder."""
    month_all = old.chargeoff_month.fillna(999)
    staged = snapshot - 2   # 24-35 months observed at the snapshot
    candidates = [y for y in [staged] + sorted((y for y in refs), reverse=True) if y not in excluded][:3]
    ratios = []
    for c in candidates:
        t = old[old.fy == c]
        if c == staged:
            rate = project(age_at(t, snapshot), month_all[t.index].to_numpy(), dev, n, "Chain ladder") / len(t)
        else:
            rate = t.co36.mean()
        ratios.append(rate / p_old[(d_old.fy == c).to_numpy()].mean())
    return float(np.mean(ratios)), candidates


def model_prior_backtests(old: pd.DataFrame, d_old: pd.DataFrame, f_old: pd.DataFrame) -> pd.DataFrame:
    """Back-test the risk-model prior at the 12-23 month stage (FY2025's), refitting the model each time."""
    rows = []
    month_all = old.chargeoff_month.fillna(999)
    stage = next(s for s, lag in STAGES.items() if lag == 1)
    for target in range(FIRST_MODEL_TARGET, LAST_COMPLETE + 1):
        snapshot = target + 1
        complete = list(range(FIRST_FY, snapshot - 2))
        prior_model = ModelPrior(d_old, f_old, complete)
        p_old = prior_model.score(f_old, d_old)
        t = old[old.fy == target]
        ages = age_at(t, snapshot)
        month = month_all[t.index].to_numpy()
        observed = float((month <= ages).sum())
        p_target = pd.Series(p_old, index=d_old.index).loc[t.loan_id].to_numpy()
        for ref_name, excluded in REFERENCE_SETS.items():
            refs = [y for y in complete if y not in excluded]
            dev, n = development(old, refs)
            level, used = recent_level(old, d_old, p_old, snapshot, refs, excluded, dev, n)
            proj = bf_loans(observed, p_target * level, ages, dev) / len(t)
            rows.append({"Stage": stage, "TargetFY": target, "SnapshotFY": snapshot, "References": ref_name,
                         "ReferenceCohorts": f"FY{refs[0]}–FY{refs[-1]}", "Method": MODEL_PRIOR, "Projected": proj,
                         "Actual": t.co36.mean(), "ActualToProjected": t.co36.mean() / proj,
                         "PriorLevel": level, "LevelCohorts": ", ".join(f"FY{c}" for c in used)})
    return pd.DataFrame(rows)


def error_summary(bt: pd.DataFrame) -> pd.DataFrame:
    """Back-test accuracy by stage, references and method: mean absolute log error and the range."""
    g = bt.assign(logerr=np.log(bt.ActualToProjected).abs())
    return (g.groupby(["Stage", "References", "Method"])
             .agg(Tests=("TargetFY", "size"), MeanAbsLogError=("logerr", "mean"),
                  LowRatio=("ActualToProjected", "min"), HighRatio=("ActualToProjected", "max"),
                  MedianRatio=("ActualToProjected", "median"))
             .reset_index())


# ------------------------------------------------------------------ forecast
def forecast(old: pd.DataFrame, new: pd.DataFrame, bt: pd.DataFrame, summary: pd.DataFrame,
             model_rates: pd.DataFrame, inputs: tuple) -> tuple[pd.DataFrame, dict]:
    rows, notes = [], {}
    d_old, f_old, d_new, f_new = inputs
    final_model = ModelPrior(d_old, f_old, range(FIRST_FY, LAST_COMPLETE + 1))   # every cohort complete now
    p_old = pd.Series(final_model.score(f_old, d_old), index=d_old.index)
    p_new = pd.Series(final_model.score(f_new, d_new), index=d_new.index)
    month_new = new.chargeoff_month.fillna(999).to_numpy()
    for fy in range(FIRST_FY, LAST_COMPLETE + 1):
        t = old[old.fy == fy]
        rows.append({"FundingFY": fy, "Status": "Actual", "References": "", "Method": "Observed 36 months",
                     "Loans": len(t), "ChargeOffsToDate": int(t.co36.sum()), "MonthsObserved": "36+",
                     "Rate": t.co36.mean(), "Low": np.nan, "High": np.nan})
    choice = {}
    for stage, lag in STAGES.items():
        fy = SNAPSHOT_YEAR - lag
        t = new[new.fy == fy]
        ages = t.months_observed.to_numpy()
        month = month_new[t.index]
        s = summary[summary.Stage == stage]
        for ref_name, excluded in REFERENCE_SETS.items():
            refs = [y for y in range(FIRST_FY, LAST_COMPLETE + 1) if y not in excluded]
            dev, n = development(old, refs)
            cand = s[s.References == ref_name].set_index("Method")
            classic = cand.loc[["Chain ladder", "Bornhuetter-Ferguson"]]
            best = classic.MeanAbsLogError.idxmin()   # the method with the smaller back-test errors
            choice[(fy, ref_name)] = best
            for method in ("Chain ladder", "Bornhuetter-Ferguson"):
                point = project(ages, month, dev, n, method) / len(t)
                e = cand.loc[method]
                rows.append({"FundingFY": fy, "Status": "Projected" if method == best else "Alternative method",
                             "References": ref_name, "Method": method, "Loans": len(t),
                             "ChargeOffsToDate": int((month <= ages).sum()),
                             "MonthsObserved": f"{ages.min()}–{ages.max()}", "Rate": point,
                             "Low": point * e.LowRatio, "High": point * e.HighRatio})
            if lag != 1:
                continue
            # The risk-model prior: the model refitted on every complete cohort, at the level of the three
            # most recent cohorts (FY2022-FY2023 observed, FY2024 by chain ladder), compared with the
            # long-run prior on the back-tests both have (FY2018 onward).
            fy24 = next(r for r in rows if r["FundingFY"] == fy - 1 and r["References"] == ref_name
                        and r["Method"] == "Chain ladder")
            ratios = [fy24["Rate"] / p_new[(d_new.fy == fy - 1).to_numpy()].mean()]
            ratios += [old[old.fy == c].co36.mean() / p_old[(d_old.fy == c).to_numpy()].mean()
                       for c in (LAST_COMPLETE, LAST_COMPLETE - 1)]
            level = float(np.mean(ratios))
            prior = p_new.loc[t.loan_id].to_numpy() * level
            point = bf_loans(float((month <= ages).sum()), prior, ages, dev) / len(t)
            common = bt[(bt.Stage == stage) & (bt.References == ref_name) & (bt.TargetFY >= FIRST_MODEL_TARGET)]
            err = common.assign(e=np.log(common.ActualToProjected).abs()).groupby("Method").e.mean()
            better = bool(err[MODEL_PRIOR] < err["Bornhuetter-Ferguson"])
            mp = common[common.Method == MODEL_PRIOR].ActualToProjected
            if better and best == "Bornhuetter-Ferguson":
                for r in rows:
                    if r["FundingFY"] == fy and r["References"] == ref_name and r["Status"] == "Projected":
                        r["Status"] = "Alternative method"
            rows.append({"FundingFY": fy, "Status": "Projected" if better else "Sensitivity", "References": ref_name,
                         "Method": MODEL_PRIOR, "Loans": len(t), "ChargeOffsToDate": int((month <= ages).sum()),
                         "MonthsObserved": f"{ages.min()}–{ages.max()}", "Rate": point,
                         "Low": point * mp.min(), "High": point * mp.max()})
            notes.setdefault("model_prior", {})[ref_name] = {
                "level": level, "ratios": ratios, "better": better, "err_model": float(err[MODEL_PRIOR]),
                "err_longrun": float(err["Bornhuetter-Ferguson"]), "tests": int(len(mp)),
                "model_rate": float(p_new.loc[t.loan_id].mean())}
    notes["choice"] = choice

    # FY2026: risk-model rates for its loan mix, at the level of recent cohorts.
    level = model_rates.set_index("FundingFY")
    recent_level = {}
    for ref_name, excluded in REFERENCE_SETS.items():
        obs = {fy: r.Rate for r in pd.DataFrame(rows).itertuples() if r.Status in ("Actual", "Projected")
               and (r.References in ("", ref_name)) for fy in [r.FundingFY]}
        ratios = pd.Series({fy: obs[fy] / level.loc[fy, "ModelRate"] for fy in obs})
        recent = ratios.loc[[2023, 2024, 2025]]
        span = ratios.drop(index=list(excluded), errors="ignore")
        recent_level[ref_name] = {"ratios": ratios, "point": float(recent.mean()), "low": float(span.min()),
                                  "high": float(span.max())}
        t = new[new.fy == SNAPSHOT_YEAR]
        ages = t.months_observed.to_numpy()
        month = month_new[t.index]
        refs = [y for y in range(FIRST_FY, LAST_COMPLETE + 1) if y not in excluded]
        dev, n = development(old, refs)
        p = level.loc[SNAPSHOT_YEAR, "ModelRate"]
        still = np.array([(dev[36] - dev[a]) / dev[36] for a in ages])
        observed = float((month <= ages).sum())
        lv = recent_level[ref_name]

        def bf(mult: float) -> float:   # Bornhuetter-Ferguson with the model's rates as the prior
            return (observed + (level.loc[SNAPSHOT_YEAR, "ScoreSum"] / len(t)) * mult * still.sum()) / len(t)

        rows.append({"FundingFY": SNAPSHOT_YEAR, "Status": "Indicative", "References": ref_name,
                     "Method": "Risk model on the loan mix, recent level", "Loans": len(t),
                     "ChargeOffsToDate": int(observed), "MonthsObserved": f"{ages.min()}–{ages.max()}",
                     "Rate": bf(lv["point"]), "Low": bf(lv["low"]), "High": bf(lv["high"])})
        notes.setdefault("fy2026_model_rate", p)
    notes["levels"] = recent_level
    return pd.DataFrame(rows), notes


def model_rates(old_ids: pd.DataFrame) -> pd.DataFrame:
    """Mean risk-model probability by funding cohort, FY2014-FY2026, from the saved coefficients."""
    coef, intercept, states = rm.load_model()
    prime = rm.load_prime()
    out = []
    for table, extra in (("loans", "co36"), ("recent_loans", "months_observed")):
        d = rm.load(table, extra)
        p = rm.score(rm.features(d, prime, states), coef, intercept)
        out.append(pd.DataFrame({"FundingFY": d.fy, "p": p}))
    m = pd.concat(out).groupby("FundingFY").p.agg(ModelRate="mean", ScoreSum="sum", Loans="size").reset_index()
    return m


def whatif_base(levels: dict[int, float]) -> pd.DataFrame:
    """One year of lending like FY2024-FY2026, by sector, size band and program (SBA Express or standard),
    for the dashboard's what-if page.

    Loans and approved dollars are the FY2024-FY2026 annual average. Expected 36-month rates are the risk
    model's (D-020) probabilities for those loans, scaled by each cohort's level in the forecast (projected
    rate / model rate), so the base reproduces the FY2024-FY2026 projections. The balance per
    charge-off is the FY2014-FY2023 average gross charged off within 36 months per 36-month charge-off,
    by sector, size band and program, or by size band and program where a cell has under 30 charge-offs.
    Expected gross charge-offs = loans x rate x balance per charge-off: gross balances before recoveries,
    including the guaranteed portion, not expected losses."""
    coef, intercept, states = rm.load_model()
    prime = rm.load_prime()
    recent = rm.load("recent_loans", "months_observed")
    recent["p"] = rm.score(rm.features(recent, prime, states), coef, intercept) * recent.fy.map(levels)
    old = rm.load("loans", "co36, gross36_cents")
    for d in (recent, old):
        d["Program"] = np.where(d.program_group == "SBA Express", "Express", "Standard")
    codes = pd.read_csv(PROCESSED / "dim_sector.csv", dtype=str).set_index("Sector").SectorCode
    years = recent.fy.nunique()
    cells = (recent.groupby(["sector", "band", "Program"])
                   .agg(Loans=("p", "size"), ApprovedUSD=("amount_cents", "sum"), Expected=("p", "sum")))
    charged = old[old.co36 == 1]
    fine = charged.groupby(["sector", "band", "Program"]).agg(n=("co36", "size"), g=("gross36_cents", "mean"))
    coarse = charged.groupby(["band", "Program"]).gross36_cents.mean()
    rows = []
    for (sector, band), part in cells.groupby(level=[0, 1]):
        row = {"SectorCode": codes[sector], "SizeOrder": int(band)}
        for prog in ("Express", "Standard"):
            key = (sector, band, prog)
            if key in part.index:
                c = part.loc[key]
                use_fine = key in fine.index and fine.loc[key, "n"] >= 30
                per_co = fine.loc[key, "g"] if use_fine else coarse.get((band, prog), coarse.xs(band).mean())
                row.update({f"{prog}Loans": c.Loans / years, f"{prog}ApprovedUSD": c.ApprovedUSD / 100 / years,
                            f"{prog}Rate": c.Expected / c.Loans, f"{prog}GrossPerChargeOffUSD": per_co / 100})
            else:
                row.update({f"{prog}Loans": 0.0, f"{prog}ApprovedUSD": 0.0, f"{prog}Rate": 0.0,
                            f"{prog}GrossPerChargeOffUSD": 0.0})
        rows.append(row)
    return pd.DataFrame(rows).sort_values(["SectorCode", "SizeOrder"]).reset_index(drop=True)


def prime_monthly() -> pd.DataFrame:
    p = rm.load_prime()
    m = p.resample("MS").mean().loc["2013-10-01":"2026-12-01"]
    return pd.DataFrame({"Month": m.index.strftime("%Y-%m-%d"), "PrimeRate": m.round(4).to_numpy()})


def prime_at_funding(old: pd.DataFrame, new: pd.DataFrame) -> pd.Series:
    p = rm.load_prime()
    both = pd.concat([old[["fy", "funded"]], new[["fy", "funded"]]])
    both["prime"] = p.reindex(pd.to_datetime(both.funded)).to_numpy()
    return both.groupby("fy").prime.mean()


# ------------------------------------------------------------------ outputs
def chart(fc: pd.DataFrame, prime_fy: pd.Series, path: Path) -> None:
    fig = charts.plt.figure(figsize=(9.0, 6.4))
    top = fig.add_axes([0.08, 0.36, 0.89, 0.46])
    low = fig.add_axes([0.08, 0.10, 0.89, 0.17], sharex=top)
    ref = "All earlier cohorts"
    act = fc[fc.Status == "Actual"]
    top.plot(act.FundingFY, act.Rate, color=charts.SERIES[0], marker="o", ms=6, mec=charts.SURFACE, zorder=3)
    proj = fc[(fc.Status == "Projected") & (fc.References == ref)].sort_values("FundingFY")
    ind = fc[(fc.Status == "Indicative") & (fc.References == ref)]
    chain = pd.concat([act.tail(1), proj])
    top.plot(chain.FundingFY, chain.Rate, color=charts.SERIES[1], linestyle=charts.DASH, linewidth=1.8, zorder=2)
    for r in proj.itertuples():
        top.plot([r.FundingFY] * 2, [r.Low, r.High], color=charts.SERIES[1], linewidth=6, alpha=0.28,
                 solid_capstyle="butt", zorder=1)
        top.plot([r.FundingFY], [r.Rate], "o", ms=7, color=charts.SERIES[1], mec=charts.SURFACE, zorder=4)
        text = f"{r.Rate:.1%}\n{100 * r.Low:.1f}–{100 * r.High:.1f}%"
        if r.FundingFY == 2024:   # left of the point, under the dashed line, clear of the next bar
            top.annotate(text, (r.FundingFY, r.Rate), xytext=(-10, -12), textcoords="offset points", ha="right",
                         va="top", fontsize=8.6, color=charts.INK)
        else:                     # above its range bar, clear of the next cohort
            top.annotate(text, (r.FundingFY, r.High), xytext=(0, 5), textcoords="offset points", ha="center",
                         va="bottom", fontsize=8.6, color=charts.INK)
    for r in ind.itertuples():
        top.plot([r.FundingFY] * 2, [r.Low, r.High], color=charts.INK_2, linewidth=6, alpha=0.18,
                 solid_capstyle="butt", zorder=1)
        top.plot([r.FundingFY], [r.Rate], "o", ms=7, mfc=charts.SURFACE, mec=charts.INK_2, mew=1.6, zorder=4)
        top.annotate(f"{r.Rate:.1%}\n{100 * r.Low:.1f}–{100 * r.High:.1f}%\nindicative", (r.FundingFY, r.Rate),
                     xytext=(9, 0),
                     textcoords="offset points", ha="left", va="center", fontsize=8.6, color=charts.INK_2)
    for r in act.itertuples():
        if r.FundingFY in (2014, 2021, 2023):
            above = r.FundingFY == 2023
            top.annotate(f"{r.Rate:.2%}", (r.FundingFY, r.Rate), xytext=(-8, 7) if above else (0, -14),
                         textcoords="offset points", ha="right" if above else "center", fontsize=8.6, color=charts.INK)
    top.yaxis.set_major_locator(charts.MultipleLocator(0.01))
    top.yaxis.set_major_formatter(charts.PercentFormatter(1, decimals=0))
    top.set_ylim(0, max(proj.High.max(), ind.High.max()) * 1.28)
    top.set_xlim(2013.5, 2026.95)
    top.grid(axis="x", visible=False)
    top.tick_params(labelbottom=False)
    top.text(2014, top.get_ylim()[1] * 0.95, "36-month charge-off rate by funding cohort", fontsize=9.2,
             color=charts.INK_2, va="top")
    low.plot(prime_fy.index, prime_fy.values, color=charts.INK_2, linewidth=1.6, marker="o", ms=3.5)
    low.set_ylim(0, 10)
    low.set_yticks([0, 5, 10])
    low.yaxis.set_major_formatter(charts.PercentFormatter(100, decimals=0))
    low.grid(axis="x", visible=False)
    low.text(2014, 9.6, "Prime rate when the cohort was funded (average)", fontsize=9.2, color=charts.INK_2, va="top")
    low.set_xlim(2013.5, 2026.95)
    low.set_xticks(range(2014, 2027))
    low.set_xticklabels([f"FY{y % 100:02d}" for y in range(2014, 2027)], fontsize=8.6)
    p24 = proj[proj.FundingFY == 2024].iloc[0]
    charts._title(fig, f"FY2024 loans are on course for about {p24.Rate:.1%} charged off within three years",
                  "Actual to FY2023; FY2024–FY2025 projected from earlier cohorts' development (FY2025 with a "
                  "risk-model prior), back-test ranges; FY2026 indicative.",
                  source="Source: SBA 7(a) FOIA data as of 2026-09-30; prime rate: Federal Reserve H.15 via FRED (DPRIME).")
    charts._save(fig, path)


def write_report(fc, bt, summary, notes, dev_table, prime_fy, mr, dev_all) -> None:
    out = []
    add = out.append
    ref = "All earlier cohorts"
    p = fc[(fc.Status == "Projected") & (fc.References == ref)].set_index("FundingFY")
    p2 = fc[(fc.Status == "Projected") & (fc.References != ref)].set_index("FundingFY")
    ind = fc[fc.Status == "Indicative"].set_index("References")
    act = fc[fc.Status == "Actual"].set_index("FundingFY")
    add("# Forecast: 36-month charge-off rates for the FY2024–FY2026 cohorts\n")
    add(f"Generated by `python/forecast.py` on {pd.Timestamp.now(tz='UTC'):%Y-%m-%d %H:%M} UTC. Decision D-021 "
        "(Accepted). Rates are the share of a funding cohort charged off within 36 months of first disbursement, "
        "the project's headline measure. As of the 2026-09-30 snapshot, FY2024 loans have 24–35 months of "
        "follow-up, FY2025 loans 12–23 and FY2026 loans 0–11.\n")
    add("## Summary\n")
    for fy in (2024, 2025):
        r = p.loc[fy]
        alt = p2.loc[fy]
        others = fc[(fc.FundingFY == fy) & fc.Status.isin(["Alternative method", "Sensitivity"]) & (fc.References == ref)]
        alternatives = " and ".join(f"{METHOD_TEXT[o.Method]} gives {pct(o.Rate)}" for o in others.itertuples())
        add(f"- **FY{fy}: {pct(r.Rate)}** (range {pct(r.Low)}–{pct(r.High)}), by {METHOD_TEXT[r.Method]}, which had "
            f"the smaller back-test errors at this stage; {alternatives}. {num(r.ChargeOffsToDate)} of its {num(r.Loans)} loans have charged off so far, "
            f"after {r.MonthsObserved} months. Without FY2020–FY2021 among the reference cohorts: {pct(alt.Rate)} "
            f"({pct(alt.Low)}–{pct(alt.High)}).")
        if fy == 2025:
            miss = bt[(bt.Stage.str.startswith("12–23")) & (bt.TargetFY == 2023) & (bt.References == ref) &
                      (bt.Method == r.Method)].iloc[0]
            mp = notes["model_prior"][ref]
            mp2 = notes["model_prior"]["Without FY2020–FY2021"]
            verdict = ("It back-tested better, so it is the projection" if mp["better"] else
                       "It back-tested worse, so the long-run prior stays and the model-based version is a sensitivity")
            add(f"  **Risk-model prior:** this version of Bornhuetter–Ferguson takes its prior from the risk model's "
                f"estimate for FY{fy}'s loan mix ({pct(mp['model_rate'])}, refitted on FY2014–FY2023), scaled to the "
                f"level of FY2022–FY2024 ({ratio(mp['level'])} times the model). On the {mp['tests']} back-tests it "
                f"shares with the long-run prior (FY{FIRST_MODEL_TARGET}–FY{LAST_COMPLETE}), its mean absolute log "
                f"error is {mp['err_model']:.3f} against {mp['err_longrun']:.3f} with every reference cohort, close to "
                f"a tie, and {mp2['err_model']:.3f} against {mp2['err_longrun']:.3f} when the pandemic cohorts are left "
                "out of the level. The second comparison is the closer match: FY2025's level comes from FY2022–FY2024, "
                f"none of them pandemic cohorts. {verdict}; the long-run prior is shown as the alternative.")
            add(f"  FY2025's own experience is still thin ({pct(dev_all[12] / dev_all[36], 0)}–"
                f"{pct(dev_all[23] / dev_all[36], 0)} of a cohort's 36-month charge-offs happen by months 12–23), so "
                "its projection leans mostly on its prior. That is why its range is wide: at this "
                f"stage the back-tests missed FY2023's jump ({pct(miss.Projected)} projected, {pct(miss.Actual)} "
                "actual).")
    i, i2 = ind.loc[ref], ind.loc["Without FY2020–FY2021"]
    add(f"- **FY2026: about {pct(i.Rate, 1)}, indicative** (range {pct(i.Low, 1)}–{pct(i.High, 1)}). Only "
        f"{num(i.ChargeOffsToDate)} of its {num(i.Loans)} loans have charged off, so the estimate comes from its "
        f"loan mix: the risk model gives {pct(notes['fy2026_model_rate'])} at the FY2014–FY2019 level, scaled to the "
        f"average level of FY2023–FY2025 ({ratio(notes['levels'][ref]['point'])} times the model). Without the "
        f"pandemic cohorts in the range: {pct(i2.Low, 1)}–{pct(i2.High, 1)}.")
    add(f"- **For comparison:** FY2023 reached {pct(act.loc[2023, 'Rate'])} and FY2014 {pct(act.loc[2014, 'Rate'])}. "
        f"FY2024 would be {'above' if p.loc[2024, 'Rate'] > act.loc[2023, 'Rate'] else 'below'} FY2023.\n")

    add("## Method\n")
    add("- **Development.** For every month of life up to 36, the reference cohorts (FY2014–FY2023, all observed "
        "for 36 months) give the share of their 36-month charge-offs already reached. A FY2024 loan observed for "
        "30 months is projected from the reference cohorts' development between months 30 and 36.")
    add("- **Two ways to use it.** *Chain ladder* multiplies each loan group's observed charge-offs by the "
        "reference factor to month 36, so a cohort running hot stays hot. *Bornhuetter–Ferguson* adds the "
        "development still to come at the reference cohorts' average rate, so early noise is not multiplied. "
        "The method with the smaller back-test errors at each stage is used, and the other is reported.")
    add("- **Ranges** are the spread of back-test errors: the projection times the lowest and highest ratio of "
        "actual to projected across the back-tests at the same stage. With n back-tests, a new error falls inside "
        "that spread with probability (n−1)/(n+1): about 80% with 8–9 back-tests, 71% with six.")
    add("- **Risk-model prior (FY2025 sensitivity test).** At each back-test date, the risk model is refitted "
        "on the cohorts complete by then, scores the cohort's loans, and is scaled to the level of the three most "
        "recent usable cohorts (observed rate, or the chain-ladder projection for the cohort at 24–35 months, divided "
        "by the model's rate for the same loans). Without FY2020–FY2021 as references, pandemic cohorts are also "
        "skipped when setting the level. Its back-tests start at FY2018, the first with three complete cohorts to "
        "fit on.")
    add("- **FY2026** uses the risk model (D-020): each loan's predicted probability from its approval-time "
        "fields, at the model's FY2014–FY2019 level, times the average observed-to-model ratio of FY2023–FY2025 "
        "(FY2024–FY2025 as projected). Its range runs from the lowest to the highest ratio of any cohort since "
        "FY2014. The few charge-offs already observed are kept, Bornhuetter–Ferguson style.")
    add("- **With and without FY2020–FY2021.** Pandemic relief delayed charge-offs in those cohorts, so every "
        "projection and back-test is also run without them as reference cohorts.\n")
    add("**How much of the 36-month development is reached by each month** (share of 36-month charge-offs):\n")
    add(md_table(["Month of life", *dev_table.columns], [[str(m), *[pct(v, 0) for v in row]]
                                                        for m, row in dev_table.iterrows()]))

    add("\n## Back-tests\n")
    add("Each complete cohort was re-projected from the point FY2024 and FY2025 are at now, using only cohorts "
        "that were complete at that earlier date, and compared with the 36-month rate it actually reached. A ratio "
        "above 1 means the projection was too low.\n")
    add(md_table(["Stage", "References", "Method", "Back-tests", "Mean absolute log error", "Median actual ÷ projected",
                  "Range of actual ÷ projected"], [
        [s.Stage, s.References, METHOD_TEXT[s.Method], s.Tests, f"{s.MeanAbsLogError:.3f}", ratio(s.MedianRatio),
         f"{ratio(s.LowRatio)}–{ratio(s.HighRatio)}"] for s in summary.itertuples()]))
    add("\nEvery back-test, all reference cohorts:\n")
    wide = bt[bt.References == ref].pivot_table(index=["Stage", "TargetFY"], columns="Method",
                                                values=["Projected", "Actual"], aggfunc="first")
    rows = []
    for (stage, fy), r in wide.iterrows():
        rows.append([stage.split(" (")[0], f"FY{fy}", pct(r[("Actual", "Chain ladder")]),
                     pct(r[("Projected", "Chain ladder")]), pct(r[("Projected", "Bornhuetter-Ferguson")])])
    add(md_table(["Stage", "Cohort", "Actual 36-month rate", "Chain ladder", "Bornhuetter–Ferguson"], rows))
    mpb = bt[(bt.Method == MODEL_PRIOR)]
    add("\n**Risk-model prior back-tests** (12–23 months observed):\n")
    add(md_table(["Cohort", "References", "Level from", "Level (× model)", "Projected", "Actual", "Actual ÷ projected"], [
        [f"FY{r.TargetFY}", r.References, r.LevelCohorts, ratio(r.PriorLevel), pct(r.Projected), pct(r.Actual),
         ratio(r.ActualToProjected)] for r in mpb.itertuples()]))

    add("\n## Cohort levels against the risk model\n")
    lv = notes["levels"][ref]["ratios"]
    add("Observed (or projected) rate divided by the risk model's mean probability for the same loans. The model "
        "ranks loans with approval-time fields; this ratio is the part it cannot know at approval.\n")
    add(md_table(["Cohort", "Rate", "Risk model", "Ratio"], [
        [f"FY{fy}", pct(fc[(fc.FundingFY == fy) & fc.Status.isin(["Actual", "Projected"]) &
                          fc.References.isin(["", ref])].Rate.iloc[0]),
         pct(mr.set_index("FundingFY").loc[fy, "ModelRate"]), ratio(v)] for fy, v in lv.items()]))

    add("\n## Prime rate context\n")
    add("Average bank prime rate on the funding dates of each cohort (Federal Reserve H.15 via FRED, series "
        "DPRIME). Variable-rate loans, 85% of FY2024 loans, reprice with prime, so the cohorts funded as prime rose "
        "to 8.5% in 2023 carried higher payments from the start. This is context, not a model input: the risk "
        "model uses each loan's spread over prime instead.\n")
    add(md_table(["Cohort", *[f"FY{y % 100:02d}" for y in prime_fy.index]],
                 [["Prime at funding", *[f"{v:.2f}%" for v in prime_fy.values]]]))
    add("\n![Forecast](../images/forecast.png)\n")
    add("## Limits\n")
    add("- The projections assume FY2024–FY2026 develop like earlier cohorts did from the same age. Conditions "
        "after the snapshot, such as rates or a recession, are not modeled.")
    add("- Back-tests cover one cohort per year, so the ranges rest on 8–9 errors per stage (6 for the risk-model "
        "prior).")
    add("- FY2026 depends on the level chosen for recent cohorts; its range is deliberately wide.")
    add("- Recorded SBA charge-offs only, not realized losses.")
    add(f"\n**Self-checks passed:** {'; '.join(notes['checks'])}.")
    OUT_MD.write_text("\n".join(out) + "\n", encoding="utf-8")


def main() -> int:
    started = time.time()
    old, new = load()
    inputs = model_inputs()
    bt = pd.concat([backtests(old), model_prior_backtests(old, inputs[0], inputs[1])], ignore_index=True)
    summary = error_summary(bt)
    mr = model_rates(old)
    fc, notes = forecast(old, new, bt, summary, mr, inputs)
    prime_fy = prime_at_funding(old, new)
    # Self-checks: the cohorts match the pipeline, and a fully observed cohort projects to itself.
    actual = fc[fc.Status == "Actual"]
    recent = fc[(fc.Status.isin(["Projected", "Indicative"])) & (fc.References == "All earlier cohorts")]
    dev, n = development(old, list(range(FIRST_FY, LAST_COMPLETE + 1)))
    t23 = old[old.fy == 2023]
    full = project(np.full(len(t23), 36), t23.chargeoff_month.fillna(999).to_numpy(), dev, n, "Chain ladder")
    checks = {
        "actual cohorts hold the 490,984 eligible loans and 8,775 charge-offs":
            int(actual.Loans.sum()) == 490984 and int(actual.ChargeOffsToDate.sum()) == 8775,
        "FY2024-FY2026 hold every recent loan": int(recent.Loans.sum()) == len(new),
        "a fully observed cohort (FY2023 at 36 months) projects to its actual rate": int(full) == int(t23.co36.sum()),
    }
    failed = [k for k, ok in checks.items() if not ok]
    if failed:
        raise SystemExit("Forecast self-checks failed: " + "; ".join(failed))
    notes["checks"] = list(checks)
    dev_rows = {}
    for name, excluded in REFERENCE_SETS.items():
        dev, _ = development(old, [y for y in range(FIRST_FY, LAST_COMPLETE + 1) if y not in excluded])
        dev_rows[name] = {m: dev[m] / dev[36] for m in (6, 12, 18, 24, 30, 33, 35)}
    dev_table = pd.DataFrame(dev_rows)
    fc = fc.merge(prime_fy.rename("PrimeAtFunding").reset_index().rename(columns={"fy": "FundingFY"}),
                  on="FundingFY", how="left")
    # "Loans" would clash with the Loans measure in Power BI, which refuses a measure named like a column
    short = {"Observed 36 months": "Observed", "Chain ladder": "Chain ladder", "Bornhuetter-Ferguson": "BF, long-run prior",
             MODEL_PRIOR: "BF, risk-model prior", "Risk model on the loan mix, recent level": "Risk model, loan mix"}
    fc["MethodShort"] = fc.Method.map(short)   # fits the dashboard's table; BF = Bornhuetter-Ferguson
    fc.rename(columns={"Loans": "LoanCount"}).to_csv(PROCESSED / "forecast_cohorts.csv", index=False,
                                                      lineterminator="\n", float_format="%.6g")
    bt.to_csv(PROCESSED / "forecast_backtest.csv", index=False, lineterminator="\n", float_format="%.6g")
    dev_table.rename_axis("MonthOfLife").reset_index().to_csv(PROCESSED / "forecast_development.csv", index=False,
                                                               lineterminator="\n", float_format="%.6g")
    prime_monthly().to_csv(PROCESSED / "prime_rate_monthly.csv", index=False, lineterminator="\n")
    lv = notes["levels"]["All earlier cohorts"]
    wb = whatif_base({2024: float(lv["ratios"][2024]), 2025: float(lv["ratios"][2025]), SNAPSHOT_YEAR: lv["point"]})
    wb.to_csv(PROCESSED / "whatif_base.csv", index=False, lineterminator="\n", float_format="%.8g")
    base_n = (wb.ExpressLoans + wb.StandardLoans).sum()
    base_co = (wb.ExpressLoans * wb.ExpressRate + wb.StandardLoans * wb.StandardRate).sum()
    base_g = (wb.ExpressLoans * wb.ExpressRate * wb.ExpressGrossPerChargeOffUSD
              + wb.StandardLoans * wb.StandardRate * wb.StandardGrossPerChargeOffUSD).sum()
    print(f"what-if base: {base_n:,.0f} loans a year, {base_co:,.0f} expected charge-offs ({base_co / base_n:.2%}), "
          f"${base_g / 1e6:,.1f}M expected gross charge-offs")
    chart(fc, prime_fy, IMAGES / "forecast.png")
    dev_all, _ = development(old, list(range(FIRST_FY, LAST_COMPLETE + 1)))
    write_report(fc, bt, summary, notes, dev_table, prime_fy, mr, dev_all)
    show = fc[fc.Status.isin(["Projected", "Indicative"])]
    for r in show.itertuples():
        print(f"FY{r.FundingFY} {r.Status:<10} {r.References:<24} {r.Method:<42} {r.Rate:.4f} ({r.Low:.4f}-{r.High:.4f})")
    print(f"wrote reports/forecast.md ({time.time() - started:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
