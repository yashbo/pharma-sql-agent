import pytest

from app.db import MAX_ROWS, QueryError, run_query


def test_tables_have_data():
    for table in ["products", "patents", "exclusivities", "partd_spend", "paragraph_iv"]:
        assert run_query(f"SELECT COUNT(*) FROM {table}").rows[0][0] > 1000


def test_row_cap():
    result = run_query("SELECT * FROM products")
    assert len(result.rows) == MAX_ROWS and result.truncated


def test_engine_refuses_writes_even_without_guard():
    with pytest.raises(QueryError):
        run_query("DELETE FROM products")


def test_known_fact():
    rows = run_query("SELECT total_spend_usd FROM partd_spend WHERE brand_name = 'ELIQUIS' AND year = 2024").rows
    assert rows[0][0] > 1e10
