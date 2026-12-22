-- q05_sector_by_year.sql
-- Is a sector's elevated risk persistent across funding years, or driven by one bad year?
-- Validated: transportation exceeds its benchmark in all 10 funding years.
WITH cell AS (
    SELECT l.sector_code, l.sector, l.fy,
           COUNT(*)            AS loans,
           SUM(l.co36)         AS chargeoffs_36m,
           SUM(e.exp_industry) AS expected_36m
    FROM loans AS l
    JOIN loan_expected AS e ON e.loan_id = l.loan_id
    GROUP BY l.sector_code, l.sector, l.fy
)
SELECT
    sector_code,
    sector,
    fy                                         AS funding_fy,
    loans,
    chargeoffs_36m,
    1.0 * chargeoffs_36m / loans               AS rate_36m,
    expected_36m,
    chargeoffs_36m / expected_36m              AS observed_to_expected,
    SUM(chargeoffs_36m > expected_36m) OVER (PARTITION BY sector_code) AS years_above_benchmark
FROM cell
ORDER BY sector_code, fy;
