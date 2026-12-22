-- 03_benchmarks.sql
-- Peer benchmarks (decision D-006). The variable under study is never part of its own
-- benchmark, so each comparison gets its own cells.

-- Industry benchmark: funding FY x size band x loan type (100 cells).
DROP TABLE IF EXISTS bench_industry;
CREATE TABLE bench_industry AS
SELECT fy, band, facility,
       COUNT(*)                   AS loans,
       SUM(co36)                  AS events,
       1.0 * SUM(co36) / COUNT(*) AS rate
FROM loans
GROUP BY fy, band, facility;

-- The same cells split by sector. Used for the benchmark that leaves a sector out of its own
-- peer cells, and as the geography benchmark (funding FY x size band x loan type x sector).
DROP TABLE IF EXISTS bench_industry_sector;
CREATE TABLE bench_industry_sector AS
SELECT fy, band, facility, sector_code,
       COUNT(*)                   AS loans,
       SUM(co36)                  AS events,
       1.0 * SUM(co36) / COUNT(*) AS rate
FROM loans
GROUP BY fy, band, facility, sector_code;

-- Expected 36-month charge-off probability of each loan under each benchmark.
-- Summing these over any group of loans gives that group's expected number of events.
DROP TABLE IF EXISTS loan_expected;
CREATE TABLE loan_expected AS
SELECT
    l.loan_id,
    b.rate AS exp_industry,
    CASE WHEN b.loans > s.loans
         THEN 1.0 * (b.events - s.events) / (b.loans - s.loans) END AS exp_industry_excl_sector,
    s.rate AS exp_geography
FROM loans AS l
JOIN bench_industry AS b
  ON b.fy = l.fy AND b.band = l.band AND b.facility = l.facility
JOIN bench_industry_sector AS s
  ON s.fy = l.fy AND s.band = l.band AND s.facility = l.facility AND s.sector_code = l.sector_code;

CREATE UNIQUE INDEX ix_loan_expected_loan_id ON loan_expected (loan_id);

-- Cells for direct standardization: funding FY x size band x loan type x program group.
-- Revolving vs term compares loan types within FY x band x program group;
-- loan size compares bands within FY x loan type x program group.
DROP TABLE IF EXISTS bench_cells;
CREATE TABLE bench_cells AS
SELECT fy, band, facility, program_group,
       COUNT(*)                               AS loans,
       SUM(co12)                              AS events12,
       SUM(co24)                              AS events24,
       SUM(co36)                              AS events36,
       SUM(has48)                             AS loans48,
       SUM(CASE WHEN has48 THEN co48 ELSE 0 END) AS events48
FROM loans
GROUP BY fy, band, facility, program_group;
