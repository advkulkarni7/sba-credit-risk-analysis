-- 00_reference.sql
-- Reference tables used by the rest of the pipeline.

-- Program groups for benchmarks (decision D-014). Keys are the published ProcessingMethod
-- values after trimming and collapsing double spaces (see 01_screen.sql).
DROP TABLE IF EXISTS ref_program_group;
CREATE TABLE ref_program_group (
    processing_method TEXT PRIMARY KEY,
    program_group     TEXT    NOT NULL,
    group_order       INTEGER NOT NULL
);

INSERT INTO ref_program_group (processing_method, program_group, group_order) VALUES
    ('SBA Express Program',                       'SBA Express',               1),
    ('SBA Express Bridge Loan',                   'SBA Express',               1),
    ('Preferred Lenders Program',                 'Preferred Lenders',         2),
    ('PLP MARC',                                  'Preferred Lenders',         2),
    ('7a General',                                'Other standard 7(a)',       3),
    ('Certified Lenders Program',                 'Other standard 7(a)',       3),
    ('MARC 7a General',                           'Other standard 7(a)',       3),
    ('Small Loan Advantage Initiative',           'Small-loan and mission',    4),
    ('Community Advantage Initiative',            'Small-loan and mission',    4),
    ('Community Advantage Recovery Loan',         'Small-loan and mission',    4),
    ('Community Advantage International Trade',   'Small-loan and mission',    4),
    ('Community Advantage RLOC',                  'Small-loan and mission',    4),
    ('Rural Loan Initiative',                     'Small-loan and mission',    4),
    ('Patriot Express Loans',                     'Small-loan and mission',    4),
    ('Community Express',                         'Small-loan and mission',    4),
    ('Gulf Opportunity Pilot Loan Program',       'Small-loan and mission',    4),
    ('Working Capital CAPLine',                   'Working capital and trade', 5),
    ('Contract CAPLine',                          'Working capital and trade', 5),
    ('Seasonal CAPLine',                          'Working capital and trade', 5),
    ('Builders CAPLine',                          'Working capital and trade', 5),
    ('Small Asset Base Line of Credit (CAPLine)', 'Working capital and trade', 5),
    ('7(a) WCP',                                  'Working capital and trade', 5),
    ('Preferred Lenders with WCP',                'Working capital and trade', 5),
    ('7a with EWCP',                              'Working capital and trade', 5),
    ('Preferred Lenders with EWCP',               'Working capital and trade', 5),
    ('Certified Lenders Program with EWCP',       'Working capital and trade', 5),
    ('International Trade Loans',                 'Working capital and trade', 5),
    ('Export Express',                            'Working capital and trade', 5),
    ('Export Import Harmonization (EXIM)',        'Working capital and trade', 5),
    ('Dealer Floor Plan Loans',                   'Working capital and trade', 5);

-- NAICS sectors (first two digits). Manufacturing, retail and transportation span
-- several two-digit codes.
DROP TABLE IF EXISTS ref_sector;
CREATE TABLE ref_sector (
    sector_code TEXT PRIMARY KEY,
    sector      TEXT NOT NULL,   -- short name used in charts
    naics_title TEXT NOT NULL    -- official NAICS sector title
);

INSERT INTO ref_sector (sector_code, sector, naics_title) VALUES
    ('11',    'Agriculture',                         'Agriculture, Forestry, Fishing and Hunting'),
    ('21',    'Mining, oil and gas',                 'Mining, Quarrying, and Oil and Gas Extraction'),
    ('22',    'Utilities',                           'Utilities'),
    ('23',    'Construction',                        'Construction'),
    ('31-33', 'Manufacturing',                       'Manufacturing'),
    ('42',    'Wholesale trade',                     'Wholesale Trade'),
    ('44-45', 'Retail trade',                        'Retail Trade'),
    ('48-49', 'Transportation and warehousing',      'Transportation and Warehousing'),
    ('51',    'Information',                         'Information'),
    ('52',    'Finance and insurance',               'Finance and Insurance'),
    ('53',    'Real estate and rental',              'Real Estate and Rental and Leasing'),
    ('54',    'Professional and technical services', 'Professional, Scientific, and Technical Services'),
    ('55',    'Management of companies',             'Management of Companies and Enterprises'),
    ('56',    'Administrative and waste services',   'Administrative and Support and Waste Management and Remediation Services'),
    ('61',    'Educational services',                'Educational Services'),
    ('62',    'Health care and social assistance',   'Health Care and Social Assistance'),
    ('71',    'Arts and entertainment',              'Arts, Entertainment, and Recreation'),
    ('72',    'Accommodation and food services',     'Accommodation and Food Services'),
    ('81',    'Other services',                      'Other Services (except Public Administration)'),
    ('92',    'Public administration',               'Public Administration');

-- Approved-amount size bands. Upper bounds are inclusive and in cents, so a loan of
-- exactly $50,000.00 belongs to band 1.
DROP TABLE IF EXISTS ref_size_band;
CREATE TABLE ref_size_band (
    band        INTEGER PRIMARY KEY,
    label       TEXT NOT NULL,
    upper_cents INTEGER            -- NULL for the open-ended top band
);

INSERT INTO ref_size_band (band, label, upper_cents) VALUES
    (1, 'Up to $50K',     5000000),
    (2, '$50K to $150K',  15000000),
    (3, '$150K to $350K', 35000000),
    (4, '$350K to $1M',   100000000),
    (5, 'Above $1M',      NULL);
