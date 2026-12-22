-- 04_reporting.sql
-- Reporting tables for Power BI and Excel. They hold counts and sums, never rates, so a
-- rate can be recomputed correctly at any level of filtering (sum events, then divide by
-- summed loans). Averaging pre-computed rates would give small groups too much weight.

-- Population funnel: records removed by each rule and the records remaining after it.
DROP TABLE IF EXISTS Audit;
CREATE TABLE Audit AS
WITH counts AS (
    SELECT decision, COUNT(*) AS records
    FROM screened
    GROUP BY decision
)
SELECT
    decision AS Decision,
    records  AS Records,
    (SELECT SUM(records) FROM counts)
      - SUM(CASE WHEN decision <> '16 Eligible' THEN records ELSE 0 END)
          OVER (ORDER BY decision ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS RemainingAfter
FROM counts;

-- Processing-method to program-group mapping with record counts (decision D-014).
DROP TABLE IF EXISTS ProgramGroups;
CREATE TABLE ProgramGroups AS
WITH all_records AS (
    SELECT processing_method, COUNT(*) AS n FROM screened GROUP BY processing_method
),
eligible AS (
    SELECT processing_method, COUNT(*) AS n FROM loans GROUP BY processing_method
)
SELECT
    g.group_order       AS GroupOrder,
    g.program_group     AS ProgramGroup,
    g.processing_method AS ProcessingMethod,
    COALESCE(a.n, 0)    AS AllRecords,
    COALESCE(e.n, 0)    AS EligibleLoans
FROM ref_program_group AS g
LEFT JOIN all_records AS a ON a.processing_method = g.processing_method
LEFT JOIN eligible    AS e ON e.processing_method = g.processing_method;

-- Main fact table: funding FY x sector x size band x loan type x franchise tag x program group.
DROP TABLE IF EXISTS LoanRisk;
CREATE TABLE LoanRisk AS
SELECT
    l.fy                                         AS FundingFY,
    l.sector_code                                AS SectorCode,
    l.sector                                     AS Sector,
    l.band                                       AS SizeOrder,
    l.band_label                                 AS SizeBand,
    l.facility                                   AS Facility,
    l.franchise                                  AS FranchiseTag,
    l.program_group                              AS ProgramGroup,
    COUNT(*)                                     AS LoanCount,
    SUM(l.amount_cents) / 100.0                  AS ApprovedUSD,
    SUM(l.guaranteed_cents) / 100.0              AS GuaranteedUSD,
    SUM(l.co12)                                  AS Events12,
    SUM(l.co24)                                  AS Events24,
    SUM(l.co36)                                  AS Events36,
    SUM(l.gross36_cents) / 100.0                 AS Gross36USD,
    SUM(e.exp_industry)                          AS Expected36,
    SUM(e.exp_industry_excl_sector)              AS Expected36ExclSector,
    SUM(l.status = 'CHGOFF')                     AS EverChargedOff,
    SUM(l.has48)                                 AS Loans48,
    SUM(CASE WHEN l.has48 THEN l.co48 ELSE 0 END) AS Events48,
    SUM(e.exp_gross36_cents) / 100.0             AS ExpectedGross36USD
FROM loans AS l
JOIN loan_expected AS e ON e.loan_id = l.loan_id
GROUP BY l.fy, l.sector_code, l.sector, l.band, l.band_label, l.facility, l.franchise, l.program_group;

-- Subsector drill-down: funding FY x sector x 3-digit NAICS subsector x size band x loan type.
DROP TABLE IF EXISTS SubsectorRisk;
CREATE TABLE SubsectorRisk AS
SELECT
    l.fy                         AS FundingFY,
    l.sector_code                AS SectorCode,
    l.sector                     AS Sector,
    l.subsector_code             AS SubsectorCode,
    COALESCE(n.subsector, 'NAICS ' || l.subsector_code) AS Subsector,
    l.band                       AS SizeOrder,
    l.band_label                 AS SizeBand,
    l.facility                   AS Facility,
    COUNT(*)                     AS LoanCount,
    SUM(l.amount_cents) / 100.0  AS ApprovedUSD,
    SUM(l.co36)                  AS Events36,
    SUM(l.gross36_cents) / 100.0 AS Gross36USD,
    SUM(e.exp_industry)          AS Expected36,
    SUM(e.exp_gross36_cents) / 100.0 AS ExpectedGross36USD
FROM loans AS l
JOIN loan_expected AS e ON e.loan_id = l.loan_id
LEFT JOIN ref_subsector AS n ON n.subsector_code = l.subsector_code
GROUP BY l.fy, l.sector_code, l.sector, l.subsector_code, n.subsector, l.band, l.band_label, l.facility;

-- State drill-down for the geography page: project state x funding FY x sector x size band x loan
-- type. ExpectedGeo36 uses the geography benchmark (funding FY x size band x loan type x sector), so
-- a state's ratio is not driven by its industry mix (findings section 8).
DROP TABLE IF EXISTS StateRisk;
CREATE TABLE StateRisk AS
SELECT
    l.state                      AS State,
    l.fy                         AS FundingFY,
    l.sector_code                AS SectorCode,
    l.band                       AS SizeOrder,
    l.facility                   AS Facility,
    COUNT(*)                     AS LoanCount,
    SUM(l.co36)                  AS Events36,
    SUM(e.exp_geography)         AS ExpectedGeo36,
    SUM(l.amount_cents) / 100.0  AS ApprovedUSD,
    SUM(l.gross36_cents) / 100.0 AS Gross36USD
FROM loans AS l
JOIN loan_expected AS e ON e.loan_id = l.loan_id
GROUP BY l.state, l.fy, l.sector_code, l.band, l.facility;

-- Monthly cumulative cohort curves: share of each cohort charged off by month m of loan life.
-- Each funding year runs to the month every one of its loans has reached by the
-- 2026-09-30 snapshot: (2026 - FY) x 12 months, from 144 for FY2014 down to 36 for FY2023.
DROP TABLE IF EXISTS CohortCurve;
CREATE TABLE CohortCurve AS
WITH RECURSIVE months(m) AS (
    SELECT 1
    UNION ALL
    SELECT m + 1 FROM months WHERE m < 144
),
cells AS (
    SELECT fy, sector_code, sector, band, band_label, facility, COUNT(*) AS loans
    FROM loans
    GROUP BY fy, sector_code, sector, band, band_label, facility
),
events AS (
    SELECT fy, sector_code, band, facility, chargeoff_month AS m, COUNT(*) AS n
    FROM loans
    WHERE chargeoff_month IS NOT NULL
    GROUP BY fy, sector_code, band, facility, chargeoff_month
),
grid AS (
    SELECT c.*, months.m
    FROM cells AS c
    JOIN months ON months.m <= (2026 - c.fy) * 12
)
SELECT
    g.fy          AS FundingFY,
    g.sector_code AS SectorCode,
    g.sector      AS Sector,
    g.band        AS SizeOrder,
    g.band_label  AS SizeBand,
    g.facility    AS Facility,
    g.m           AS MonthsSinceFunding,
    g.loans       AS LoanCount,
    SUM(COALESCE(e.n, 0)) OVER (
        PARTITION BY g.fy, g.sector_code, g.band, g.facility
        ORDER BY g.m
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    )             AS CumEvents
FROM grid AS g
LEFT JOIN events AS e
  ON e.fy = g.fy AND e.sector_code = g.sector_code AND e.band = g.band
 AND e.facility = g.facility AND e.m = g.m;
