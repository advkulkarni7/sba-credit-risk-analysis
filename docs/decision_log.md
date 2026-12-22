# Analytical decision log

Each entry records a decision, the alternatives considered, the reasoning and what the decision limits. Status is **Accepted**, **Proposed** (awaiting review) or **Superseded**. D-010 to D-015 were approved at Gate A on 2026-12-21.

| ID | Decision | Status |
|---|---|---|
| D-001 | Use the SBA FOIA 7(a) release as of 2026-09-30, appending the two approval-year files | Accepted |
| D-002 | Analyze the 7(a) program only | Accepted |
| D-003 | Outcome: recorded SBA charge-off within 36 months of first disbursement | Accepted |
| D-004 | Cohorts: first funded in FY2014–FY2023 | Accepted |
| D-005 | Keep EXEMPT loans in the denominator | Accepted |
| D-006 | A separate benchmark for each comparison; the variable under study is never in its own benchmark | Accepted |
| D-007 | Borrower names and street addresses are never loaded; publish aggregates only | Accepted |
| D-008 | Standard-library Python pipeline, SQLite, pinned virtual environment | Accepted |
| D-009 | Earlier exploratory figures are validation references, not targets | Accepted |
| D-010 | Normalize values at ingestion (trim, blanks to NULL, status and code clean-up) | Accepted |
| D-011 | Keep exact duplicate rows, flag them, test without them | Accepted |
| D-012 | Keep recorded disbursement dates; document three recording conventions; test ±1-month windows | Accepted |
| D-013 | Report charge-off amounts as published; flag those above approval; test excluding and capping | Accepted |
| D-014 | Group the 30 processing methods into five program groups for benchmarks | Accepted |
| D-015 | Treat fields with known limits cautiously (term, business age, jobs, geography, NAICS) | Accepted |
| D-016 | Frequency review: transportation and warehousing, starting with truck transportation | PROVISIONAL |
| D-017 | Balance review: accommodation and food services, focused on restaurants | PROVISIONAL |
| D-018 | The revolving-loan gap is mostly SBA Express and loan mix; a smaller revolving effect remains | PROVISIONAL |
| D-019 | Headline findings hold under all 39 robustness tests | PROVISIONAL |

---

## D-001 Data release
- **Decision:** Use the SBA 7(a) FOIA files "as of September 30, 2026": the FY2010–FY2019 and FY2020–Present approval files, appended vertically. Never combine quarterly releases.
- **Alternatives:** Also load the FY2000–FY2009 file. Use a different quarterly snapshot.
- **Reasoning:** The two files hold every approval year that can produce a FY2014–FY2023 funding cohort, apart from the rare loan approved in FY2009 or earlier and first funded years later. A single snapshot gives every loan the same observation cutoff. Combining releases would duplicate loans, because the files have no stable loan identifier.
- **Limits:** Loans approved before FY2010 but first funded in FY2014 or later are absent. The SBA replaces the files each quarter, so this release is identified by checksum (`data/raw_manifest.json`).

## D-002 Program scope
- **Decision:** 7(a) loans only. The 504 program is excluded.
- **Reasoning:** 504 loans have a different structure (a CDC debenture alongside a third-party lender loan). Mixing the two programs would blur the comparison.

## D-003 Outcome definition
- **Decision:** A loan counts as an event when its recorded `ChargeOffDate` falls between its first disbursement and the third anniversary of that disbursement, inclusive. A February 29 disbursement uses February 28 as its anniversary in non-leap years.
- **Alternatives:** Current loan status (gives older loans more time to fail). Lifetime charge-off (same problem). Default (not in the data).
- **Reasoning:** An equal observation window makes cohorts comparable. Status alone reverses the ranking between old and new cohorts.
- **Limits:** A charge-off is an administrative event that lags payment distress, and it is not a realized loss. The window measures early risk only, and it favors large secured loans, which take longer to liquidate.

## D-004 Cohorts
- **Decision:** Group loans by the federal fiscal year of first disbursement (October 1 to September 30), FY2014 through FY2023.
- **Alternatives:** Approval fiscal year (approval can precede funding by months). A 48-month window, which would drop FY2023.
- **Reasoning:** Loans first funded by September 30, 2023 have at least 36 months of follow-up by the snapshot. Ten cohorts span pre-pandemic, pandemic and rising-rate periods.

## D-005 EXEMPT loans
- **Decision:** Keep EXEMPT loans in the denominator.
- **Reasoning:** EXEMPT loans were disbursed and were not cancelled, paid in full or charged off. The SBA withholds their detailed status. Dropping them would remove performing loans and inflate every rate, most of all for recent cohorts.
- **Limits:** An EXEMPT loan may be delinquent or in liquidation without a recorded charge-off yet.

## D-006 Benchmarks
- **Decision:** Each comparison has its own peer benchmark, built from variables other than the one under study.

  | Comparison | Benchmark cells | Method |
  |---|---|---|
  | Industry ranking | Funding FY × size band × loan type | Observed ÷ expected (indirect standardization) |
  | Revolving vs term | Funding FY × size band × processing method | Direct standardization |
  | Loan size | Funding FY × loan type × processing method | Direct standardization |
  | Geography (optional) | Funding FY × size band × loan type × industry | Observed ÷ expected |
- **Reasoning:** When the variable under study is part of the benchmark, every level of it has an observed-to-expected ratio of exactly 1, which shows nothing. Observed ÷ expected suits rankings of many groups. Direct standardization gives two groups comparable adjusted rates.
- **Limits:** Benchmarks adjust only for the variables in the cells. Terms, collateral, servicing and borrower credit quality remain uncontrolled.

## D-007 Privacy
- **Decision:** Borrower names and street addresses are never loaded into the database. Only aggregated results are published. Raw files and the database are excluded from version control.

## D-008 Tooling
- **Decision:** Ingestion uses only the Python standard library, so anyone can rebuild the database without installing packages. Analysis SQL runs in SQLite. Notebooks and statistics use a project virtual environment pinned in `requirements.txt`. Power BI and Excel handle presentation and reconciliation.
- **Alternatives:** PostgreSQL or SQL Server. Rejected because about one million rows fit comfortably in SQLite, which needs no server.

## D-009 Reference figures
- **Decision:** Figures from earlier exploratory work are references for validation only. Every result is computed from the raw files first and compared afterwards. Each mismatch is logged with its cause and never tuned away.
- **Phase 1 result:** An independent Python implementation of the eligibility rules (`python/profile_raw.py`, section 9 of `reports/data_profile.md`) reproduced every reference figure exactly. That covers the population funnel, 490,984 eligible loans, 373 / 3,426 / 8,775 charge-offs at 12 / 24 / 36 months and $917,295,439.61 charged off within 36 months. The SQL pipeline in Phase 2 will be the second, independent implementation.
- **Phase 3 result:** The SQL pipeline passed all 193 validation checks (`reports/validation.md`). They cover:
  - record counts and every exclusion rule;
  - eligible totals, 36-month events and benchmarks;
  - segment figures against the earlier references;
  - rules that must hold by construction;
  - reporting-table totals;
  - a rule-by-rule comparison with the Python implementation.

  The only difference found was the one-cent rounding gap described in D-010. The Python profile was corrected.

---

## D-010 Value normalization at ingestion
- **Decision:** Trim every value and store blanks as NULL. Remove the spaces inside `LoanStatus` (`P I F` → `PIF`). Read `RevolverStatus` Y as a revolving line and N as a term loan. Convert whole numbers stored as text (`120.0`) to integers and dollar amounts to integer cents.
- **Money rounding:** Cents are rounded half up. One eligible SBA-guaranteed amount is published with a fraction of a cent ($3,749,992.425). With half-up rounding the guaranteed total is $168,364,237,826.87; Python's default round-half-to-even would make it one cent lower. Phase 3 validation found this difference between the two implementations, and both now round half up.
- **Treated as unknown for analysis:**
  - `InitialInterestRate` = 0 (95 rows)
  - `TermInMonths` = 0 (249 rows) or above 360 (14 rows)
  - `SBAGuaranteedApproval` = 0 (1 row)
  - `FranchiseCode` = `0` (1 row)
- **Evidence:**
  - `Program` is `' 7A'`, with a leading space, in all 949,395 rows, so an untrimmed comparison with `'7A'` matches none of them.
  - Blank fields arrive as empty strings. Compared as text, an empty charge-off date sorts before every real date, which would exclude almost every loan as "charged off before funding".
  - Stray spaces appear in 215,914 `NaicsDescription` values, 481 `FranchiseName` values and 3 `FranchiseCode` values.
  - The dictionary lists `PIF` and describes `RevolverStatus` as 0/1, but the files contain `P I F` and Y/N.
  - Every date is ISO `YYYY-MM-DD` (0 unparseable), so dates stay as text.

## D-011 Exact duplicate rows
- **Decision:** Keep the 1,532 rows that repeat another row in all 42 columns. Flag them, and test a de-duplicated version in Phase 5.
- **Evidence:** They form 1,186 groups of 2 to 8 rows. 72% are cancelled loans, 264 fall in the eligible population and none were charged off. They are spread over 232 lender locations.
- **Reasoning:** The files have no loan identifier. A duplicated record can't be told apart from two genuine loans with identical terms, such as one borrower financing two identical units on the same day. Because none of them were charged off, keeping them only adds 264 loans (0.05%) to the denominator.

## D-012 Disbursement date conventions
- **Evidence:** The first-disbursement date was recorded three different ways:
  - **FY2010–FY2016:** 60–67% of dates fall on the 1st of a month, and 96–98% of those are in a month after the approval month. They read as the first day of the following reporting month, not the true day.
  - **FY2017:** the changeover year.
  - **FY2018–FY2020:** 85–95% of dates fall on the last day of the month. This includes 2,906 loans dated Saturday, February 29, 2020.
  - **FY2021–FY2022:** a transition period.
  - **FY2023 onward:** dates look genuine (6.5% month-end, 1.6% weekends).

  Approval and charge-off dates have a natural spread in every year. `PaidInFullDate` is a month-end date in 100% of rows.
- **Decision:**
  - Keep the recorded dates for the 36-month window and for assigning cohorts, and document the three conventions.
  - In Phase 5, test 35- and 37-month windows, plus 48 months on FY2014–FY2022.
  - Don't treat days from approval to disbursement as reliable before FY2023.
  - Read paid-in-full timing at month precision only.
- **Reasoning:** Under both early conventions the recorded date is up to a month later than the true date. FY2014–FY2020 loans therefore get about half a month more follow-up, on average, than FY2023 loans. That would make older cohorts look slightly worse, so the bias works against the finding that FY2023 deteriorated. The ±1-month windows bound its size.
- **Limits:** In FY2014–FY2016, loans disbursed in late September can land in the next fiscal year.

## D-013 Charge-off amounts above the approved amount
- **Decision:** Main results use the charge-off amounts as published, with the high ones flagged. Phase 5 adds two versions: one excluding the flagged loans, and one capping each amount at the approved amount.
- **Evidence:** 1,661 of 42,756 charged-off loans (3.9%) report more charged off than was approved. The median is 1.12 times the approval, the P90 2.3 times and the maximum 19.5 times. 57% of them are revolving lines, against 32.5% of all charge-offs, and 69% are SBA Express loans. Among the 36-month events there are 351 such loans, totalling $51.17M.
- **Reasoning:** Accrued interest, fees or a line increase after approval can explain a small excess. Ratios of 2 to 19 look like recording errors. The data can't tell the two apart.

## D-014 Program groups for benchmarks
- **Decision:** Group the 30 `ProcessingMethod` values into five program groups. The mapping is defined in `sql/00_reference.sql`. Record counts come from the Phase 1 profile, and Phase 3 validation confirms that the SQL pipeline reproduces them.

  | Program group | Methods | All records | Eligible loans | Share of eligible |
  |---|---|---|---|---|
  | SBA Express | 2 | 414,397 | 224,273 | 45.7% |
  | Preferred Lenders | 2 | 398,555 | 194,415 | 39.6% |
  | Other standard 7(a) | 3 | 67,089 | 34,043 | 6.9% |
  | Small-loan and mission | 9 | 56,606 | 31,579 | 6.4% |
  | Working capital and trade | 14 | 12,748 | 6,674 | 1.4% |
  | **Total** | **30** | **949,395** | **490,984** | **100%** |

  Full mapping:

  | Program group | Processing method (as published) | All records | Eligible loans |
  |---|---|---|---|
  | SBA Express | SBA Express Program | 414,395 | 224,271 |
  | SBA Express | SBA Express Bridge Loan | 2 | 2 |
  | Preferred Lenders | Preferred Lenders Program | 398,508 | 194,415 |
  | Preferred Lenders | PLP MARC | 47 | 0 |
  | Other standard 7(a) | 7a General | 64,424 | 32,857 |
  | Other standard 7(a) | Certified Lenders Program | 2,653 | 1,186 |
  | Other standard 7(a) | MARC 7a General | 12 | 0 |
  | Small-loan and mission | Small Loan Advantage Initiative | 31,522 | 23,891 |
  | Small-loan and mission | Community Advantage Initiative | 8,467 | 6,907 |
  | Small-loan and mission | Patriot Express Loans | 6,247 | 441 |
  | Small-loan and mission | Community Express | 5,468 | 4 |
  | Small-loan and mission | Rural Loan Initiative | 3,096 | 179 |
  | Small-loan and mission | Gulf Opportunity Pilot Loan Program | 1,720 | 79 |
  | Small-loan and mission | Community Advantage Recovery Loan | 67 | 60 |
  | Small-loan and mission | Community Advantage International Trade | 14 | 13 |
  | Small-loan and mission | Community Advantage RLOC | 5 | 5 |
  | Working capital and trade | Working Capital CAPLine | 4,326 | 2,535 |
  | Working capital and trade | International Trade Loans | 2,783 | 1,570 |
  | Working capital and trade | Export Express | 1,615 | 592 |
  | Working capital and trade | 7a with EWCP | 1,201 | 641 |
  | Working capital and trade | Preferred Lenders with EWCP | 995 | 595 |
  | Working capital and trade | Contract CAPLine | 793 | 414 |
  | Working capital and trade | Seasonal CAPLine | 334 | 186 |
  | Working capital and trade | Builders CAPLine | 294 | 139 |
  | Working capital and trade | 7(a) WCP | 155 | 0 |
  | Working capital and trade | Dealer Floor Plan Loans | 125 | 1 |
  | Working capital and trade | Preferred Lenders with WCP | 65 | 0 |
  | Working capital and trade | Small Asset Base Line of Credit (CAPLine) | 48 | 0 |
  | Working capital and trade | Export Import Harmonization (EXIM) | 11 | 0 |
  | Working capital and trade | Certified Lenders Program with EWCP | 3 | 1 |

  The source spells one value with a double space ("Export Import Harmonization  (EXIM)"). The pipeline collapses double spaces before mapping.
- **Evidence:**
  - SBA Express holds 96.81% of eligible revolving lines and 92.68% of eligible loans up to $50K. SBA Express and Preferred Lenders together are 85% of eligible loans.
  - The field mixes product types (Express, CAPLines) with lender delegation (PLP, General).
- **Limits:** Some programs ran only in certain years. Small Loan Advantage covers FY2011–FY2017, Patriot Express ends in FY2014 and WCP starts in FY2024.

## D-015 Fields with known limits
- **TermInMonths:** most zeros are on charged-off loans (174 of 249), so the field may be updated after the outcome. Zero is treated as unknown, and the term is never used to predict charge-off.
- **BusinessAge:** two category schemes are used, one through FY2018 and another from FY2018. They must be harmonized before any business-age analysis.
- **JobsSupported:** lender-reported, and 14% of values are zero.
- **SoldSecMrktInd:** blank in 74% of rows. Blank means "not reported as sold".
- **Geography:** use `ProjectState`, not `BorrState`; they differ in 1,512 rows. `ProjectState` includes the territories PR, GU, VI, MP, FM, AS and MH.
- **NAICS:** all codes are 6-digit and map to a valid sector. Three-digit subsectors can move between NAICS revisions, so subsector work stays inside stable codes such as 484, 721 and 722.

## D-016 Frequency review sector (PROVISIONAL)
- **Status:** PROVISIONAL. Chosen on 2026-12-22 under the owner's instruction to pick what the evidence best supports; awaiting review. Evidence: `reports/findings.md` sections 3–4. Robustness: `reports/robustness.md`. Transportation stays first, with O/E above 1, under all robustness tests (D-019).
- **Decision:** Recommend transportation and warehousing for a review of charge-off frequency, starting with truck transportation (NAICS 484).
- **Evidence:**
  - It has the highest 36-month rate of the 16 rankable sectors: 3.27% (95% CI 3.08–3.48%), against 1.79% for the portfolio.
  - It has the highest observed/expected ratio: 1.41 (95% CI 1.32–1.50), or 1.45 when the sector is left out of its own peer cells.
  - It exceeds its benchmark in all 10 funding years.
  - Truck transportation accounts for 210 of the sector's 290 excess charge-offs (72%) and 70% of its charged-off dollars.
  - Trucking cohorts deteriorated sharply: loans funded in FY2023 charged off at 7.01% within 36 months (O/E 1.68) and FY2022 at 4.23%, against 1.4–1.5% for FY2020–FY2021.
- **Alternatives considered:**
  - *Wholesale trade* has almost the same ratio (1.41, CI 1.29–1.53) and is above benchmark in 10 of 10 years. But its raw rate is lower (2.24%) and its excess is about half (149 charge-offs). It is a strong runner-up.
  - *Construction* has the third-highest raw rate (2.07%), but its ratio is 0.97, so its loan mix explains it.
- **Limits:** The ratios control for funding year, size band and loan type only (D-006). Terms, collateral, servicing and borrower credit quality are unobserved.

## D-017 Balance review sector (PROVISIONAL)
- **Status:** PROVISIONAL. Chosen on 2026-12-22 under the owner's instruction; awaiting review. Evidence: `reports/findings.md` section 5.
- **Decision:** Recommend accommodation and food services for a review of large charged-off balances, focused on restaurants (NAICS 722). Frame it as exposure concentration, not elevated risk.
- **Evidence:**
  - It has the largest gross charged-off balance within 36 months: $145.6M, 15.9% of the portfolio total.
  - Restaurants hold $133.5M of that (92%) from 1,017 charge-offs, the most of any subsector by both count and dollars. The next subsector is specialty trade contractors at $78.5M.
  - The sector's share of charged-off dollars (15.9%) is below its share of approvals (18.7%), giving a concentration index of 0.85.
  - Restaurants charge off slightly more than similar loans (O/E 1.08), while hotels (721) rarely do (O/E 0.34).
- **Alternatives considered:**
  - *Construction* lost $126.4M on just 6.8% of approvals: concentration index 2.03, with gross charged off at 0.83% of approvals, twice the portfolio rate. It is the better choice if the review is meant to target loss per dollar lent rather than absolute dollars.
  - *Transportation* has the highest concentration index (2.31), but its total is smaller ($67.9M).
- **Limits:** Gross charge-offs include guaranteed and unguaranteed portions and are not realized losses. 351 of the 36-month amounts exceed their approval; Phase 5 found that excluding or capping them does not change the ranking (D-019).

## D-018 What explains the revolving-loan gap (PROVISIONAL)
- **Status:** PROVISIONAL. This is the Phase 5 conclusion, chosen on 2026-12-22 under the owner's instruction; awaiting review. Evidence: `reports/robustness.md` section 1.
- **Conclusion:** Most of the raw gap between revolving lines and term loans comes from program and loan mix: revolving lines are almost all SBA Express loans, and they are smaller. A smaller revolving effect remains within SBA Express. The dashboard and memo should present the adjusted comparison, not the raw one.
- **Evidence:**
  - Raw rates are 2.56% vs 1.47%, a gap of 1.09 points (risk ratio 1.74, 95% CI 1.67–1.81, z = 26).
  - SBA Express accounts for 96.8% of revolving lines and 24.9% of term loans.
  - Within SBA Express, raw rates are 2.63% vs 1.83% (risk ratio 1.43).
  - Comparing Express revolving and term loans at the same funding year and size gives 2.45% vs 2.07%, a gap of 0.38 points. The Mantel–Haenszel risk ratio is 1.19 (1.12–1.26), and about 65% of the raw gap is explained.
  - The 48-month version (FY2014–FY2022) gives a risk ratio of 1.16 (1.11–1.22).
- **Method:** Direct standardization over funding FY × size band within SBA Express. Only strata with at least 30 loans of each type enter: 34 of 38 strata, covering 100% of Express revolving lines and 100% of Express term loans. The all-programs version (FY × band × program group) gives the same answer (risk ratio 1.19) but covers only 26.7% of term loans, because Preferred Lenders loans have no revolving counterpart.
- **Limits:** This is an association. Underwriting, collateral and borrower credit quality are not observed.

## D-019 Robustness of the headline findings (PROVISIONAL)
- **Status:** PROVISIONAL. Phase 5 conclusion; awaiting review. Evidence: `reports/robustness.md` sections 2–4.
- **Conclusion:** All 39 test results hold.
  - *Transportation* has the highest rate and an O/E significantly above 1 under every test:
    - 35-, 36-, 37- and 48-month windows on FY2014–FY2022 (rates 2.76%, 2.92%, 3.06% and 4.76%; O/E 1.32–1.37);
    - without FY2020–FY2021, without exact duplicates, and at ranking thresholds of 500 or 2,000 loans;
    - with program group added to the benchmark, and in the FY2023 cohort alone.
  - *Accommodation and food services* stays first by dollars when the 351 above-approval charge-offs are excluded or capped, without FY2020–FY2021, and without duplicates.
  - *FY2023* remains the worst cohort.
  - *The size gradient* stays monotonic, including when measured in deciles.
- **The date-recording conventions (D-012) do not affect the conclusions.** Windows one month shorter or longer move transportation's O/E by at most 0.01.
- **The size gradient is not just a program effect.** Within Preferred Lenders, loans up to $50K charge off 23 times as often as loans above $1M in the same funding year (risk ratio 23.4, 17.7–30.8). Within SBA Express, loans up to $50K run at 19.7 times the rate of $350K–$1M loans (8.2–47.3). Part of the gradient is timing, because large loans reach charge-off later (findings section 7).
