-- 02_cohorts.sql
-- One row per eligible loan: funding cohort, segment fields, charge-off flags at 12, 24,
-- 36 and 48 months (decision D-003) and data-quality flags (D-011, D-012, D-013).
-- The same derivations also give `recent_loans`: loans funded FY2024-FY2026 that pass every
-- rule except the 36-month follow-up (rule 07), with the months observed so far, for the
-- forecast (decision D-021). Both tables come from one definition, so their fields match.

DROP TABLE IF EXISTS loans_all;
CREATE TEMP TABLE loans_all AS
WITH base AS (
    SELECT
        s.*,
        -- federal fiscal year of first disbursement: October to December count toward the next year
        CAST(SUBSTR(funded, 1, 4) AS INTEGER) + (SUBSTR(funded, 6, 2) >= '10')  AS fy,
        CAST(SUBSTR(funded, 1, 4) AS INTEGER)                                    AS funding_year,
        CAST(SUBSTR(funded, 6, 2) AS INTEGER)                                    AS funding_month,
        -- a February 29 disbursement uses February 28 as its anniversary in non-leap years
        CASE WHEN SUBSTR(funded, 6) = '02-29' THEN DATE(funded, '-1 day') ELSE funded END AS anchor,
        CASE WHEN amount_cents <= 5000000   THEN 1
             WHEN amount_cents <= 15000000  THEN 2
             WHEN amount_cents <= 35000000  THEN 3
             WHEN amount_cents <= 100000000 THEN 4
             ELSE 5 END                                                          AS band,
        CASE WHEN SUBSTR(naics, 1, 2) IN ('31', '32', '33') THEN '31-33'
             WHEN SUBSTR(naics, 1, 2) IN ('44', '45')       THEN '44-45'
             WHEN SUBSTR(naics, 1, 2) IN ('48', '49')       THEN '48-49'
             ELSE SUBSTR(naics, 1, 2) END                                        AS sector_code,
        SUBSTR(naics, 1, 3)                                                      AS subsector_code,
        -- how the disbursement date was recorded (D-012)
        CASE WHEN SUBSTR(funded, 9, 2) = '01' THEN 'First of month'
             WHEN funded = DATE(funded, 'start of month', '+1 month', '-1 day') THEN 'Month-end'
             ELSE 'Other day' END                                                AS disbursement_day,
        -- whole months completed between funding and charge-off; a funding day that does not
        -- exist in the charge-off month is clamped to that month's last day
        CASE WHEN charged IS NOT NULL THEN
              (CAST(SUBSTR(charged, 1, 4) AS INTEGER) * 12 + CAST(SUBSTR(charged, 6, 2) AS INTEGER))
            - (CAST(SUBSTR(funded,  1, 4) AS INTEGER) * 12 + CAST(SUBSTR(funded,  6, 2) AS INTEGER))
            - (CAST(SUBSTR(charged, 9, 2) AS INTEGER)
                 < MIN(CAST(SUBSTR(funded, 9, 2) AS INTEGER),
                       CAST(STRFTIME('%d', DATE(charged, 'start of month', '+1 month', '-1 day')) AS INTEGER)))
        END                                                                      AS months_completed,
        CASE WHEN charged IS NOT NULL THEN
            CAST(SUBSTR(charged, 9, 2) AS INTEGER)
              = MIN(CAST(SUBSTR(funded, 9, 2) AS INTEGER),
                    CAST(STRFTIME('%d', DATE(charged, 'start of month', '+1 month', '-1 day')) AS INTEGER))
        END                                                                      AS on_month_anniversary
    FROM screened AS s
    WHERE s.decision_any_followup = '16 Eligible'
),
windows AS (
    SELECT
        b.*,
        DATE(anchor, '+1 year')  AS end12,
        DATE(anchor, '+2 years') AS end24,
        DATE(anchor, '+3 years') AS end36,
        DATE(funded, '+4 years') AS end48,   -- four years after February 29 is again February 29
        -- month of loan life in which the charge-off falls (1 = first month); a charge-off on an
        -- anniversary date belongs to the month that ends on it, matching the inclusive windows
        CASE WHEN months_completed IS NULL THEN NULL
             WHEN months_completed >= 1 AND on_month_anniversary THEN months_completed
             ELSE months_completed + 1 END AS chargeoff_month
    FROM base AS b
)
SELECT
    w.loan_id, w.src, w.rec, w.row_hash,
    w.approved, w.approval_fy, w.funded, w.fy, w.funding_year, w.funding_month,
    w.paid, w.charged, w.status,
    w.amount_cents, w.guaranteed_cents, w.gross_cents,
    CASE WHEN w.guaranteed_cents > 0 THEN 1.0 * w.guaranteed_cents / w.amount_cents END AS guarantee_share,
    w.band, z.label AS band_label,
    w.naics, w.subsector_code, w.sector_code, COALESCE(r.sector, 'Unknown') AS sector,
    w.processing_method, COALESCE(g.program_group, 'Unmapped') AS program_group,
    w.facility, w.franchise, w.franchise_code, w.franchise_name,
    w.rate, w.rate_type, w.term_months,
    CASE WHEN w.term_months IS NULL  THEN 'Unknown'
         WHEN w.term_months <= 36    THEN 'Up to 3 years'
         WHEN w.term_months <= 84    THEN '3 to 7 years'
         WHEN w.term_months <= 120   THEN '7 to 10 years'
         ELSE 'Over 10 years' END AS term_category,
    w.jobs, w.state, w.county, w.borrower_state, w.business_type, w.business_age,
    w.collateral, w.sold_secondary, w.lender_location, w.bank_name, w.bank_fdic, w.bank_ncua,
    w.disbursement_day,
    CASE WHEN w.fy <= 2016 THEN 'First-of-month era'
         WHEN w.fy =  2017 THEN 'Changeover'
         WHEN w.fy <= 2020 THEN 'Month-end era'
         WHEN w.fy <= 2022 THEN 'Transition'
         ELSE 'Actual dates' END AS date_era,
    w.anchor, w.end12, w.end24, w.end36, w.end48,
    (w.charged IS NOT NULL AND w.charged <= w.end12) AS co12,
    (w.charged IS NOT NULL AND w.charged <= w.end24) AS co24,
    (w.charged IS NOT NULL AND w.charged <= w.end36) AS co36,
    -- 48-month flag only where 48 months have passed by the snapshot (funded by 2022-09-30);
    -- NULL otherwise, so a half-observed window can never be counted by accident
    CASE WHEN w.funded <= '2022-09-30'
         THEN (w.charged IS NOT NULL AND w.charged <= w.end48) END AS co48,
    (w.funded <= '2022-09-30')                       AS has48,
    w.chargeoff_month,
    CASE WHEN w.charged IS NOT NULL AND w.charged <= w.end36 THEN w.gross_cents ELSE 0 END AS gross36_cents,
    (w.status = 'CHGOFF' AND w.gross_cents > w.amount_cents) AS flag_gross_above_approval,
    COUNT(*)     OVER (PARTITION BY w.row_hash)                     AS duplicate_group_size,
    ROW_NUMBER() OVER (PARTITION BY w.row_hash ORDER BY w.loan_id)  AS duplicate_rank,
    -- exact duplicates share every field, so a duplicate group never spans the two populations
    w.decision
FROM windows AS w
LEFT JOIN ref_sector        AS r ON r.sector_code = w.sector_code
LEFT JOIN ref_program_group AS g ON g.processing_method = w.processing_method
LEFT JOIN ref_size_band     AS z ON z.band = w.band;

DROP TABLE IF EXISTS loans;
CREATE TABLE loans AS
SELECT
    loan_id, src, rec, row_hash, approved, approval_fy, funded, fy,
    funding_year, funding_month, paid, charged, status, amount_cents, guaranteed_cents, gross_cents,
    guarantee_share, band, band_label, naics, subsector_code, sector_code, sector, processing_method,
    program_group, facility, franchise, franchise_code, franchise_name, rate, rate_type, term_months,
    term_category, jobs, state, county, borrower_state, business_type, business_age, collateral,
    sold_secondary, lender_location, bank_name, bank_fdic, bank_ncua, disbursement_day, date_era, anchor,
    end12, end24, end36, end48, co12, co24, co36, co48,
    has48, chargeoff_month, gross36_cents, flag_gross_above_approval, duplicate_group_size, duplicate_rank
FROM loans_all
WHERE decision = '16 Eligible';

CREATE UNIQUE INDEX ix_loans_loan_id ON loans (loan_id);

-- Loans funded after FY2023, observed for fewer than 36 months. Charge-off flags would cover
-- incomplete windows, so they are left out; chargeoff_month and months_observed carry the
-- follow-up instead (whole months from first disbursement to the 2026-09-30 snapshot, with the
-- same day-of-month rule as chargeoff_month).
DROP TABLE IF EXISTS recent_loans;
CREATE TABLE recent_loans AS
SELECT
    loan_id, fy, funded, funding_year, funding_month, approved, approval_fy, paid, charged, status,
    amount_cents, guaranteed_cents, gross_cents, guarantee_share, band, band_label, naics, subsector_code,
    sector_code, sector, processing_method, program_group, facility, franchise, rate, rate_type,
    term_months, term_category, jobs, state, business_type, business_age, collateral, bank_fdic, bank_ncua,
    chargeoff_month, duplicate_rank,
    (2026 * 12 + 9) - (funding_year * 12 + funding_month)
      - (30 < MIN(CAST(SUBSTR(funded, 9, 2) AS INTEGER), 30)) AS months_observed
FROM loans_all
WHERE decision = '07 Under 36 months of follow-up';

CREATE UNIQUE INDEX ix_recent_loans_loan_id ON recent_loans (loan_id);
DROP TABLE loans_all;
