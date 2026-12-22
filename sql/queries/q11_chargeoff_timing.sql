-- q11_chargeoff_timing.sql
-- How quickly are loans charged off, and does the 36-month window favor some loan types?
-- Uses FY2014-FY2019 cohorts (at least 84 months of follow-up), so most of their charge-offs
-- have already happened. chargeoff_month is the month of loan life in which the charge-off fell.
SELECT
    facility,
    band                                                   AS size_order,
    band_label                                             AS size_band,
    COUNT(*)                                               AS chargeoffs_to_date,
    SUM(chargeoff_month <= 36)                             AS within_36m,
    1.0 * SUM(chargeoff_month <= 36) / COUNT(*)            AS share_within_36m,
    1.0 * SUM(chargeoff_month <= 60) / COUNT(*)            AS share_within_60m,
    AVG(chargeoff_month)                                   AS mean_month
FROM loans
WHERE status = 'CHGOFF' AND fy <= 2019
GROUP BY facility, band, band_label
ORDER BY facility, band;
