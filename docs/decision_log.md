# Analytical decision log

Each entry records a decision, the alternatives considered, the reasoning and what the decision limits. Status is **Accepted**, **PROVISIONAL** (chosen from the evidence and in use, awaiting the owner's review), **Proposed** (awaiting review) or **Superseded**. D-010 to D-015 were approved at Gate A on 2026-12-21. D-016 to D-019 were drafted as provisional choices on 2026-12-22 and accepted after the owner's review the same day; the review moved the balance review (D-017) from restaurants to construction, once construction passed the robustness tests. D-020 and D-021 were drafted as PROVISIONAL the same day and accepted after the owner's review, which added a boosted benchmark, a fair-lending check and a risk-model prior for FY2025.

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
| D-016 | Frequency review: transportation and warehousing, starting with truck transportation | Accepted |
| D-017 | Balance review: construction (changed from restaurants after robustness and loan-mix tests) | Accepted |
| D-018 | Most of the revolving-loan gap is associated with SBA Express and loan mix; a smaller revolving difference remains | Accepted |
| D-019 | Headline findings hold under all 59 robustness tests, including 20 construction dollar results | Accepted |
| D-020 | Risk model: logistic regression on approval-time fields, fitted on FY2014–FY2019, tested by funding year; boosted trees as benchmark | Accepted |
| D-021 | Forecast: FY2024 by chain ladder, FY2025 by Bornhuetter–Ferguson with a risk-model prior, each chosen by back-test; FY2026 indicative | Accepted |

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

## D-016 Frequency review sector
- **Status:** Accepted on 2026-12-22. Drafted as a provisional choice under the owner's overnight instruction, then approved without change. Evidence: `reports/findings.md` sections 3–4; robustness: `reports/robustness.md` sections 3 and 5.
- **Decision:** Recommend transportation and warehousing for a review of charge-off frequency, starting with truck transportation (NAICS 484).
- **Why start with trucking:** it holds most of the sector's excess charge-offs, 210 of 290, largely because it makes up 74% of the sector's loans. The rest of transportation is also elevated: 242 charge-offs against 162 expected, O/E 1.50 (95% CI 1.31–1.70). The memo says both.
- **Evidence:**
  - It has the highest 36-month rate of the 16 rankable sectors: 3.27% (95% CI 3.08–3.48%), against 1.79% for the portfolio.
  - It has the highest observed/expected ratio: 1.41 (95% CI 1.32–1.50), or 1.45 when the sector is left out of its own peer cells.
  - It exceeds its benchmark in all 10 funding years.
  - Truck transportation accounts for 210 of the sector's 290 excess charge-offs (72%) and 70% of its charged-off dollars, at an O/E of 1.38 (1.28–1.48).
  - Trucking cohorts deteriorated sharply: loans funded in FY2023 charged off at 7.01% within 36 months (O/E 1.68) and FY2022 at 4.23%, against 1.4–1.5% for FY2020–FY2021.
- **Alternatives considered:**
  - *Wholesale trade* has almost the same ratio (1.41, CI 1.29–1.53) and is above benchmark in 10 of 10 years. But its raw rate is lower (2.24%) and its excess is about half (149 charge-offs). It is a strong runner-up.
  - *Construction* has the third-highest raw rate (2.07%), but its ratio is 0.97: its rate is what its loan mix predicts. Its dollars are a different matter (D-017).
- **Limits:** The ratios control for funding year, size band and loan type only (D-006). Terms, collateral, servicing and borrower credit quality are unobserved.

## D-017 Balance review sector
- **Status:** Accepted on 2026-12-22. The overnight provisional choice was accommodation and food services, focused on restaurants. On review, the owner switched the recommendation to construction, on condition that construction pass the existing robustness tests plus a loan-mix control, and that restaurants be kept if it did not. It passed all ten tests. At the design-pass review the owner added an eleventh, finer size control, which it also passes, and asked that the memo give construction's lead in excess dollars as the reason for the review. Evidence: `reports/robustness.md` section 4 and `reports/findings.md` section 5.
- **Decision:** Recommend construction for a review of charged-off balances, because it has the most excess charged-off dollars of any sector: $36.0M above similar loans, against $21.5M for transportation and $15.5M for wholesale trade. This mirrors the frequency review, where transportation has the most excess charge-offs. Keep restaurants in the memo as the largest pool of charged-off dollars, framed as mostly in line with their lending and loan mix, not as elevated risk.
- **Evidence:**
  - Construction lost $126.4M within 36 months: 13.8% of charged-off dollars on 6.8% of approved dollars (concentration index 2.03).
  - **Loan-mix control:** loans with the same funding year, size band and loan type would have lost $90.4M. Construction's dollar O/E is 1.40 (95% CI 1.22–1.58), or 1.44 (1.26–1.63) with construction left out of its own peer cells: $36.0M more than similar loans.
  - Its loans charge off about as often as similar loans (O/E 0.97), so the excess is in the size of the balances charged off, not their number.
  - It is above its dollar benchmark in all 10 funding years (dollar O/E 1.07–1.82).
  - Construction of buildings (NAICS 236) is the most elevated (dollar O/E 1.91). Specialty trade contractors (238) hold the largest pool ($78.5M, 1.23).
  - The 10 largest of its 1,148 charge-offs total $19.0M, 15% of the sector's dollars, so a handful of loans does not drive the result.
- **Method:** each loan's expected charged-off dollars are its approved amount times the dollars charged off per approved dollar in its peer cell (the frequency benchmark's cells). SQL computes this in `loan_expected.exp_gross36_cents`, and `python/robustness.py` recomputes it in pandas; the two agree to the cent, and validation checks E17–E24 and S31–S35 cover the figures. Intervals come from 2,000 bootstrap resamples of the sector's loans, with peer-cell rates held fixed (as the Poisson intervals hold expected counts fixed).
- **Robustness.** The rule: construction holds up if, in every test, its share of charged-off dollars is above its share of approvals and the 95% interval of its dollar O/E lies above 1. It holds in all eleven tests:
  - flagged balances excluded: 1.43 (1.24–1.62); capped at the approved amount: 1.40 (1.22–1.59);
  - FY2020–FY2021 dropped: 1.39 (1.20–1.60); exact duplicates dropped: 1.40 (1.23–1.59);
  - 35-, 36-, 37- and 48-month windows on FY2014–FY2022: 1.43, 1.45, 1.44 and 1.30, with the lowest interval at 48 months (1.16–1.45);
  - construction left out of its own peer cells: 1.44 (1.26–1.63);
  - 50 size groups (each size band split into tenths of approved amount) instead of 5 bands: 1.37 (1.20–1.55), added at the owner's request;
  - its concentration index stays between 1.77 and 2.06.
- **Restaurants, kept as context:**
  - They are the largest pool of charged-off dollars: $133.5M from 1,017 charge-offs, 92% of the accommodation and food sector's charged-off dollars.
  - On their own they lost 14.6% of charged-off dollars on 9.6% of approvals. Similar loans would have lost $112.9M of that (85%): dollar O/E 1.18 (1.06–1.32).
  - The whole accommodation and food sector lost 15.9% of charged-off dollars on 18.7% of approvals (dollar O/E 1.06, 0.93–1.21).
  - "Proportional to its lending" is exact for the sector. Restaurants on their own run modestly above similar loans, so the memo describes them as mostly in line with their lending and loan mix.
- **Alternatives considered:**
  - *Restaurants*, the overnight choice: the largest absolute pool, but mostly in line with their volume and loan mix, with less than half construction's excess over similar loans (18% vs 40%; $20.6M vs $36.0M).
  - *Transportation* has the highest concentration index (2.31) and a dollar O/E of 1.46, but its total is smaller ($67.9M) and it is already the frequency review (D-016).
- **Limits:**
  - Gross charge-offs include guaranteed and unguaranteed portions and are not realized losses.
  - The loan-mix control holds funding year, size band and loan type constant. Project type, collateral and recoveries are not in the data.
  - The intervals treat peer-cell rates as fixed.

## D-018 The revolving-loan gap and what it is associated with
- **Status:** Accepted on 2026-12-22. The owner asked for "associated with" rather than "explained by". The owner also asked that the write-up state the reference mix and how many loans the minimum-group-size rule drops. Both are in `reports/robustness.md` section 1.
- **Conclusion:** Most of the raw gap between revolving lines and term loans is associated with program and loan mix: revolving lines are almost all SBA Express loans, and they are smaller. A smaller revolving difference remains within SBA Express. The dashboard and memo present the adjusted comparison, not the raw one. This is an association, not a causal explanation.
- **Evidence:**
  - Raw rates are 2.56% vs 1.47%, a gap of 1.09 points (risk ratio 1.74, 95% CI 1.67–1.81, z = 26).
  - SBA Express accounts for 96.8% of revolving lines and 24.9% of term loans.
  - Within SBA Express, raw rates are 2.63% vs 1.83% (risk ratio 1.43).
  - Comparing Express revolving and term loans at the same funding year and size gives 2.45% vs 2.07%, a gap of 0.38 points. The Mantel–Haenszel risk ratio is 1.19 (1.12–1.26), and about 65% of the raw gap is associated with program, funding year and size.
  - The 48-month version (FY2014–FY2022) gives a risk ratio of 1.16 (1.11–1.22).
- **Method:** Direct standardization over funding FY × size band within SBA Express.
  - **Reference mix:** both loan types' stratum rates are weighted by the combined number of Express revolving and term loans in each stratum used. That is 224,265 loans in 34 strata. By size band the mix is 59.1% up to $50K, 27.5% $50K–$150K, 12.1% $150K–$350K and 1.3% $350K–$1M. By funding year it runs from 7.2% (FY2021) to 12.6% (FY2016). Revolving lines are smaller than Express term loans (65.7% vs 48.8% up to $50K).
  - **Minimum group size:** a stratum enters only with at least 30 loans of each type. The rule drops 4 of 38 strata, holding 7 revolving lines and 1 term loan (8 of 224,273 Express loans). All four are $350K–$1M strata in FY2014–FY2017. The 48-month version drops the same 7 and 1.
  - **All-programs version:** FY × band × program group gives the same answer (risk ratio 1.19). But the rule drops 881 revolving lines and 255,939 term loans there (161 of 223 strata), mostly Preferred Lenders loans with no revolving counterpart. It covers 99.4% of revolving lines and 26.7% of term loans, so it is a cross-check.
- **Limits:** Underwriting, collateral and borrower credit quality are not observed.

## D-019 Robustness of the headline findings
- **Status:** Accepted on 2026-12-22, once the construction checks were added. Evidence: `reports/robustness.md` sections 3–5.
- **Conclusion:** All 59 test results hold.
  - *Transportation* has the highest rate and an O/E significantly above 1 under every test:
    - 35-, 36-, 37- and 48-month windows on FY2014–FY2022 (rates 2.76%, 2.92%, 3.06% and 4.76%; O/E 1.32–1.37);
    - without FY2020–FY2021, without exact duplicates, and at ranking thresholds of 500 or 2,000 loans;
    - with program group added to the benchmark, and in the FY2023 cohort alone.
  - *Construction* (20 results across 11 tests): its share of charged-off dollars stays above its share of approvals (index 1.77–2.06), and its dollar O/E stays significantly above 1 (1.30–1.45) under the windows, without FY2020–FY2021, without duplicates, with flagged balances excluded or capped, with the sector left out of its own peer cells, and with 50 size groups instead of 5 (D-017).
  - *Accommodation and food services* stays the largest pool of charged-off dollars when the 351 above-approval charge-offs are excluded or capped, without FY2020–FY2021, and without duplicates.
  - *FY2023* remains the worst cohort.
  - *The size gradient* stays monotonic, including when measured in deciles.
- **The date-recording conventions (D-012) do not affect the conclusions.** Windows one month shorter or longer move transportation's O/E by at most 0.01, and construction's dollar O/E by at most 0.02.
- **The size gradient is not just a program effect.** Within Preferred Lenders, loans up to $50K charge off 23 times as often as loans above $1M in the same funding year (risk ratio 23.4, 17.7–30.8). Within SBA Express, loans up to $50K run at 19.7 times the rate of $350K–$1M loans (8.2–47.3). Part of the gradient is timing, because large loans reach charge-off later (findings section 7).

## D-020 Risk model
- **Status:** Accepted on 2026-12-22. The owner asked for a risk model using only fields known at approval, tested by funding year with FY2022–FY2023 as the headline test; the choices below were made from the evidence and drafted as PROVISIONAL. On review the owner asked for a gradient-boosted benchmark scored the same way, the AUC without state as a fair-lending check, and drivers worded as associations, then accepted it. Report: `reports/risk_model.md`; code: `python/risk_model.py`.
- **Decision:** a logistic regression of the 36-month charge-off flag on 13 banded approval-time features, fitted by maximum likelihood on the FY2014–FY2019 cohorts (315,261 loans, 5,794 charge-offs). Each later funding year is scored on its own.
- **Evidence:**
  - **Out of time:** AUC 0.78 (95% CI 0.76–0.79) in FY2022 and 0.76 (0.75–0.78) in FY2023; 0.77 (0.76–0.78) pooled. A baseline with only size, loan type and program reaches 0.72 and 0.69. The riskiest tenth of FY2022–FY2023 loans holds 34% of their charge-offs.
  - **Stable inside the period:** with each training year held out in turn, AUC is 0.75–0.78.
  - **Pandemic years:** AUC 0.82–0.83 in FY2020–FY2021, but rates at 0.62 times the model's level. They are reported and not used to judge the model.
  - **Level:** observed ÷ predicted runs from 0.62 (FY2020–FY2021) to 1.26 (FY2022) and 1.75 (FY2023). Approval-time fields rank loans; the level moves with conditions after approval. Matched to the right level, every FY2022–FY2023 risk decile is within 0.5 points of its observed rate (calibration slope 0.90).
  - **Strongest associations** (AUC lost on FY2022–FY2023 when shuffled): size band 0.160, spread over prime 0.082, sector 0.012, state 0.009, collateral 0.008, program 0.007. Holding the other features constant, loans above $1M are associated with 0.06 times the odds of a charge-off of loans up to $50K; a spread above 5 points over prime with double the odds of 2.25–2.75 points; transportation with 1.55 times the odds of accommodation and food services; no collateral with 1.37 times; startups with 1.33 times. These are associations, not effects.
  - **Benchmark:** gradient-boosted trees on the same features (scikit-learn 1.10, 152 trees, scored the same way) reach AUC 0.768 (0.760–0.777) on FY2022–FY2023, 0.003 below the logistic model (paired 95% CI −0.007 to +0.001), and calibrate similarly (slope 0.87). The rule set beforehand was at least 0.01 more AUC with the paired interval above zero, so logistic regression stays the headline.
  - **Fair-lending check:** without state, AUC 0.767 (0.758–0.775); state adds 0.004 (paired 95% CI 0.002–0.006). The ranking barely depends on geography.
- **Choices made from the evidence:**
  - *Training years FY2014–FY2019*, so FY2022–FY2023 is a true out-of-time test and the pandemic cohorts do not set the model's level.
  - *Spread over prime instead of the rate:* the median rate moved from 5.85% (FY2014) to 11.25% (FY2024) with prime, while the median spread stayed at 2.25–2.75 points. Prime comes from the Federal Reserve's H.15 series (FRED DPRIME), on the approval date.
  - *Left out:* the term (D-015), the secondary-market flag (set after approval), lender identity, and the guarantee share. The guarantee share follows SBA rules from program and size, and was above 85% for 47% of FY2021 loans against under 1% in other years, so it would mark the pandemic period rather than risk.
  - *Business age harmonized* into startup, new (up to 2 years), existing (2+ years), change of ownership and not stated (D-015).
  - *Grouping:* the four smallest sectors, and states with under 1,500 training loans.
  - *All 13 features kept.* The six strongest alone give the same out-of-time AUC (0.771), but the full model shows more drivers and the conclusions do not change.
- **Alternatives considered:** gradient-boosted trees, tested as the benchmark and no better out of time; fitting on FY2014–FY2021; adding the funding year or the prime-rate level, which would tie the model to its training years.
- **Limits:** no credit scores, financials or collateral values. Use for portfolio monitoring, forecasting and what-if analysis, not individual credit decisions; an approval model would need a fair-lending review, in particular of geography. Business age mixes two category schemes, and jobs supported is lender-reported.

## D-021 Forecast of the FY2024–FY2026 cohorts
- **Status:** Accepted on 2026-12-22. The owner asked for FY2024–FY2025 projections based on how older cohorts developed month by month, an indicative FY2026 estimate from its loan mix with the risk model and a wide range, and tests with and without FY2020–FY2021; it was drafted as PROVISIONAL. On review the owner asked for one more test: a Bornhuetter–Ferguson version for FY2025 whose prior is the risk model's estimate for the loan mix at recent cohorts' level, back-tested with only the data available at each point, and used if it back-tests better. It did, so FY2025 moved from 1.78% to 2.48%. Report: `reports/forecast.md`; code: `python/forecast.py`.
- **Population:** loans funded FY2024–FY2026 that pass every screening rule except the 36-month follow-up (rule 07): 160,025 loans in `recent_loans`, built from the same SQL as `loans`, which the change left byte-identical. Checks G01–G06 cover it.
- **Decision:**
  - *FY2024 (24–35 months observed): 2.34%, range 2.01%–3.00%*, by chain ladder: observed charge-offs times the FY2014–FY2023 cohorts' development from each loan's age to month 36.
  - *FY2025 (12–23 months observed): 2.48%, range 1.90%–5.11%*, by Bornhuetter–Ferguson with a risk-model prior: observed charge-offs plus the development still to come, at the risk model's rate for FY2025's loan mix (2.06%, refitted on FY2014–FY2023) times 1.29, the level of FY2022–FY2024. With the long-run prior it is 1.78% (0.89%–3.16%); chain ladder gives 1.91%.
  - *FY2026 (0–11 months observed): about 2.3%, range 1.0%–2.9%, indicative.* The risk model gives 1.66% for its loan mix at the FY2014–FY2019 level, scaled by 1.38, the average observed-to-model ratio of FY2023–FY2025 (1.26 before FY2025's projection changed). The range uses the lowest and highest ratio of any cohort since FY2014 (0.62–1.75).
- **Choices made from the evidence:**
  - *Method by stage, chosen by back-test.* Every complete cohort was re-projected from the same age, using only cohorts complete at that earlier date. From 24–35 months, chain ladder had the smaller mean absolute log error (0.126 against 0.149). From 12–23 months, Bornhuetter–Ferguson did (0.312 against 0.447): only 4% of 36-month charge-offs happen by month 12, so chain-ladder factors reach 23 and multiply noise.
  - *Risk-model prior for FY2025, chosen by back-test.* At each back-test date the model is refitted on the cohorts complete by then and scaled to the level of the three most recent usable cohorts. On the six back-tests both priors share (FY2018–FY2023), its mean absolute log error is 0.339 against 0.342 for the long-run prior with every reference cohort (close to a tie) and 0.290 against 0.322 when pandemic cohorts are left out of the level. The second is the closer match, because FY2025's level comes from FY2022–FY2024.
  - *Ranges from back-test errors:* the projection times the lowest and highest actual-to-projected ratio at that stage. With n back-tests, a new error lands inside that spread with probability (n−1)/(n+1): about 80% with 8–9 back-tests, 71% with the six for the risk-model prior.
  - *With and without FY2020–FY2021 as reference cohorts:* FY2024 2.34% vs 2.32%; FY2025 2.48% vs 2.45%; FY2026 range 1.0%–2.9% vs 1.4%–2.9%. The conclusions do not depend on the pandemic cohorts.
- **Alternatives considered:** one method for every stage; Cape Cod; the long-run prior for FY2025 (kept as the alternative); survival models (out of scope for now, at the owner's request).
- **Limits:** the projections assume recent cohorts develop as earlier ones did from the same age, with no view on rates or a recession after the snapshot. The back-test ranges rest on 6–9 errors per stage. At the 12–23 month stage the back-tests missed FY2023's jump (1.43% projected with the risk-model prior, 2.96% actual), so FY2025's range is wide. FY2026 depends on the level chosen and is labeled indicative everywhere.
