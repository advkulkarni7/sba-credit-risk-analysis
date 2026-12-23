# Case study: Small Business Lending Risk

*A portfolio summary of this project, for a portfolio site or LinkedIn. The full analysis is in the repository.*

## The problem
A lender growing its small-business book needs to know where early losses concentrate. Two different questions are often mixed up:
- **Which sectors fail most often?** That points to an underwriting review.
- **Where are charged-off balances out of proportion to lending?** That points to a review of loss severity.

## The data
949,395 SBA 7(a) loan records from the U.S. Small Business Administration's FOIA release (September 2026). After 15 documented exclusion rules, 490,984 loans first funded in FY2014–FY2023 remain, with $224.8B approved.

## What I did
- **Built a reproducible pipeline** (Python → SQLite → SQL) and validated it with 241 automated checks and a second, independent Python implementation. The two agree to the cent.
- **Measured early charge-offs over the same 36 months for every loan.** A simple status snapshot gets the trend backwards: it makes FY2014 loans look riskier than FY2023 loans, when FY2023 loans actually failed twice as fast.
- **Compared every sector with loans of the same funding year, size and loan type** (observed ÷ expected), for both the number of charge-offs and the dollars charged off. This separates sector risk from loan mix.
- **Re-tested the headline findings 59 ways:** different windows, without the pandemic years or duplicates, excluded or capped dollar amounts, different thresholds and benchmarks, finer size groups. All 59 results held.
- **Built a risk model from approval-time fields and tested it out of time:** AUC 0.78 and 0.76 on FY2022 and FY2023 loans it never saw, against 0.72 and 0.69 for size, loan type and program alone. A gradient-boosted benchmark did no better, and the model barely depends on state.
- **Projected the cohorts still maturing with back-tested methods:** FY2024 at 2.34% (2.01%–3.00%) by chain ladder, FY2025 at 2.48% by Bornhuetter–Ferguson with a risk-model prior, each chosen by re-running it on every earlier cohort.
- **Found and documented data issues the official dictionary does not mention.** The most striking: first-disbursement dates were recorded three different ways over the years.

## What I found
- **Transportation charges off 41% more often than similar loans.** It does so in every funding year, and trucking holds most of the excess (210 of 290 charge-offs). Trucking loans funded in FY2023 charged off at 7% within three years.
- **Construction has the most excess charged-off dollars of any sector:** $36.0M more than similar loans would have lost, or 40% more. It accounts for 13.8% of charged-off dollars on 6.8% of approved dollars, though its loans charge off about as often as similar loans. Restaurants are the largest pool of charged-off dollars ($133.5M), but 85% of that is what similar loans would have lost: it mostly reflects how much is lent to them.
- **Most of the apparent extra risk of revolving credit lines is associated with the SBA Express program and smaller loan sizes.** The gap shrinks from 1.09 to 0.38 points once like is compared with like.

## The deliverables
- **Power BI dashboard:** ten pages generated from code, with a drill-through, mini-chart tooltips, a decomposition tree, a metric switch, the risk model, the forecast and a what-if page; 27 tables and 119 DAX measures.
- **Excel reconciliation workbook:** matches the pipeline on 20 of 20 figures.
- **One-page decision memo** for a risk manager.
- **Decision log:** every analytical choice, with its alternatives and limits.

**Tools:** Python (pandas, SciPy, statsmodels, matplotlib), SQL (SQLite: CTEs, window functions), Power BI and DAX, Excel (SUMIFS, INDEX/MATCH, conditional formatting), Git.
