-- q02_funding_cohorts.sql
-- How did each funding cohort perform with the same follow-up, and how misleading is the
-- current status? 48-month figures use only loans funded by 2022-09-30 (co48 is NULL otherwise).
-- Validated: FY2014 1.48% vs FY2023 2.96% at 36 months; status-only FY2014 6.33% vs FY2023 4.38%.
SELECT
    fy                                               AS funding_fy,
    COUNT(*)                                         AS loans,
    SUM(amount_cents) / 100.0                        AS approved_usd,
    SUM(co12)                                        AS chargeoffs_12m,
    SUM(co24)                                        AS chargeoffs_24m,
    SUM(co36)                                        AS chargeoffs_36m,
    1.0 * SUM(co12) / COUNT(*)                       AS rate_12m,
    1.0 * SUM(co24) / COUNT(*)                       AS rate_24m,
    1.0 * SUM(co36) / COUNT(*)                       AS rate_36m,
    LAG(1.0 * SUM(co36) / COUNT(*)) OVER (ORDER BY fy) AS prior_year_rate_36m,
    SUM(has48)                                       AS loans_48m,
    SUM(co48)                                        AS chargeoffs_48m,
    1.0 * SUM(co48) / NULLIF(SUM(has48), 0)          AS rate_48m,
    SUM(status = 'CHGOFF')                           AS chargeoffs_ever,
    1.0 * SUM(status = 'CHGOFF') / COUNT(*)          AS rate_status_only,
    SUM(gross36_cents) / 100.0                       AS gross_36m_usd
FROM loans
GROUP BY fy
ORDER BY fy;
