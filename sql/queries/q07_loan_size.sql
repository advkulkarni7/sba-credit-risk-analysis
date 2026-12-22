-- q07_loan_size.sql
-- Do smaller loans charge off more often? Raw rates only; Phase 5 compares sizes within
-- program groups. 48-month rates use loans funded by 2022-09-30.
-- Validated: 3.118% up to $50K vs 0.159% above $1M at 36 months.
SELECT
    band                                               AS size_order,
    band_label                                         AS size_band,
    COUNT(*)                                           AS loans,
    SUM(co36)                                          AS chargeoffs_36m,
    1.0 * SUM(co36) / COUNT(*)                         AS rate_36m,
    SUM(has48)                                         AS loans_48m,
    SUM(co48)                                          AS chargeoffs_48m,
    1.0 * SUM(co48) / NULLIF(SUM(has48), 0)            AS rate_48m,
    SUM(gross36_cents) / 100.0                         AS gross_36m_usd,
    SUM(gross36_cents) / 100.0 / NULLIF(SUM(co36), 0)  AS avg_charged_balance_usd,
    AVG(facility = 'Revolver')                         AS revolving_share,
    AVG(program_group = 'SBA Express')                 AS express_share,
    AVG(collateral = 'Y')                              AS collateral_share
FROM loans
GROUP BY band, band_label
ORDER BY band;
