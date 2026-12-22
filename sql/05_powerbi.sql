-- 05_powerbi.sql
-- Dimension tables for the Power BI star schema, plus the data-quality table for the
-- methodology page. LoanRisk, CohortCurve and SubsectorRisk share these keys, so one
-- slicer filters every fact table.

DROP TABLE IF EXISTS DimFiscalYear;
CREATE TABLE DimFiscalYear AS
SELECT DISTINCT
    fy           AS FundingFY,
    'FY' || fy   AS FYLabel,
    date_era     AS DateEra
FROM loans;

DROP TABLE IF EXISTS DimSector;
CREATE TABLE DimSector AS
SELECT sector_code AS SectorCode, sector AS Sector, naics_title AS NaicsTitle
FROM ref_sector;

DROP TABLE IF EXISTS DimSizeBand;
CREATE TABLE DimSizeBand AS
SELECT band AS SizeOrder, label AS SizeBand
FROM ref_size_band;

DROP TABLE IF EXISTS DimLoanType;
CREATE TABLE DimLoanType AS
SELECT DISTINCT facility AS Facility FROM loans;

DROP TABLE IF EXISTS DimProgramGroup;
CREATE TABLE DimProgramGroup AS
SELECT DISTINCT program_group AS ProgramGroup, group_order AS GroupOrder
FROM ref_program_group;

DROP TABLE IF EXISTS DimFranchise;
CREATE TABLE DimFranchise AS
SELECT DISTINCT franchise AS FranchiseTag FROM loans;

DROP TABLE IF EXISTS DimSubsector;
CREATE TABLE DimSubsector AS
SELECT DISTINCT
    l.subsector_code                                     AS SubsectorCode,
    COALESCE(n.subsector, 'NAICS ' || l.subsector_code)  AS Subsector,
    l.sector_code                                        AS SectorCode
FROM loans AS l
LEFT JOIN ref_subsector AS n ON n.subsector_code = l.subsector_code;

-- How first-disbursement dates were recorded, by funding year, for every record with a
-- disbursement date on or before the snapshot (decision D-012).
DROP TABLE IF EXISTS DateConventions;
CREATE TABLE DateConventions AS
WITH dated AS (
    SELECT funded,
           CAST(SUBSTR(funded, 1, 4) AS INTEGER) + (SUBSTR(funded, 6, 2) >= '10') AS fy,
           SUBSTR(funded, 9, 2) = '01'                                         AS first_of_month,
           funded = DATE(funded, 'start of month', '+1 month', '-1 day')       AS month_end
    FROM screened
    WHERE funded IS NOT NULL AND funded <= cutoff
)
SELECT
    fy                                         AS FundingFY,
    COUNT(*)                                   AS DatedRecords,
    SUM(first_of_month)                        AS FirstOfMonth,
    SUM(month_end)                             AS MonthEnd,
    SUM(NOT first_of_month AND NOT month_end)  AS OtherDay
FROM dated
GROUP BY fy;
