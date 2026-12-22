<!-- DRAFT: awaiting the owner's read-through. Decisions D-016 to D-019 are Accepted (docs/decision_log.md). Remove this comment after review. -->
# Decision memo: where to focus small-business loan reviews

**To:** Portfolio Risk Manager · **From:** Credit Risk Analyst · **Data:** SBA 7(a) FOIA, as of 2026-09-30 (490,984 loans first funded FY2014–FY2023, $224.8B approved)

## Recommendation 1: review charge-off frequency in transportation, starting with trucking
- **Evidence:**
  - Transportation and warehousing has the highest share of loans charged off within 36 months: 3.27%, against 1.79% for the portfolio.
  - It charges off 41% more often than loans with the same funding year, size and loan type (observed ÷ expected 1.41, 95% CI 1.32–1.50), and exceeds that benchmark in all 10 funding years.
  - Trucking loans funded in FY2023 charged off at 7.0% within three years, against 1.4–1.5% for FY2020–FY2021.
- **Why start with trucking:** it holds most of the sector's excess charge-offs, about 210 of 290. The rest of transportation is also elevated (observed ÷ expected 1.50, 95% CI 1.31–1.70), so the review should extend to the whole sector.
- **Alternative explanations tested:**
  - *Loan mix:* already removed by the benchmark.
  - *The pandemic years:* transportation is still first without FY2020–FY2021, at 3.66%.
  - *The observation window:* it is first at 35, 36, 37 and 48 months.
  - *Program mix:* it is first with SBA Express and other programs added to the benchmark.
- **Next step:** review underwriting, collateral and servicing on trucking loans originated in FY2022–FY2023, and add early-warning monitoring for new trucking exposures. Wholesale trade is the runner-up (observed ÷ expected 1.41) and should be watched.

## Recommendation 2: review charged-off balances in construction
- **Evidence:**
  - Construction lost $126.4M within 36 months: 13.8% of all charged-off dollars, on 6.8% of approved dollars.
  - Loan mix does not account for it. Loans with the same funding year, size and loan type would have lost $90.4M; construction lost 40% more (dollars observed ÷ expected 1.40, 95% CI 1.22–1.58), and it was above that benchmark in every funding year.
  - Its loans charge off about as often as similar loans (0.97). The difference is the size of the balances charged off. Construction of buildings (NAICS 236) is the most elevated, at 1.91 times similar loans.
- **Why construction:** it has the most excess charged-off dollars of any sector, $36.0M above what similar loans would have lost. Transportation is next at $21.5M, then wholesale trade at $15.5M. Building construction and specialty trade contractors hold $20.3M and $14.9M of construction's excess.
- **Alternative explanations tested:** the result holds with above-approval balances excluded or capped, without FY2020–FY2021, without duplicates, at 35-, 37- and 48-month windows (lowest: 1.30, 95% CI 1.16–1.45), with construction left out of its own benchmark, and with 50 size groups instead of 5 (1.37, 95% CI 1.20–1.55). The 10 largest charge-offs are only 15% of the total.
- **Next step:** review loss severity on construction charge-offs, meaning collateral, guarantees and recoveries, starting with building construction.
- **Restaurants:** they hold the largest pool of charged-off dollars ($133.5M), and most of it reflects how much is lent to them, in small loans: similar loans would have lost $112.9M of it (85%). Their excess over similar loans is modest (1.18, 95% CI 1.06–1.32), less than half of construction's. Their sector as a whole loses 15.9% of charged-off dollars on 18.7% of lending.

## Also worth knowing
- **Revolving lines are not as risky as they look.** Their raw rate is 1.74 times that of term loans, but 97% of them are SBA Express loans. Compared with Express term loans of the same funding year and size, the gap falls from 1.09 to 0.38 points (risk ratio 1.19, 95% CI 1.12–1.26): about 65% of the gap is associated with program and loan mix. Both rates are weighted to one reference mix, all SBA Express loans in the comparison (59% of them up to $50K), and the 30-loan minimum per group drops only 8 of 224,273 Express loans. Monitor Express revolving lines specifically, not revolving credit in general.
- **Recent cohorts are deteriorating.** Loans funded in FY2023 charged off twice as often in their first three years as FY2014 loans (2.96% vs 1.48%). Judged by current status, the opposite appears to be true.

## Limits
These are recorded SBA charge-offs, not realized losses. Gross balances include the guaranteed portion. A 36-month window understates risk on large, secured loans, which are charged off later. The benchmarks control only for funding year, size, loan type and program; credit scores, cash flow, collateral values and recoveries are not in the data. All findings are associations, not causes.
