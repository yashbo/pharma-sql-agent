"""Hand-written schema guide for the model. Column meanings matter more than types."""

SCHEMA_DOC = """\
SQLite database of public US drug data. Dates are ISO text 'YYYY-MM-DD' (compare as strings or with date()).
Today's date for "currently"/"still"/"upcoming" questions: use date('now').

TABLE products  -- FDA Orange Book: every approved drug product (one row per product strength)
  appl_type TEXT            -- 'NDA' (brand / innovator) or 'ANDA' (generic)
  appl_no TEXT              -- application number, 6 digits with leading zeros, e.g. '021436'
  product_no TEXT           -- product number within the application, e.g. '001'
  ingredient TEXT           -- active ingredient(s), UPPERCASE, e.g. 'APIXABAN'; combos joined with '; '
  trade_name TEXT           -- brand or label name, UPPERCASE, e.g. 'ELIQUIS'
  dosage_form TEXT          -- e.g. 'TABLET', 'INJECTABLE', 'CAPSULE'
  route TEXT                -- e.g. 'ORAL', 'INTRAVENOUS'
  strength TEXT             -- e.g. '5MG'
  applicant TEXT            -- company holding the application, UPPERCASE full name
  te_code TEXT              -- therapeutic equivalence code ('AB' = substitutable generic); NULL if none
  approval_date TEXT        -- ISO date ('1982-01-01' means approved before 1982)
  is_reference_listed_drug INTEGER  -- 1 if this is the RLD generics are compared against
  is_reference_standard INTEGER
  marketing_status TEXT     -- 'Rx', 'OTC' or 'Discontinued'

TABLE patents  -- patents listed in the Orange Book for NDA products
  appl_type, appl_no, product_no  -- join to products on (appl_no, product_no)
  patent_no TEXT
  expire_date TEXT          -- ISO date the patent expires
  is_drug_substance INTEGER -- 1 = covers the active compound itself
  is_drug_product INTEGER   -- 1 = covers the formulation/product
  use_code TEXT             -- method-of-use code like 'U-141'; NULL if not a use patent
  is_delist_requested INTEGER

TABLE exclusivities  -- FDA regulatory exclusivities for NDA products
  appl_type, appl_no, product_no  -- join to products on (appl_no, product_no)
  exclusivity_code TEXT     -- e.g. 'NCE' (new chemical entity), 'ODE-xxx' (orphan), 'PED' (pediatric), 'M-xxx', 'I-xxx', 'D-xxx'
  expire_date TEXT

TABLE partd_spend  -- CMS Medicare Part D total spending per brand per year, 2011-2024
  brand_name TEXT           -- UPPERCASE; usually matches products.trade_name, e.g. 'ELIQUIS'
  generic_name TEXT         -- UPPERCASE molecule name, e.g. 'APIXABAN' (generics have brand_name = generic_name)
  year INTEGER
  total_spend_usd REAL      -- total Medicare Part D spend in US dollars

TABLE paragraph_iv  -- FDA list of Paragraph IV patent challenges by generic makers
  drug_name TEXT            -- mixed case, e.g. 'Apixaban'
  dosage_form TEXT, strength TEXT
  reference_drug TEXT       -- brand being challenged, UPPERCASE, e.g. 'ELIQUIS'
  nda_no TEXT               -- NDA number, 6 digits, joins to products.appl_no
  first_challenge_date TEXT -- date the first Paragraph IV ANDA was submitted
  andas_submitted INTEGER   -- number of ANDAs with Paragraph IV certifications
  exclusivity_180_day_status TEXT  -- e.g. 'Eligible', 'Forfeited', 'Expired', 'Relinquished'
  first_generic_approval_date TEXT
  first_generic_marketing_date TEXT
  last_qualifying_patent_expiry TEXT

Matching tips:
- Brand names live in products.trade_name and partd_spend.brand_name (UPPERCASE). Use UPPER() or LIKE for user input.
- A "brand" product is appl_type = 'NDA'; a "generic" is appl_type = 'ANDA'.
- A brand "has a generic" if some ANDA product shares its ingredient (and usually dosage form / route).
- Patents/exclusivities are per product: use DISTINCT or MAX(expire_date) per appl_no to avoid double counting.
"""

FEW_SHOT = [
    {
        "question": "Which 5 drugs had the highest Medicare Part D spend in 2024?",
        "sql": "SELECT brand_name, generic_name, total_spend_usd FROM partd_spend WHERE year = 2024 ORDER BY total_spend_usd DESC LIMIT 5",
    },
    {
        "question": "When does the last patent on Eliquis expire?",
        "sql": "SELECT MAX(pt.expire_date) AS last_patent_expiry FROM patents pt JOIN products p ON p.appl_no = pt.appl_no AND p.product_no = pt.product_no WHERE p.trade_name = 'ELIQUIS'",
    },
    {
        "question": "How many generic versions of atorvastatin are approved?",
        "sql": "SELECT COUNT(DISTINCT appl_no) AS generic_applications FROM products WHERE appl_type = 'ANDA' AND ingredient = 'ATORVASTATIN CALCIUM' AND marketing_status != 'Discontinued'",
    },
]
