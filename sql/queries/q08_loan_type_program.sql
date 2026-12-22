-- q08_loan_type_program.sql
-- How do revolving lines and term loans differ in program mix and raw charge-off rates?
-- Validated: revolving 2.56% (3,633 of 141,979) vs term 1.47% (5,142 of 349,005);
-- SBA Express holds 96.81% of revolving lines.
SELECT
    facility,
    program_group,
    COUNT(*)                                                     AS loans,
    SUM(co36)                                                    AS chargeoffs_36m,
    1.0 * SUM(co36) / COUNT(*)                                   AS rate_36m,
    1.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY facility)  AS share_of_loan_type,
    AVG(amount_cents) / 100.0                                    AS avg_loan_usd
FROM loans
GROUP BY facility, program_group
ORDER BY facility, loans DESC;
