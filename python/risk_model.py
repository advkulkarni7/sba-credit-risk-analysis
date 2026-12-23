"""Risk model: the probability that a loan is charged off within 36 months, from fields known at
approval (project Phase 10, decision D-020, accepted).

Design
- Population and outcome: the 490,984 eligible loans and the 36-month charge-off flag used everywhere
  else in the project.
- Out-of-time test: the model is fitted on the FY2014-FY2019 cohorts and tested on each later funding
  year on its own. FY2022-FY2023 is the headline test: FY2020-FY2021 rates were unusually low during
  pandemic relief, so they are reported but not used to judge the model.
- Features: only fields known when the loan is approved (FEATURES below). Left out: the term (D-015:
  the field may be updated after the outcome), the secondary-market flag (set after approval), the
  guarantee share (set by SBA rules from program and size, and temporarily 90% in FY2021) and lender
  identity. The interest rate enters as its spread over the prime rate on the approval date, so
  pricing is comparable across years when prime moved from 3.25% to 8.5%.
- Model: logistic regression on banded features, fitted by maximum likelihood (statsmodels), so every
  driver is an odds ratio with a confidence interval.

Benchmarks, scored the same way: gradient-boosted trees on the same features (scikit-learn), and,
as a fair-lending check, the logistic model without state. Logistic regression stays the headline
unless boosting is clearly better on FY2022-FY2023: at least 0.01 more AUC, with the 95% interval of
the paired difference above zero.

Writes reports/risk_model.md; data/processed/model_performance.csv, model_calibration.csv,
model_drivers.csv, model_summary.csv and model_coefficients.csv; images/model_by_year.png and
model_calibration.png.
forecast.py scores recent loans with the saved coefficients.

Usage, from the project root, after build.py:
    .venv\\Scripts\\python.exe -I python\\risk_model.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy.stats import rankdata
from sklearn.ensemble import HistGradientBoostingClassifier

sys.path.insert(0, str(Path(__file__).resolve().parent))
import charts  # noqa: E402
from common import IMAGES, PROCESSED, REPORTS, ROOT, connect, md_table, num, pct, ratio  # noqa: E402

TRAIN_YEARS = tuple(range(2014, 2020))
TEST_YEARS = (2020, 2021, 2022, 2023)
HEADLINE = (2022, 2023)
PANDEMIC = (2020, 2021)
PRIME_FILE = ROOT / "data" / "external" / "prime_rate_daily.csv"
COEF_FILE = PROCESSED / "model_coefficients.csv"
OUT_MD = REPORTS / "risk_model.md"
SEED = 20261222
BOOT_REPS = 200          # bootstrap resamples for the AUC intervals
PERMUTATIONS = 5         # shuffles per feature group for permutation importance
MIN_STATE_LOANS = 1500   # training loans a state needs to keep its own coefficient
SMALL_SECTORS = {"Utilities", "Mining, oil and gas", "Public administration", "Management of companies"}

# BusinessAge uses two category schemes (D-015); both map onto these five groups. The earlier
# scheme has no 1-2 year category, so "New" means under 1 year there and up to 2 years later.
BUSINESS_AGE = {
    "Startup, Loan Funds will Open Business": "Startup",
    "New, Less than 1 Year old": "New (up to 2 years)",
    "New Business or 2 years or less": "New (up to 2 years)",
    "Less than 3 years old but at least 2": "Existing (2+ years)",
    "Less than 4 years old but at least 3": "Existing (2+ years)",
    "Less than 5 years old but at least 4": "Existing (2+ years)",
    "Existing, 5 or more years": "Existing (2+ years)",
    "Existing or more than 2 years old": "Existing (2+ years)",
    "Change of Ownership": "Change of ownership",
}
SPREAD_BINS = [-np.inf, 1.5, 2.25, 2.75, 3.75, 5.0, np.inf]   # points over prime; right-closed
SPREAD_LABELS = ["up to 1.5", "1.5–2.25", "2.25–2.75", "2.75–3.75", "3.75–5", "over 5"]
JOB_BINS = [-1, 0, 2, 5, 10, 25, np.inf]
JOB_LABELS = ["0", "1–2", "3–5", "6–10", "11–25", "26+"]

# feature name -> why it is in the model (all are known when the loan is approved)
FEATURES = {
    "Sector": "NAICS sector; the four smallest are grouped",
    "Size band": "approved amount, the project's five bands",
    "Loan type": "revolving line or term loan",
    "Program": "program group (D-014), including SBA Express",
    "Spread over prime": "initial rate minus the prime rate on the approval date",
    "Rate type": "fixed or variable",
    "Collateral": "collateral indicator",
    "Business type": "corporation, individual or partnership",
    "Business age": "harmonized across the two category schemes (D-015)",
    "Franchise": "franchise code or name present",
    "Jobs supported": "lender-reported at approval; zero is its own band",
    "Lender type": "bank (FDIC number), credit union (NCUA number) or non-bank lender",
    "State": f"project state; states with under {MIN_STATE_LOANS:,} training loans are grouped",
}
LEFT_OUT = [
    ("Term in months", "may be updated after the outcome; never used to predict charge-off (D-015)"),
    ("Sold on the secondary market", "set after approval"),
    ("Guarantee share", "set by SBA rules from program and size; 90% for 47% of FY2021 loans under pandemic relief, "
                        "so it would mark that period rather than risk"),
    ("Lender identity, county, ZIP, borrower name", "lender identity is not modeled; borrower details are never "
                                                    "loaded (D-007)"),
    ("Funding year, prime-rate level", "would tie the model to the training years; the year-to-year level is "
                                       "handled in the forecast instead"),
    ("Disbursement timing, payments, status", "known only after approval"),
]
COLUMNS = ("loan_id, fy, approved, amount_cents, sector, band, band_label, facility, program_group, rate, "
           "rate_type, collateral, business_type, business_age, franchise, jobs, state, bank_fdic, bank_ncua")


# ------------------------------------------------------------------ data and features
def load_prime() -> pd.Series:
    """Prime rate for every calendar day: the last published value on or before the day."""
    p = pd.read_csv(PRIME_FILE, parse_dates=["observation_date"])
    p = p[pd.to_numeric(p.DPRIME, errors="coerce").notna()]
    s = p.set_index("observation_date").DPRIME.astype(float)
    return s.asfreq("D").ffill()


def load(table: str = "loans", extra: str = "co36, gross36_cents") -> pd.DataFrame:
    with connect() as con:
        cols = COLUMNS + (", " + extra if extra else "")
        return pd.read_sql_query(f"SELECT {cols} FROM {table} ORDER BY loan_id", con)


def features(d: pd.DataFrame, prime: pd.Series, states: set[str]) -> pd.DataFrame:
    """The model's banded features. `states` are those with their own coefficient."""
    approved = pd.to_datetime(d.approved)
    spread = d.rate.to_numpy(float) - prime.reindex(approved).to_numpy(float)
    f = pd.DataFrame(index=d.index)
    f["Sector"] = d.sector.where(~d.sector.isin(SMALL_SECTORS), "Other small sectors")
    f["Size band"] = d.band_label
    f["Loan type"] = d.facility
    f["Program"] = d.program_group
    f["Spread over prime"] = pd.cut(pd.Series(spread, index=d.index), SPREAD_BINS,
                                    labels=SPREAD_LABELS).astype(object).fillna("not known")
    f["Rate type"] = d.rate_type.map({"F": "Fixed", "V": "Variable"}).fillna("Variable")
    f["Collateral"] = d.collateral.map({"Y": "Yes", "N": "No"}).fillna("Yes")
    f["Business type"] = d.business_type.fillna("CORPORATION").str.title()
    f["Business age"] = d.business_age.map(BUSINESS_AGE).fillna("Not stated")
    f["Franchise"] = d.franchise.map({"Tag present": "Yes", "No tag": "No"})
    f["Jobs supported"] = pd.cut(d.jobs.fillna(0), JOB_BINS, labels=JOB_LABELS).astype(str)
    f["Lender type"] = np.select([d.bank_fdic.notna(), d.bank_ncua.notna()], ["Bank", "Credit union"],
                                 "Non-bank lender")
    f["State"] = d.state.where(d.state.isin(states), "Other states")
    return f


class Design:
    """Dummy coding with the most common training level of each feature as the reference."""

    def __init__(self, train: pd.DataFrame, groups: list[str]):
        self.groups = groups
        self.reference = {g: train[g].value_counts().idxmax() for g in groups}
        self.columns = [(g, level) for g in groups for level in sorted(train[g].unique())
                        if level != self.reference[g]]
        self.slices = {g: [i + 1 for i, (gg, _) in enumerate(self.columns) if gg == g] for g in groups}

    def matrix(self, f: pd.DataFrame) -> np.ndarray:
        x = np.zeros((len(f), 1 + len(self.columns)))
        x[:, 0] = 1.0
        values = {g: f[g].to_numpy() for g in self.groups}
        for j, (g, level) in enumerate(self.columns, start=1):
            x[:, j] = values[g] == level
        return x

    def unseen(self, f: pd.DataFrame) -> dict[str, set]:
        known = {g: {lvl for gg, lvl in self.columns if gg == g} | {self.reference[g]} for g in self.groups}
        return {g: set(f[g].unique()) - known[g] for g in self.groups if set(f[g].unique()) - known[g]}


def fit(x: np.ndarray, y: np.ndarray):
    return sm.Logit(y, x).fit(method="newton", maxiter=100, disp=False)


def predict(beta: np.ndarray, x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-(x @ beta)))


# ------------------------------------------------------------------ metrics
def auc(y: np.ndarray, p: np.ndarray) -> float:
    """Area under the ROC curve (Mann-Whitney, ties counted as half)."""
    r = rankdata(p)
    n1 = y.sum()
    n0 = len(y) - n1
    return float((r[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def auc_interval(y: np.ndarray, p: np.ndarray, reps: int = BOOT_REPS, seed: int = SEED) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(reps):
        idx = rng.integers(0, len(y), len(y))
        draws.append(auc(y[idx], p[idx]))
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return float(lo), float(hi)


def ks(y: np.ndarray, p: np.ndarray) -> float:
    """Largest gap between the cumulative shares of charged-off and other loans, ranked by risk."""
    order = np.argsort(-p, kind="stable")
    ps, ys = p[order], y[order]
    tpr = np.cumsum(ys) / ys.sum()
    fpr = np.cumsum(1 - ys) / (1 - ys).sum()
    last = np.r_[ps[1:] != ps[:-1], True]   # evaluate only where the score changes (ties together)
    return float(np.max(np.abs(tpr - fpr)[last]))


def top_decile_capture(y: np.ndarray, p: np.ndarray) -> float:
    cut = len(p) // 10
    order = np.argsort(-p, kind="stable")
    return float(y[order[:cut]].sum() / y.sum())


def paired_difference(y: np.ndarray, p1: np.ndarray, p2: np.ndarray, reps: int = BOOT_REPS,
                      seed: int = SEED) -> tuple[float, float, float]:
    """AUC(p1) - AUC(p2) on the same loans, with a 95% paired bootstrap interval."""
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(reps):
        idx = rng.integers(0, len(y), len(y))
        draws.append(auc(y[idx], p1[idx]) - auc(y[idx], p2[idx]))
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return auc(y, p1) - auc(y, p2), float(lo), float(hi)


def boosted(f: pd.DataFrame, y: np.ndarray, fit_rows: np.ndarray, groups: list[str]) -> tuple[np.ndarray, int]:
    """Gradient-boosted trees on the same banded features, as categories; predictions for every row.
    Categories unseen in the fitting rows are treated as missing."""
    x = pd.DataFrame({g: pd.Categorical(f[g], categories=sorted(f.loc[fit_rows, g].unique())) for g in groups},
                     index=f.index)
    model = HistGradientBoostingClassifier(learning_rate=0.05, max_iter=600, max_leaf_nodes=31,
                                           min_samples_leaf=200, l2_regularization=1.0, early_stopping=True,
                                           validation_fraction=0.1, n_iter_no_change=30,
                                           categorical_features="from_dtype", random_state=SEED)
    model.fit(x[fit_rows], y[fit_rows])
    return model.predict_proba(x)[:, 1], int(model.n_iter_)


def decile_table(y: np.ndarray, p: np.ndarray, model_name: str) -> pd.DataFrame:
    shifted = level_shift(y, p)
    decile = pd.qcut(rankdata(p, method="ordinal"), 10, labels=False) + 1
    return (pd.DataFrame({"Decile": decile, "y": y, "p": p, "q": shifted})
            .groupby("Decile").agg(Loans=("y", "size"), ChargeOffs=("y", "sum"), ObservedRate=("y", "mean"),
                                   PredictedRate=("p", "mean"), LevelAdjustedRate=("q", "mean"))
            .reset_index().assign(Model=model_name))


def calibration_line(y: np.ndarray, p: np.ndarray) -> tuple[float, float]:
    """Intercept and slope of a logistic regression of the outcome on the model's log-odds."""
    lo = np.log(p / (1 - p))
    res = sm.Logit(y, sm.add_constant(lo)).fit(disp=False)
    return float(res.params[0]), float(res.params[1])


def level_shift(y: np.ndarray, p: np.ndarray) -> np.ndarray:
    """Shift the log-odds so the mean prediction equals the observed rate (shape kept)."""
    lo = np.log(p / (1 - p))
    a, b = -10.0, 10.0
    for _ in range(80):   # bisection on the shift
        mid = (a + b) / 2
        if (1 / (1 + np.exp(-(lo + mid)))).mean() > y.mean():
            b = mid
        else:
            a = mid
    return 1 / (1 + np.exp(-(lo + (a + b) / 2)))


# ------------------------------------------------------------------ analysis
def run(df: pd.DataFrame, f: pd.DataFrame) -> dict:
    started = time.time()
    y = df.co36.to_numpy(int)
    train = df.fy.isin(TRAIN_YEARS).to_numpy()
    groups = list(FEATURES)
    design = Design(f[train], groups)
    x_all = design.matrix(f)
    model = fit(x_all[train], y[train])
    beta = model.params
    p_all = predict(beta, x_all)
    print(f"  fitted {len(beta)} coefficients on {train.sum():,} loans ({time.time() - started:.0f}s)")

    # Baseline: the variables of the existing peer benchmark that are known at approval.
    base_groups = ["Size band", "Loan type", "Program"]
    base_design = Design(f[train], base_groups)
    xb = base_design.matrix(f)
    p_base = predict(fit(xb[train], y[train]).params, xb)

    # Leave-one-year-out within the training years: honest discrimination inside the period.
    loyo = {}
    for year in TRAIN_YEARS:
        held = (df.fy == year).to_numpy()
        part = train & ~held
        d_part = Design(f[part], groups)
        xp = d_part.matrix(f[held])
        loyo[year] = auc(y[held], predict(fit(d_part.matrix(f[part]), y[part]).params, xp))
    print(f"  leave-one-year-out fits done ({time.time() - started:.0f}s)")

    # Benchmark: gradient-boosted trees, fitted and scored the same way (including held-out years).
    p_boost, boost_iters = boosted(f, y, train, groups)
    loyo_boost = {}
    for year in TRAIN_YEARS:
        held = (df.fy == year).to_numpy()
        loyo_boost[year] = auc(y[held], boosted(f, y, train & ~held, groups)[0][held])
    print(f"  boosted benchmark done, {boost_iters} trees ({time.time() - started:.0f}s)")

    # Fair-lending check: the logistic model without state.
    no_state = [g for g in groups if g != "State"]
    dn = Design(f[train], no_state)
    xn = dn.matrix(f)
    p_nostate = predict(fit(xn[train], y[train]).params, xn)
    loyo_nostate = {}
    for year in TRAIN_YEARS:
        held = (df.fy == year).to_numpy()
        part = train & ~held
        d_part = Design(f[part], no_state)
        loyo_nostate[year] = auc(y[held], predict(fit(d_part.matrix(f[part]), y[part]).params,
                                                  d_part.matrix(f[held])))
    print(f"  no-state check done ({time.time() - started:.0f}s)")

    rows = []
    for year in sorted(df.fy.unique()):
        m = (df.fy == year).to_numpy()
        yy, pp = y[m], p_all[m]
        role = "training" if year in TRAIN_YEARS else ("test, pandemic years" if year in PANDEMIC else "test")
        held_out = year in TRAIN_YEARS
        lo, hi = auc_interval(yy, pp) if not held_out else (np.nan, np.nan)
        blo, bhi = auc_interval(yy, p_boost[m]) if not held_out else (np.nan, np.nan)
        nlo, nhi = auc_interval(yy, p_nostate[m]) if not held_out else (np.nan, np.nan)
        row = {"FundingFY": int(year), "Role": role, "Loans": int(m.sum()), "ChargeOffs": int(yy.sum()),
               "ObservedRate": yy.mean(), "PredictedRate": pp.mean(), "ObservedToPredicted": yy.mean() / pp.mean(),
               "AUC": loyo[year] if held_out else auc(yy, pp), "AUCLower": lo, "AUCUpper": hi,
               "BoostedAUC": loyo_boost[year] if held_out else auc(yy, p_boost[m]), "BoostedAUCLower": blo,
               "BoostedAUCUpper": bhi, "BoostedObservedToPredicted": yy.mean() / p_boost[m].mean(),
               "NoStateAUC": loyo_nostate[year] if held_out else auc(yy, p_nostate[m]), "NoStateAUCLower": nlo,
               "NoStateAUCUpper": nhi,
               "BaselineAUC": auc(yy, p_base[m]), "KS": ks(yy, pp), "TopDecileCapture": top_decile_capture(yy, pp),
               "Brier": float(np.mean((pp - yy) ** 2))}
        rows.append(row)
    perf = pd.DataFrame(rows)
    head = df.fy.isin(HEADLINE).to_numpy()
    yh, ph = y[head], p_all[head]
    h_lo, h_hi = auc_interval(yh, ph)
    cal_a, cal_b = calibration_line(yh, ph)
    pooled = {"Loans": int(head.sum()), "ChargeOffs": int(yh.sum()), "ObservedRate": yh.mean(),
              "PredictedRate": ph.mean(), "AUC": auc(yh, ph), "AUCLower": h_lo, "AUCUpper": h_hi,
              "BaselineAUC": auc(yh, p_base[head]), "KS": ks(yh, ph), "TopDecileCapture": top_decile_capture(yh, ph),
              "CalibrationIntercept": cal_a, "CalibrationSlope": cal_b}
    # The same pooled scores for the benchmarks, and paired differences against the headline model.
    def scores(name: str, role: str, p: np.ndarray) -> dict:
        lo_, hi_ = auc_interval(yh, p[head])
        a_, b_ = calibration_line(yh, p[head])
        return {"Model": name, "Role": role, "AUC": auc(yh, p[head]), "AUCLower": lo_, "AUCUpper": hi_,
                "AUCFY2022": auc(y[(df.fy == 2022).to_numpy()], p[(df.fy == 2022).to_numpy()]),
                "AUCFY2023": auc(y[(df.fy == 2023).to_numpy()], p[(df.fy == 2023).to_numpy()]),
                "TopDecileCapture": top_decile_capture(yh, p[head]), "CalibrationSlope": b_,
                "CalibrationIntercept": a_, "ObservedRate": yh.mean(), "PredictedRate": p[head].mean(),
                "ObservedToPredicted": yh.mean() / p[head].mean()}
    boost_diff = paired_difference(yh, p_boost[head], ph)
    state_diff = paired_difference(yh, ph, p_nostate[head])
    boost_better = boost_diff[0] >= 0.01 and boost_diff[1] > 0
    summary = pd.DataFrame([
        scores("Logistic regression", "headline" if not boost_better else "benchmark", p_all),
        scores("Gradient boosting", "headline" if boost_better else "benchmark", p_boost),
        scores("Logistic regression without state", "fair-lending check", p_nostate),
        scores("Baseline: size, loan type and program", "baseline", p_base)])
    comparison = {"boost_diff": boost_diff, "state_diff": state_diff, "boost_better": boost_better,
                  "boost_trees": boost_iters}
    print(f"  test metrics done ({time.time() - started:.0f}s)")

    # Calibration by risk decile in the headline test, before and after matching the level.
    cal = pd.concat([decile_table(yh, ph, "Logistic regression"),
                     decile_table(yh, p_boost[head], "Gradient boosting")], ignore_index=True)

    # Permutation importance on the headline test: AUC lost when one feature group is shuffled.
    rng = np.random.default_rng(SEED)
    xh = x_all[head]
    eta = xh @ beta
    base_auc = pooled["AUC"]
    importance = {}
    for g in groups:
        cols = design.slices[g]
        part = xh[:, cols] @ beta[cols]
        drops = []
        for _ in range(PERMUTATIONS):
            perm = rng.permutation(len(eta))
            drops.append(base_auc - auc(yh, eta - part + part[perm]))
        importance[g] = float(np.mean(drops))
    print(f"  permutation importance done ({time.time() - started:.0f}s)")

    # Parsimony check: the six most important features alone, fitted and tested the same way.
    top6 = [g for g, _ in sorted(importance.items(), key=lambda t: -t[1])[:6]]
    d6 = Design(f[train], top6)
    x6 = d6.matrix(f)
    p6 = predict(fit(x6[train], y[train]).params, x6)
    reduced = {"features": top6, "AUC": auc(yh, p6[head])}

    # Odds ratios with 95% intervals, and each level's training count and rate.
    se = model.bse
    drivers = []
    ftrain, ytrain = f[train], y[train]
    for g in groups:
        ref = design.reference[g]
        counts = ftrain[g].value_counts()
        rates = pd.Series(ytrain, index=ftrain.index).groupby(ftrain[g]).mean()
        drivers.append({"Feature": g, "Level": ref, "Reference": True, "Coefficient": 0.0, "OddsRatio": 1.0,
                        "Lower": np.nan, "Upper": np.nan, "TrainingLoans": int(counts[ref]),
                        "TrainingRate": float(rates[ref]), "GroupImportance": importance[g]})
        for j in design.slices[g]:
            level = design.columns[j - 1][1]
            drivers.append({"Feature": g, "Level": level, "Reference": False, "Coefficient": float(beta[j]),
                            "OddsRatio": float(np.exp(beta[j])), "Lower": float(np.exp(beta[j] - 1.96 * se[j])),
                            "Upper": float(np.exp(beta[j] + 1.96 * se[j])), "TrainingLoans": int(counts[level]),
                            "TrainingRate": float(rates[level]), "GroupImportance": importance[g]})
    drivers = pd.DataFrame(drivers)
    coefficients = pd.DataFrame([{"Feature": "(intercept)", "Level": "", "Coefficient": float(beta[0]),
                                  "StdError": float(se[0])}] +
                                [{"Feature": g, "Level": lvl, "Coefficient": float(beta[j]), "StdError": float(se[j])}
                                 for j, (g, lvl) in enumerate(design.columns, start=1)] +
                                [{"Feature": g, "Level": design.reference[g], "Coefficient": 0.0, "StdError": 0.0}
                                 for g in groups])
    return {"perf": perf, "pooled": pooled, "cal": cal, "drivers": drivers, "coefficients": coefficients,
            "summary": summary, "comparison": comparison,
            "importance": importance, "design": design, "reduced": reduced, "model": model, "train_n": int(train.sum()),
            "train_events": int(ytrain.sum()), "train_rate": float(ytrain.mean()),
            "train_pred": float(p_all[train].mean()), "unseen": design.unseen(f[~train]),
            "n_params": len(beta), "states": sorted({lvl for g, lvl in design.columns if g == "State"} |
                                                     {design.reference["State"]} - {"Other states"})}


# ------------------------------------------------------------------ scoring (used by forecast.py)
def load_model() -> tuple[dict[tuple[str, str], float], float, set[str]]:
    """Coefficients saved by this script: {(feature, level): coefficient}, intercept, modeled states."""
    c = pd.read_csv(COEF_FILE, keep_default_na=False)
    intercept = float(c.loc[c.Feature == "(intercept)", "Coefficient"].iloc[0])
    coef = {(r.Feature, r.Level): float(r.Coefficient) for r in c.itertuples() if r.Feature != "(intercept)"}
    states = {lvl for (g, lvl) in coef if g == "State"} - {"Other states"}
    return coef, intercept, states


def score(f: pd.DataFrame, coef: dict[tuple[str, str], float], intercept: float) -> np.ndarray:
    eta = np.full(len(f), intercept)
    for g in FEATURES:
        levels = f[g].to_numpy()
        missing = set(levels) - {lvl for (gg, lvl) in coef if gg == g}
        if missing:
            raise SystemExit(f"Feature {g} has levels the model has not seen: {sorted(missing)}")
        eta += np.array([coef[(g, lvl)] for lvl in levels])
    return 1.0 / (1.0 + np.exp(-eta))


# ------------------------------------------------------------------ outputs
def chart_by_year(perf: pd.DataFrame, path: Path) -> None:
    fig, ax = charts._figure(height=5.0, left=0.09)
    off = 0.17
    ax.plot(perf.FundingFY, perf.BaselineAUC, "o", ms=5.5, color=charts.CONTEXT, zorder=2)
    for r in perf.itertuples():
        held = r.Role == "training"
        for dx, value, lo, hi, color, marker in ((-off, r.AUC, r.AUCLower, r.AUCUpper, charts.SERIES[0], "o"),
                                                 (off, r.BoostedAUC, r.BoostedAUCLower, r.BoostedAUCUpper,
                                                  charts.SERIES[1], "D")):
            x = r.FundingFY + dx
            if not held:
                ax.plot([x, x], [lo, hi], color=color, linewidth=1.4, zorder=3)
            ax.plot([x], [value], marker, ms=6.5 if marker == "o" else 5.5, mfc=charts.SURFACE if held else color,
                    mec=color, mew=1.6, zorder=4)
        if not held:
            ax.annotate(f"{r.AUC:.2f}", (r.FundingFY - off, r.AUCUpper), xytext=(0, 5), textcoords="offset points",
                        ha="center", fontsize=8.8, color=charts.INK)
    ax.axvspan(2019.5, 2021.5, color="#f3f5f8", zorder=0)
    ax.text(2020.5, 0.535, "Pandemic relief", ha="center", fontsize=8.6, color=charts.INK_2)
    ax.text(2016.5, 0.535, "Training years (each held out in turn)", ha="center", fontsize=8.6, color=charts.INK_2)
    last = perf.iloc[-1]
    for y, text, color in ((last.AUC + 0.012, "Logistic regression (headline)", charts.INK),
                           (last.BoostedAUC - 0.012, "Gradient boosting (benchmark)", charts.INK),
                           (last.BaselineAUC, "Baseline: size, loan type, program", charts.INK_2)):
        ax.annotate(text, (last.FundingFY + 0.35, y), xytext=(4, 0), textcoords="offset points", va="center",
                    fontsize=8.6, color=color)
    ax.set_xlim(2013.4, 2026.9)
    ax.set_xticks(perf.FundingFY)
    ax.set_xticklabels([f"FY{y}" for y in perf.FundingFY], fontsize=8.6)
    ax.set_ylim(0.5, max(0.8, perf[["AUCUpper", "BoostedAUCUpper"]].max().max() + 0.03))
    ax.set_ylabel("AUC (0.5 = chance)")
    ax.grid(axis="x", visible=False)
    h = perf[perf.FundingFY.isin(HEADLINE)]
    charts._title(fig, f"The risk model ranks loans consistently: AUC {h.AUC.min():.2f}–{h.AUC.max():.2f} on FY2022–FY2023",
                  "Fitted on FY2014–FY2019. Blue: logistic regression; orange: boosted trees; filled marks: "
                  "out-of-time tests with 95% intervals.")
    charts._save(fig, path)


def chart_calibration(cal: pd.DataFrame, pooled: dict, path: Path) -> None:
    cal = cal[cal.Model == "Logistic regression"].reset_index(drop=True)
    fig, ax = charts._figure(height=5.0, left=0.09)
    ax.plot(cal.Decile, cal.ObservedRate, color=charts.SERIES[0], marker="o", ms=6.5, mec=charts.SURFACE, zorder=4)
    ax.plot(cal.Decile, cal.PredictedRate, color=charts.SERIES[1], marker="o", ms=5.5, mec=charts.SURFACE, zorder=3)
    ax.plot(cal.Decile, cal.LevelAdjustedRate, color=charts.INK_2, linestyle=charts.DASH, linewidth=1.4, zorder=2)
    end = cal.iloc[-1]
    labels = [(end.ObservedRate, "Observed", charts.INK), (end.PredictedRate, "Model as fitted", charts.INK),
              (end.LevelAdjustedRate, "Model, level matched", charts.INK_2)]
    labels.sort(key=lambda t: t[0])
    for i, (yv, text, color) in enumerate(labels):   # keep end labels apart
        offset = (-12, 0, 12)[i] if abs(labels[-1][0] - labels[0][0]) < 0.01 else 0
        ax.annotate(text, (10, yv), xytext=(8, offset), textcoords="offset points", va="center", fontsize=9,
                    color=color)
    ax.set_xlim(0.6, 12.2)
    ax.set_xticks(range(1, 11))
    ax.set_xlabel("Risk decile in FY2022–FY2023 (1 = lowest predicted risk)")
    ax.yaxis.set_major_formatter(charts.PercentFormatter(1, decimals=0))
    ax.set_ylim(0, None)
    ax.grid(axis="x", visible=False)
    gap = pooled["ObservedRate"] / pooled["PredictedRate"] - 1
    charts._title(fig, f"Riskier deciles charge off more, but FY2022–FY2023 ran {gap:.0%} above the model's level",
                  f"36-month charge-off rate by predicted-risk decile. Top decile: "
                  f"{pct(cal.ObservedRate.iloc[-1], 1)} observed; bottom decile: {pct(cal.ObservedRate.iloc[0], 1)}.")
    charts._save(fig, path)


def write_report(r: dict, df: pd.DataFrame, f: pd.DataFrame) -> None:
    perf, pooled, drivers, imp = r["perf"], r["pooled"], r["drivers"], r["importance"]
    cal_all = r["cal"]
    cal = cal_all[cal_all.Model == "Logistic regression"].reset_index(drop=True)
    cal_b = cal_all[cal_all.Model == "Gradient boosting"].reset_index(drop=True)
    summ = r["summary"].set_index("Model")
    cmp_ = r["comparison"]
    lr, gb, ns = (summ.loc["Logistic regression"], summ.loc["Gradient boosting"],
                  summ.loc["Logistic regression without state"])
    out = []
    add = out.append
    add("# Risk model: probability of a charge-off within 36 months\n")
    add(f"Generated by `python/risk_model.py` on {pd.Timestamp.now(tz='UTC'):%Y-%m-%d %H:%M} UTC. Decision D-020 "
        "(Accepted). The model scores each loan with fields known when it is approved and is tested out of time: "
        "fitted on the FY2014–FY2019 cohorts, then judged on each later funding year. Results describe how "
        "approval-time characteristics are associated with charge-offs; they are not causes.\n")
    test = perf[perf.FundingFY.isin(HEADLINE)]
    pan = perf[perf.FundingFY.isin(PANDEMIC)]
    add("## Summary\n")
    add(f"- **Ranking holds out of time.** On FY2022–FY2023 loans, which the model never saw, the AUC is "
        f"{ratio(pooled['AUC'])} (95% CI {ratio(pooled['AUCLower'])}–{ratio(pooled['AUCUpper'])}), against "
        f"{ratio(pooled['BaselineAUC'])} for a baseline with only size, loan type and program. The riskiest tenth of "
        f"loans holds {pct(pooled['TopDecileCapture'], 0)} of their charge-offs. By year: FY2022 "
        f"{ratio(test.AUC.iloc[0])}, FY2023 {ratio(test.AUC.iloc[1])}.")
    d, dlo, dhi = cmp_["boost_diff"]
    verdict = ("is clearly better, so it becomes the headline" if cmp_["boost_better"] else
               "is not clearly better (the rule: at least 0.01 more AUC, with the paired interval above zero), so "
               "logistic regression stays the headline: it is simpler and its drivers read as odds ratios")
    add(f"- **Benchmark:** gradient-boosted trees on the same features (scikit-learn, {cmp_['boost_trees']} trees) "
        f"score AUC {ratio(gb.AUC, 3)} ({ratio(gb.AUCLower)}–{ratio(gb.AUCUpper)}) on FY2022–FY2023, against "
        f"{ratio(lr.AUC, 3)} for the logistic model: a difference of {d:+.3f} (paired 95% CI {dlo:+.3f} to "
        f"{dhi:+.3f}). Boosting {verdict}.")
    s, slo, shi = cmp_["state_diff"]
    add(f"- **Fair-lending check:** without state, the logistic model scores AUC {ratio(ns.AUC, 3)} "
        f"({ratio(ns.AUCLower)}–{ratio(ns.AUCUpper)}); state adds {s:+.3f} (paired 95% CI {slo:+.3f} to {shi:+.3f}). "
        f"FY2022 {ratio(ns.AUCFY2022)}, FY2023 {ratio(ns.AUCFY2023)} without state, against "
        f"{ratio(lr.AUCFY2022)} and {ratio(lr.AUCFY2023)} with it.")
    add(f"- **The level does not hold.** The model, fitted on FY2014–FY2019, predicts "
        f"{pct(pooled['PredictedRate'])} for FY2022–FY2023; {pct(pooled['ObservedRate'])} was observed. Year to year, "
        f"observed ÷ predicted runs from {ratio(perf.ObservedToPredicted.min())} (FY"
        f"{int(perf.loc[perf.ObservedToPredicted.idxmin(), 'FundingFY'])}) to {ratio(perf.ObservedToPredicted.max())} "
        f"(FY{int(perf.loc[perf.ObservedToPredicted.idxmax(), 'FundingFY'])}). Approval-time fields rank loans well, "
        "but the overall level moves with conditions after approval, so the forecast sets the level separately.")
    add(f"- **Pandemic years:** AUC {ratio(pan.AUC.iloc[0])} (FY2020) and {ratio(pan.AUC.iloc[1])} (FY2021), with "
        f"rates at {ratio(pan.ObservedToPredicted.iloc[0])} and {ratio(pan.ObservedToPredicted.iloc[1])} times the "
        "model's level. They are reported, not used to judge the model.")
    top = sorted(imp.items(), key=lambda t: -t[1])
    add(f"- **Strongest associations** (AUC lost on FY2022–FY2023 when the feature is shuffled): "
        + "; ".join(f"{g.lower()} {v:.3f}" for g, v in top[:5]) + ".")

    def odds(feature: str, level: str) -> str:
        row = drivers[(drivers.Feature == feature) & (drivers.Level == level)].iloc[0]
        return f"{ratio(row.OddsRatio)} times the odds ({ratio(row.Lower)}–{ratio(row.Upper)})"
    add(f"- **In plain terms**, holding the other features constant: loans above $1M are associated with "
        f"{odds('Size band', 'Above $1M')} of a charge-off compared with loans up to $50K; a spread above 5 points "
        f"over prime with {odds('Spread over prime', 'over 5')} compared with 2.25–2.75 points; no collateral with "
        f"{odds('Collateral', 'No')}; transportation with {odds('Sector', 'Transportation and warehousing')} compared "
        "with accommodation and food services. These are associations, not effects.\n")

    add("## Design\n")
    add(f"- **Population and outcome:** the {num(len(df))} eligible loans, and the 36-month charge-off flag used "
        "throughout the project.")
    add(f"- **Training:** FY2014–FY2019, {num(r['train_n'])} loans and {num(r['train_events'])} charge-offs "
        f"({pct(r['train_rate'])}). **Tests:** each later funding year on its own; FY2022–FY2023 is the headline "
        "test, because FY2020–FY2021 rates were unusually low during pandemic relief.")
    add(f"- **Model:** logistic regression on banded features, maximum likelihood, {r['n_params']} coefficients. Each "
        "feature's reference level is its most common training value. In the training data the mean prediction "
        f"equals the observed rate ({pct(r['train_pred'])} vs {pct(r['train_rate'])}), as maximum likelihood "
        "guarantees.")
    add("- **Within the training years**, each year was also held out in turn and predicted by a model fitted on "
        "the other five (the training rows in the table below).")
    add("- **Spread over prime:** the initial interest rate minus the bank prime rate on the approval date "
        "(Federal Reserve H.15, FRED series DPRIME, `data/external/`).\n")
    add(md_table(["Feature", "What it is"], [[k, v] for k, v in FEATURES.items()]))
    add("\n**Left out on purpose:**\n")
    add(md_table(["Field", "Reason"], [[a, b] for a, b in LEFT_OUT]))
    if r["unseen"]:
        add(f"\nLevels in test years that training never saw (scored at the reference): {r['unseen']}.")

    add("\n## Results by funding year\n")
    add(md_table(["Funding year", "Role", "Loans", "Charge-offs", "Observed", "Predicted", "Observed ÷ predicted",
                  "AUC (95% CI)", "Boosted AUC", "AUC without state", "Baseline AUC", "KS", "Top-decile capture"], [
        [f"FY{int(p.FundingFY)}", p.Role, num(p.Loans), num(p.ChargeOffs), pct(p.ObservedRate), pct(p.PredictedRate),
         ratio(p.ObservedToPredicted),
         ratio(p.AUC) + (f" ({ratio(p.AUCLower)}–{ratio(p.AUCUpper)})" if p.Role != "training" else " (held out)"),
         ratio(p.BoostedAUC), ratio(p.NoStateAUC), ratio(p.BaselineAUC), ratio(p.KS), pct(p.TopDecileCapture, 0)]
        for p in perf.itertuples()]))
    add(f"\nFY2022–FY2023 pooled: AUC {ratio(pooled['AUC'])} ({ratio(pooled['AUCLower'])}–{ratio(pooled['AUCUpper'])}), "
        f"KS {ratio(pooled['KS'])}, calibration slope {ratio(pooled['CalibrationSlope'])} (1.00 = spread of risk "
        f"right), intercept {ratio(pooled['CalibrationIntercept'])} (above 0 = level too low).\n")
    add("![AUC by funding year](../images/model_by_year.png)\n")
    add("**The models side by side, FY2022–FY2023 pooled:**\n")
    add(md_table(["Model", "Role", "AUC (95% CI)", "FY2022", "FY2023", "Top-decile capture", "Calibration slope",
                  "Observed ÷ predicted"], [
        [m, s.Role, f"{ratio(s.AUC, 3)} ({ratio(s.AUCLower)}–{ratio(s.AUCUpper)})", ratio(s.AUCFY2022),
         ratio(s.AUCFY2023), pct(s.TopDecileCapture, 0), ratio(s.CalibrationSlope), ratio(s.ObservedToPredicted)]
        for m, s in summ.iterrows()]))
    add("")

    add("## Calibration\n")
    add(f"Risk deciles of the FY2022–FY2023 loans. *Model as fitted* is the FY2014–FY2019 model; *level matched* "
        f"shifts its log-odds by one constant so the average matches FY2022–FY2023 "
        f"({pct(pooled['ObservedRate'])}), keeping the ranking.\n")
    add(md_table(["Risk decile", "Loans", "Charge-offs", "Observed", "Model as fitted", "Model, level matched"], [
        [int(c.Decile), num(c.Loans), num(c.ChargeOffs), pct(c.ObservedRate), pct(c.PredictedRate),
         pct(c.LevelAdjustedRate)] for c in cal.itertuples()]))
    worst = (cal.LevelAdjustedRate - cal.ObservedRate).abs()
    add(f"\nThe riskiest decile charges off {ratio(cal.ObservedRate.iloc[-1] / cal.ObservedRate.iloc[0], 1)} times as "
        f"often as the safest. Once the level is matched, every decile is within {100 * worst.max():.1f} points of "
        f"its observed rate (largest gap: decile {int(cal.Decile[worst.idxmax()])}). The calibration slope of "
        f"{ratio(pooled['CalibrationSlope'])} means the model spreads risk slightly more widely than FY2022–FY2023 "
        "showed.")
    worst_b = (cal_b.LevelAdjustedRate - cal_b.ObservedRate).abs()
    add(f"\nThe boosted benchmark calibrates similarly: slope {ratio(gb.CalibrationSlope)}, top decile "
        f"{pct(cal_b.ObservedRate.iloc[-1])} observed against {pct(cal_b.PredictedRate.iloc[-1])} predicted, and "
        f"within {100 * worst_b.max():.1f} points in every decile once the level is matched. Both decile tables are "
        "in `data/processed/model_calibration.csv`.\n")
    add("![Calibration by decile](../images/model_calibration.png)\n")

    add("## Drivers\n")
    add("**Associations, not effects.** Importance is the AUC lost on FY2022–FY2023 when one feature's values are "
        f"shuffled across loans (average of {PERMUTATIONS} shuffles). An odds ratio compares loans at one level with "
        "loans at the feature's reference level, holding the other features constant: 2.0 means the level is "
        "associated with double the odds of a charge-off, 0.5 with half. Intervals are 95% Wald intervals from the "
        "training fit.\n")
    rows = []
    for g, v in top:
        d = drivers[(drivers.Feature == g) & ~drivers.Reference & (drivers.TrainingLoans >= 500)]
        ref = drivers[(drivers.Feature == g) & drivers.Reference].iloc[0]
        hi = d.loc[d.OddsRatio.idxmax()] if len(d) else None
        lo = d.loc[d.OddsRatio.idxmin()] if len(d) else None
        rows.append([g, f"{v:.3f}", ref.Level,
                     f"{hi.Level}: {ratio(hi.OddsRatio)} ({ratio(hi.Lower)}–{ratio(hi.Upper)})" if hi is not None else "",
                     f"{lo.Level}: {ratio(lo.OddsRatio)} ({ratio(lo.Lower)}–{ratio(lo.Upper)})" if lo is not None else ""])
    add(md_table(["Feature", "AUC lost when shuffled", "Reference level", "Level associated with the highest odds",
                  "Level associated with the lowest odds"], rows))
    add("\nLevels with at least 500 training loans. Every coefficient is in `data/processed/model_drivers.csv`.\n")
    red = r["reduced"]
    add(f"**Parsimony check.** A model with only the six most important features ({', '.join(red['features']).lower()}) "
        f"scores AUC {ratio(red['AUC'], 3)} on FY2022–FY2023, against {ratio(pooled['AUC'], 3)} for all "
        f"{len(FEATURES)}. The other features add little ranking power out of time, although several are significant "
        "in training (startups, franchises and individual borrowers run higher). The full model is kept for its "
        "drivers; either version supports the same conclusions.\n")

    add("## Limits and use\n")
    add("- **Use:** portfolio monitoring, forecasting and what-if analysis, not individual credit decisions. A model "
        "for approving loans would need a fair-lending review, in particular of geography.")
    add("- **Missing information:** credit scores, financial statements, collateral values and lender underwriting "
        "notes are not in the data, so the model ranks loans by observable characteristics only.")
    add("- **Level:** charge-off levels shift with conditions after approval (FY2023 ran far above FY2021). The "
        "model's level is a training-period average; the forecast calibrates it to recent cohorts.")
    add("- **Business age** combines two category schemes (D-015); the earlier scheme has no 1–2 year category.")
    add("- **Jobs supported** is lender-reported, with many zeros (D-015).")
    add(f"\n**Self-checks passed:** {'; '.join(r['checks'])}.")
    OUT_MD.write_text("\n".join(out) + "\n", encoding="utf-8")


def main() -> int:
    started = time.time()
    df = load()
    prime = load_prime()
    counts = df[df.fy.isin(TRAIN_YEARS)].state.value_counts()
    states = set(counts[counts >= MIN_STATE_LOANS].index)
    f = features(df, prime, states)
    r = run(df, f)
    perf = r["perf"]
    # Self-checks: maximum likelihood with an intercept reproduces the training rate exactly, and the
    # yearly results cover every eligible loan and charge-off.
    checks = {
        "training mean prediction equals the training rate": abs(r["train_pred"] - r["train_rate"]) < 1e-9,
        "results cover the 490,984 eligible loans": int(perf.Loans.sum()) == 490984,
        "results cover the 8,775 charge-offs": int(perf.ChargeOffs.sum()) == 8775,
    }
    failed = [k for k, ok in checks.items() if not ok]
    if failed:
        raise SystemExit("Risk model self-checks failed: " + "; ".join(failed))
    r["checks"] = list(checks)
    # "Loans" would clash with the Loans measure in Power BI, which refuses a measure named like a column
    perf.rename(columns={"Loans": "LoanCount"}).to_csv(PROCESSED / "model_performance.csv", index=False,
                                                        lineterminator="\n", float_format="%.6g")
    r["cal"].rename(columns={"Loans": "LoanCount"}).to_csv(PROCESSED / "model_calibration.csv", index=False,
                                                            lineterminator="\n", float_format="%.6g")
    r["summary"].to_csv(PROCESSED / "model_summary.csv", index=False, lineterminator="\n", float_format="%.6g")
    (r["drivers"].assign(Reference=r["drivers"].Reference.map({True: "Yes", False: "No"}))
     .to_csv(PROCESSED / "model_drivers.csv", index=False, lineterminator="\n", float_format="%.6g"))
    r["coefficients"].to_csv(COEF_FILE, index=False, lineterminator="\n", float_format="%.10g")
    chart_by_year(perf, IMAGES / "model_by_year.png")
    chart_calibration(r["cal"], r["pooled"], IMAGES / "model_calibration.png")
    write_report(r, df, f)
    p = r["pooled"]
    c = r["comparison"]
    print(f"boosted minus logistic {c['boost_diff'][0]:+.4f} ({c['boost_diff'][1]:+.4f} to {c['boost_diff'][2]:+.4f}); "
          f"state adds {c['state_diff'][0]:+.4f} ({c['state_diff'][1]:+.4f} to {c['state_diff'][2]:+.4f}); "
          f"headline: {'gradient boosting' if c['boost_better'] else 'logistic regression'}")
    print(f"FY2022-23 AUC {p['AUC']:.3f} ({p['AUCLower']:.3f}-{p['AUCUpper']:.3f}), baseline {p['BaselineAUC']:.3f}; "
          f"observed {p['ObservedRate']:.4f} vs predicted {p['PredictedRate']:.4f}; "
          f"wrote reports/risk_model.md ({time.time() - started:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
