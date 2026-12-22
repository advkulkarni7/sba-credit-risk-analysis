-- q10_states.sql
-- How does performance vary by project state once industry mix is accounted for?
-- Expected events use the geography benchmark (funding FY x size band x loan type x sector),
-- so a state's ratio is not driven by its industry mix (decision D-006).
-- Validated: Massachusetts 16,159 loans, 260 charge-offs (1.61%).
WITH st AS (
    SELECT l.state,
           COUNT(*)             AS loans,
           SUM(l.co36)          AS chargeoffs_36m,
           SUM(e.exp_geography) AS expected_36m
    FROM loans AS l
    JOIN loan_expected AS e ON e.loan_id = l.loan_id
    GROUP BY l.state
)
SELECT
    state,
    loans,
    chargeoffs_36m,
    1.0 * chargeoffs_36m / loans                     AS rate_36m,
    expected_36m,
    chargeoffs_36m / expected_36m                    AS observed_to_expected,
    (loans >= 1000 AND expected_36m >= 20)           AS rankable,
    state IN ('MA', 'CT', 'RI', 'ME', 'VT', 'NH')    AS new_england
FROM st
ORDER BY rate_36m DESC;
