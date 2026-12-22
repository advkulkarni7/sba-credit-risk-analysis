-- 99_checks.sql
-- Validation checks (project Phase 3). Each row compares a value computed from the pipeline
-- tables with an expected value. A check passes when |actual - expected| <= tolerance.
--
-- Expected values come from five places:
--   * the source files (record counts, see docs/data_provenance.md);
--   * the independent Python implementation in python/profile_raw.py (reports/data_profile.md);
--   * figures from earlier exploratory work on the same release, which that profile reproduced;
--   * the pandas implementation of the dollar benchmark in python/robustness.py, which derives
--     each loan's expected dollars without SQL (decision D-017);
--   * rules that must hold by construction (expected: 0 exceptions).
-- A tolerance of half a unit in the last reported digit tests that a value rounds to the
-- reference figure.

DROP TABLE IF EXISTS validation;
CREATE TABLE validation AS
WITH
r AS (
    SELECT SUM(src = 1) AS file1, SUM(src = 2) AS file2, COUNT(*) AS records,
           COUNT(DISTINCT AsOfDate) AS asof_values, SUM(Program IS NOT '7A') AS other_program
    FROM raw
),
dup AS (
    SELECT COALESCE(SUM(n - 1), 0) AS repeated
    FROM (SELECT COUNT(*) AS n FROM raw GROUP BY row_hash HAVING COUNT(*) > 1)
),
s AS (
    SELECT SUBSTR(decision, 1, 2) AS code, COUNT(*) AS n FROM screened GROUP BY decision
),
l AS (
    SELECT
        COUNT(*)                                       AS loans,
        SUM(status = 'PIF')                            AS pif,
        SUM(status = 'EXEMPT')                         AS exempt,
        SUM(status = 'CHGOFF')                         AS chgoff,
        SUM(amount_cents)                              AS amount,
        SUM(guaranteed_cents)                          AS guaranteed,
        SUM(facility = 'Revolver')                     AS revolvers,
        SUM(facility = 'Term')                         AS terms,
        SUM(facility = 'Unknown')                      AS unknown_facility,
        SUM(sector = 'Unknown')                        AS unknown_sector,
        SUM(program_group = 'Unmapped')                AS unmapped_group,
        SUM(franchise = 'Tag present')                 AS franchise_tag,
        SUM(duplicate_rank > 1)                        AS repeated,
        COUNT(*) - COUNT(DISTINCT loan_id)             AS duplicate_ids,
        SUM(co12)                                      AS co12,
        SUM(co24)                                      AS co24,
        SUM(co36)                                      AS co36,
        SUM(status = 'CHGOFF' AND co36 = 0)            AS after36,
        SUM(gross36_cents)                             AS gross36,
        SUM(co36 = 1 AND gross_cents > amount_cents)   AS flagged,
        SUM(CASE WHEN co36 = 1 AND gross_cents > amount_cents THEN gross_cents ELSE 0 END) AS flagged_gross,
        COALESCE(SUM(charged = end36), 0)              AS boundary_day,
        SUM(SUBSTR(funded, 6) = '02-29')               AS leap_day,
        SUM(co12 > co24 OR co24 > co36 OR co36 > co48) AS out_of_order,
        SUM(COALESCE(chargeoff_month <= 12, 0) <> co12 OR COALESCE(chargeoff_month <= 24, 0) <> co24
         OR COALESCE(chargeoff_month <= 36, 0) <> co36 OR COALESCE(chargeoff_month <= 48, 0) <> co48) AS month_mismatch,
        COALESCE(SUM(charged = end36 AND co36 = 0), 0)                 AS anniversary_excluded,
        COALESCE(SUM(charged = DATE(end36, '+1 day') AND co36 = 1), 0) AS day_after_included,
        SUM(SUBSTR(funded, 6) = '02-29' AND end36 <> DATE(funded, '-1 day', '+3 years')) AS leap_anchor_errors,
        SUM(amount_cents IN (5000000, 15000000, 35000000, 100000000)
            AND band <> CASE amount_cents WHEN 5000000 THEN 1 WHEN 15000000 THEN 2
                                          WHEN 35000000 THEN 3 ELSE 4 END) AS boundary_band_errors,
        SUM(funded >  '2022-09-30' AND co48 IS NOT NULL)  AS co48_too_early,
        SUM(funded <= '2022-09-30' AND co48 IS NULL)      AS co48_missing,
        SUM(co48 IS NOT NULL AND end48 > '2026-09-30')    AS co48_unobserved
    FROM loans
),
fy AS (
    SELECT fy, COUNT(*) AS loans, SUM(co36) AS events, SUM(status = 'CHGOFF') AS ever
    FROM loans GROUP BY fy
),
band AS (
    SELECT band, COUNT(*) AS loans, SUM(co36) AS events, SUM(gross36_cents) AS gross
    FROM loans GROUP BY band
),
fac AS (
    SELECT facility, COUNT(*) AS loans, SUM(co36) AS events FROM loans GROUP BY facility
),
st AS (
    SELECT state, COUNT(*) AS loans, SUM(co36) AS events FROM loans GROUP BY state
),
sec AS (
    SELECT l.sector_code, COUNT(*) AS loans, SUM(l.co36) AS events, SUM(l.gross36_cents) AS gross,
           SUM(l.amount_cents) AS amount, SUM(e.exp_industry) AS expected,
           SUM(e.exp_industry_excl_sector) AS expected_excl,
           SUM(e.exp_gross36_cents) AS exp_gross, SUM(e.exp_gross36_excl_sector_cents) AS exp_gross_excl
    FROM loans AS l JOIN loan_expected AS e ON e.loan_id = l.loan_id
    GROUP BY l.sector_code
),
sub AS (
    SELECT l.subsector_code, SUM(l.gross36_cents) AS gross, SUM(l.amount_cents) AS amount,
           SUM(e.exp_gross36_cents) AS exp_gross
    FROM loans AS l JOIN loan_expected AS e ON e.loan_id = l.loan_id
    WHERE l.subsector_code IN ('236', '722')
    GROUP BY l.subsector_code
),
cfy AS (
    SELECT l.fy, SUM(l.gross36_cents) AS gross, SUM(e.exp_gross36_cents) AS exp_gross
    FROM loans AS l JOIN loan_expected AS e ON e.loan_id = l.loan_id
    WHERE l.sector_code = '23'
    GROUP BY l.fy
),
trk AS (
    SELECT COUNT(*) AS loans, SUM(l.co36) AS events, SUM(e.exp_industry) AS expected
    FROM loans AS l JOIN loan_expected AS e ON e.loan_id = l.loan_id
    WHERE l.subsector_code = '484'
),
tfy AS (
    SELECT l.fy, COUNT(*) AS loans, SUM(l.co36) AS events, SUM(e.exp_industry) AS expected
    FROM loans AS l JOIN loan_expected AS e ON e.loan_id = l.loan_id
    WHERE l.sector_code = '48-49'
    GROUP BY l.fy
),
fr AS (
    SELECT l.franchise, SUM(l.co36) AS events, SUM(e.exp_industry) AS expected
    FROM loans AS l JOIN loan_expected AS e ON e.loan_id = l.loan_id
    GROUP BY l.franchise
),
et AS (
    SELECT SUM(e.exp_industry) - SUM(l.co36) AS gap,
           SUM(e.exp_gross36_cents) - SUM(l.gross36_cents) AS gross_gap
    FROM loans AS l JOIN loan_expected AS e ON e.loan_id = l.loan_id
),
lr AS (
    SELECT SUM(LoanCount) AS loans, SUM(Events36) AS events, SUM(Gross36USD) AS gross,
           SUM(ApprovedUSD) AS approved, SUM(Expected36) AS expected, SUM(ExpectedGross36USD) AS expected_gross,
           SUM(CASE WHEN Facility = 'Revolver' THEN LoanCount END) AS rev_loans,
           SUM(CASE WHEN Facility = 'Revolver' THEN Events36 END)  AS rev_events
    FROM LoanRisk
),
cc AS (
    SELECT MonthsSinceFunding AS m, SUM(CumEvents) AS events
    FROM CohortCurve WHERE MonthsSinceFunding IN (12, 24, 36, 48)
    GROUP BY MonthsSinceFunding
),
ccd AS (
    SELECT COUNT(*) AS decreases
    FROM (SELECT CumEvents - LAG(CumEvents) OVER (
                     PARTITION BY FundingFY, SectorCode, SizeOrder, Facility
                     ORDER BY MonthsSinceFunding) AS step
          FROM CohortCurve)
    WHERE step < 0
),
pg AS (
    SELECT ProgramGroup, SUM(AllRecords) AS all_records, SUM(EligibleLoans) AS eligible
    FROM ProgramGroups GROUP BY ProgramGroup
),
checks (check_id, area, description, expected, actual, tolerance) AS (
    -- Inputs
              SELECT 'A01', 'Inputs', 'Records in the FY2010-FY2019 file', 545751, file1, 0 FROM r
    UNION ALL SELECT 'A02', 'Inputs', 'Records in the FY2020-Present file', 403644, file2, 0 FROM r
    UNION ALL SELECT 'A03', 'Inputs', 'Records in both files', 949395, records, 0 FROM r
    UNION ALL SELECT 'A04', 'Inputs', 'Distinct AsOfDate values (one release)', 1, asof_values, 0 FROM r
    UNION ALL SELECT 'A05', 'Inputs', 'Records whose trimmed Program is not 7A', 0, other_program, 0 FROM r
    UNION ALL SELECT 'A06', 'Inputs', 'Exact duplicate rows (repeats of an earlier row)', 1532, repeated, 0 FROM dup
    UNION ALL SELECT 'A07', 'Inputs', 'Borrower name or address columns stored in the database', 0,
        (SELECT COUNT(*) FROM pragma_table_info('raw') WHERE name IN ('BorrName', 'BorrStreet', 'BorrCity', 'BorrZip')), 0
    -- Population funnel (first applicable rule)
    UNION ALL SELECT 'B01', 'Population funnel', '01 Wrong release or program', 0, (SELECT COALESCE(SUM(n), 0) FROM s WHERE code = '01'), 0
    UNION ALL SELECT 'B02', 'Population funnel', '02 Cancelled', 119685, (SELECT COALESCE(SUM(n), 0) FROM s WHERE code = '02'), 0
    UNION ALL SELECT 'B03', 'Population funnel', '03 Never disbursed', 21523, (SELECT COALESCE(SUM(n), 0) FROM s WHERE code = '03'), 0
    UNION ALL SELECT 'B04', 'Population funnel', '04 No disbursement date', 266, (SELECT COALESCE(SUM(n), 0) FROM s WHERE code = '04'), 0
    UNION ALL SELECT 'B05', 'Population funnel', '05 Funded before FY2014', 156798, (SELECT COALESCE(SUM(n), 0) FROM s WHERE code = '05'), 0
    UNION ALL SELECT 'B06', 'Population funnel', '06 Funded after the snapshot', 5, (SELECT COALESCE(SUM(n), 0) FROM s WHERE code = '06'), 0
    UNION ALL SELECT 'B07', 'Population funnel', '07 Under 36 months of follow-up', 160068, (SELECT COALESCE(SUM(n), 0) FROM s WHERE code = '07'), 0
    UNION ALL SELECT 'B08', 'Population funnel', '08 Funded before approval', 22, (SELECT COALESCE(SUM(n), 0) FROM s WHERE code = '08'), 0
    UNION ALL SELECT 'B09', 'Population funnel', '09 Charge-off date missing', 18, (SELECT COALESCE(SUM(n), 0) FROM s WHERE code = '09'), 0
    UNION ALL SELECT 'B10', 'Population funnel', '10 Charged off after the snapshot', 15, (SELECT COALESCE(SUM(n), 0) FROM s WHERE code = '10'), 0
    UNION ALL SELECT 'B11', 'Population funnel', '11 Charged off before funding', 0, (SELECT COALESCE(SUM(n), 0) FROM s WHERE code = '11'), 0
    UNION ALL SELECT 'B12', 'Population funnel', '12 Paid off before funding', 10, (SELECT COALESCE(SUM(n), 0) FROM s WHERE code = '12'), 0
    UNION ALL SELECT 'B13', 'Population funnel', '13 Paid off after the snapshot', 0, (SELECT COALESCE(SUM(n), 0) FROM s WHERE code = '13'), 0
    UNION ALL SELECT 'B14', 'Population funnel', '14 Status conflict', 1, (SELECT COALESCE(SUM(n), 0) FROM s WHERE code = '14'), 0
    UNION ALL SELECT 'B15', 'Population funnel', '15 Invalid amount', 0, (SELECT COALESCE(SUM(n), 0) FROM s WHERE code = '15'), 0
    UNION ALL SELECT 'B16', 'Population funnel', '16 Eligible', 490984, (SELECT COALESCE(SUM(n), 0) FROM s WHERE code = '16'), 0
    UNION ALL SELECT 'B17', 'Population funnel', 'Records across all rules equal the records loaded', 949395, (SELECT SUM(n) FROM s), 0
    -- Eligible population
    UNION ALL SELECT 'C01', 'Eligible population', 'Paid in full', 320119, pif, 0 FROM l
    UNION ALL SELECT 'C02', 'Eligible population', 'EXEMPT (disbursed, status withheld)', 140607, exempt, 0 FROM l
    UNION ALL SELECT 'C03', 'Eligible population', 'Charged off at any time by the snapshot', 30258, chgoff, 0 FROM l
    UNION ALL SELECT 'C04', 'Eligible population', 'Loans first funded in FY2014', 45332, (SELECT loans FROM fy WHERE fy = 2014), 0
    UNION ALL SELECT 'C05', 'Eligible population', 'Loans first funded in FY2015', 52836, (SELECT loans FROM fy WHERE fy = 2015), 0
    UNION ALL SELECT 'C06', 'Eligible population', 'Loans first funded in FY2016', 56709, (SELECT loans FROM fy WHERE fy = 2016), 0
    UNION ALL SELECT 'C07', 'Eligible population', 'Loans first funded in FY2017', 57212, (SELECT loans FROM fy WHERE fy = 2017), 0
    UNION ALL SELECT 'C08', 'Eligible population', 'Loans first funded in FY2018', 55669, (SELECT loans FROM fy WHERE fy = 2018), 0
    UNION ALL SELECT 'C09', 'Eligible population', 'Loans first funded in FY2019', 47503, (SELECT loans FROM fy WHERE fy = 2019), 0
    UNION ALL SELECT 'C10', 'Eligible population', 'Loans first funded in FY2020', 39849, (SELECT loans FROM fy WHERE fy = 2020), 0
    UNION ALL SELECT 'C11', 'Eligible population', 'Loans first funded in FY2021', 43782, (SELECT loans FROM fy WHERE fy = 2021), 0
    UNION ALL SELECT 'C12', 'Eligible population', 'Loans first funded in FY2022', 43557, (SELECT loans FROM fy WHERE fy = 2022), 0
    UNION ALL SELECT 'C13', 'Eligible population', 'Loans first funded in FY2023', 48535, (SELECT loans FROM fy WHERE fy = 2023), 0
    UNION ALL SELECT 'C14', 'Eligible population', 'Approved amount (USD)', 224756951543.00, amount / 100.0, 0.005 FROM l
    -- One eligible guaranteed amount is published as $3,749,992.425; both implementations round
    -- half up to cents (earlier exploratory work reported $168.36 billion).
    UNION ALL SELECT 'C15', 'Eligible population', 'SBA-guaranteed amount (USD)', 168364237826.87, guaranteed / 100.0, 0.005 FROM l
    UNION ALL SELECT 'C16', 'Eligible population', 'Revolving lines', 141979, revolvers, 0 FROM l
    UNION ALL SELECT 'C17', 'Eligible population', 'Term loans', 349005, terms, 0 FROM l
    UNION ALL SELECT 'C18', 'Eligible population', 'Loans with an unknown loan type', 0, unknown_facility, 0 FROM l
    UNION ALL SELECT 'C19', 'Eligible population', 'Loans without a sector', 0, unknown_sector, 0 FROM l
    UNION ALL SELECT 'C20', 'Eligible population', 'Loans without a program group', 0, unmapped_group, 0 FROM l
    UNION ALL SELECT 'C21', 'Eligible population', 'Loans with a franchise code or name', 57470, franchise_tag, 0 FROM l
    UNION ALL SELECT 'C22', 'Eligible population', 'Exact duplicate rows among eligible loans', 264, repeated, 0 FROM l
    UNION ALL SELECT 'C23', 'Eligible population', 'Duplicate loan IDs', 0, duplicate_ids, 0 FROM l
    -- 36-month measure
    UNION ALL SELECT 'D01', '36-month measure', 'Charge-offs within 12 months', 373, co12, 0 FROM l
    UNION ALL SELECT 'D02', '36-month measure', 'Charge-offs within 24 months', 3426, co24, 0 FROM l
    UNION ALL SELECT 'D03', '36-month measure', 'Charge-offs within 36 months', 8775, co36, 0 FROM l
    UNION ALL SELECT 'D04', '36-month measure', 'Charged off after month 36', 21483, after36, 0 FROM l
    UNION ALL SELECT 'D05', '36-month measure', 'Gross charged off within 36 months (USD)', 917295439.61, gross36 / 100.0, 0.005 FROM l
    UNION ALL SELECT 'D06', '36-month measure', '36-month charge-offs above the approved amount', 351, flagged, 0 FROM l
    UNION ALL SELECT 'D07', '36-month measure', 'Gross amount of those charge-offs (USD)', 51168127.91, flagged_gross / 100.0, 0.005 FROM l
    UNION ALL SELECT 'D08', '36-month measure', 'Gross within 36 months excluding them ($ millions)', 866.13, (gross36 - flagged_gross) / 1e8, 0.005 FROM l
    UNION ALL SELECT 'D09', '36-month measure', 'Charge-offs dated exactly on the third anniversary', 18, boundary_day, 0 FROM l
    UNION ALL SELECT 'D10', '36-month measure', 'Eligible loans first disbursed on February 29', 2930, leap_day, 0 FROM l
    UNION ALL SELECT 'D11', '36-month measure', '36-month charge-offs, FY2014', 671, (SELECT events FROM fy WHERE fy = 2014), 0
    UNION ALL SELECT 'D12', '36-month measure', '36-month charge-offs, FY2015', 949, (SELECT events FROM fy WHERE fy = 2015), 0
    UNION ALL SELECT 'D13', '36-month measure', '36-month charge-offs, FY2016', 1187, (SELECT events FROM fy WHERE fy = 2016), 0
    UNION ALL SELECT 'D14', '36-month measure', '36-month charge-offs, FY2017', 1131, (SELECT events FROM fy WHERE fy = 2017), 0
    UNION ALL SELECT 'D15', '36-month measure', '36-month charge-offs, FY2018', 1029, (SELECT events FROM fy WHERE fy = 2018), 0
    UNION ALL SELECT 'D16', '36-month measure', '36-month charge-offs, FY2019', 827, (SELECT events FROM fy WHERE fy = 2019), 0
    UNION ALL SELECT 'D17', '36-month measure', '36-month charge-offs, FY2020', 381, (SELECT events FROM fy WHERE fy = 2020), 0
    UNION ALL SELECT 'D18', '36-month measure', '36-month charge-offs, FY2021', 353, (SELECT events FROM fy WHERE fy = 2021), 0
    UNION ALL SELECT 'D19', '36-month measure', '36-month charge-offs, FY2022', 810, (SELECT events FROM fy WHERE fy = 2022), 0
    UNION ALL SELECT 'D20', '36-month measure', '36-month charge-offs, FY2023', 1437, (SELECT events FROM fy WHERE fy = 2023), 0
    UNION ALL SELECT 'D21', '36-month measure', 'FY2014 charge-off rate using status only (%)', 6.33, (SELECT 100.0 * ever / loans FROM fy WHERE fy = 2014), 0.005
    UNION ALL SELECT 'D22', '36-month measure', 'FY2023 charge-off rate using status only (%)', 4.38, (SELECT 100.0 * ever / loans FROM fy WHERE fy = 2023), 0.005
    UNION ALL SELECT 'D23', '36-month measure', '36-month charge-off rate (%)', 1.79, 100.0 * co36 / loans, 0.005 FROM l
    UNION ALL SELECT 'D24', '36-month measure', 'Gross 36-month charge-offs as a share of approvals (%)', 0.408, 100.0 * gross36 / amount, 0.0005 FROM l
    UNION ALL SELECT 'D25', '36-month measure', 'Average 36-month charged-off balance (USD)', 104535, gross36 / 100.0 / co36, 0.5 FROM l
    -- Rules that must hold by construction
    UNION ALL SELECT 'I01', 'Invariants', 'Loans whose 12/24/36/48-month flags are out of order', 0, out_of_order, 0 FROM l
    UNION ALL SELECT 'I02', 'Invariants', 'Loans whose charge-off month disagrees with the window flags', 0, month_mismatch, 0 FROM l
    UNION ALL SELECT 'I03', 'Invariants', 'Charge-offs on the third anniversary left out of the 36-month count', 0, anniversary_excluded, 0 FROM l
    UNION ALL SELECT 'I04', 'Invariants', 'Charge-offs one day after the third anniversary counted', 0, day_after_included, 0 FROM l
    UNION ALL SELECT 'I05', 'Invariants', 'February 29 loans without a February 28 third anniversary', 0, leap_anchor_errors, 0 FROM l
    UNION ALL SELECT 'I06', 'Invariants', 'Loans exactly on a size-band boundary placed in the higher band', 0, boundary_band_errors, 0 FROM l
    UNION ALL SELECT 'I07', 'Invariants', 'Loans funded after 2022-09-30 that carry a 48-month flag', 0, co48_too_early, 0 FROM l
    UNION ALL SELECT 'I08', 'Invariants', 'Loans funded by 2022-09-30 without a 48-month flag', 0, co48_missing, 0 FROM l
    UNION ALL SELECT 'I09', 'Invariants', 'Loans with a 48-month flag whose 48-month window ends after the snapshot', 0, co48_unobserved, 0 FROM l
    -- Benchmarks
    UNION ALL SELECT 'E01', 'Benchmarks', 'Industry benchmark cells (FY x size band x loan type)', 100, (SELECT COUNT(*) FROM bench_industry), 0
    UNION ALL SELECT 'E02', 'Benchmarks', 'Expected minus actual 36-month charge-offs, whole portfolio', 0, (SELECT gap FROM et), 0.000001
    UNION ALL SELECT 'E03', 'Benchmarks', 'Transportation and warehousing: loans', 30627, (SELECT loans FROM sec WHERE sector_code = '48-49'), 0
    UNION ALL SELECT 'E04', 'Benchmarks', 'Transportation and warehousing: 36-month charge-offs', 1003, (SELECT events FROM sec WHERE sector_code = '48-49'), 0
    UNION ALL SELECT 'E05', 'Benchmarks', 'Transportation and warehousing: expected charge-offs', 713.01, (SELECT expected FROM sec WHERE sector_code = '48-49'), 0.005
    UNION ALL SELECT 'E06', 'Benchmarks', 'Transportation and warehousing: observed / expected', 1.407, (SELECT events / expected FROM sec WHERE sector_code = '48-49'), 0.0005
    UNION ALL SELECT 'E07', 'Benchmarks', 'Transportation: expected with the sector left out of its peer cells (reference: about 692)', 692, (SELECT expected_excl FROM sec WHERE sector_code = '48-49'), 0.5
    UNION ALL SELECT 'E08', 'Benchmarks', 'Funding years in which transportation exceeds its benchmark', 10, (SELECT COUNT(*) FROM tfy WHERE events > expected), 0
    UNION ALL SELECT 'E09', 'Benchmarks', 'Truck transportation (NAICS 484): loans', 22528, (SELECT loans FROM trk), 0
    UNION ALL SELECT 'E10', 'Benchmarks', 'Truck transportation: 36-month charge-offs', 761, (SELECT events FROM trk), 0
    UNION ALL SELECT 'E11', 'Benchmarks', 'Truck transportation: expected charge-offs', 551.17, (SELECT expected FROM trk), 0.005
    UNION ALL SELECT 'E12', 'Benchmarks', 'Transportation excluding trucking: 36-month charge-offs', 242,
        (SELECT events FROM sec WHERE sector_code = '48-49') - (SELECT events FROM trk), 0
    UNION ALL SELECT 'E13', 'Benchmarks', 'Franchise-tagged loans: observed / expected', 1.416, (SELECT events / expected FROM fr WHERE franchise = 'Tag present'), 0.0005
    UNION ALL SELECT 'E14', 'Benchmarks', 'Untagged loans: observed / expected', 0.962, (SELECT events / expected FROM fr WHERE franchise = 'No tag'), 0.0005
    UNION ALL SELECT 'E15', 'Benchmarks', 'Transportation excluding trucking: expected charge-offs', 161.84,
        (SELECT expected FROM sec WHERE sector_code = '48-49') - (SELECT expected FROM trk), 0.005
    UNION ALL SELECT 'E16', 'Benchmarks', 'Transportation excluding trucking: observed / expected', 1.495,
        1.0 * ((SELECT events FROM sec WHERE sector_code = '48-49') - (SELECT events FROM trk))
            / ((SELECT expected FROM sec WHERE sector_code = '48-49') - (SELECT expected FROM trk)), 0.0005
    -- Dollar benchmark (decision D-017): expected dollars from the same peer cells
    UNION ALL SELECT 'E17', 'Benchmarks', 'Expected minus actual gross charged off within 36 months, whole portfolio (USD)', 0,
        (SELECT gross_gap / 100.0 FROM et), 0.01
    UNION ALL SELECT 'E18', 'Benchmarks', 'Construction: gross charged off expected from its peer cells ($ millions)', 90.43,
        (SELECT exp_gross / 1e8 FROM sec WHERE sector_code = '23'), 0.005
    UNION ALL SELECT 'E19', 'Benchmarks', 'Construction: charged-off dollars, observed / expected', 1.398,
        (SELECT gross / exp_gross FROM sec WHERE sector_code = '23'), 0.0005
    UNION ALL SELECT 'E20', 'Benchmarks', 'Construction: dollars observed / expected with the sector left out of its peer cells', 1.441,
        (SELECT gross / exp_gross_excl FROM sec WHERE sector_code = '23'), 0.0005
    UNION ALL SELECT 'E21', 'Benchmarks', 'Funding years in which construction lost more dollars than its benchmark', 10,
        (SELECT COUNT(*) FROM cfy WHERE gross > exp_gross), 0
    UNION ALL SELECT 'E22', 'Benchmarks', 'Construction of buildings (NAICS 236): dollars observed / expected', 1.911,
        (SELECT gross / exp_gross FROM sub WHERE subsector_code = '236'), 0.0005
    UNION ALL SELECT 'E23', 'Benchmarks', 'Food services and drinking places (NAICS 722): dollars observed / expected', 1.182,
        (SELECT gross / exp_gross FROM sub WHERE subsector_code = '722'), 0.0005
    UNION ALL SELECT 'E24', 'Benchmarks', 'Accommodation and food services: dollars observed / expected', 1.061,
        (SELECT gross / exp_gross FROM sec WHERE sector_code = '72'), 0.0005
    -- Loan size and loan type
    UNION ALL SELECT 'F01', 'Size and loan type', 'Loans up to $50K', 143113, (SELECT loans FROM band WHERE band = 1), 0
    UNION ALL SELECT 'F02', 'Size and loan type', 'Loans $50K to $150K', 114979, (SELECT loans FROM band WHERE band = 2), 0
    UNION ALL SELECT 'F03', 'Size and loan type', 'Loans $150K to $350K', 89216, (SELECT loans FROM band WHERE band = 3), 0
    UNION ALL SELECT 'F04', 'Size and loan type', 'Loans $350K to $1M', 81397, (SELECT loans FROM band WHERE band = 4), 0
    UNION ALL SELECT 'F05', 'Size and loan type', 'Loans above $1M', 62279, (SELECT loans FROM band WHERE band = 5), 0
    UNION ALL SELECT 'F06', 'Size and loan type', '36-month rate, up to $50K (%)', 3.118, (SELECT 100.0 * events / loans FROM band WHERE band = 1), 0.0005
    UNION ALL SELECT 'F07', 'Size and loan type', '36-month rate, $50K to $150K (%)', 2.411, (SELECT 100.0 * events / loans FROM band WHERE band = 2), 0.0005
    UNION ALL SELECT 'F08', 'Size and loan type', '36-month rate, $150K to $350K (%)', 1.280, (SELECT 100.0 * events / loans FROM band WHERE band = 3), 0.0005
    UNION ALL SELECT 'F09', 'Size and loan type', '36-month rate, $350K to $1M (%)', 0.369, (SELECT 100.0 * events / loans FROM band WHERE band = 4), 0.0005
    UNION ALL SELECT 'F10', 'Size and loan type', '36-month rate, above $1M (%)', 0.159, (SELECT 100.0 * events / loans FROM band WHERE band = 5), 0.0005
    UNION ALL SELECT 'F11', 'Size and loan type', 'Gross charged off, up to $50K ($ millions)', 99.32, (SELECT gross / 1e8 FROM band WHERE band = 1), 0.005
    UNION ALL SELECT 'F12', 'Size and loan type', 'Gross charged off, $50K to $150K ($ millions)', 282.59, (SELECT gross / 1e8 FROM band WHERE band = 2), 0.005
    UNION ALL SELECT 'F13', 'Size and loan type', 'Gross charged off, $150K to $350K ($ millions)', 257.63, (SELECT gross / 1e8 FROM band WHERE band = 3), 0.005
    UNION ALL SELECT 'F14', 'Size and loan type', 'Gross charged off, $350K to $1M ($ millions)', 136.87, (SELECT gross / 1e8 FROM band WHERE band = 4), 0.005
    UNION ALL SELECT 'F15', 'Size and loan type', 'Gross charged off, above $1M ($ millions)', 140.88, (SELECT gross / 1e8 FROM band WHERE band = 5), 0.005
    UNION ALL SELECT 'F16', 'Size and loan type', 'Revolving lines: 36-month charge-offs', 3633, (SELECT events FROM fac WHERE facility = 'Revolver'), 0
    UNION ALL SELECT 'F17', 'Size and loan type', 'Term loans: 36-month charge-offs', 5142, (SELECT events FROM fac WHERE facility = 'Term'), 0
    -- Sectors
    UNION ALL SELECT 'S01', 'Sectors', 'Transportation and warehousing: loans', 30627, (SELECT loans FROM sec WHERE sector_code = '48-49'), 0
    UNION ALL SELECT 'S02', 'Sectors', 'Transportation and warehousing: 36-month rate (%)', 3.275, (SELECT 100.0 * events / loans FROM sec WHERE sector_code = '48-49'), 0.0005
    UNION ALL SELECT 'S03', 'Sectors', 'Transportation and warehousing: gross ($ millions)', 67.94, (SELECT gross / 1e8 FROM sec WHERE sector_code = '48-49'), 0.005
    UNION ALL SELECT 'S04', 'Sectors', 'Wholesale trade: loans', 23116, (SELECT loans FROM sec WHERE sector_code = '42'), 0
    UNION ALL SELECT 'S05', 'Sectors', 'Wholesale trade: 36-month rate (%)', 2.237, (SELECT 100.0 * events / loans FROM sec WHERE sector_code = '42'), 0.0005
    UNION ALL SELECT 'S06', 'Sectors', 'Wholesale trade: gross ($ millions)', 64.11, (SELECT gross / 1e8 FROM sec WHERE sector_code = '42'), 0.005
    UNION ALL SELECT 'S07', 'Sectors', 'Construction: loans', 55355, (SELECT loans FROM sec WHERE sector_code = '23'), 0
    UNION ALL SELECT 'S08', 'Sectors', 'Construction: 36-month rate (%)', 2.074, (SELECT 100.0 * events / loans FROM sec WHERE sector_code = '23'), 0.0005
    UNION ALL SELECT 'S09', 'Sectors', 'Construction: gross ($ millions)', 126.44, (SELECT gross / 1e8 FROM sec WHERE sector_code = '23'), 0.005
    UNION ALL SELECT 'S10', 'Sectors', 'Educational services: loans', 6983, (SELECT loans FROM sec WHERE sector_code = '61'), 0
    UNION ALL SELECT 'S11', 'Sectors', 'Educational services: 36-month rate (%)', 2.034, (SELECT 100.0 * events / loans FROM sec WHERE sector_code = '61'), 0.0005
    UNION ALL SELECT 'S12', 'Sectors', 'Educational services: gross ($ millions)', 13.32, (SELECT gross / 1e8 FROM sec WHERE sector_code = '61'), 0.005
    UNION ALL SELECT 'S13', 'Sectors', 'Retail trade: loans', 64535, (SELECT loans FROM sec WHERE sector_code = '44-45'), 0
    UNION ALL SELECT 'S14', 'Sectors', 'Retail trade: 36-month rate (%)', 1.873, (SELECT 100.0 * events / loans FROM sec WHERE sector_code = '44-45'), 0.0005
    UNION ALL SELECT 'S15', 'Sectors', 'Retail trade: gross ($ millions)', 119.92, (SELECT gross / 1e8 FROM sec WHERE sector_code = '44-45'), 0.005
    UNION ALL SELECT 'S16', 'Sectors', 'Accommodation and food services: loans', 65177, (SELECT loans FROM sec WHERE sector_code = '72'), 0
    UNION ALL SELECT 'S17', 'Sectors', 'Accommodation and food services: 36-month rate (%)', 1.583, (SELECT 100.0 * events / loans FROM sec WHERE sector_code = '72'), 0.0005
    UNION ALL SELECT 'S18', 'Sectors', 'Accommodation and food services: gross ($ millions)', 145.64, (SELECT gross / 1e8 FROM sec WHERE sector_code = '72'), 0.005
    UNION ALL SELECT 'S19', 'Sectors', 'Manufacturing: loans', 35151, (SELECT loans FROM sec WHERE sector_code = '31-33'), 0
    UNION ALL SELECT 'S20', 'Sectors', 'Manufacturing: 36-month rate (%)', 1.141, (SELECT 100.0 * events / loans FROM sec WHERE sector_code = '31-33'), 0.0005
    UNION ALL SELECT 'S21', 'Sectors', 'Manufacturing: gross ($ millions)', 51.59, (SELECT gross / 1e8 FROM sec WHERE sector_code = '31-33'), 0.005
    UNION ALL SELECT 'S22', 'Sectors', 'Health care and social assistance: loans', 43857, (SELECT loans FROM sec WHERE sector_code = '62'), 0
    UNION ALL SELECT 'S23', 'Sectors', 'Health care and social assistance: 36-month rate (%)', 0.958, (SELECT 100.0 * events / loans FROM sec WHERE sector_code = '62'), 0.0005
    UNION ALL SELECT 'S24', 'Sectors', 'Health care and social assistance: gross ($ millions)', 50.04, (SELECT gross / 1e8 FROM sec WHERE sector_code = '62'), 0.005
    UNION ALL SELECT 'S25', 'Sectors', 'Agriculture: loans', 7089, (SELECT loans FROM sec WHERE sector_code = '11'), 0
    UNION ALL SELECT 'S26', 'Sectors', 'Agriculture: 36-month rate (%)', 0.607, (SELECT 100.0 * events / loans FROM sec WHERE sector_code = '11'), 0.0005
    UNION ALL SELECT 'S27', 'Sectors', 'Agriculture: gross ($ millions)', 2.39, (SELECT gross / 1e8 FROM sec WHERE sector_code = '11'), 0.005
    UNION ALL SELECT 'S28', 'Sectors', 'Accommodation and food services: approved amount ($ billions)', 42.05, (SELECT amount / 1e11 FROM sec WHERE sector_code = '72'), 0.005
    UNION ALL SELECT 'S29', 'Sectors', 'Accommodation and food services: share of 36-month gross charge-offs (%)', 15.88,
        (SELECT 100.0 * gross FROM sec WHERE sector_code = '72') / (SELECT gross36 FROM l), 0.005
    UNION ALL SELECT 'S30', 'Sectors', 'Transportation 36-month rate excluding FY2020-FY2021 (%)', 3.66,
        (SELECT 100.0 * SUM(events) / SUM(loans) FROM tfy WHERE fy NOT IN (2020, 2021)), 0.005
    UNION ALL SELECT 'S31', 'Sectors', 'Construction: share of 36-month gross charge-offs (%)', 13.78,
        (SELECT 100.0 * gross FROM sec WHERE sector_code = '23') / (SELECT gross36 FROM l), 0.005
    UNION ALL SELECT 'S32', 'Sectors', 'Construction: share of approved dollars (%)', 6.78,
        (SELECT 100.0 * amount FROM sec WHERE sector_code = '23') / (SELECT amount FROM l), 0.005
    UNION ALL SELECT 'S33', 'Sectors', 'Construction: concentration index (share of gross / share of approvals)', 2.032,
        (SELECT 1.0 * gross / amount FROM sec WHERE sector_code = '23') / (SELECT 1.0 * gross36 / amount FROM l), 0.0005
    UNION ALL SELECT 'S34', 'Sectors', 'Food services and drinking places (NAICS 722): share of 36-month gross charge-offs (%)', 14.55,
        (SELECT 100.0 * gross FROM sub WHERE subsector_code = '722') / (SELECT gross36 FROM l), 0.005
    UNION ALL SELECT 'S35', 'Sectors', 'Food services and drinking places (NAICS 722): share of approved dollars (%)', 9.61,
        (SELECT 100.0 * amount FROM sub WHERE subsector_code = '722') / (SELECT amount FROM l), 0.005
    -- Geography (project state)
    UNION ALL SELECT 'N01', 'Geography', 'Massachusetts: loans', 16159, (SELECT loans FROM st WHERE state = 'MA'), 0
    UNION ALL SELECT 'N02', 'Geography', 'Massachusetts: 36-month charge-offs', 260, (SELECT events FROM st WHERE state = 'MA'), 0
    UNION ALL SELECT 'N03', 'Geography', 'Connecticut: loans', 5650, (SELECT loans FROM st WHERE state = 'CT'), 0
    UNION ALL SELECT 'N04', 'Geography', 'Connecticut: 36-month charge-offs', 80, (SELECT events FROM st WHERE state = 'CT'), 0
    UNION ALL SELECT 'N05', 'Geography', 'Rhode Island: loans', 2396, (SELECT loans FROM st WHERE state = 'RI'), 0
    UNION ALL SELECT 'N06', 'Geography', 'Rhode Island: 36-month charge-offs', 31, (SELECT events FROM st WHERE state = 'RI'), 0
    UNION ALL SELECT 'N07', 'Geography', 'Maine: loans', 2739, (SELECT loans FROM st WHERE state = 'ME'), 0
    UNION ALL SELECT 'N08', 'Geography', 'Maine: 36-month charge-offs', 22, (SELECT events FROM st WHERE state = 'ME'), 0
    UNION ALL SELECT 'N09', 'Geography', 'Vermont: loans', 1848, (SELECT loans FROM st WHERE state = 'VT'), 0
    UNION ALL SELECT 'N10', 'Geography', 'Vermont: 36-month charge-offs', 12, (SELECT events FROM st WHERE state = 'VT'), 0
    UNION ALL SELECT 'N11', 'Geography', 'New Hampshire: loans', 4081, (SELECT loans FROM st WHERE state = 'NH'), 0
    UNION ALL SELECT 'N12', 'Geography', 'New Hampshire: 36-month charge-offs', 26, (SELECT events FROM st WHERE state = 'NH'), 0
    -- Reporting tables
    UNION ALL SELECT 'R01', 'Reporting tables', 'LoanRisk: loans', 490984, (SELECT loans FROM lr), 0
    UNION ALL SELECT 'R02', 'Reporting tables', 'LoanRisk: 36-month charge-offs', 8775, (SELECT events FROM lr), 0
    UNION ALL SELECT 'R03', 'Reporting tables', 'LoanRisk: gross charged off within 36 months (USD)', 917295439.61, (SELECT gross FROM lr), 0.005
    UNION ALL SELECT 'R04', 'Reporting tables', 'LoanRisk: approved amount (USD)', 224756951543.00, (SELECT approved FROM lr), 0.005
    UNION ALL SELECT 'R05', 'Reporting tables', 'LoanRisk: expected charge-offs', 8775, (SELECT expected FROM lr), 0.000001
    UNION ALL SELECT 'R06', 'Reporting tables', 'Non-empty cells at FY x sector x band x loan type x franchise (reference: 3,000)', 3000,
        (SELECT COUNT(*) FROM (SELECT DISTINCT fy, sector_code, band, facility, franchise FROM loans)), 0
    UNION ALL SELECT 'R07', 'Reporting tables', 'LoanRisk filtered to revolving lines: loans', 141979, (SELECT rev_loans FROM lr), 0
    UNION ALL SELECT 'R08', 'Reporting tables', 'LoanRisk filtered to revolving lines: charge-offs', 3633, (SELECT rev_events FROM lr), 0
    UNION ALL SELECT 'R09', 'Reporting tables', 'LoanRisk filtered to revolving lines: rate (%)', 2.56, (SELECT 100.0 * rev_events / rev_loans FROM lr), 0.005
    UNION ALL SELECT 'R10', 'Reporting tables', 'CohortCurve at month 12: cumulative charge-offs', 373, (SELECT events FROM cc WHERE m = 12), 0
    UNION ALL SELECT 'R11', 'Reporting tables', 'CohortCurve at month 24: cumulative charge-offs', 3426, (SELECT events FROM cc WHERE m = 24), 0
    UNION ALL SELECT 'R12', 'Reporting tables', 'CohortCurve at month 36: cumulative charge-offs', 8775, (SELECT events FROM cc WHERE m = 36), 0
    UNION ALL SELECT 'R13', 'Reporting tables', 'CohortCurve at month 48 equals the 48-month charge-offs of FY2014-FY2022',
        (SELECT SUM(co48) FROM loans WHERE has48), (SELECT events FROM cc WHERE m = 48), 0
    UNION ALL SELECT 'R14', 'Reporting tables', 'CohortCurve cumulative counts that fall from one month to the next', 0, (SELECT decreases FROM ccd), 0
    UNION ALL SELECT 'R15', 'Reporting tables', 'CohortCurve months beyond a cohort''s full follow-up', 0,
        (SELECT COUNT(*) FROM CohortCurve WHERE MonthsSinceFunding > (2026 - FundingFY) * 12), 0
    UNION ALL SELECT 'R16', 'Reporting tables', 'SubsectorRisk: loans', 490984, (SELECT SUM(LoanCount) FROM SubsectorRisk), 0
    UNION ALL SELECT 'R17', 'Reporting tables', 'SubsectorRisk: 36-month charge-offs', 8775, (SELECT SUM(Events36) FROM SubsectorRisk), 0
    UNION ALL SELECT 'R18', 'Reporting tables', 'Processing methods mapped to a program group', 30, (SELECT COUNT(*) FROM ProgramGroups), 0
    UNION ALL SELECT 'R19', 'Reporting tables', 'Processing methods in the data without a program group', 0,
        (SELECT COUNT(DISTINCT processing_method) FROM screened
          WHERE processing_method NOT IN (SELECT processing_method FROM ref_program_group)), 0
    UNION ALL SELECT 'R20', 'Reporting tables', 'SBA Express: eligible loans', 224273, (SELECT eligible FROM pg WHERE ProgramGroup = 'SBA Express'), 0
    UNION ALL SELECT 'R21', 'Reporting tables', 'Preferred Lenders: eligible loans', 194415, (SELECT eligible FROM pg WHERE ProgramGroup = 'Preferred Lenders'), 0
    UNION ALL SELECT 'R22', 'Reporting tables', 'Other standard 7(a): eligible loans', 34043, (SELECT eligible FROM pg WHERE ProgramGroup = 'Other standard 7(a)'), 0
    UNION ALL SELECT 'R23', 'Reporting tables', 'Small-loan and mission: eligible loans', 31579, (SELECT eligible FROM pg WHERE ProgramGroup = 'Small-loan and mission'), 0
    UNION ALL SELECT 'R24', 'Reporting tables', 'Working capital and trade: eligible loans', 6674, (SELECT eligible FROM pg WHERE ProgramGroup = 'Working capital and trade'), 0
    UNION ALL SELECT 'R25', 'Reporting tables', 'SBA Express: all records', 414397, (SELECT all_records FROM pg WHERE ProgramGroup = 'SBA Express'), 0
    UNION ALL SELECT 'R26', 'Reporting tables', 'Preferred Lenders: all records', 398555, (SELECT all_records FROM pg WHERE ProgramGroup = 'Preferred Lenders'), 0
    UNION ALL SELECT 'R27', 'Reporting tables', 'Other standard 7(a): all records', 67089, (SELECT all_records FROM pg WHERE ProgramGroup = 'Other standard 7(a)'), 0
    UNION ALL SELECT 'R28', 'Reporting tables', 'Small-loan and mission: all records', 56606, (SELECT all_records FROM pg WHERE ProgramGroup = 'Small-loan and mission'), 0
    UNION ALL SELECT 'R29', 'Reporting tables', 'Working capital and trade: all records', 12748, (SELECT all_records FROM pg WHERE ProgramGroup = 'Working capital and trade'), 0
    UNION ALL SELECT 'R30', 'Reporting tables', 'Audit: records remaining after the last exclusion', 490984,
        (SELECT RemainingAfter FROM Audit WHERE Decision LIKE '16 %'), 0
    -- Only observed follow-up: 48-month figures from loans funded by 2022-09-30 (FY2014-FY2022),
    -- and each cohort curve ends exactly where its follow-up ends
    UNION ALL SELECT 'R31', 'Reporting tables', 'LoanRisk: loans with 48 months of follow-up (FY2014-FY2022)', 442449,
        (SELECT SUM(Loans48) FROM LoanRisk), 0
    UNION ALL SELECT 'R32', 'Reporting tables', 'LoanRisk: FY2023 loans or charge-offs counted in 48-month figures', 0,
        (SELECT SUM(Loans48 + Events48) FROM LoanRisk WHERE FundingFY = 2023), 0
    UNION ALL SELECT 'R33', 'Reporting tables', 'bench_cells: loans with 48 months of follow-up', 442449,
        (SELECT SUM(loans48) FROM bench_cells), 0
    UNION ALL SELECT 'R34', 'Reporting tables', 'Funding years whose cohort curve does not end exactly at its full follow-up', 0,
        (SELECT COUNT(*) FROM (SELECT FundingFY, MAX(MonthsSinceFunding) AS last_month FROM CohortCurve GROUP BY FundingFY)
          WHERE last_month <> (2026 - FundingFY) * 12), 0
    UNION ALL SELECT 'R35', 'Reporting tables', 'Last month of the FY2023 cohort curve', 36,
        (SELECT MAX(MonthsSinceFunding) FROM CohortCurve WHERE FundingFY = 2023), 0
    UNION ALL SELECT 'R36', 'Reporting tables', 'Last month of the FY2022 cohort curve', 48,
        (SELECT MAX(MonthsSinceFunding) FROM CohortCurve WHERE FundingFY = 2022), 0
    UNION ALL SELECT 'R37', 'Reporting tables', 'Eligible loans whose subsector has no name', 0,
        (SELECT COUNT(*) FROM loans WHERE subsector_code NOT IN (SELECT subsector_code FROM ref_subsector)), 0
    UNION ALL SELECT 'R38', 'Reporting tables', 'SubsectorRisk rows without a subsector name', 0,
        (SELECT COUNT(*) FROM SubsectorRisk WHERE Subsector LIKE 'NAICS %'), 0
    UNION ALL SELECT 'R39', 'Reporting tables', 'LoanRisk: expected gross charged off within 36 months (USD), equal to the actual total', 917295439.61,
        (SELECT expected_gross FROM lr), 0.01
    UNION ALL SELECT 'R40', 'Reporting tables', 'SubsectorRisk: expected gross charged off within 36 months (USD)', 917295439.61,
        (SELECT SUM(ExpectedGross36USD) FROM SubsectorRisk), 0.01
    -- State table for the geography page; ratios match the analysis query q10_states
    UNION ALL SELECT 'R41', 'Reporting tables', 'StateRisk: loans', 490984, (SELECT SUM(LoanCount) FROM StateRisk), 0
    UNION ALL SELECT 'R42', 'Reporting tables', 'StateRisk: 36-month charge-offs', 8775, (SELECT SUM(Events36) FROM StateRisk), 0
    UNION ALL SELECT 'R43', 'Reporting tables', 'StateRisk: expected charge-offs under the geography benchmark, equal to actual', 8775,
        (SELECT SUM(ExpectedGeo36) FROM StateRisk), 0.000001
    UNION ALL SELECT 'R44', 'Reporting tables', 'StateRisk: Massachusetts observed / expected with the industry control', 0.716,
        (SELECT 1.0 * SUM(Events36) / SUM(ExpectedGeo36) FROM StateRisk WHERE State = 'MA'), 0.0005
    UNION ALL SELECT 'R45', 'Reporting tables', 'StateRisk: Florida observed / expected with the industry control', 1.569,
        (SELECT 1.0 * SUM(Events36) / SUM(ExpectedGeo36) FROM StateRisk WHERE State = 'FL'), 0.0005
    UNION ALL SELECT 'R46', 'Reporting tables', 'StateRisk: California observed / expected with the industry control', 1.413,
        (SELECT 1.0 * SUM(Events36) / SUM(ExpectedGeo36) FROM StateRisk WHERE State = 'CA'), 0.0005
    -- Power BI star schema: every fact key has exactly one dimension row
    UNION ALL SELECT 'P01', 'Power BI model', 'LoanRisk rows whose keys are missing from a dimension table', 0,
        (SELECT COUNT(*) FROM LoanRisk
          WHERE FundingFY NOT IN (SELECT FundingFY FROM DimFiscalYear)
             OR SectorCode NOT IN (SELECT SectorCode FROM DimSector)
             OR SizeOrder NOT IN (SELECT SizeOrder FROM DimSizeBand)
             OR Facility NOT IN (SELECT Facility FROM DimLoanType)
             OR ProgramGroup NOT IN (SELECT ProgramGroup FROM DimProgramGroup)
             OR FranchiseTag NOT IN (SELECT FranchiseTag FROM DimFranchise)), 0
    UNION ALL SELECT 'P02', 'Power BI model', 'CohortCurve rows whose keys are missing from a dimension table', 0,
        (SELECT COUNT(*) FROM CohortCurve
          WHERE FundingFY NOT IN (SELECT FundingFY FROM DimFiscalYear)
             OR SectorCode NOT IN (SELECT SectorCode FROM DimSector)
             OR SizeOrder NOT IN (SELECT SizeOrder FROM DimSizeBand)
             OR Facility NOT IN (SELECT Facility FROM DimLoanType)), 0
    UNION ALL SELECT 'P08', 'Power BI model', 'StateRisk rows whose keys are missing from a dimension table', 0,
        (SELECT COUNT(*) FROM StateRisk
          WHERE FundingFY NOT IN (SELECT FundingFY FROM DimFiscalYear)
             OR SectorCode NOT IN (SELECT SectorCode FROM DimSector)
             OR SizeOrder NOT IN (SELECT SizeOrder FROM DimSizeBand)
             OR Facility NOT IN (SELECT Facility FROM DimLoanType)
             OR State IS NULL), 0
    UNION ALL SELECT 'P03', 'Power BI model', 'SubsectorRisk rows whose keys are missing from a dimension table', 0,
        (SELECT COUNT(*) FROM SubsectorRisk
          WHERE SubsectorCode NOT IN (SELECT SubsectorCode FROM DimSubsector)
             OR SectorCode NOT IN (SELECT SectorCode FROM DimSector)
             OR FundingFY NOT IN (SELECT FundingFY FROM DimFiscalYear)), 0
    UNION ALL SELECT 'P04', 'Power BI model', 'Duplicate keys across the dimension tables', 0,
        (SELECT (SELECT COUNT(*) - COUNT(DISTINCT FundingFY) FROM DimFiscalYear)
              + (SELECT COUNT(*) - COUNT(DISTINCT SectorCode) FROM DimSector)
              + (SELECT COUNT(*) - COUNT(DISTINCT Sector) FROM DimSector)
              + (SELECT COUNT(*) - COUNT(DISTINCT SizeOrder) FROM DimSizeBand)
              + (SELECT COUNT(*) - COUNT(DISTINCT Facility) FROM DimLoanType)
              + (SELECT COUNT(*) - COUNT(DISTINCT ProgramGroup) FROM DimProgramGroup)
              + (SELECT COUNT(*) - COUNT(DISTINCT FranchiseTag) FROM DimFranchise)
              + (SELECT COUNT(*) - COUNT(DISTINCT SubsectorCode) FROM DimSubsector)), 0
    UNION ALL SELECT 'P05', 'Power BI model', 'DateConventions: records with a disbursement date on or before the snapshot', 807916,
        (SELECT SUM(DatedRecords) FROM DateConventions), 0
    UNION ALL SELECT 'P06', 'Power BI model', 'DateConventions: FY2018 share dated month-end (%), as in the Phase 1 profile', 94.6,
        (SELECT 100.0 * MonthEnd / DatedRecords FROM DateConventions WHERE FundingFY = 2018), 0.05
    UNION ALL SELECT 'P07', 'Power BI model', 'DateConventions: FY2015 share dated the 1st (%), as in the Phase 1 profile', 59.7,
        (SELECT 100.0 * FirstOfMonth / DatedRecords FROM DateConventions WHERE FundingFY = 2015), 0.05
    -- Forecast population (decision D-021): loans funded FY2024-FY2026 that pass every rule but rule 07.
    UNION ALL SELECT 'G01', 'Forecast population', 'Records whose decision differs with and without rule 07, other than rule-07 records', 0,
        (SELECT COUNT(*) FROM screened
          WHERE decision <> '07 Under 36 months of follow-up' AND decision <> decision_any_followup), 0
    UNION ALL SELECT 'G02', 'Forecast population', 'Eligible plus recent loans minus records passing every rule but rule 07', 0,
        (SELECT (SELECT COUNT(*) FROM loans) + (SELECT COUNT(*) FROM recent_loans)
              - (SELECT COUNT(*) FROM screened WHERE decision_any_followup = '16 Eligible')), 0
    UNION ALL SELECT 'G03', 'Forecast population', 'Recent loans funded outside FY2024-FY2026', 0,
        (SELECT COUNT(*) FROM recent_loans WHERE fy NOT BETWEEN 2024 AND 2026), 0
    UNION ALL SELECT 'G04', 'Forecast population', 'Recent loans whose months observed do not match their funding year (24-35, 12-23, 0-11)', 0,
        (SELECT COUNT(*) FROM recent_loans
          WHERE months_observed NOT BETWEEN 12 * (2026 - fy) AND 12 * (2026 - fy) + 11), 0
    UNION ALL SELECT 'G05', 'Forecast population', 'Recent charge-offs after the snapshot or beyond the month in progress', 0,
        (SELECT COUNT(*) FROM recent_loans
          WHERE charged > '2026-09-30' OR chargeoff_month > months_observed + 1), 0
    UNION ALL SELECT 'G06', 'Forecast population', 'Exact-duplicate groups split between eligible and recent loans', 0,
        (SELECT COUNT(*) FROM (SELECT l.row_hash FROM loans AS l
                               JOIN screened AS s ON s.row_hash = l.row_hash
                              WHERE s.decision = '07 Under 36 months of follow-up' AND s.decision_any_followup = '16 Eligible'
                              GROUP BY l.row_hash)), 0
)
SELECT
    check_id, area, description, expected, actual, tolerance,
    CASE WHEN actual IS NOT NULL AND ABS(actual - expected) <= tolerance THEN 'PASS' ELSE 'FAIL' END AS status
FROM checks;
