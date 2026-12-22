"""Profile the raw SBA 7(a) FOIA files (project Phase 1).

Reads the two original CSVs and the data dictionary without modifying them, then writes
    reports/data_profile.md   the readable profile
    reports/profile/*.csv     supporting tables

Borrower names, street addresses, cities and ZIP codes are counted, but their values
are never written out.

Usage, from the project root:
    .venv\\Scripts\\python.exe -I python\\profile_raw.py                full run
    .venv\\Scripts\\python.exe -I python\\profile_raw.py --limit 20000  quick test on the first rows of each file
"""
from __future__ import annotations

import argparse
import codecs
import csv
import re
import string
import time
from array import array
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
REPORT = ROOT / "reports" / "data_profile.md"
OUT = ROOT / "reports" / "profile"

FILES = [
    (1, "FOIA_7a_FY2010_FY2019_asof_260930.csv"),
    (2, "FOIA_7a_FY2020_Present_asof_260930.csv"),
]
DICTIONARY = "7a_504_foia_data_dictionary.xlsx"
SNAPSHOT = date(2026, 9, 30)
FIRST_FUNDING = date(2013, 10, 1)  # first day of FY2014
LAST_FUNDING = date(2023, 9, 30)   # last day of FY2023

PRIVATE = {"BorrName", "BorrStreet", "BorrCity", "BorrZip"}
DATE_COLS = ["AsOfDate", "ApprovalDate", "FirstDisbursementDate", "PaidInFullDate", "ChargeOffDate"]
NUM_COLS = ["GrossApproval", "SBAGuaranteedApproval", "GrossChargeOffAmount",
            "InitialInterestRate", "TermInMonths", "JobsSupported"]
COUNTED = ["AsOfDate", "Program", "ApprovalFY", "ProcessingMethod", "FixedorVariableInterestInd",
           "BusinessType", "BusinessAge", "LoanStatus", "RevolverStatus", "CollateralInd",
           "SoldSecMrktInd", "ProjectState", "BorrState", "BankState", "SBADistrictOffice",
           "NaicsCode", "NaicsDescription", "FranchiseCode", "FranchiseName", "BankName",
           "LocationID", "BankFDICNumber", "BankNCUANumber", "TermInMonths",
           "InitialInterestRate", "JobsSupported", "CongressionalDistrict", "ProjectCounty"]
PATTERNED = DATE_COLS + NUM_COLS + ["ApprovalFY", "Program", "NaicsCode", "FranchiseCode",
                                    "LocationID", "BankFDICNumber", "BankNCUANumber", "BankZip",
                                    "BorrZip", "CongressionalDistrict"]
STATUS = {"PIF": 1, "EXEMPT": 2, "CHGOFF": 3, "CANCLD": 4, "COMMIT": 5}
STATUS_NAME = {0: "OTHER", 1: "PIF", 2: "EXEMPT", 3: "CHGOFF", 4: "CANCLD", 5: "COMMIT"}
SECTOR_PREFIXES = {"11", "21", "22", "23", "31", "32", "33", "42", "44", "45", "48", "49", "51",
                   "52", "53", "54", "55", "56", "61", "62", "71", "72", "81", "92"}
STATES = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE "
             "NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split())
BAND_LIMITS = [5_000_000, 15_000_000, 35_000_000, 100_000_000]  # cents
BAND_NAMES = ["Up to $50K", "$50K–$150K", "$150K–$350K", "$350K–$1M", "Above $1M"]
SHAPE = str.maketrans(string.digits + string.ascii_letters, "9" * 10 + "A" * 52)
NAN = float("nan")


# ---------------------------------------------------------------- helpers
def pct(part: float, whole: float, digits: int = 2) -> str:
    return f"{100 * part / whole:.{digits}f}%" if whole else "–"


def cell(value) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def md_table(headers: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def write_csv(name: str, headers: list[str], rows: list[list]) -> None:
    with (OUT / name).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)


def short(text: str, width: int = 60) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= width else text[: width - 1] + "…"


def to_cents(dollars: float) -> int:
    """Dollars to integer cents, rounding half up on the published decimal value.

    Python's round() rounds half to even, and one SBA-guaranteed amount is published with a
    fraction of a cent ($3,749,992.425), so round() would differ from standard money
    rounding and from SQLite's ROUND() by one cent.
    """
    return int((Decimal(repr(dollars)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def band_of(cents: int) -> int:
    for band, limit in enumerate(BAND_LIMITS):
        if cents <= limit:
            return band
    return len(BAND_LIMITS)


_DATES: dict[str, int] = {}


def to_ordinal(text: str) -> int:
    """0 when blank, -1 when unparseable, otherwise the date's proleptic ordinal."""
    if not text:
        return 0
    value = _DATES.get(text)
    if value is None:
        try:
            value = date.fromisoformat(text).toordinal()
        except ValueError:
            value = -1
        _DATES[text] = value
    return value


_DAYS: dict[int, tuple[int, int, bool, bool]] = {}


def day_info(ordinal: int) -> tuple[int, int, bool, bool]:
    """(federal fiscal year, day of month, last day of its month, Saturday or Sunday)."""
    info = _DAYS.get(ordinal)
    if info is None:
        d = date.fromordinal(ordinal)
        info = (d.year + (d.month >= 10), d.day, (d + timedelta(days=1)).day == 1, d.weekday() >= 5)
        _DAYS[ordinal] = info
    return info


_MONTHS: dict[int, int] = {}


def month_index(ordinal: int) -> int:
    """Months since year 0, so that differences count calendar months."""
    value = _MONTHS.get(ordinal)
    if value is None:
        d = date.fromordinal(ordinal)
        value = _MONTHS[ordinal] = d.year * 12 + d.month - 1
    return value


_ENDS: dict[int, tuple[int, int, int]] = {}


def window_ends(funded: int) -> tuple[int, int, int]:
    """Ordinals of the 1st, 2nd and 3rd anniversaries; Feb 29 loans use Feb 28."""
    ends = _ENDS.get(funded)
    if ends is None:
        d = date.fromordinal(funded)
        if d.month == 2 and d.day == 29:
            d -= timedelta(days=1)
        ends = tuple(date(d.year + k, d.month, d.day).toordinal() for k in (1, 2, 3))
        _ENDS[funded] = ends
    return ends


def quantiles(values) -> dict | None:
    data = sorted(v for v in values if v == v)
    if not data:
        return None
    last = len(data) - 1

    def q(p: float) -> float:
        return data[int(p * last + 0.5)]

    return {"n": len(data), "min": data[0], "p01": q(0.01), "p25": q(0.25), "median": q(0.5),
            "p75": q(0.75), "p99": q(0.99), "max": data[-1], "zeros": sum(1 for v in data if v == 0)}


def num(value: float) -> str:
    return f"{value:,.0f}" if abs(value) >= 1000 else f"{value:,.2f}".rstrip("0").rstrip(".")


# ---------------------------------------------------------------- pass 1: files
def check_encoding(path: Path) -> dict:
    info = {"bytes": path.stat().st_size, "bom": False, "crlf": 0, "lf": 0, "non_ascii": 0}
    decoder = codecs.getincrementaldecoder("utf-8")("strict")
    valid = True
    with path.open("rb") as handle:
        for n, chunk in enumerate(iter(lambda: handle.read(1 << 24), b"")):
            if n == 0:
                info["bom"] = chunk.startswith(codecs.BOM_UTF8)
            info["crlf"] += chunk.count(b"\r\n")
            info["lf"] += chunk.count(b"\n")
            info["non_ascii"] += len(chunk) - len(chunk.decode("ascii", "ignore"))
            if valid:
                try:
                    decoder.decode(chunk)
                except UnicodeDecodeError:
                    valid = False
    if valid:
        try:
            decoder.decode(b"", final=True)
        except UnicodeDecodeError:
            valid = False
    info["utf8_valid"] = valid
    if valid:
        info["encoding"] = "utf-8-sig" if info["bom"] else "utf-8"
        return info
    bad = 0
    replacing = codecs.getincrementaldecoder("utf-8")("replace")
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 24), b""):
            bad += replacing.decode(chunk).count("\ufffd")
    info["utf8_invalid_sequences"] = bad
    try:
        strict = codecs.getincrementaldecoder("cp1252")("strict")
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 24), b""):
                strict.decode(chunk)
        info["encoding"] = "cp1252"
    except UnicodeDecodeError:
        info["encoding"] = "latin-1"
    return info


def scan(limit: int | None) -> dict:
    header: list[str] | None = None
    files = []
    missing = padded = maxlen = None
    counters = patterns = None
    padded_example: dict[int, str] = {}
    parse_fail = Counter()
    multiline_cols = Counter()
    seen: dict[int, int] = {}
    duplicates = Counter()
    duplicate_rows: list[tuple[int, int]] = []
    state_mismatch = 0
    program_exact = 0
    lookups = {"method": {}, "naics2": {}, "state": {}, "age": {}, "lender": {}}
    A = {name: array(code) for name, code in [
        ("file", "b"), ("release", "b"), ("status", "b"), ("revolver", "b"), ("franchise", "b"),
        ("rtype", "b"), ("method", "h"), ("naics2", "h"), ("appr_fy", "h"), ("state", "h"),
        ("age", "h"), ("lender", "h"), ("appr", "l"), ("fund", "l"), ("paid", "l"), ("chg", "l"),
        ("amount", "d"), ("guar", "d"), ("gross", "d"), ("rate", "d"), ("term", "d"), ("jobs", "d")]}

    def code(kind: str, value: str) -> int:
        table = lookups[kind]
        if value not in table:
            table[value] = len(table)
        return table[value]

    for file_id, name in FILES:
        started = time.time()
        path = RAW / name
        enc = check_encoding(path)
        records = bad_width = multiline = 0
        bad_lines: list[int] = []
        with path.open(newline="", encoding=enc["encoding"]) as handle:
            reader = csv.reader(handle)
            this_header = next(reader)
            if header is None:
                header = this_header
                width = len(header)
                I = {h: i for i, h in enumerate(header)}
                missing, padded, maxlen = [0] * width, [0] * width, [0] * width
                counters = [Counter() if h in COUNTED else None for h in header]
                patterns = [Counter() if h in PATTERNED else None for h in header]
            if set(this_header) != set(header) or len(this_header) != len(header):
                raise SystemExit(f"{name}: header differs from the first file")
            order = None if this_header == header else [this_header.index(h) for h in header]
            for row in reader:
                records += 1
                if len(row) != width:
                    bad_width += 1
                    if len(bad_lines) < 5:
                        bad_lines.append(reader.line_num)
                    continue
                if order:
                    row = [row[j] for j in order]
                joined = "\x1f".join(row)
                if "\n" in joined or "\r" in joined:
                    multiline += 1
                    for i, v in enumerate(row):
                        if "\n" in v or "\r" in v:
                            multiline_cols[header[i]] += 1
                key = hash(joined)
                position = len(A["file"])
                first = seen.get(key)
                if first is None:
                    seen[key] = position
                else:
                    duplicate_rows.append((position, first))
                    duplicates[(A["file"][first], file_id)] += 1
                S = []
                for i, v in enumerate(row):
                    s = v.strip()
                    S.append(s)
                    if not s:
                        missing[i] += 1
                        continue
                    if len(s) != len(v):
                        padded[i] += 1
                        if i not in padded_example and header[i] not in PRIVATE:
                            padded_example[i] = v
                    if len(s) > maxlen[i]:
                        maxlen[i] = len(s)
                    counter = counters[i]
                    if counter is not None:
                        counter[s] += 1
                    pattern = patterns[i]
                    if pattern is not None:
                        pattern[s.translate(SHAPE)] += 1

                A["file"].append(file_id)
                if row[I["Program"]] == "7A":
                    program_exact += 1
                A["release"].append(1 if S[I["AsOfDate"]] == SNAPSHOT.isoformat() and S[I["Program"]] == "7A" else 0)
                A["status"].append(STATUS.get(S[I["LoanStatus"]].upper().replace(" ", ""), 0))
                rv = S[I["RevolverStatus"]].upper()
                A["revolver"].append(1 if rv in ("Y", "1") else (0 if rv in ("N", "0") else -1))
                A["franchise"].append((1 if S[I["FranchiseCode"]] else 0) | (2 if S[I["FranchiseName"]] else 0))
                rt = S[I["FixedorVariableInterestInd"]].upper()
                A["rtype"].append(1 if rt == "F" else (2 if rt == "V" else 0))
                A["method"].append(code("method", S[I["ProcessingMethod"]]))
                A["naics2"].append(code("naics2", S[I["NaicsCode"]][:2]))
                fy = S[I["ApprovalFY"]]
                A["appr_fy"].append(int(fy) if fy.isdigit() else 0)
                A["state"].append(code("state", S[I["ProjectState"]]))
                A["age"].append(code("age", S[I["BusinessAge"]]))
                A["lender"].append(code("lender", S[I["LocationID"]]))
                if S[I["BorrState"]] != S[I["ProjectState"]]:
                    state_mismatch += 1
                A["appr"].append(to_ordinal(S[I["ApprovalDate"]]))
                A["fund"].append(to_ordinal(S[I["FirstDisbursementDate"]]))
                A["paid"].append(to_ordinal(S[I["PaidInFullDate"]]))
                A["chg"].append(to_ordinal(S[I["ChargeOffDate"]]))
                for key_, col in (("amount", "GrossApproval"), ("guar", "SBAGuaranteedApproval"),
                                  ("gross", "GrossChargeOffAmount"), ("rate", "InitialInterestRate"),
                                  ("term", "TermInMonths"), ("jobs", "JobsSupported")):
                    text = S[I[col]]
                    value = NAN
                    if text:
                        try:
                            value = float(text)
                        except ValueError:
                            parse_fail[col] += 1
                    A[key_].append(value)
                if records % 200_000 == 0:
                    print(f"  {name}: {records:,} rows", flush=True)
                if limit and records >= limit:
                    break
            physical = reader.line_num
        files.append({"id": file_id, "name": name, **enc, "records": records, "bad_width": bad_width,
                      "bad_lines": bad_lines, "multiline": multiline, "physical_lines": physical,
                      "same_order": order is None, "seconds": time.time() - started})
        print(f"{name}: {records:,} records in {time.time() - started:.0f}s", flush=True)

    return {"header": header, "files": files, "missing": missing, "padded": padded, "maxlen": maxlen,
            "counters": counters, "patterns": patterns, "padded_example": padded_example,
            "parse_fail": parse_fail, "multiline_cols": multiline_cols, "duplicates": duplicates,
            "duplicate_rows": duplicate_rows, "state_mismatch": state_mismatch, "program_exact": program_exact, "lookups": lookups, "A": A}


# ---------------------------------------------------------------- pass 2: analysis
def analyze(R: dict) -> dict:
    A = R["A"]
    n = len(A["status"])
    o_snap, o_first, o_last = SNAPSHOT.toordinal(), FIRST_FUNDING.toordinal(), LAST_FUNDING.toordinal()
    leap = {date(y, 2, 29).toordinal(): y for y in (2012, 2016, 2020, 2024)}
    st_a, fund_a, appr_a, paid_a, chg_a = A["status"], A["fund"], A["appr"], A["paid"], A["chg"]
    amt_a, guar_a, gross_a = A["amount"], A["guar"], A["gross"]
    rev_a, meth_a, afy_a, age_a, rel_a, fr_a = (A["revolver"], A["method"], A["appr_fy"], A["age"],
                                                A["release"], A["franchise"])

    presence: dict[int, list[int]] = {}
    conv: dict[str, dict[int, list]] = {k: {} for k in ("fund", "appr", "paid", "chg")}
    fy_mismatch = Counter()
    lags: list[int] = []
    leap_all = Counter()
    decisions = Counter()
    method_by_fy = Counter()
    age_by_fy = Counter()
    anomalies = Counter()
    ratios: list[float] = []
    ratio_values = Counter()
    e = Counter()  # eligible totals
    e_fy, e_fy_me, e_status = Counter(), Counter(), Counter()
    e_method, e_rev_method, e_band_method, e_leap = Counter(), Counter(), Counter(), Counter()
    decision_code = array("b")
    lag_fy: dict[int, list[int]] = {}
    timing: dict[int, Counter] = {}
    flagged = {"rev": Counter(), "method": Counter(), "ratio": []}
    e_flagged = {"rev": Counter(), "method": Counter()}
    chg_rev = Counter()

    def tally(kind: str, ordinal: int) -> None:
        fy, day, month_end, weekend = day_info(ordinal)
        bucket = conv[kind].get(fy)
        if bucket is None:
            bucket = conv[kind][fy] = [0, 0, 0, 0, [0] * 32]
        bucket[0] += 1
        bucket[1] += day == 1
        bucket[2] += month_end
        bucket[3] += weekend
        bucket[4][day] += 1

    for i in range(n):
        st, f, a, p, c = st_a[i], fund_a[i], appr_a[i], paid_a[i], chg_a[i]
        amt, gross = amt_a[i], gross_a[i]
        row = presence.setdefault(st, [0, 0, 0, 0, 0])
        row[0] += 1
        row[1] += f > 0
        row[2] += p > 0
        row[3] += c > 0
        row[4] += gross == gross and gross > 0

        for kind, value in (("fund", f), ("appr", a), ("paid", p), ("chg", c)):
            if value > 0:
                tally(kind, value)
        if a > 0:
            derived = day_info(a)[0]
            if derived != afy_a[i]:
                fy_mismatch[(afy_a[i], derived)] += 1
        if a > 0 and f > 0:
            lag = f - a
            lags.append(lag)
            ffy, fday, _, _ = day_info(f)
            months = month_index(f) - month_index(a)
            lag_fy.setdefault(ffy, []).append(lag)
            t = timing.setdefault(ffy, Counter())
            t["n"] += 1
            t["negative"] += lag < 0
            t["same_month"] += months == 0
            t["next_month"] += months == 1
            if fday == 1:
                t["day1"] += 1
                t["day1_same_month"] += months == 0
        if st == 3:
            chg_rev[rev_a[i]] += 1
        if f in leap:
            leap_all[leap[f]] += 1
        method_by_fy[(afy_a[i], meth_a[i])] += 1
        age_by_fy[(afy_a[i], age_a[i])] += 1

        # whole-file anomalies
        if st in (1, 2, 3) and f == 0:
            anomalies["Disbursed status without a disbursement date"] += 1
        if st in (4, 5) and f > 0:
            anomalies["Cancelled or undisbursed loan with a disbursement date"] += 1
        if st == 1 and p == 0:
            anomalies["PIF without a paid-in-full date"] += 1
        if st != 1 and p > 0:
            anomalies["Paid-in-full date on a loan not marked PIF"] += 1
        if st == 3 and c == 0:
            anomalies["CHGOFF without a charge-off date"] += 1
        if st != 3 and c > 0:
            anomalies["Charge-off date on a loan not marked CHGOFF"] += 1
        if st == 3 and not (gross == gross and gross > 0):
            anomalies["CHGOFF with a zero or blank charge-off amount"] += 1
        if st != 3 and gross == gross and gross > 0:
            anomalies["Positive charge-off amount on a loan not marked CHGOFF"] += 1
        if st == 3 and gross == gross and amt == amt and gross > amt:
            anomalies["Charge-off amount above the approved amount (all CHGOFF)"] += 1
            flagged["rev"][rev_a[i]] += 1
            flagged["method"][meth_a[i]] += 1
            flagged["ratio"].append(gross / amt)
        if 0 < f < a:
            anomalies["Disbursement before approval"] += 1
        if f > o_snap:
            anomalies["Disbursement after the snapshot date"] += 1
        if c > o_snap:
            anomalies["Charge-off after the snapshot date"] += 1
        if p > o_snap:
            anomalies["Paid-in-full after the snapshot date"] += 1
        if 0 < c < f:
            anomalies["Charge-off before disbursement"] += 1
        if 0 < p < f:
            anomalies["Paid-in-full before disbursement"] += 1
        if not (amt == amt and amt > 0):
            anomalies["Approved amount zero, negative or blank"] += 1
        guar = guar_a[i]
        if amt == amt and amt > 0 and guar == guar:
            ratio = guar / amt
            ratios.append(ratio)
            ratio_values[round(ratio, 2)] += 1

        # preliminary eligibility, following the rules planned for the SQL pipeline
        if not rel_a[i]:
            decision = "01 Wrong release"
        elif min(f, a, p, c) < 0:
            decision = "00 Unparseable date"
        elif st == 4:
            decision = "02 Cancelled"
        elif st == 5:
            decision = "03 Undisbursed"
        elif f == 0:
            decision = "04 Funding date missing"
        elif f < o_first:
            decision = "05 Before FY2014"
        elif f > o_snap:
            decision = "06 Future funding"
        elif f > o_last:
            decision = "07 Incomplete window"
        elif a == 0 or f < a:
            decision = "08 Approval conflict"
        elif st == 3 and c == 0:
            decision = "09 Charge-off date missing"
        elif c > o_snap:
            decision = "10 Future charge-off"
        elif c and c < f:
            decision = "11 Charge-off before funding"
        elif p and p < f:
            decision = "12 Early payoff date error"
        elif p > o_snap:
            decision = "13 Future payoff"
        elif (p and st != 1) or (c and st != 3) or st not in (1, 2, 3):
            decision = "14 Status conflict"
        elif not (amt > 0):
            decision = "15 Invalid amount"
        else:
            decision = "16 Eligible"
        decisions[decision] += 1
        decision_code.append(int(decision[:2]))
        if decision != "16 Eligible":
            continue

        fy, _, month_end, _ = day_info(f)
        cents = to_cents(amt)
        band = band_of(cents)
        method = meth_a[i]
        e["loans"] += 1
        e["approved_cents"] += cents
        if guar == guar:
            e["guaranteed_cents"] += to_cents(guar)
        e["franchise_tag"] += fr_a[i] > 0
        e_fy[fy] += 1
        e_fy_me[fy] += month_end
        e_status[st] += 1
        e_method[method] += 1
        e_rev_method[(rev_a[i], method)] += 1
        e_band_method[(band, method)] += 1
        if f in leap:
            e_leap[leap[f]] += 1
        if c > 0:
            end12, end24, end36 = window_ends(f)
            if c <= end36:
                e["co36"] += 1
                e["co24"] += c <= end24
                e["co12"] += c <= end12
                e["boundary_day"] += c == end36
                if gross == gross:
                    gross_cents = to_cents(gross)
                    e["gross36_cents"] += gross_cents
                    if gross_cents > cents:
                        e["flagged"] += 1
                        e["flagged_cents"] += gross_cents
                        e_flagged["rev"][rev_a[i]] += 1
                        e_flagged["method"][method] += 1
                else:
                    e["gross36_missing"] += 1
            else:
                e["after36"] += 1

    return {"presence": presence, "conv": conv, "fy_mismatch": fy_mismatch, "lags": lags,
            "leap_all": leap_all, "decisions": decisions, "method_by_fy": method_by_fy,
            "age_by_fy": age_by_fy, "anomalies": anomalies, "ratios": ratios,
            "ratio_values": ratio_values, "e": e, "e_fy": e_fy, "e_fy_me": e_fy_me,
            "e_status": e_status, "e_method": e_method, "e_rev_method": e_rev_method,
            "e_band_method": e_band_method, "e_leap": e_leap, "decision_code": decision_code,
            "lag_fy": lag_fy, "timing": timing, "flagged": flagged, "e_flagged": e_flagged,
            "chg_rev": chg_rev}


# ---------------------------------------------------------------- data dictionary
def read_dictionary(header: list[str]) -> dict:
    path = RAW / DICTIONARY
    try:
        import openpyxl
    except ImportError:
        return {"error": "openpyxl is not installed; dictionary not read"}
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    wanted = {h.lower(): h for h in header}
    best = None
    sheets = {}
    for sheet in book.worksheets:
        rows = [["" if v is None else " ".join(str(v).split()) for v in r]
                for r in sheet.iter_rows(values_only=True)]
        sheets[sheet.title] = rows
        found: dict[str, str] = {}
        name_col = Counter()
        for r in rows:
            for j, value in enumerate(r[:3]):
                field = wanted.get(value.lower())
                if field and field not in found:
                    others = [x for k, x in enumerate(r) if k != j and x]
                    found[field] = max(others, key=len) if others else ""
                    name_col[j] += 1
        if best is None or len(found) > len(best["fields"]):
            col = name_col.most_common(1)[0][0] if name_col else 0
            listed = [r[col] for r in rows if len(r) > col and r[col] and re.fullmatch(r"[A-Za-z]+", r[col])]
            best = {"sheet": sheet.title, "fields": found, "listed": listed}
    for title, rows in sheets.items():
        slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")
        width = max((len(r) for r in rows), default=0)
        write_csv(f"data_dictionary_{slug}.csv", [f"col{k + 1}" for k in range(width)],
                  [r + [""] * (width - len(r)) for r in rows])
    best["sheets"] = list(sheets)
    best["extra"] = [x for x in best["listed"] if x.lower() not in wanted and x.lower() not in
                     {"field", "fieldname", "name", "description", "column"}]
    return best


# ---------------------------------------------------------------- report
def report(R: dict, X: dict, D: dict, limit: int | None, seconds: float) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    header, A = R["header"], R["A"]
    total = len(A["status"])
    methods = {v: k for k, v in R["lookups"]["method"].items()}
    ages = {v: k for k, v in R["lookups"]["age"].items()}
    naics2 = {v: k for k, v in R["lookups"]["naics2"].items()}
    md: list[str] = []
    add = md.append
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    add("# Raw data profile: SBA 7(a) FOIA, release as of 2026-09-30\n")
    add(f"Generated by `python/profile_raw.py` on {stamp}"
        + (f" from the first {limit:,} rows of each file (test run)." if limit else ".")
        + " The script reads the original files without changing them. Borrower names, street"
          " addresses, cities and ZIP codes are counted but never printed.\n")

    # 1 files
    add("## 1. Files\n")
    rows = []
    for f in R["files"]:
        rows.append([f["name"], f"{f['bytes']:,}", f["encoding"], "yes" if f["bom"] else "no",
                     f"{f['non_ascii']:,}", f"{f['crlf']:,} / {f['lf']:,}", f"{f['records']:,}",
                     f"{f['physical_lines']:,}", f["multiline"], f["bad_width"]])
    add(md_table(["File", "Bytes", "Encoding", "BOM", "Non-ASCII bytes", "CRLF / LF", "Records",
                  "Physical lines", "Records with a line break inside a field", "Malformed rows"], rows))
    add(f"\nTotal records: **{total:,}**. Columns: **{len(header)}**; both files have the same header"
        + (" in the same order." if all(f["same_order"] for f in R["files"]) else " (different order; realigned)."))
    if R["multiline_cols"]:
        add("Fields containing line breaks: " + ", ".join(f"{k} ({v})" for k, v in R["multiline_cols"].most_common()) + ".")
    dup = R["duplicates"]
    add(f"Exact duplicate rows: **{sum(dup.values()):,}**"
        + (" (" + ", ".join(f"file {a}→file {b}: {v}" for (a, b), v in dup.items()) + ")" if dup else "") + ".")
    fy_ranges = []
    for f in R["files"]:
        years = [A["appr_fy"][i] for i in range(total) if A["file"][i] == f["id"]]
        fy_ranges.append(f"file {f['id']}: FY{min(years)}–FY{max(years)}")
    add("Approval fiscal years by file: " + "; ".join(fy_ranges) + ".\n")

    # 2 dictionary
    add("## 2. Data dictionary\n")
    if "error" in D:
        add(D["error"] + "\n")
    else:
        matched = len(D["fields"])
        add(f"Sheets: {', '.join(D['sheets'])}. Best match: **{D['sheet']}**, which describes {matched} of the {len(header)} file columns.")
        missing_cols = [h for h in header if h not in D["fields"]]
        add("Columns without a dictionary entry: " + (", ".join(missing_cols) if missing_cols else "none") + ".")
        add("Dictionary names not found in the files: " + (", ".join(D["extra"]) if D["extra"] else "none") + ".\n")

    # 3 column profile
    add("## 3. Column profile\n")
    rows, csv_rows = [], []
    for i, h in enumerate(header):
        counter, pattern = R["counters"][i], R["patterns"][i]
        distinct = f"{len(counter):,}" if counter is not None else "–"
        shapes = ", ".join(f"`{k}` {pct(v, total - R['missing'][i], 1)}" for k, v in pattern.most_common(3)) if pattern else "–"
        if h in PRIVATE or counter is None:
            top = "–"
        else:
            top = "; ".join(f"{short(k, 28)} ({v:,})" for k, v in counter.most_common(3))
        dict_desc = short(D.get("fields", {}).get(h, ""), 70) if "error" not in D else ""
        rows.append([h, f"{R['missing'][i]:,}", pct(R["missing"][i], total, 1), f"{R['padded'][i]:,}", distinct, shapes, top])
        csv_rows.append([h, R["missing"][i], R["padded"][i], R["maxlen"][i],
                         len(counter) if counter is not None else "", shapes, top, dict_desc])
    add(md_table(["Column", "Blank", "Blank %", "Padded with spaces", "Distinct", "Value shapes (9 = digit, A = letter)", "Top values"], rows))
    write_csv("column_profile.csv", ["column", "blank", "padded", "max_length", "distinct", "shapes", "top_values", "dictionary_description"], csv_rows)
    pads = [f"{header[i]} (e.g. {R['padded_example'][i]!r})" for i in sorted(R["padded_example"])]
    if pads:
        add("\nValues with leading or trailing spaces: " + "; ".join(pads) + ".")
    add(f"`Program` exactly equal to `7A` without trimming: {R['program_exact']:,} rows.")
    if R["parse_fail"]:
        add("Numeric fields that failed to parse: " + ", ".join(f"{k} ({v:,})" for k, v in R["parse_fail"].items()) + ".")
    date_fail = {k: sum(1 for v in A[k] if v < 0) for k in ("appr", "fund", "paid", "chg")}
    add("Unparseable dates: " + ", ".join(f"{k} {v:,}" for k, v in date_fail.items()) + ".\n")

    # 4 categories
    add("## 4. Codes and categories\n")
    for col in ["LoanStatus", "RevolverStatus", "FixedorVariableInterestInd", "CollateralInd",
                "SoldSecMrktInd", "BusinessType", "Program", "AsOfDate"]:
        counter = R["counters"][header.index(col)]
        blank = R["missing"][header.index(col)]
        items = [[repr(k), f"{v:,}", pct(v, total)] for k, v in counter.most_common(12)]
        if blank:
            items.append(["(blank)", f"{blank:,}", pct(blank, total)])
        add(f"**{col}**\n")
        add(md_table(["Value", "Rows", "Share"], items) + "\n")
        if "error" not in D and D["fields"].get(col):
            add(f"> Dictionary: {short(D['fields'][col], 400)}\n")

    add("**ProcessingMethod** (all rows; approval-year range in which each value appears)\n")
    spans: dict[int, list[int]] = {}
    for (fy, m), v in X["method_by_fy"].items():
        span = spans.setdefault(m, [9999, 0, 0])
        span[0], span[1], span[2] = min(span[0], fy), max(span[1], fy), span[2] + v
    rows = [[methods[m] or "(blank)", f"{v:,}", pct(v, total), f"FY{lo}–FY{hi}"]
            for m, (lo, hi, v) in sorted(spans.items(), key=lambda kv: -kv[1][2])]
    add(md_table(["Processing method", "Rows", "Share", "Approval years"], rows) + "\n")
    years = sorted({fy for fy, _ in X["method_by_fy"]})
    write_csv("processing_method_by_approval_fy.csv", ["processing_method"] + [f"FY{y}" for y in years],
              [[methods[m]] + [X["method_by_fy"].get((y, m), 0) for y in years] for m in spans])

    add("**BusinessAge** (all rows; approval-year range in which each category appears)\n")
    spans = {}
    for (fy, g), v in X["age_by_fy"].items():
        span = spans.setdefault(g, [9999, 0, 0])
        span[0], span[1], span[2] = min(span[0], fy), max(span[1], fy), span[2] + v
    rows = [[ages[g] or "(blank)", f"{v:,}", f"FY{lo}–FY{hi}"] for g, (lo, hi, v) in sorted(spans.items(), key=lambda kv: -kv[1][2])]
    add(md_table(["Business age category", "Rows", "Approval years"], rows) + "\n")
    write_csv("business_age_by_approval_fy.csv", ["business_age"] + [f"FY{y}" for y in years],
              [[ages[g]] + [X["age_by_fy"].get((y, g), 0) for y in years] for g in spans])

    # 5 numeric
    add("## 5. Numeric fields\n")
    rows = []
    for key, col in (("amount", "GrossApproval"), ("guar", "SBAGuaranteedApproval"), ("gross", "GrossChargeOffAmount"),
                     ("rate", "InitialInterestRate"), ("term", "TermInMonths"), ("jobs", "JobsSupported")):
        q = quantiles(A[key])
        if q:
            rows.append([col, f"{q['n']:,}", num(q["min"]), num(q["p01"]), num(q["p25"]), num(q["median"]),
                         num(q["p75"]), num(q["p99"]), num(q["max"]), f"{q['zeros']:,}"])
    add(md_table(["Field", "Values", "Min", "P1", "P25", "Median", "P75", "P99", "Max", "Zeros"], rows))
    term_whole = sum(1 for v in A["term"] if v == v and v != int(v))
    jobs_whole = sum(1 for v in A["jobs"] if v == v and v != int(v))
    add(f"\nNon-whole values: TermInMonths {term_whole:,}; JobsSupported {jobs_whole:,}.")
    q = quantiles(X["ratios"])
    add(f"Guarantee share (SBAGuaranteedApproval ÷ GrossApproval): median {q['median']:.2f}, "
        f"P1 {q['p01']:.2f}, P99 {q['p99']:.2f}, above 1: {sum(1 for r in X['ratios'] if r > 1.0000001):,}. "
        "Most common values: " + ", ".join(f"{k:.2f} ({pct(v, q['n'], 1)})" for k, v in X["ratio_values"].most_common(6)) + ".\n")

    # 6 consistency
    add("## 6. Consistency checks (all rows)\n")
    rows = []
    for st in sorted(X["presence"]):
        cnt, has_f, has_p, has_c, has_g = X["presence"][st]
        rows.append([STATUS_NAME[st], f"{cnt:,}", pct(has_f, cnt, 1), pct(has_p, cnt, 1), pct(has_c, cnt, 1), pct(has_g, cnt, 1)])
    add(md_table(["Status (spaces removed)", "Rows", "Has disbursement date", "Has paid-in-full date", "Has charge-off date", "Charge-off amount > 0"], rows) + "\n")
    add(md_table(["Check", "Rows"], [[k, f"{v:,}"] for k, v in sorted(X["anomalies"].items())]) + "\n")
    mism = X["fy_mismatch"]
    add(f"ApprovalFY that disagrees with the fiscal year of ApprovalDate: **{sum(mism.values()):,}**"
        + (" (top: " + ", ".join(f"FY{a} vs FY{b}: {v}" for (a, b), v in mism.most_common(5)) + ")" if mism else "") + ".")
    q = quantiles(X["lags"])
    add(f"Days from approval to first disbursement: median {q['median']:.0f}, P75 {q['p75']:.0f}, P99 {q['p99']:.0f}, "
        f"max {q['max']:,.0f}; negative {sum(1 for v in X['lags'] if v < 0):,}; over 365 days {sum(1 for v in X['lags'] if v > 365):,}.")
    bad_prefix = Counter()
    for i in range(total):
        prefix = naics2[A["naics2"][i]]
        if prefix not in SECTOR_PREFIXES:
            bad_prefix[prefix or "(blank)"] += 1
    add("NAICS codes whose first two digits are not a NAICS sector: "
        + (", ".join(f"{k!r} ({v:,})" for k, v in bad_prefix.most_common()) if bad_prefix else "none") + ".")
    naics_shapes = R["patterns"][header.index("NaicsCode")]
    add("NAICS code shapes: " + ", ".join(f"`{k}` ({v:,})" for k, v in naics_shapes.most_common(4)) + ".")
    fr = Counter(A["franchise"])
    add(f"Franchise fields: code and name {fr[3]:,}; code only {fr[1]:,}; name only {fr[2]:,}; neither {fr[0]:,}.")
    fcode = R["counters"][header.index("FranchiseCode")]
    add("Most common FranchiseCode values: " + ", ".join(f"{k!r} ({v:,})" for k, v in fcode.most_common(8)) + ".")
    pstate = R["counters"][header.index("ProjectState")]
    add("ProjectState values outside the 50 states and DC: "
        + (", ".join(f"{k} ({v:,})" for k, v in pstate.most_common() if k not in STATES) or "none")
        + f". BorrState differs from ProjectState in {R['state_mismatch']:,} rows.")
    lender = [f"{c}: {len(R['counters'][header.index(c)]):,} distinct" for c in ("LocationID", "BankName", "BankFDICNumber", "BankNCUANumber")]
    add("Lenders: " + "; ".join(lender) + ".\n")

    # 7 date conventions
    add("## 7. Date conventions\n")
    add("Share of each date column's values that fall on the 1st, on the last day of the month, or on a weekend, "
        "by the fiscal year of that date. A natural spread puts about 3.3% of dates on any one calendar day "
        "position, and business-day processes put very few on weekends.\n")
    years = sorted(y for y in X["conv"]["fund"] if 2010 <= y <= 2026)
    rows, csv_rows = [], []
    for y in years:
        cnt, d1, me, wk, days = X["conv"]["fund"][y]
        top_day = max(range(1, 32), key=lambda d: days[d])
        rows.append([f"FY{y}", f"{cnt:,}", pct(d1, cnt, 1), pct(me, cnt, 1), pct(wk, cnt, 1), f"{top_day} ({pct(days[top_day], cnt, 1)})"])
        csv_rows.append([y, cnt, d1, me, wk] + days[1:])
    add("**FirstDisbursementDate** (by funding fiscal year)\n")
    add(md_table(["Funding FY", "Loans", "On the 1st", "On month-end", "On a weekend", "Most common day"], rows) + "\n")
    write_csv("disbursement_day_by_funding_fy.csv", ["funding_fy", "loans", "day_1", "month_end", "weekend"] + [f"day_{d}" for d in range(1, 32)], csv_rows)
    rows = []
    for kind, label in (("appr", "ApprovalDate"), ("paid", "PaidInFullDate"), ("chg", "ChargeOffDate")):
        for y in sorted(X["conv"][kind]):
            if 2010 <= y <= 2026:
                cnt, d1, me, wk, _ = X["conv"][kind][y]
                rows.append([label, f"FY{y}", f"{cnt:,}", pct(d1, cnt, 1), pct(me, cnt, 1), pct(wk, cnt, 1)])
    write_csv("date_conventions_by_fy.csv", ["column", "fiscal_year", "rows", "on_1st", "month_end", "weekend"],
              [[r[0], r[1][2:], r[2].replace(",", ""), r[3], r[4], r[5]] for r in rows])
    summary = []
    for kind, label in (("appr", "ApprovalDate"), ("paid", "PaidInFullDate"), ("chg", "ChargeOffDate")):
        for lo, hi in ((2010, 2016), (2017, 2020), (2021, 2026)):
            cnt = sum(X["conv"][kind][y][0] for y in X["conv"][kind] if lo <= y <= hi)
            d1 = sum(X["conv"][kind][y][1] for y in X["conv"][kind] if lo <= y <= hi)
            me = sum(X["conv"][kind][y][2] for y in X["conv"][kind] if lo <= y <= hi)
            wk = sum(X["conv"][kind][y][3] for y in X["conv"][kind] if lo <= y <= hi)
            summary.append([label, f"FY{lo}–FY{hi}", f"{cnt:,}", pct(d1, cnt, 1), pct(me, cnt, 1), pct(wk, cnt, 1)])
    add("**Other date columns** (grouped; yearly detail in `profile/date_conventions_by_fy.csv`)\n")
    add(md_table(["Column", "Fiscal years", "Rows", "On the 1st", "On month-end", "On a weekend"], summary) + "\n")
    add("Disbursements dated February 29 (all rows): " + ", ".join(f"{y}: {v:,}" for y, v in sorted(X["leap_all"].items())) + ".\n")

    # 8 program mix
    e = X["e"]
    add("## 8. Program mix in the preliminary eligible population\n")
    elig = e["loans"]
    rows = [[methods[m] or "(blank)", f"{v:,}", pct(v, elig)] for m, v in X["e_method"].most_common()]
    add(md_table(["Processing method", "Eligible loans", "Share"], rows) + "\n")
    rev_total = sum(v for (r, _), v in X["e_rev_method"].items() if r == 1)
    term_total = sum(v for (r, _), v in X["e_rev_method"].items() if r == 0)
    small_total = sum(v for (b, _), v in X["e_band_method"].items() if b == 0)
    rows = []
    for m, _ in X["e_method"].most_common(8):
        rows.append([methods[m] or "(blank)", pct(X["e_rev_method"].get((1, m), 0), rev_total, 2),
                     pct(X["e_rev_method"].get((0, m), 0), term_total, 2), pct(X["e_band_method"].get((0, m), 0), small_total, 2)])
    add(md_table(["Processing method", "Share of revolving loans", "Share of term loans", "Share of loans up to $50K"], rows))
    add(f"\nRevolving loans {rev_total:,}; term loans {term_total:,}; other revolver codes "
        f"{sum(v for (r, _), v in X['e_rev_method'].items() if r not in (0, 1)):,}; loans up to $50K {small_total:,}.\n")
    write_csv("eligible_method_composition.csv", ["processing_method", "eligible", "revolving", "term", "up_to_50k"],
              [[methods[m], v, X["e_rev_method"].get((1, m), 0), X["e_rev_method"].get((0, m), 0), X["e_band_method"].get((0, m), 0)]
               for m, v in X["e_method"].most_common()])

    # 9 preliminary population
    add("## 9. Preliminary population check\n")
    add("An independent Python implementation of the eligibility rules planned for the SQL pipeline "
        "(first applicable rule wins). The SQL pipeline built in Phase 2 is the authoritative version, "
        "and Phase 3 compares the two.\n")
    remaining = total
    rows = [["Records in both files", "", f"{total:,}"]]
    for decision, v in sorted(X["decisions"].items()):
        if decision == "16 Eligible":
            continue
        remaining -= v
        rows.append([decision[3:], f"−{v:,}", f"{remaining:,}"])
    rows.append(["**Eligible loans**", "", f"**{X['decisions']['16 Eligible']:,}**"])
    add(md_table(["Rule", "Removed", "Remaining"], rows) + "\n")
    write_csv("preliminary_funnel.csv", ["decision", "records"], sorted(X["decisions"].items()))
    st = X["e_status"]
    rows = [
        ["Eligible loans", f"{elig:,}"],
        ["…paid in full / EXEMPT / charged off", f"{st[1]:,} / {st[2]:,} / {st[3]:,}"],
        ["Approved amount", f"${e['approved_cents'] / 100:,.2f}"],
        ["SBA-guaranteed amount", f"${e['guaranteed_cents'] / 100:,.2f} ({pct(e['guaranteed_cents'], e['approved_cents'], 1)})"],
        ["Charge-offs within 12 / 24 / 36 months", f"{e['co12']:,} / {e['co24']:,} / {e['co36']:,}"],
        ["36-month charge-off rate", pct(e["co36"], elig, 2)],
        ["Charge-offs after month 36", f"{e['after36']:,}"],
        ["Gross charged-off amount within 36 months", f"${e['gross36_cents'] / 100:,.2f}"],
        ["…of which charge-off above the approved amount", f"{e['flagged']:,} loans, ${e['flagged_cents'] / 100:,.2f}"],
        ["Charge-offs dated exactly on the third anniversary", f"{e['boundary_day']:,}"],
        ["Eligible loans first disbursed on February 29", ", ".join(f"{y}: {v:,}" for y, v in sorted(X["e_leap"].items())) or "0"],
        ["Eligible loans with a franchise code or name", f"{e['franchise_tag']:,}"],
    ]
    add(md_table(["Measure", "Value"], rows) + "\n")
    rows = [[f"FY{y}", f"{X['e_fy'][y]:,}", pct(X["e_fy_me"][y], X["e_fy"][y], 2)] for y in sorted(X["e_fy"])]
    add(md_table(["Funding FY", "Eligible loans", "Disbursed on month-end"], rows) + "\n")

    # 10 follow-up checks
    add("## 10. Follow-up checks\n")
    add("### 10.1 Exact duplicate rows\n")
    dups = R["duplicate_rows"]
    if dups:
        group = Counter(first for _, first in dups)
        sizes = Counter(v + 1 for v in group.values())
        dcode = X["decision_code"]
        elig_dups = sum(1 for p, _ in dups if dcode[p] == 16)
        lenders = Counter(A["lender"][p] for p, _ in dups)
        lender_ids = {v: k for k, v in R["lookups"]["lender"].items()}
        add(f"{len(dups):,} rows repeat an earlier row in all 42 columns, in {len(group):,} groups (group sizes: "
            + ", ".join(f"{s} rows × {v:,}" for s, v in sorted(sizes.items())) + "). "
            f"{elig_dups:,} of the repeated rows fall in the preliminary eligible population.\n")
        amounts = quantiles(A["amount"][p] for p, _ in dups)
        rows = [
            ["Status", ", ".join(f"{k} ({v:,})" for k, v in Counter(STATUS_NAME[A["status"][p]] for p, _ in dups).most_common())],
            ["Processing method", ", ".join(f"{k} ({v:,})" for k, v in Counter(methods[A["method"][p]] for p, _ in dups).most_common(5))],
            ["Revolving line", ", ".join(f"{k} ({v:,})" for k, v in Counter({1: "yes", 0: "no"}.get(A["revolver"][p], "other") for p, _ in dups).most_common())],
            ["Approval FY", ", ".join(f"FY{k} ({v:,})" for k, v in sorted(Counter(A["appr_fy"][p] for p, _ in dups).items()))],
            ["Lender location (LocationID)", ", ".join(f"{lender_ids[k]} ({v:,})" for k, v in lenders.most_common(5))
             + f"; {len(lenders):,} locations in all"],
            ["Approved amount", f"median ${amounts['median']:,.0f}; P75 ${amounts['p75']:,.0f}; max ${amounts['max']:,.0f}"],
        ]
        add(md_table(["Repeated rows by", "Most common values"], rows) + "\n")
    else:
        add("None.\n")

    add("### 10.2 How first disbursement dates were recorded\n")
    add("Calendar months between approval and recorded first disbursement, by funding fiscal year. "
        "Where the recorded dates are true dates (recent years), a large share of loans disburse in the month of approval.\n")
    rows = []
    for y in sorted(X["timing"]):
        if 2010 <= y <= 2026:
            t = X["timing"][y]
            lags_y = sorted(X["lag_fy"][y])
            rows.append([f"FY{y}", f"{t['n']:,}", f"{lags_y[len(lags_y) // 2]}", pct(t["negative"], t["n"], 2),
                         pct(t["same_month"], t["n"], 1), pct(t["next_month"], t["n"], 1), pct(t["day1"], t["n"], 1),
                         pct(t["day1_same_month"], t["day1"], 1) if t["day1"] else "–"])
    add(md_table(["Funding FY", "Loans", "Median days after approval", "Before approval", "Same month as approval",
                  "Following month", "Dated the 1st", "…dated the 1st and same month as approval"], rows) + "\n")
    write_csv("disbursement_timing_by_funding_fy.csv",
              ["funding_fy", "loans", "median_days", "before_approval", "same_month", "next_month", "dated_1st", "dated_1st_same_month"],
              [[y, t["n"], sorted(X["lag_fy"][y])[len(X["lag_fy"][y]) // 2], t["negative"], t["same_month"], t["next_month"], t["day1"], t["day1_same_month"]]
               for y, t in sorted(X["timing"].items())])

    add("### 10.3 Charge-off amounts above the approved amount\n")
    fl = X["flagged"]
    if fl["ratio"]:
        ratios = sorted(fl["ratio"])
        n_fl = len(ratios)
        n_chg = sum(X["chg_rev"].values())
        add(f"{n_fl:,} of {n_chg:,} charged-off loans report a gross charge-off above the original approval. "
            f"Ratio of charge-off to approval: median {ratios[n_fl // 2]:.3f}, P90 {ratios[int(0.9 * (n_fl - 1))]:.3f}, max {ratios[-1]:.2f}. "
            f"Revolving lines make up {pct(fl['rev'][1], n_fl, 1)} of them, against {pct(X['chg_rev'][1], n_chg, 1)} of all charged-off loans. "
            "Processing methods: " + ", ".join(f"{methods[k]} ({v:,})" for k, v in fl["method"].most_common(4)) + ".")
        ef = X["e_flagged"]
        n_ef = sum(ef["rev"].values())
        if n_ef:
            add(f"Within the 36-month events of the eligible population: {n_ef:,} loans, {pct(ef['rev'][1], n_ef, 1)} revolving; "
                + ", ".join(f"{methods[k]} ({v:,})" for k, v in ef["method"].most_common(3)) + ".\n")

    add("### 10.4 Other edge values\n")
    fcode = R["counters"][header.index("FranchiseCode")]
    placeholders = {k: v for k, v in fcode.items() if re.fullmatch(r"0+|0*1", k)}
    term0 = Counter(STATUS_NAME[A["status"][i]] for i in range(total) if A["term"][i] == 0)
    rate0 = Counter(methods[A["method"][i]] for i in range(total) if A["rate"][i] == 0)
    guar0 = [f"{methods[A['method'][i]]}, ${A['amount'][i]:,.0f}" for i in range(total) if A["guar"][i] == 0]
    rows = [
        ["Placeholder franchise codes (all zeros or 1)", ", ".join(f"{k!r} ({v:,})" for k, v in placeholders.items()) or "none"],
        ["TermInMonths = 0, by status", ", ".join(f"{k} ({v:,})" for k, v in term0.most_common()) or "none"],
        ["TermInMonths above 360", f"{sum(1 for v in A['term'] if v == v and v > 360):,}"],
        ["InitialInterestRate = 0, by processing method", ", ".join(f"{k} ({v:,})" for k, v in rate0.most_common(4)) or "none"],
        ["SBAGuaranteedApproval = 0", "; ".join(guar0) or "none"],
    ]
    add(md_table(["Check", "Result"], rows) + "\n")
    add(f"_Run time {seconds:.0f} seconds._\n")
    REPORT.write_text("\n".join(md), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Profile the raw SBA 7(a) FOIA files.")
    parser.add_argument("--limit", type=int, default=None, help="rows per file, for a quick test")
    args = parser.parse_args()
    started = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    scanned = scan(args.limit)
    analysis = analyze(scanned)
    dictionary = read_dictionary(scanned["header"])
    report(scanned, analysis, dictionary, args.limit, time.time() - started)
    e = analysis["e"]
    print(f"records={len(scanned['A']['status']):,} eligible={e['loans']:,} co12/24/36={e['co12']}/{e['co24']}/{e['co36']} "
          f"gross36=${e['gross36_cents'] / 100:,.2f} approved=${e['approved_cents'] / 100:,.2f}")
    print(f"report: {REPORT.relative_to(ROOT)}  ({time.time() - started:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
