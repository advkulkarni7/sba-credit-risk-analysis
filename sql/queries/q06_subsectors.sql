-- q06_subsectors.sql
-- Which 3-digit NAICS subsectors explain a sector's result? Excess charge-offs = observed - expected.
-- Validated: truck transportation (484) 761 observed vs 551.17 expected; the rest of
-- transportation 242 observed.
WITH sub AS (
    SELECT
        l.sector_code, l.sector, l.subsector_code,
        COALESCE(n.subsector, 'NAICS ' || l.subsector_code) AS subsector,
        COUNT(*)                     AS loans,
        SUM(l.co36)                  AS chargeoffs_36m,
        SUM(e.exp_industry)          AS expected_36m,
        SUM(l.gross36_cents) / 100.0 AS gross_36m_usd,
        SUM(l.amount_cents) / 100.0  AS approved_usd
    FROM loans AS l
    JOIN loan_expected AS e ON e.loan_id = l.loan_id
    LEFT JOIN ref_subsector AS n ON n.subsector_code = l.subsector_code
    GROUP BY l.sector_code, l.sector, l.subsector_code, n.subsector
)
SELECT
    sector_code,
    sector,
    subsector_code,
    subsector,
    loans,
    chargeoffs_36m,
    1.0 * chargeoffs_36m / loans                                   AS rate_36m,
    expected_36m,
    chargeoffs_36m / NULLIF(expected_36m, 0)                       AS observed_to_expected,
    chargeoffs_36m - expected_36m                                  AS excess_chargeoffs,
    gross_36m_usd,
    approved_usd,
    gross_36m_usd / NULLIF(SUM(gross_36m_usd) OVER (PARTITION BY sector_code), 0) AS share_of_sector_gross,
    approved_usd / SUM(approved_usd) OVER (PARTITION BY sector_code)              AS share_of_sector_approvals
FROM sub
ORDER BY sector_code, excess_chargeoffs DESC;
