-- q03_sector_frequency.sql
-- Which sectors charge off most often, and does the difference survive a comparison with
-- similar loans? Expected events come from the industry benchmark (funding FY x size band x
-- loan type, decision D-006), with and without the sector in its own peer cells.
-- Rankings require 1,000 loans and 20 expected events (a display rule, not a significance test).
-- Validated: transportation 3.275%, 1,003 vs 713.01 expected (O/E 1.407), 691.52 with the sector left out.
WITH sector AS (
    SELECT
        l.sector_code, l.sector,
        COUNT(*)                         AS loans,
        SUM(l.co36)                      AS chargeoffs_36m,
        SUM(e.exp_industry)              AS expected_36m,
        SUM(e.exp_industry_excl_sector)  AS expected_excl_sector,
        SUM(l.gross36_cents) / 100.0     AS gross_36m_usd
    FROM loans AS l
    JOIN loan_expected AS e ON e.loan_id = l.loan_id
    GROUP BY l.sector_code, l.sector
),
flagged AS (
    SELECT *, (loans >= 1000 AND expected_36m >= 20) AS rankable FROM sector
)
SELECT
    sector_code,
    sector,
    loans,
    chargeoffs_36m,
    1.0 * chargeoffs_36m / loans                AS rate_36m,
    expected_36m,
    chargeoffs_36m / expected_36m               AS observed_to_expected,
    chargeoffs_36m - expected_36m               AS excess_chargeoffs,
    expected_excl_sector,
    chargeoffs_36m / expected_excl_sector       AS observed_to_expected_excl_sector,
    rankable,
    CASE WHEN rankable THEN DENSE_RANK() OVER (PARTITION BY rankable ORDER BY 1.0 * chargeoffs_36m / loans DESC) END AS rate_rank,
    CASE WHEN rankable THEN DENSE_RANK() OVER (PARTITION BY rankable ORDER BY chargeoffs_36m / expected_36m DESC) END AS oe_rank,
    gross_36m_usd
FROM flagged
ORDER BY rankable DESC, rate_36m DESC;
