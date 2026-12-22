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

-- Three-digit NAICS subsectors present in the data. Loans span several NAICS editions,
-- so both pre-2022 and 2022 retail and information codes appear; 233 and 235 are NAICS 1997.
DROP TABLE IF EXISTS ref_subsector;
CREATE TABLE ref_subsector (
    subsector_code TEXT PRIMARY KEY,
    subsector      TEXT NOT NULL
);

INSERT INTO ref_subsector (subsector_code, subsector) VALUES
    ('111', 'Crop production'), ('112', 'Animal production and aquaculture'), ('113', 'Forestry and logging'),
    ('114', 'Fishing, hunting and trapping'), ('115', 'Support activities for agriculture and forestry'),
    ('211', 'Oil and gas extraction'), ('212', 'Mining (except oil and gas)'), ('213', 'Support activities for mining'),
    ('221', 'Utilities'),
    ('233', 'Building, developing and general contracting (NAICS 1997)'), ('235', 'Special trade contractors (NAICS 1997)'),
    ('236', 'Construction of buildings'), ('237', 'Heavy and civil engineering construction'), ('238', 'Specialty trade contractors'),
    ('311', 'Food manufacturing'), ('312', 'Beverage and tobacco product manufacturing'), ('313', 'Textile mills'),
    ('314', 'Textile product mills'), ('315', 'Apparel manufacturing'), ('316', 'Leather and allied product manufacturing'),
    ('321', 'Wood product manufacturing'), ('322', 'Paper manufacturing'), ('323', 'Printing and related support activities'),
    ('324', 'Petroleum and coal products manufacturing'), ('325', 'Chemical manufacturing'),
    ('326', 'Plastics and rubber products manufacturing'), ('327', 'Nonmetallic mineral product manufacturing'),
    ('331', 'Primary metal manufacturing'), ('332', 'Fabricated metal product manufacturing'), ('333', 'Machinery manufacturing'),
    ('334', 'Computer and electronic product manufacturing'), ('335', 'Electrical equipment, appliance and component manufacturing'),
    ('336', 'Transportation equipment manufacturing'), ('337', 'Furniture and related product manufacturing'),
    ('339', 'Miscellaneous manufacturing'),
    ('423', 'Merchant wholesalers, durable goods'), ('424', 'Merchant wholesalers, nondurable goods'),
    ('425', 'Wholesale trade agents and brokers'),
    ('441', 'Motor vehicle and parts dealers'), ('442', 'Furniture and home furnishings stores (pre-2022)'),
    ('443', 'Electronics and appliance stores (pre-2022)'), ('444', 'Building material and garden supply dealers'),
    ('445', 'Food and beverage stores'), ('446', 'Health and personal care stores (pre-2022)'), ('447', 'Gasoline stations (pre-2022)'),
    ('448', 'Clothing and accessories stores (pre-2022)'), ('449', 'Furniture, electronics and appliance retailers (2022)'),
    ('451', 'Sporting goods, hobby, music and book stores (pre-2022)'), ('452', 'General merchandise stores (pre-2022)'),
    ('453', 'Miscellaneous store retailers (pre-2022)'), ('454', 'Nonstore retailers (pre-2022)'),
    ('455', 'General merchandise retailers (2022)'), ('456', 'Health and personal care retailers (2022)'),
    ('457', 'Gasoline stations and fuel dealers (2022)'), ('458', 'Clothing, shoe and jewelry retailers (2022)'),
    ('459', 'Sporting goods, hobby, book and miscellaneous retailers (2022)'),
    ('481', 'Air transportation'), ('482', 'Rail transportation'), ('483', 'Water transportation'), ('484', 'Truck transportation'),
    ('485', 'Transit and ground passenger transportation'), ('486', 'Pipeline transportation'),
    ('487', 'Scenic and sightseeing transportation'), ('488', 'Support activities for transportation'), ('491', 'Postal service'),
    ('492', 'Couriers and messengers'), ('493', 'Warehousing and storage'),
    ('511', 'Publishing industries (pre-2022)'), ('512', 'Motion picture and sound recording'), ('513', 'Publishing industries (2022)'),
    ('515', 'Broadcasting (pre-2022)'), ('516', 'Broadcasting and content providers'), ('517', 'Telecommunications'),
    ('518', 'Data processing, hosting and related services'), ('519', 'Other information services'),
    ('521', 'Monetary authorities (central bank)'), ('522', 'Credit intermediation'), ('523', 'Securities and other financial investments'),
    ('524', 'Insurance carriers and related activities'), ('525', 'Funds, trusts and other financial vehicles'),
    ('531', 'Real estate'), ('532', 'Rental and leasing services'), ('533', 'Lessors of nonfinancial intangible assets'),
    ('541', 'Professional, scientific and technical services'), ('551', 'Management of companies and enterprises'),
    ('561', 'Administrative and support services'), ('562', 'Waste management and remediation services'),
    ('611', 'Educational services'),
    ('621', 'Ambulatory health care services'), ('622', 'Hospitals'), ('623', 'Nursing and residential care facilities'),
    ('624', 'Social assistance'),
    ('711', 'Performing arts and spectator sports'), ('712', 'Museums, historical sites and similar institutions'),
    ('713', 'Amusement, gambling and recreation'),
    ('721', 'Accommodation'), ('722', 'Food services and drinking places'),
    ('811', 'Repair and maintenance'), ('812', 'Personal and laundry services'),
    ('813', 'Religious, civic and professional organizations'), ('814', 'Private households'),
    ('921', 'General government support'), ('922', 'Justice, public order and safety'),
    ('923', 'Administration of human resource programs'), ('924', 'Administration of environmental programs'),
    ('925', 'Housing, urban planning and community development'), ('926', 'Administration of economic programs'),
    ('928', 'National security and international affairs');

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
