-- q09_franchise.sql
-- Do franchise-tagged loans perform differently once loan mix is accounted for?
-- Validated: tag present 1.803% (O/E 1.416) vs no tag 1.785% (O/E 0.962).
SELECT
    l.franchise                              AS franchise_tag,
    COUNT(*)                                 AS loans,
    SUM(l.co36)                              AS chargeoffs_36m,
    1.0 * SUM(l.co36) / COUNT(*)             AS rate_36m,
    SUM(e.exp_industry)                      AS expected_36m,
    SUM(e.exp_industry) / COUNT(*)           AS benchmark_rate,
    SUM(l.co36) / SUM(e.exp_industry)        AS observed_to_expected,
    AVG(l.facility = 'Term')                 AS term_share,
    AVG(l.amount_cents) / 100.0              AS avg_loan_usd
FROM loans AS l
JOIN loan_expected AS e ON e.loan_id = l.loan_id
GROUP BY l.franchise;
