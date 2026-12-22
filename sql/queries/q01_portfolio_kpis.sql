-- q01_portfolio_kpis.sql
-- How large is the eligible portfolio, and how much of it was charged off early?
-- Validated: 490,984 loans; $224.76B approved; 8,775 charge-offs within 36 months (1.79%);
-- $917.30M gross charged off within 36 months.
SELECT
    COUNT(*)                                         AS loans,
    SUM(amount_cents) / 100.0                        AS approved_usd,
    SUM(guaranteed_cents) / 100.0                    AS guaranteed_usd,
    1.0 * SUM(guaranteed_cents) / SUM(amount_cents)  AS guaranteed_share,
    AVG(amount_cents) / 100.0                        AS mean_loan_usd,
    SUM(co12)                                        AS chargeoffs_12m,
    SUM(co24)                                        AS chargeoffs_24m,
    SUM(co36)                                        AS chargeoffs_36m,
    1.0 * SUM(co36) / COUNT(*)                       AS rate_36m,
    SUM(status = 'CHGOFF')                           AS chargeoffs_ever,
    SUM(gross36_cents) / 100.0                       AS gross_36m_usd,
    1.0 * SUM(gross36_cents) / SUM(amount_cents)     AS gross_to_approval,
    SUM(gross36_cents) / 100.0 / SUM(co36)           AS avg_charged_balance_usd
FROM loans;
