-- q04_sector_dollars.sql
-- Where are the largest charged-off balances, and are they large because the sector is risky
-- or because it is big? concentration_index = share of gross charge-offs / share of approvals
-- (above 1: more charged off than its share of lending).
-- Validated: accommodation and food services $145.64M, 15.88% of gross, $42.05B approved.
WITH sector AS (
    SELECT sector_code, sector,
           COUNT(*)            AS loans,
           SUM(co36)           AS chargeoffs_36m,
           SUM(amount_cents)   AS amount_cents,
           SUM(gross36_cents)  AS gross_cents
    FROM loans
    GROUP BY sector_code, sector
)
SELECT
    sector_code,
    sector,
    loans,
    amount_cents / 100.0                                       AS approved_usd,
    1.0 * amount_cents / SUM(amount_cents) OVER ()             AS share_of_approvals,
    gross_cents / 100.0                                        AS gross_36m_usd,
    1.0 * gross_cents / SUM(gross_cents) OVER ()               AS share_of_gross,
    (1.0 * gross_cents / SUM(gross_cents) OVER ())
      / (1.0 * amount_cents / SUM(amount_cents) OVER ())       AS concentration_index,
    1.0 * gross_cents / amount_cents                           AS gross_to_approval,
    gross_cents / 100.0 / NULLIF(chargeoffs_36m, 0)            AS avg_charged_balance_usd,
    amount_cents / 100.0 / loans                               AS avg_loan_usd,
    RANK() OVER (ORDER BY gross_cents DESC)                    AS gross_rank,
    1.0 * SUM(gross_cents) OVER (ORDER BY gross_cents DESC ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
        / SUM(gross_cents) OVER ()                             AS cumulative_share_of_gross
FROM sector
ORDER BY gross_cents DESC;
