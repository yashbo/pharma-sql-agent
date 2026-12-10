"""Build data/pharma.db (SQLite) from the public FDA and CMS files in raw/.

Sources (US government works, public domain):
- FDA Orange Book data files: products, patents, exclusivities
- FDA Paragraph IV patent certifications list
- CMS Medicare Part D spending by drug, 2011-2024

Run: python scripts/build_db.py
"""

import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw"
DB = ROOT / "data" / "pharma.db"


def iso(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, errors="coerce", format="mixed").dt.strftime("%Y-%m-%d")


def products() -> pd.DataFrame:
    df = pd.read_csv(RAW / "products.txt", sep="~", dtype=str).fillna("")
    form_route = df["DF;Route"].str.split(";", n=1, expand=True)
    return pd.DataFrame(
        {
            "appl_type": df["Appl_Type"].map({"N": "NDA", "A": "ANDA"}),
            "appl_no": df["Appl_No"],
            "product_no": df["Product_No"],
            "ingredient": df["Ingredient"],
            "trade_name": df["Trade_Name"],
            "dosage_form": form_route[0].str.strip(),
            "route": form_route[1].str.strip(),
            "strength": df["Strength"],
            "applicant": df["Applicant_Full_Name"],
            "te_code": df["TE_Code"].replace("", None),
            "approval_date": iso(df["Approval_Date"].replace("Approved Prior to Jan 1, 1982", "Jan 1, 1982")),
            "is_reference_listed_drug": (df["RLD"] == "Yes").astype(int),
            "is_reference_standard": (df["RS"] == "Yes").astype(int),
            "marketing_status": df["Type"].map({"RX": "Rx", "OTC": "OTC", "DISCN": "Discontinued"}),
        }
    )


def patents() -> pd.DataFrame:
    df = pd.read_csv(RAW / "patent.txt", sep="~", dtype=str).fillna("")
    return pd.DataFrame(
        {
            "appl_type": df["Appl_Type"].map({"N": "NDA", "A": "ANDA"}),
            "appl_no": df["Appl_No"],
            "product_no": df["Product_No"],
            "patent_no": df["Patent_No"],
            "expire_date": iso(df["Patent_Expire_Date_Text"]),
            "is_drug_substance": (df["Drug_Substance_Flag"] == "Y").astype(int),
            "is_drug_product": (df["Drug_Product_Flag"] == "Y").astype(int),
            "use_code": df["Patent_Use_Code"].replace("", None),
            "is_delist_requested": (df["Delist_Flag"] == "Y").astype(int),
        }
    )


def exclusivities() -> pd.DataFrame:
    df = pd.read_csv(RAW / "exclusivity.txt", sep="~", dtype=str).fillna("")
    return pd.DataFrame(
        {
            "appl_type": df["Appl_Type"].map({"N": "NDA", "A": "ANDA"}),
            "appl_no": df["Appl_No"],
            "product_no": df["Product_No"],
            "exclusivity_code": df["Exclusivity_Code"],
            "expire_date": iso(df["Exclusivity_Date"]),
        }
    )


def partd_spend() -> pd.DataFrame:
    df = pd.read_csv(RAW / "partd_spend.csv")
    return pd.DataFrame(
        {
            "brand_name": df["brand_key"].str.upper().str.strip(),
            "generic_name": df["molecule_key"].str.upper().str.strip(),
            "year": df["year"].astype(int),
            "total_spend_usd": df["spend"].round(2),
        }
    )


def paragraph_iv() -> pd.DataFrame:
    df = pd.read_excel(RAW / "paragraph_iv.xlsx", header=1, dtype=str)
    df.columns = [str(c).strip() for c in df.columns]
    rld = df["RLD/NDA"].fillna("").str.split("\n", n=1, expand=True)
    return pd.DataFrame(
        {
            "drug_name": df["DRUG NAME"].str.strip(),
            "dosage_form": df["DOSAGE FORM"].str.strip(),
            "strength": df["STRENGTH"].str.strip(),
            "reference_drug": rld[0].str.strip().str.upper(),
            "nda_no": rld[1].str.strip().str.zfill(6) if 1 in rld else None,
            "first_challenge_date": iso(df["DATE OF SUBMISSION"]),
            "andas_submitted": pd.to_numeric(df["NUMBER OF ANDAs SUBMITTED"], errors="coerce").astype("Int64"),
            "exclusivity_180_day_status": df["180-DAY STATUS"].str.strip(),
            "first_generic_approval_date": iso(df["DATE OF FIRST APPLICANTAPPROVAL"]),
            "first_generic_marketing_date": iso(df["DATE OF FIRST COMMERCIAL MARKETING BY FTF"]),
            "last_qualifying_patent_expiry": iso(df["EXPIRATION DATE OF LAST QUALIFYING PATENT"]),
        }
    ).dropna(subset=["drug_name"])


INDEXES = [
    "CREATE INDEX ix_products_appl ON products(appl_no)",
    "CREATE INDEX ix_products_ingredient ON products(ingredient)",
    "CREATE INDEX ix_products_trade ON products(trade_name)",
    "CREATE INDEX ix_patents_appl ON patents(appl_no)",
    "CREATE INDEX ix_excl_appl ON exclusivities(appl_no)",
    "CREATE INDEX ix_spend_brand ON partd_spend(brand_name, year)",
    "CREATE INDEX ix_piv_nda ON paragraph_iv(nda_no)",
]


def main() -> None:
    DB.parent.mkdir(exist_ok=True)
    DB.unlink(missing_ok=True)
    with sqlite3.connect(DB) as con:
        for name, frame in {
            "products": products(),
            "patents": patents(),
            "exclusivities": exclusivities(),
            "partd_spend": partd_spend(),
            "paragraph_iv": paragraph_iv(),
        }.items():
            frame.to_sql(name, con, index=False)
            print(f"{name}: {len(frame):,} rows")
        for stmt in INDEXES:
            con.execute(stmt)
    with sqlite3.connect(DB) as con:
        con.execute("VACUUM")
    print(f"wrote {DB} ({DB.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
