"""Static checks on model-written SQL before it touches the database."""

import sqlglot
from sqlglot import exp

ALLOWED_TABLES = {"products", "patents", "exclusivities", "partd_spend", "paragraph_iv"}
DEFAULT_LIMIT = 200


class UnsafeSQL(ValueError):
    pass


def check_sql(sql: str) -> str:
    """Return a safe, LIMITed version of `sql`, or raise UnsafeSQL explaining why not."""
    try:
        statements = [s for s in sqlglot.parse(sql, dialect="sqlite") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQL(f"could not parse SQL: {e}") from e
    if len(statements) != 1:
        raise UnsafeSQL("exactly one statement is allowed")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise UnsafeSQL("only SELECT queries are allowed")
    for node in tree.walk():
        if isinstance(node, (exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Drop, exp.Alter, exp.Command, exp.Pragma, exp.Attach)):
            raise UnsafeSQL(f"{node.key.upper()} is not allowed")
    cte_names = {cte.alias_or_name.lower() for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        name = table.name.lower()
        if name not in ALLOWED_TABLES and name not in cte_names:
            raise UnsafeSQL(f"unknown table: {table.name}")
    if isinstance(tree, exp.Select) and tree.args.get("limit") is None:
        tree = tree.limit(DEFAULT_LIMIT)
    return tree.sql(dialect="sqlite")
