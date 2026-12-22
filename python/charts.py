"""Static charts (PNG, light mode) for the README, memo and reports.

Chart rules followed here:
- one validated categorical palette, always in the same order (checked with the dataviz
  palette validator); gray for context;
- thin marks, a solid hairline grid and a single y-axis;
- text in text colors, never the series color;
- selective direct labels, and titles that state the finding.
"""
from __future__ import annotations

import logging
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)  # fallback-font notices are harmless
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import MultipleLocator, PercentFormatter  # noqa: E402

# validated categorical slots (light mode, fixed order)
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
CONTEXT = "#c9ced3"   # de-emphasized marks
INK = "#191919"       # primary text
INK_2 = "#666666"     # secondary text, reference lines
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
SURFACE = "#ffffff"
SOURCE = "Source: SBA 7(a) FOIA data as of 2026-09-30; loans first disbursed FY2014–FY2023 unless stated."
DASH = (0, (6, 4))

plt.rcParams.update({
    "font.family": ["Segoe UI", "DejaVu Sans"],
    "font.size": 10,
    "text.color": INK,
    "axes.labelcolor": INK_2,
    "axes.edgecolor": AXIS,
    "axes.linewidth": 0.8,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.color": GRID,
    "grid.linewidth": 0.8,
    "xtick.color": INK_2,
    "ytick.color": INK_2,
    "xtick.major.size": 0,
    "ytick.major.size": 0,
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
    "savefig.facecolor": SURFACE,
    "savefig.dpi": 200,
    "lines.linewidth": 2,
    "lines.solid_capstyle": "round",
    "lines.solid_joinstyle": "round",
})


def _figure(width: float = 9.0, height: float = 5.4, left: float = 0.08, top: float = 0.82, bottom: float = 0.13):
    fig, ax = plt.subplots(figsize=(width, height))
    fig.subplots_adjust(left=left, right=0.97, top=top, bottom=bottom)
    return fig, ax


def _title(fig, title: str, subtitle: str | None = None, source: str = SOURCE) -> None:
    fig.text(0.012, 0.965, title, ha="left", va="top", fontsize=13.5, fontweight="semibold", color=INK)
    if subtitle:
        fig.text(0.012, 0.905, subtitle, ha="left", va="top", fontsize=9.8, color=INK_2)
    if source:
        fig.text(0.012, 0.015, source, ha="left", va="bottom", fontsize=8, color=INK_2)


def _save(fig, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)


def _end_dot(ax, x, y, color) -> None:
    ax.plot([x], [y], "o", ms=6.5, color=color, mec=SURFACE, mew=1.6, zorder=5)


# ------------------------------------------------------------------ Phase 4
def cohort_curves(curves: pd.DataFrame, path: Path, max_month: int = 60) -> None:
    """curves: columns fy, m, rate (cumulative share charged off by month m)."""
    fig, ax = _figure()
    highlight = {2014: SERIES[0], 2023: SERIES[1], 2021: SERIES[2], 2022: SERIES[3]}
    for fy, g in curves[curves.m <= max_month].groupby("fy"):
        if fy not in highlight:
            ax.plot(g.m, g.rate, color=CONTEXT, linewidth=1.2, zorder=1)
    for fy, color in highlight.items():
        g = curves[(curves.fy == fy) & (curves.m <= max_month)].sort_values("m")
        ax.plot(g.m, g.rate, color=color, zorder=3)
        end = g.iloc[-1]
        _end_dot(ax, end.m, end.rate, color)
        label = f"FY{fy}  {end.rate:.1%}"
        if end.m < max_month:   # shorter cohorts end mid-plot: label above-left, clear of later lines
            ax.annotate(label, (end.m, end.rate), xytext=(-6, 9), textcoords="offset points", ha="right",
                        va="bottom", fontsize=9.3, color=INK)
        else:
            ax.annotate(label, (end.m, end.rate), xytext=(7, 0), textcoords="offset points", va="center",
                        fontsize=9.3, color=INK)
    ax.text(28, 0.024, "Gray: FY2015–FY2020 cohorts", fontsize=8.8, color=INK_2, ha="center")
    ax.set_xlim(0, max_month + 12)
    ax.set_xticks(range(0, max_month + 1, 12))
    ax.set_ylim(0, None)
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.set_xlabel("Months since first disbursement")
    ax.grid(axis="x", visible=False)
    _title(fig, "Loans funded in FY2023 charged off fastest in their first three years",
           f"Cumulative share of each funding cohort charged off, first {max_month} months. "
           "A cohort's line stops where all its loans have been observed.")
    _save(fig, path)


def fy_reversal(cohorts: pd.DataFrame, path: Path) -> None:
    """cohorts: funding_fy, rate_36m, rate_status_only."""
    fig, ax = _figure(left=0.08)
    x = cohorts.funding_fy
    for col, color, label in (("rate_status_only", SERIES[1], "Any time before the snapshot (status only)"),
                              ("rate_36m", SERIES[0], "Within 36 months of funding (equal follow-up)")):
        ax.plot(x, cohorts[col], color=color, marker="o", ms=6, mec=SURFACE, mew=1.5, zorder=3)
        last = cohorts.iloc[-1]
        ax.annotate(label, (last.funding_fy, last[col]), xytext=(8, 0), textcoords="offset points",
                    va="center", fontsize=9.3, color=INK)
        for fy in (2014, 2023):
            row = cohorts[cohorts.funding_fy == fy].iloc[0]
            ax.annotate(f"{row[col]:.2%}", (fy, row[col]), xytext=(0, 9), textcoords="offset points",
                        ha="center", fontsize=8.8, color=INK)
    ax.set_xlim(2013.5, 2029.5)
    ax.set_xticks(range(2014, 2024))
    ax.set_xticklabels([f"FY{y}" for y in range(2014, 2024)], fontsize=8.8)
    ax.set_ylim(0, None)
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="x", visible=False)
    _title(fig, "With equal follow-up, the cohort ranking reverses",
           "Share of each funding cohort charged off. By current status FY2014 looks worst; over the same 36 months FY2023 is worst")
    _save(fig, path)


def sector_frequency(freq: pd.DataFrame, portfolio_rate: float, path: Path,
                     focus: str = "Transportation and warehousing") -> None:
    d = freq[freq.rankable == 1].sort_values("rate_36m")
    fig, ax = _figure(height=6.0, left=0.30)
    colors = [SERIES[0] if s == focus else CONTEXT for s in d.sector]
    ax.barh(d.sector, d.rate_36m, color=colors, height=0.62, zorder=2)
    ax.axvline(portfolio_rate, color=INK_2, lw=1.5, ls=DASH, zorder=3)
    ax.text(portfolio_rate, len(d) - 0.35, f"  Portfolio {portfolio_rate:.2%}", fontsize=8.8, color=INK_2, va="bottom")
    top = d[d.sector == focus].iloc[0]
    ax.annotate(f"{top.rate_36m:.2%}", (top.rate_36m, len(d) - 1), xytext=(5, 0), textcoords="offset points",
                va="center", fontsize=9.3, color=INK)
    ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=1))
    ax.grid(axis="y", visible=False)
    ax.tick_params(axis="y", labelcolor=INK)
    _title(fig, "Transportation has the highest early charge-off rate",
           "Share of loans charged off within 36 months of first disbursement; sectors with at least 1,000 loans")
    _save(fig, path)


def sector_oe(freq: pd.DataFrame, path: Path) -> None:
    d = freq[freq.rankable == 1].sort_values("observed_to_expected").reset_index(drop=True)
    fig, ax = _figure(height=6.0, left=0.30)
    y = range(len(d))
    ax.hlines(list(y), d.oe_low, d.oe_high, color=INK_2, lw=1.2, zorder=2)
    ax.plot(d.observed_to_expected, list(y), "o", ms=7, color=SERIES[0], mec=SURFACE, mew=1.6, zorder=3)
    ax.axvline(1.0, color=INK_2, lw=1.5, ls=DASH, zorder=1)
    ax.text(1.0, len(d) - 0.3, "  1.0 = same as similar loans", fontsize=8.8, color=INK_2, va="bottom")
    for i in (len(d) - 1, len(d) - 2, 0):
        row = d.iloc[i]
        ax.annotate(f"{row.observed_to_expected:.2f}", (row.oe_high, i), xytext=(5, 0), textcoords="offset points",
                    va="center", fontsize=9, color=INK)
    ax.set_yticks(list(y))
    ax.set_yticklabels(d.sector)
    ax.tick_params(axis="y", labelcolor=INK)
    ax.grid(axis="y", visible=False)
    _title(fig, "Transportation and wholesale trade charge off about 40% more than similar loans",
           "Observed ÷ expected 36-month charge-offs; expected from loans with the same funding year, size band and loan type.\n"
           "Lines show 95% intervals.")
    _save(fig, path)


def sector_dollars(dollars: pd.DataFrame, path: Path, focus: str = "Construction",
                   largest: str = "Accommodation and food services") -> None:
    """dollars: q04 rows, largest charged-off balance first. Paired bars: share of charged-off dollars
    (the measure) against share of approved dollars (the reference, in gray)."""
    d = dollars.head(10).iloc[::-1].reset_index(drop=True)
    fig, ax = _figure(height=6.0, left=0.30, top=0.78)
    y = list(range(len(d)))
    h, gap = 0.36, 0.02
    up = [i + h / 2 + gap for i in y]
    down = [i - h / 2 - gap for i in y]
    ax.barh(up, d.share_of_gross, height=h, color=SERIES[0], zorder=2, label="Share of charged-off dollars")
    ax.barh(down, d.share_of_approvals, height=h, color=CONTEXT, zorder=2, label="Share of approved dollars")
    for name in (focus, largest):
        i = int(d.index[d.sector == name][0])
        r = d.loc[i]
        ax.annotate(f"{r.share_of_gross:.1%}", (r.share_of_gross, up[i]), xytext=(4, 0), textcoords="offset points",
                    va="center", fontsize=9, color=INK)
        ax.annotate(f"{r.share_of_approvals:.1%}", (r.share_of_approvals, down[i]), xytext=(4, 0),
                    textcoords="offset points", va="center", fontsize=9, color=INK_2)
    ax.set_yticks(y)
    ax.set_yticklabels(d.sector)
    ax.tick_params(axis="y", labelcolor=INK)
    for label in ax.get_yticklabels():
        if label.get_text() == focus:
            label.set_fontweight("semibold")
    ax.set_ylim(-0.6, len(d) - 0.4)
    ax.xaxis.set_major_locator(MultipleLocator(0.05))
    ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="y", visible=False)
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, fontsize=9.3, handlelength=1.2,
              borderaxespad=0.3)
    _title(fig, "Construction loses twice its share of lending",
           "Share of gross dollars charged off within 36 months vs share of dollars approved, for the ten sectors with the\n"
           "largest charged-off balances. Accommodation and food services, the largest pool, loses less than its share.")
    _save(fig, path)


def date_conventions(days: pd.DataFrame, path: Path) -> None:
    """days: funding_fy, loans, day_1, month_end (counts of first-disbursement dates)."""
    d = days[(days.funding_fy >= 2010) & (days.funding_fy <= 2026)]
    fig, ax = _figure(left=0.08)
    first = d.day_1 / d.loans
    month_end = d.month_end / d.loans
    ax.plot(d.funding_fy, first, color=SERIES[0], marker="o", ms=5.5, mec=SURFACE, mew=1.4, zorder=3)
    ax.plot(d.funding_fy, month_end, color=SERIES[1], marker="o", ms=5.5, mec=SURFACE, mew=1.4, zorder=3)
    ax.annotate("Dated the 1st of a month", (2011, first[d.funding_fy == 2011].iloc[0]), xytext=(0, 10),
                textcoords="offset points", fontsize=9.3, color=INK, ha="left")
    ax.annotate("Dated the last day of a month", (2018, month_end[d.funding_fy == 2018].iloc[0]), xytext=(0, 10),
                textcoords="offset points", fontsize=9.3, color=INK, ha="center")
    for x0, x1, label in ((2009.6, 2016.5, "First of the following month"), (2016.5, 2020.5, "Month-end"),
                          (2022.5, 2026.4, "Actual dates")):
        ax.text((x0 + x1) / 2, 1.04, label, fontsize=8.8, color=INK_2, ha="center", va="bottom")
    ax.set_ylim(0, 1.1)
    ax.set_xlim(2009.6, 2026.4)
    ax.set_xticks(range(2010, 2027, 2))
    ax.set_xticklabels([f"FY{y}" for y in range(2010, 2027, 2)], fontsize=8.8)
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="x", visible=False)
    _title(fig, "Disbursement dates were recorded three different ways",
           "Share of first-disbursement dates on the 1st or the last day of a month, by funding year (all disbursed loans)",
           source="Source: SBA 7(a) FOIA data as of 2026-09-30, all records with a first-disbursement date.")
    _save(fig, path)


# ------------------------------------------------------------------ Phase 5
def revolver_adjusted(rows: pd.DataFrame, path: Path) -> None:
    """rows: comparison (x label), revolver_rate, term_rate."""
    fig, ax = _figure(left=0.08)
    x = range(len(rows))
    width = 0.24
    for offset, col, color, label in ((-width / 2 - 0.01, "revolver_rate", SERIES[0], "Revolving lines"),
                                      (width / 2 + 0.01, "term_rate", SERIES[1], "Term loans")):
        bars = ax.bar([i + offset for i in x], rows[col], width=width, color=color, zorder=2, label=label)
        for b, v in zip(bars, rows[col]):
            ax.annotate(f"{v:.2%}", (b.get_x() + b.get_width() / 2, v), xytext=(0, 4), textcoords="offset points",
                        ha="center", fontsize=9, color=INK)
    ax.set_xticks(list(x))
    ax.set_xticklabels(rows.comparison, fontsize=9.3, color=INK)
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=1))
    ax.set_ylim(0, rows[["revolver_rate", "term_rate"]].max().max() * 1.25)
    ax.grid(axis="x", visible=False)
    ax.legend(frameon=False, loc="upper right", fontsize=9.3)
    _title(fig, "Most of the revolving-loan gap is associated with SBA Express and loan mix",
           "36-month charge-off rate. Adjusted: both loan types weighted to the funding-year and size mix of all SBA Express loans")
    _save(fig, path)


def window_sensitivity(rows: pd.DataFrame, path: Path, sectors: list[str], portfolio: dict[int, float]) -> None:
    """rows: window, sector, rate (FY2014–FY2022 cohorts). Windows sit at evenly spaced positions."""
    fig, ax = _figure(left=0.08)
    windows = sorted(rows.window.unique())
    pos = {w: i for i, w in enumerate(windows)}
    ax.plot([pos[w] for w in windows], [portfolio[w] for w in windows], color=INK_2, lw=1.5, ls=DASH, zorder=2)
    ax.annotate(f"All sectors  {portfolio[windows[-1]]:.2%}", (pos[windows[-1]], portfolio[windows[-1]]),
                xytext=(8, 0), textcoords="offset points", va="center", fontsize=9.3, color=INK_2)
    for i, sector in enumerate(sectors):
        g = rows[rows.sector == sector].sort_values("window")
        x = [pos[w] for w in g.window]
        ax.plot(x, g.rate, color=SERIES[i], marker="o", ms=6.5, mec=SURFACE, mew=1.5, zorder=3)
        last = g.iloc[-1]
        ax.annotate(f"{sector}  {last.rate:.2%}", (x[-1], last.rate), xytext=(8, 0), textcoords="offset points",
                    va="center", fontsize=9.3, color=INK)
        first = g.iloc[0]
        ax.annotate(f"{first.rate:.2%}", (x[0], first.rate), xytext=(-8, 0), textcoords="offset points",
                    ha="right", va="center", fontsize=8.8, color=INK)
    ax.set_xticks(list(pos.values()))
    ax.set_xticklabels([f"{w} months" for w in windows], fontsize=9.3)
    ax.set_xlim(-0.5, len(windows) + 1.1)
    ax.set_ylim(0, None)
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.grid(axis="x", visible=False)
    _title(fig, "Transportation stays first at every observation window",
           "Share of loans charged off within each window, FY2014–FY2022 cohorts (all observed for at least 48 months).\n"
           "Wholesale trade is second at every window.",
           source="Source: SBA 7(a) FOIA data as of 2026-09-30; loans first disbursed FY2014–FY2022.")
    _save(fig, path)
