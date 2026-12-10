import pytest

from app.sql_guard import UnsafeSQL, check_sql


def test_adds_limit():
    assert check_sql("SELECT * FROM products").upper().endswith("LIMIT 200")


def test_keeps_existing_limit():
    assert check_sql("SELECT * FROM products LIMIT 5").upper().endswith("LIMIT 5")


def test_allows_cte_and_join():
    sql = "WITH s AS (SELECT * FROM partd_spend) SELECT p.trade_name FROM products p JOIN s ON s.brand_name = p.trade_name"
    assert "products" in check_sql(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM products",
        "DROP TABLE products",
        "UPDATE products SET trade_name = 'x'",
        "INSERT INTO products VALUES (1)",
        "SELECT 1; DROP TABLE products",
        "PRAGMA table_info(products)",
        "ATTACH DATABASE 'x.db' AS x",
        "SELECT * FROM sqlite_master",
        "SELECT * FROM users",
        "not even sql (",
    ],
)
def test_rejects_unsafe(sql):
    with pytest.raises(UnsafeSQL):
        check_sql(sql)
