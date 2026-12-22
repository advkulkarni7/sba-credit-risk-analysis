-- q12_cohort_curve_points.sql
-- Cumulative charge-off rate of each funding cohort at selected loan ages. A cohort appears
-- only at ages every one of its loans has reached (FY2023 up to 36 months, FY2022 up to 48).
SELECT
    FundingFY                                AS funding_fy,
    MonthsSinceFunding                       AS months,
    SUM(LoanCount)                           AS loans,
    SUM(CumEvents)                           AS cumulative_chargeoffs,
    1.0 * SUM(CumEvents) / SUM(LoanCount)    AS cumulative_rate
FROM CohortCurve
WHERE MonthsSinceFunding IN (12, 24, 36, 48, 60, 84, 120)
GROUP BY FundingFY, MonthsSinceFunding
ORDER BY FundingFY, MonthsSinceFunding;
