-- 01_screen.sql
-- Types every field, applies the value rules of decision D-010 and records, for every
-- source record, the first eligibility rule it fails (column `decision`).
-- The input table `raw` already holds trimmed values with blanks stored as NULL.

DROP TABLE IF EXISTS screened;
CREATE TABLE screened AS
WITH typed AS (
    SELECT
        src,
        rec,
        src * 1000000 + rec                                              AS loan_id,
        row_hash,
        AsOfDate                                                         AS cutoff,
        Program                                                          AS program_code,
        REPLACE(UPPER(LoanStatus), ' ', '')                              AS status,  -- 'P I F' -> 'PIF'
        ApprovalDate                                                     AS approved,
        CAST(ApprovalFY AS INTEGER)                                      AS approval_fy,
        FirstDisbursementDate                                            AS funded,
        PaidInFullDate                                                   AS paid,
        ChargeOffDate                                                    AS charged,
        -- money is stored as integer cents to avoid floating-point drift in sums
        CAST(ROUND(CAST(GrossApproval AS REAL) * 100) AS INTEGER)         AS amount_cents,
        CAST(ROUND(CAST(SBAGuaranteedApproval AS REAL) * 100) AS INTEGER) AS guaranteed_cents,
        CAST(ROUND(CAST(GrossChargeOffAmount AS REAL) * 100) AS INTEGER)  AS gross_cents,
        NULLIF(CAST(InitialInterestRate AS REAL), 0)                     AS rate,       -- 0% treated as unknown
        FixedorVariableInterestInd                                       AS rate_type,
        CASE WHEN CAST(TermInMonths AS REAL) BETWEEN 1 AND 360
             THEN CAST(CAST(TermInMonths AS REAL) AS INTEGER) END        AS term_months, -- 0 or >360 unknown
        CAST(CAST(JobsSupported AS REAL) AS INTEGER)                     AS jobs,
        NaicsCode                                                        AS naics,
        REPLACE(ProcessingMethod, '  ', ' ')                             AS processing_method,
        CASE WHEN RevolverStatus IN ('Y', '1') THEN 'Revolver'
             WHEN RevolverStatus IN ('N', '0') THEN 'Term'
             ELSE 'Unknown' END                                          AS facility,
        CASE WHEN NULLIF(FranchiseCode, '0') IS NOT NULL OR FranchiseName IS NOT NULL
             THEN 'Tag present' ELSE 'No tag' END                        AS franchise,
        NULLIF(FranchiseCode, '0')                                       AS franchise_code,
        FranchiseName                                                    AS franchise_name,
        ProjectState                                                     AS state,
        ProjectCounty                                                    AS county,
        BorrState                                                        AS borrower_state,
        BusinessType                                                     AS business_type,
        BusinessAge                                                      AS business_age,
        CollateralInd                                                    AS collateral,
        SoldSecMrktInd                                                   AS sold_secondary,
        LocationID                                                       AS lender_location,
        BankName                                                         AS bank_name,
        BankFDICNumber                                                   AS bank_fdic,
        BankNCUANumber                                                   AS bank_ncua
    FROM raw
)
SELECT
    *,
    -- Dates are ISO 'YYYY-MM-DD' text, so text comparison orders them correctly.
    -- The first rule that applies wins.
    CASE
        WHEN cutoff IS NOT '2026-09-30' OR program_code IS NOT '7A'
                                                       THEN '01 Wrong release or program'
        WHEN status = 'CANCLD'                         THEN '02 Cancelled'
        WHEN status = 'COMMIT'                         THEN '03 Never disbursed'
        WHEN funded IS NULL                            THEN '04 No disbursement date'
        WHEN funded < '2013-10-01'                     THEN '05 Funded before FY2014'
        WHEN funded > cutoff                           THEN '06 Funded after the snapshot'
        WHEN funded > '2023-09-30'                     THEN '07 Under 36 months of follow-up'
        WHEN approved IS NULL OR funded < approved     THEN '08 Funded before approval'
        WHEN status = 'CHGOFF' AND charged IS NULL     THEN '09 Charge-off date missing'
        WHEN charged > cutoff                          THEN '10 Charged off after the snapshot'
        WHEN charged < funded                          THEN '11 Charged off before funding'
        WHEN paid < funded                             THEN '12 Paid off before funding'
        WHEN paid > cutoff                             THEN '13 Paid off after the snapshot'
        WHEN (paid IS NOT NULL AND status <> 'PIF')
          OR (charged IS NOT NULL AND status <> 'CHGOFF')
          OR status IS NULL
          OR status NOT IN ('PIF', 'EXEMPT', 'CHGOFF') THEN '14 Status conflict'
        WHEN amount_cents IS NULL OR amount_cents <= 0 THEN '15 Invalid amount'
        ELSE '16 Eligible'
    END AS decision,
    -- The same rules without rule 07, for the forecast (decision D-021): loans funded FY2024-FY2026
    -- that pass every other rule. Check G01 confirms the two columns agree outside rule 07.
    CASE
        WHEN cutoff IS NOT '2026-09-30' OR program_code IS NOT '7A'
                                                       THEN '01 Wrong release or program'
        WHEN status = 'CANCLD'                         THEN '02 Cancelled'
        WHEN status = 'COMMIT'                         THEN '03 Never disbursed'
        WHEN funded IS NULL                            THEN '04 No disbursement date'
        WHEN funded < '2013-10-01'                     THEN '05 Funded before FY2014'
        WHEN funded > cutoff                           THEN '06 Funded after the snapshot'
        WHEN approved IS NULL OR funded < approved     THEN '08 Funded before approval'
        WHEN status = 'CHGOFF' AND charged IS NULL     THEN '09 Charge-off date missing'
        WHEN charged > cutoff                          THEN '10 Charged off after the snapshot'
        WHEN charged < funded                          THEN '11 Charged off before funding'
        WHEN paid < funded                             THEN '12 Paid off before funding'
        WHEN paid > cutoff                             THEN '13 Paid off after the snapshot'
        WHEN (paid IS NOT NULL AND status <> 'PIF')
          OR (charged IS NOT NULL AND status <> 'CHGOFF')
          OR status IS NULL
          OR status NOT IN ('PIF', 'EXEMPT', 'CHGOFF') THEN '14 Status conflict'
        WHEN amount_cents IS NULL OR amount_cents <= 0 THEN '15 Invalid amount'
        ELSE '16 Eligible'
    END AS decision_any_followup
FROM typed;
