"""Shared helpers for the analysis scripts (Phases 4 and 5)."""
from __future__ import annotations

import math
import sqlite3
from pathlib import Path

from scipy.stats import chi2

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "database" / "risk.sqlite"
REPORTS = ROOT / "reports"
ANALYSIS = REPORTS / "analysis"
PROCESSED = ROOT / "data" / "processed"
IMAGES = ROOT / "images"
Z95 = 1.959963984540054


def connect() -> sqlite3.Connection:
    if not DB.exists():
        raise SystemExit("database/risk.sqlite not found: run python/build.py first")
    return sqlite3.connect(DB)


def wilson(events: float, n: float, z: float = Z95) -> tuple[float, float]:
    """Wilson score 95% interval for a proportion."""
    if n <= 0:
        return (math.nan, math.nan)
    p = events / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (centre - half, centre + half)


def poisson_ratio_ci(observed: float, expected: float, alpha: float = 0.05) -> tuple[float, float]:
    """Exact (Garwood) 95% interval for observed / expected, treating the observed count as Poisson."""
    if expected <= 0:
        return (math.nan, math.nan)
    low = chi2.ppf(alpha / 2, 2 * observed) / 2 if observed > 0 else 0.0
    high = chi2.ppf(1 - alpha / 2, 2 * (observed + 1)) / 2
    return (low / expected, high / expected)


def pct(x: float, digits: int = 2) -> str:
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{100 * x:.{digits}f}%"


def ratio(x: float, digits: int = 2) -> str:
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.{digits}f}"


def usd_m(x: float, digits: int = 1) -> str:
    return f"${x / 1e6:,.{digits}f}M"


def usd_b(x: float, digits: int = 2) -> str:
    return f"${x / 1e9:,.{digits}f}B"


def num(x: float, digits: int = 0) -> str:
    return f"{x:,.{digits}f}"


def md_table(headers: list[str], rows: list[list]) -> str:
    def cell(v) -> str:
        return str(v).replace("|", "\\|")
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)
