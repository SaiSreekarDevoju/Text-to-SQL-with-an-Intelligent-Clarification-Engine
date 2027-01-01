from datetime import date, timedelta
from decimal import Decimal
from sqlalchemy import (
    MetaData,
    Table,
    Column,
    Integer,
    String,
    Date,
    Numeric,
    Boolean,
    ForeignKey,
    select,
    func,
    case,
    distinct,
    extract,
    and_,
    exists,
    create_engine,
    text,
    bindparam,
)
from sqlalchemy.dialects import postgresql
from .domain import dates_for
from .catalog import DIMENSIONS

# Only explicitly declared, curated analytics objects can enter compiled statements.
meta = MetaData()
c = Table(
    "customers",
    meta,
    Column("customer_id", Integer, primary_key=True),
    Column("customer_name", String(120), nullable=False),
    Column("region", String(80), nullable=False),
    Column("segment", String(50)),
)
p = Table(
    "products",
    meta,
    Column("product_id", Integer, primary_key=True),
    Column("product_name", String(120), nullable=False),
    Column("category", String(80)),
    Column("unit_price", Numeric(14, 2)),
    Column("unit_cost", Numeric(14, 2)),
)
s = Table(
    "stores",
    meta,
    Column("store_id", Integer, primary_key=True),
    Column("store_name", String(100)),
    Column("region", String(80)),
)
e = Table(
    "employees",
    meta,
    Column("employee_id", Integer, primary_key=True),
    Column("employee_name", String(100)),
    Column("store_id", ForeignKey("stores.store_id")),
)
o = Table(
    "orders",
    meta,
    Column("order_id", Integer, primary_key=True),
    Column("customer_id", ForeignKey("customers.customer_id"), nullable=False),
    Column("store_id", ForeignKey("stores.store_id")),
    Column("order_date", Date, nullable=False, index=True),
    Column("status", String(30)),
    Column("gross_amount", Numeric(14, 2)),
    Column("net_amount", Numeric(14, 2)),
)
oi = Table(
    "order_items",
    meta,
    Column("item_id", Integer, primary_key=True),
    Column("order_id", ForeignKey("orders.order_id"), nullable=False, index=True),
    Column("product_id", ForeignKey("products.product_id"), nullable=False),
    Column("quantity", Integer),
    Column("line_amount", Numeric(14, 2)),
)
v = Table(
    "visits",
    meta,
    Column("visit_id", Integer, primary_key=True),
    Column("customer_id", ForeignKey("customers.customer_id"), index=True),
    Column("visit_date", Date, index=True),
    Column("is_valid", Boolean),
)
pa = Table(
    "payments",
    meta,
    Column("payment_id", Integer, primary_key=True),
    Column("order_id", ForeignKey("orders.order_id"), index=True),
    Column("payment_date", Date, index=True),
    Column("status", String(30)),
    Column("amount", Numeric(14, 2)),
)
r = Table(
    "returns",
    meta,
    Column("return_id", Integer, primary_key=True),
    Column("order_id", ForeignKey("orders.order_id"), index=True),
    Column("return_date", Date, index=True),
    Column("status", String(30)),
    Column("amount", Numeric(14, 2)),
)
inv = Table(
    "inventory",
    meta,
    Column("inventory_id", Integer, primary_key=True),
    Column("product_id", ForeignKey("products.product_id")),
    Column("store_id", ForeignKey("stores.store_id")),
    Column("quantity", Integer),
)


def make_engine(url):
    args = (
        {"check_same_thread": False}
        if url.startswith("sqlite")
        else {"connect_timeout": 5}
    )
    return create_engine(url, pool_pre_ping=True, connect_args=args)


def period_where(col, start, end):
    return [col >= start, col < end] if start is not None else []


def compile_plan(i, metrics, today, max_rows=1000, window=None):
    if (
        i.kind not in ("ranking", "aggregate", "trend", "lookup", "comparison")
        or not i.metric
    ):
        raise ValueError("Unresolved or unsupported intent")
    if i.metric not in metrics and i.metric not in (
        "never_orders",
        "repeat_no_orders",
        "high_value_orders",
    ):
        raise ValueError("Unknown or unresolved metric")
    if i.kind == "comparison" and i.period == "all_time":
        raise ValueError("Choose a bounded comparison period")
    start, end = window or dates_for(i, today)
    filters = i.filters
    if not start and i.kind == "lookup":
        start, end = date.min, today + timedelta(days=1)
    if i.metric in ("never_orders", "repeat_no_orders", "high_value_orders"):
        if i.kind != "lookup":
            raise ValueError("Unsupported special query")
        if i.metric == "never_orders":
            stmt = select(c.c.customer_id, c.c.customer_name).where(
                ~exists(
                    select(o.c.order_id)
                    .select_from(o)
                    .where(
                        o.c.customer_id == c.c.customer_id,
                        *period_where(o.c.order_date, start, end),
                    )
                )
            )
            allowed = {"region": c.c.region}
        elif i.metric == "repeat_no_orders":
            stmt = (
                select(
                    c.c.customer_id,
                    c.c.customer_name,
                    (func.count(v.c.visit_id) - 1).label("repeat_visits"),
                )
                .select_from(c.join(v))
                .where(
                    v.c.is_valid.is_(True),
                    *period_where(v.c.visit_date, start, end),
                    ~exists(
                        select(o.c.order_id)
                        .select_from(o)
                        .where(
                            o.c.customer_id == c.c.customer_id,
                            o.c.status == "completed",
                            *period_where(o.c.order_date, start, end),
                        )
                    ),
                )
                .group_by(c.c.customer_id, c.c.customer_name)
                .having(func.count(v.c.visit_id) > 1)
            )
            allowed = {"region": c.c.region}
        else:
            stmt = (
                select(o.c.order_id, c.c.customer_name, o.c.order_date, o.c.net_amount)
                .select_from(o.join(c))
                .where(*period_where(o.c.order_date, start, end))
            )
            allowed = {"region": c.c.region, "net_amount": o.c.net_amount}
        for f in filters:
            stmt = stmt.where(filter_expr(f, allowed))
        stmt = stmt.order_by(
            c.c.customer_id if i.metric != "high_value_orders" else o.c.order_id
        ).limit(min(i.limit or max_rows, max_rows))
        return stmt
    m = metrics[i.metric]
    t = meta.tables[m.table]
    source = t
    # The join graph only permits known many-to-one paths from the metric grain.
    d = i.dimension
    filter_fields = {f.field for f in filters}
    need_customer = d in ("customer", "region") or "region" in filter_fields
    need_product = d in ("product", "category") or "category" in filter_fields
    if t in (pa, r, oi):
        if t == oi or need_customer:
            source = source.join(o, t.c.order_id == o.c.order_id)
    if need_customer:
        if t == c:
            pass
        elif t in (v, o):
            source = source.join(c, t.c.customer_id == c.c.customer_id)
        elif t in (pa, r, oi):
            source = source.join(c, o.c.customer_id == c.c.customer_id)
        else:
            raise ValueError("Customer dimension unsupported")
    if need_product:
        if t in (oi, inv):
            source = source.join(p, t.c.product_id == p.c.product_id)
        elif t != p:
            raise ValueError("Product dimension unsupported")
    col = t.c[m.column]
    if m.aggregation == "sum":
        value = func.sum(col)
    elif m.aggregation == "avg":
        value = func.avg(col)
    elif m.aggregation == "count_distinct":
        value = func.count(distinct(col))
    elif m.aggregation == "repeat":
        if d != "customer":
            raise ValueError("Repeat visits requires customer grouping")
        value = func.count(distinct(col)) - 1
    else:
        raise ValueError("Unsupported aggregation")
    value = value.label("metric_value")
    groups = []
    labels = []
    date_col = (
        None
        if not m.date_field
        else (t.c[m.date_field] if m.date_field in t.c else o.c[m.date_field])
    )
    if d == "month":
        if date_col is None:
            raise ValueError("No historical date column")
        y = extract("year", date_col).label("year")
        mo = extract("month", date_col).label("month")
        groups = [y, mo]
        labels = groups
    elif d in DIMENSIONS:
        dt, dc = DIMENSIONS[d]
        tab = meta.tables[dt]
        lab = tab.c[dc]
        groups = [lab]
        labels = [lab.label(d)]
        if d in ("customer", "product"):
            key = tab.c[d + "_id"]
            groups = [key, lab]
            labels = [key, lab.label(d)]
    elif d is not None:
        raise ValueError("Unsupported dimension")
    stmt = select(*labels, value).select_from(source)
    if m.status_field:
        status = t.c[m.status_field] if m.status_field in t.c else o.c[m.status_field]
        stmt = stmt.where(
            status.is_(True) if m.status_value == "true" else status == m.status_value
        )
    if start is None and date_col is not None:
        stmt = stmt.where(date_col <= today)
    if start is not None:
        if date_col is None:
            raise ValueError("No historical date column")
        stmt = stmt.where(*period_where(date_col, start, end))
    allowed = {}
    if need_customer:
        allowed["region"] = c.c.region
    if need_product:
        allowed["category"] = p.c.category
    if t == o:
        allowed["net_amount"] = o.c.net_amount
    for f in filters:
        stmt = stmt.where(filter_expr(f, allowed))
    if groups:
        stmt = stmt.group_by(*groups)
    if m.aggregation == "repeat":
        stmt = stmt.having(func.count(distinct(col)) > 1)
    if i.kind == "ranking":
        stmt = stmt.order_by(
            value.desc() if i.direction == "desc" else value.asc(), *groups
        )
    elif groups:
        stmt = stmt.order_by(*groups)
    return stmt.limit(min(i.limit or max_rows, max_rows))


def filter_expr(f, allowed):
    if f.field not in allowed:
        raise ValueError("Unsupported or unauthorized filter: " + f.field)
    col = allowed[f.field]
    val = f.value
    if f.field == "net_amount":
        if isinstance(val, list):
            raise ValueError("Numeric filter required")
        val = Decimal(str(val))
        if not val.is_finite():
            raise ValueError("Invalid number")
    elif f.op != "in" and not isinstance(val, str):
        raise ValueError("Text filter required")
    if f.op == "in":
        if not isinstance(val, list) or len(val) > 100:
            raise ValueError("Invalid list filter")
        return col.in_(val)
    return {
        "eq": lambda: col == val,
        "gt": lambda: col > val,
        "gte": lambda: col >= val,
        "lt": lambda: col < val,
        "lte": lambda: col <= val,
    }[f.op]()


def validate_statement(stmt):
    from sqlalchemy.sql.selectable import Select
    from sqlalchemy.sql import visitors
    from sqlalchemy.sql.elements import TextClause, ColumnClause

    if not isinstance(stmt, Select):
        raise ValueError("Only compiled SELECT statements allowed")
    for node in visitors.iterate(stmt):
        if isinstance(node, TextClause):
            raise ValueError("Raw SQL is prohibited")
        if isinstance(node, Table) and node not in meta.tables.values():
            raise ValueError("Unknown table")
        if isinstance(node, ColumnClause) and getattr(node, "is_literal", False):
            raise ValueError("Literal SQL prohibited")
    return stmt


def sql_preview(stmt, dialect=None):
    compiled = stmt.compile(
        dialect=dialect or postgresql.dialect(paramstyle="named"),
        compile_kwargs={"render_postcompile": True},
    )
    return str(compiled), {
        k: str(v) if isinstance(v, (date, Decimal)) else v
        for k, v in compiled.params.items()
    }


def execute(engine, stmt, settings, previous=None):
    validate_statement(stmt)
    with engine.connect() as conn, conn.begin():
        if engine.dialect.name == "postgresql":
            conn.exec_driver_sql(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
            )
            conn.execute(
                text("SELECT set_config('statement_timeout', :v, true)"),
                {"v": str(settings.query_timeout_ms)},
            )
            conn.exec_driver_sql("SET LOCAL lock_timeout = '1000ms'")
            conn.exec_driver_sql("SET LOCAL search_path = pg_catalog, analytics")
        else:
            conn.exec_driver_sql("BEGIN")
        current = fetch(conn, stmt, settings)
        return (
            (current, fetch(conn, validate_statement(previous), settings))
            if previous is not None
            else current
        )


def fetch(conn, stmt, settings):
    result = conn.execute(stmt)
    cols = list(result.keys())
    rows = []
    size = 0
    truncated = False
    import json

    for row in result.mappings():
        if len(rows) >= settings.max_rows:
            truncated = True
            break
        item = {
            k: (str(val) if isinstance(val, (date, Decimal)) else val)
            for k, val in row.items()
        }
        size += len(json.dumps(item, ensure_ascii=False).encode())
        if size > settings.max_bytes:
            truncated = True
            break
        rows.append(item)
    return cols, rows, truncated


def earlier_window(i, start, end):
    if not start or not end:
        raise ValueError("Choose a bounded comparison period")
    if i.comparison == "previous_year":

        def shift(d):
            try:
                return d.replace(year=d.year - 1)
            except ValueError:
                return d.replace(year=d.year - 1, day=28)

        return shift(start), shift(end)
    if not start or not end:
        raise ValueError("Choose a bounded comparison period")
    return start - (end - start), start
