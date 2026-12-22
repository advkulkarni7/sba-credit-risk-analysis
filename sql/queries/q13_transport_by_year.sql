-- q13_transport_by_year.sql
-- Is transportation's result a trucking story, a recent-cohort story, or both?
SELECT
    CASE WHEN l.subsector_code = '484' THEN 'Truck transportation (484)'
         ELSE 'Other transportation and warehousing' END   AS segment,
    l.fy                                                    AS funding_fy,
    COUNT(*)                                                AS loans,
    SUM(l.co36)                                             AS chargeoffs_36m,
    1.0 * SUM(l.co36) / COUNT(*)                            AS rate_36m,
    SUM(e.exp_industry)                                     AS expected_36m,
    SUM(l.co36) / SUM(e.exp_industry)                       AS observed_to_expected
FROM loans AS l
JOIN loan_expected AS e ON e.loan_id = l.loan_id
WHERE l.sector_code = '48-49'
GROUP BY segment, l.fy
ORDER BY segment, l.fy;
