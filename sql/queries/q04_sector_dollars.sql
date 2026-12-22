-- q04_sector_dollars.sql
-- Where are the largest charged-off balances, and are they large because the sector is risky
-- or because it is big? concentration_index = share of gross charge-offs / share of approvals
-- (above 1: more charged off than its share of lending). dollar_observed_to_expected compares
-- the gross charged off with the dollars expected from loans with the same funding FY, size band
-- and loan type, so it holds the loan mix constant (decision D-017).
-- Validated: accommodation and food services $145.64M, 15.88% of gross, $42.05B approved;
-- construction $126.44M observed vs $90.43M expected (1.398).
WITH sector AS (
    SELECT l.sector_code, l.sector,
           COUNT(*)                  AS loans,
           SUM(l.co36)               AS chargeoffs_36m,
           SUM(l.amount_cents)       AS amount_cents,
           SUM(l.gross36_cents)      AS gross_cents,
           SUM(e.exp_gross36_cents)  AS expected_gross_cents
    FROM loans AS l
    JOIN loan_expected AS e ON e.loan_id = l.loan_id
    GROUP BY l.sector_code, l.sector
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
    expected_gross_cents / 100.0                               AS expected_gross_36m_usd,
    gross_cents / NULLIF(expected_gross_cents, 0)              AS dollar_observed_to_expected,
    (gross_cents - expected_gross_cents) / 100.0               AS excess_gross_36m_usd,
    1.0 * gross_cents / amount_cents                           AS gross_to_approval,
    gross_cents / 100.0 / NULLIF(chargeoffs_36m, 0)            AS avg_charged_balance_usd,
    amount_cents / 100.0 / loans                               AS avg_loan_usd,
    RANK() OVER (ORDER BY gross_cents DESC)                    AS gross_rank,
    1.0 * SUM(gross_cents) OVER (ORDER BY gross_cents DESC ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
        / SUM(gross_cents) OVER ()                             AS cumulative_share_of_gross
FROM sector
ORDER BY gross_cents DESC;
