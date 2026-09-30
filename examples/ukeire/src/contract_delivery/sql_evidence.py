from typing import NoReturn
from uuid import UUID

from psycopg import sql
from sqlglot import exp, parse

from contract_delivery.store import ROOT, target_schema

RULE_ID = "order-charge-match"
DELIVERY_TOKEN = "${DELIVERY_ID}"
SCHEMA_TOKEN = "${schema}"
EXAMPLE_LIMIT = 10
DELIVERY_BIND_MARKER = "__ukeire_delivery_id_parameter__"
EVALUATED_COLUMNS = {"order_key", "declared_total", "calculated_total", "missing_lines"}
VIOLATION_COLUMNS = EVALUATED_COLUMNS | {"discrepancy"}


def _reject(reason: str) -> NoReturn:
    raise ValueError(f"{RULE_ID}: {reason}")


def _selects(query: exp.Select, columns: set[str]) -> bool:
    return columns <= {item.alias_or_name for item in query.expressions} and all(
        not isinstance(item, exp.Star) and not (isinstance(item, exp.Column) and item.is_star)
        for item in query.expressions
    )


def _from_only(query: exp.Select, relation: str) -> bool:
    source = query.args.get("from_")
    return (
        isinstance(source, exp.From)
        and isinstance(source.this, exp.Table)
        and source.this.name == relation
        and not source.this.db
        and not source.this.catalog
        and len(source.expressions) == 0
    )


def reconciliation_ctes(query: str, *, require_placeholder: bool) -> tuple[exp.CTE, exp.CTE]:
    try:
        statements = parse(query, read="postgres")
    except Exception as error:
        _reject(f"invalid PostgreSQL SQL: {error}")
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        _reject("expected one SELECT statement")
    root = statements[0]
    if root.find(exp.Command, exp.DML, exp.DDL, exp.Drop, exp.Alter, exp.LoadData):
        _reject("data modifying or opaque SQL is not supported")
    with_clause = root.args.get("with_")
    if not isinstance(with_clause, exp.With) or with_clause.args.get("recursive"):
        _reject("expected nonrecursive evaluated and violations CTEs")
    ctes = with_clause.expressions
    if len(ctes) != 2:
        _reject("expected evaluated then violations CTEs")
    evaluated, violations = ctes
    if not isinstance(evaluated, exp.CTE) or not isinstance(violations, exp.CTE):
        _reject("expected evaluated then violations CTEs")
    if [evaluated.alias_or_name, violations.alias_or_name] != ["evaluated", "violations"]:
        _reject("expected evaluated then violations CTEs")
    if not isinstance(evaluated.this, exp.Select) or not isinstance(violations.this, exp.Select):
        _reject("both CTEs must be SELECT queries")
    if not _selects(evaluated.this, EVALUATED_COLUMNS):
        _reject("evaluated must project explicit order, total, and missing line columns")
    if not _selects(violations.this, VIOLATION_COLUMNS):
        _reject("violations must project explicit diagnostic columns")
    if any(cte.find(exp.Limit, exp.Offset, exp.TableSample) for cte in ctes):
        _reject("CTEs must not sample or limit rows")
    if not evaluated.this.args.get("where"):
        _reject("evaluated must scope a delivery")
    if not any(
        identifier.this == SCHEMA_TOKEN for identifier in evaluated.find_all(exp.Identifier)
    ):
        _reject("evaluated must reference ${schema}")
    if not _from_only(violations.this, "evaluated") or not violations.this.args.get("where"):
        _reject("violations must filter evaluated directly")
    if any(
        value
        for key, value in violations.this.args.items()
        if key not in {"expressions", "from_", "where"}
    ):
        _reject("violations cannot join, group, sort, or limit rows")
    if not _from_only(root, "violations") or len(root.expressions) != 1:
        _reject("final query must count violations only")
    count = root.expressions[0]
    if isinstance(count, exp.Alias):
        count = count.this
    if not isinstance(count, exp.Count) or not isinstance(count.this, exp.Star):
        _reject("final query must SELECT COUNT(*) FROM violations")
    if any(
        value for key, value in root.args.items() if key not in {"with_", "expressions", "from_"}
    ):
        _reject("final query cannot filter, group, sort, or limit violations")
    if require_placeholder and not any(
        literal.this == DELIVERY_TOKEN
        for literal in evaluated.this.args["where"].find_all(exp.Literal)
    ):
        _reject("evaluated must scope orders with ${DELIVERY_ID}")
    return evaluated, violations


def has_delivery_binding(query: str) -> bool:
    try:
        statements = parse(query, read="postgres")
    except Exception:
        return False
    return any(
        literal.this == DELIVERY_TOKEN
        for statement in statements
        if statement is not None
        for literal in statement.find_all(exp.Literal)
    )


def evidence_statement(query: str, delivery_id: UUID) -> sql.Composed:
    if DELIVERY_BIND_MARKER in query:
        _reject("reserved delivery bind marker in SQL")
    ctes = reconciliation_ctes(query, require_placeholder=False)
    copied = [cte.copy() for cte in ctes]
    scoped = False
    for cte in copied:
        for identifier in cte.find_all(exp.Identifier):
            if identifier.this == SCHEMA_TOKEN:
                identifier.set("this", target_schema())
                identifier.set("quoted", True)
    for literal in copied[0].find_all(exp.Literal):
        if literal.is_string and literal.this == str(delivery_id):
            literal.replace(exp.Var(this=DELIVERY_BIND_MARKER))
            scoped = True
    if not scoped:
        _reject("bound evaluated CTE lacks delivery identity")
    # Psycopg treats every percent sign as parameter syntax, including SQL operators and literals.
    rendered = [
        cte.sql(dialect="postgres")
        .replace("%", "%%")
        .replace(DELIVERY_BIND_MARKER, "%(delivery_id)s")
        for cte in copied
    ]
    return sql.SQL((ROOT / "sql/orders/reconciliation_evidence.sql").read_text()).format(
        evaluated=sql.SQL(rendered[0]),
        violations=sql.SQL(rendered[1]),
        example_limit=sql.Placeholder("example_limit"),
    )
