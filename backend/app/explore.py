import re, time, json, os, tempfile
from datetime import date, timedelta
from pathlib import Path
from functools import lru_cache
from sqlalchemy import (
    MetaData,
    Table,
    select,
    func,
    inspect,
    Numeric,
    Integer,
    Date,
    String,
    create_engine,
)
from .samples import root, industries, install
from .database import sql_preview
from .domain import Intent, dates_for
from .intent import PERIODS


@lru_cache(maxsize=12)
def demo(key):
    if key not in industries:
        raise ValueError("Unknown dataset")
    path = Path(".samples-domain-4") / (key + ".db")
    path.parent.mkdir(exist_ok=True)
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = f.name
        try:
            install(root / key, tmp)
            try:
                os.link(tmp, path)
            except FileExistsError:
                pass
        finally:
            Path(tmp).unlink(missing_ok=True)
    engine = create_engine(
        "sqlite:///file:" + path.resolve().as_posix() + "?mode=ro&uri=true"
    )

    engine.demo_readonly = True
    engine.historical_demo = True
    return engine


@lru_cache(maxsize=12)
def _demo_catalog(engine):
    return _reflect(engine, None)


def catalog(engine, scope=None):
    if scope is None and getattr(engine, "demo_readonly", False):
        return _demo_catalog(engine)
    return _reflect(engine, scope)


def _reflect(engine, scope):
    schema = "analytics" if engine.dialect.name == "postgresql" else None
    out = {}
    for name in inspect(engine).get_table_names(schema=schema):
        if scope is not None and name not in scope:
            continue
        if not re.fullmatch("[a-z][a-z0-9_]*", name):
            continue
        t = Table(
            name, MetaData(), schema=schema, autoload_with=engine, resolve_fks=False
        )
        fields = {
            c.name: str(c.type)
            for c in t.c
            if isinstance(c.type, (String, Integer, Numeric, Date))
            and (scope is None or c.name in scope[name])
            and re.fullmatch("[a-z][a-z0-9_]*", c.name)
            and not re.search(
                "password|token|secret|phone|email|ssn|address|credential", c.name
            )
        }
        if fields:
            out[name] = (t, fields)
    return out


def norm(x):
    return x.replace("_", " ")


def plan(question, tables, prior=None, metrics=None):
    q = " ".join(norm(question.lower()).strip(" ?.").split())
    if re.search(
        r";|--|/\*|\b(ignore|delete|update|drop|password|secret|insert|truncate|alter|grant|system|select|union|execute)\b",
        q,
    ):
        return {
            "status": "restricted",
            "answer": "Only approved analytics are permitted.",
        }

    q = re.sub(r"\b(?:in each|for each|broken down by|split by|grouped by)\b", "by", q)
    q = re.sub(
        r"\b(?:what are|what was|what were|can you|could you|tell me|list)\b", "", q
    )
    q = re.sub(r"\b(?:total number of|number of)\b", "count", q)
    q = re.sub(
        r"\b(?:were|are|have been) (completed|cancelled|canceled|pending|approved|declined)\b",
        r"\1",
        q,
    )
    q = re.sub(r"\bcanceled\b", "cancelled", q)
    q = re.sub(r"\b(?:during|over) the last\b", "last", q)
    if "net sales" in (metrics or {}):
        q = re.sub(r"\btotal sales\b", "sum amount sales", q)
    if "gross revenue" in (metrics or {}):
        q = re.sub(r"\btotal revenue\b", "gross revenue", q)
    q = re.sub(r"\b(?:are there|do we have|are recorded|have been recorded)\b", "", q)
    q = " ".join(q.split())

    def take(pattern):
        nonlocal q
        if not q.strip():
            return None
        m = re.search(r"\b(?:" + pattern + r")\b", q)
        if m:
            q = q[: m.start()] + " " + q[m.end() :]
        return m

    p = (
        dict(prior or {})
        if re.match(r"^(by |only |for |what about |same |instead |compare |now )", q)
        else {}
    )
    selected_metric = None
    for label, definition in sorted(
        (metrics or {}).items(), key=lambda pair: -len(pair[0])
    ):
        if take(re.escape(label)):
            if p.get("table") and p["table"] != definition["table"]:
                raise ValueError("Start a new question to change tables.")
            p.update(definition)
            selected_metric = label
            break
    parent = None
    for name in sorted(tables, key=len, reverse=True):
        for field in tables[name][1]:
            if take("by " + norm(name) + " " + norm(field)):
                parent = (name, field)
                break
        if parent:
            break
    for name in sorted(tables, key=len, reverse=True):
        if take(norm(name) + r"(?! +id\b)"):
            if p.get("table") and p["table"] != name:
                raise ValueError("Conflicting metric and table")
            p["table"] = name
            break
    if p.get("table") not in tables:
        # Resolve an unqualified field only when exactly one table contains it.
        found = [
            name
            for name, (_, cols) in tables.items()
            if any(
                re.search(r"\b" + re.escape(norm(f)) + r"\b", q)
                for f in cols
                if f != "id" and not f.endswith("_id")
            )
        ]
        if len(found) == 1:
            p["table"] = found[0]
        elif len(tables) == 1:
            p["table"] = next(iter(tables))
        elif len(found) > 1 or re.fullmatch(r"(how many|count)( records| rows)?", q):
            options = found or list(tables)
            return dict(
                status="needs_clarification",
                question="Which table should I use?",
                choices=[norm(n) for n in options],
                append_table=True,
            )
        else:
            raise ValueError("Specify one available table.")
    t, fields = tables[p["table"]]
    if (
        prior
        and p.get("table") != prior.get("table")
        and re.match(
            r"^(by |only |for |what about |same |instead |now )", question.lower()
        )
    ):
        raise ValueError("Start a new question to change tables.")
    if take("compare"):
        p["compare"] = True
    if take("previous period"):
        p["compare"] = True
    span = take(
        r"(?:from|between) (\d{4}-\d{2}-\d{2}) (?:to|and|through) (\d{4}-\d{2}-\d{2})"
    )
    if span:
        first = date.fromisoformat(span[1])
        last = date.fromisoformat(span[2])
        if first > last or last == date.max:
            raise ValueError("Invalid date range.")
        p.update(period="custom", start=str(first), end=str(last + timedelta(days=1)))
    year = take(r"(?:in|for|during) (20\d\d)")
    if year:
        if span:
            raise ValueError("Choose one period.")
        p.update(
            period="custom",
            start=year[1] + "-01-01",
            end=str(int(year[1]) + 1) + "-01-01",
        )
    for phrase, period in PERIODS.items():
        if take(phrase):
            if year or span:
                raise ValueError("Choose one period.")
            p.pop("start", None)
            p.pop("end", None)
            p["period"] = period
            break
    rank = take(r"(top|bottom) +([1-9][0-9]{0,2})")
    if rank:
        p.update(limit=int(rank[2]), direction=rank[1])
    if (
        not selected_metric
        and p.get("op")
        and re.search(
            r"\b(how many|count|sum|average|mean|minimum|maximum|missing|total)\b", q
        )
    ):
        p.pop("denominator", None)
    if selected_metric and re.search(
        r"\b(how many|count|sum|average|mean|minimum|maximum|missing)\b", q
    ):
        raise ValueError("The aggregate conflicts with the selected measure.")
    if selected_metric and p.get("op") == "sum":
        take("total")
    if take("how many|number of|count"):
        p.update(op="count", column=None)
    else:
        op = take("sum|total|average|mean|avg|minimum|maximum|min|max|missing")
        if op:
            p.update(
                op={
                    "average": "avg",
                    "mean": "avg",
                    "total": "sum",
                    "minimum": "min",
                    "maximum": "max",
                }.get(op[0], op[0]),
                column=None,
            )
    if parent:
        p.update(parent=parent[0], group=parent[1])
    grouped = bool(parent)
    filtered = False
    if "status" in fields and not re.search(r"\b(?:where|only|for|with) +status\b", q):
        state = take("completed|cancelled|pending|approved|declined|active|withdrawn")
        if state:
            p.pop("comparison_op", None)
            p.update(filter="status", value=state[0])
            filtered = True
    if "region" in fields:
        area = take(
            r"(?:in|from|for|only) (?:the )?(north|south|east|west)(?: region)?"
        )
        if area:
            if filtered:
                raise ValueError("Choose one filter")
            p.pop("comparison_op", None)
            p.update(filter="region", value=area[1])
            filtered = True
    for field in sorted(fields, key=len, reverse=True):
        word = norm(field)
        if take("(?:by|per|grouped by) +" + word):
            if grouped:
                raise ValueError("Choose one grouping")
            grouped = True
            p.pop("parent", None)
            p["group"] = field
        if isinstance(t.c[field].type, String):
            match = take(
                "(?:where |for |only |with )"
                + word
                + r"(?: +(?:is +|equals +)?| *= *)([a-z0-9]+)"
            )
            if match:
                if filtered:
                    raise ValueError("Choose one filter")
                filtered = True
                p.pop("comparison_op", None)
                p.update(filter=field, value=match[1])
        if isinstance(t.c[field].type, (Integer, Numeric)):
            numeric = take(
                r"(?:where |with |for )"
                + word
                + r" *(above|over|below|under|greater than|less than|>=|<=|>|<|=) *(-?[0-9]+(?:[.][0-9]+)?)"
            )
            if numeric:
                if filtered:
                    raise ValueError("Choose one filter")
                filtered = True
                p.update(
                    filter=field, value=float(numeric[2]), comparison_op=numeric[1]
                )
    if p.get("op") != "count" and not p.get("column"):
        for field in sorted(fields, key=len, reverse=True):
            if take(norm(field)):
                p["column"] = field
                break
    rest = re.sub(
        r"\b(please|what about|what is|show|give|me|find|get|calculate|the|of|for|only|in|same|now|instead|from|all|records|rows|events|against|versus|to|with)\b",
        "",
        q,
    ).strip()
    if rest:
        raise ValueError("Unsupported or conflicting terms: " + rest[:100])
    nums = [
        k
        for k in fields
        if isinstance(t.c[k].type, (Integer, Numeric))
        and k != "id"
        and not k.endswith("_id")
    ]
    if p.get("limit") and not p.get("group"):
        raise ValueError("A ranking needs a grouping field.")
    if not p.get("op") or (p["op"] != "count" and not p.get("column")):
        # Keep filters, grouping, joins and date bounds when resolving a choice.
        choices = ["Count"] + [
            op + " " + norm(k) for k in nums for op in ["Sum", "Average", "Missing"]
        ]
        if p.get("op") in ("sum", "avg", "min", "max", "missing"):
            title = {
                "sum": "Sum",
                "avg": "Average",
                "max": "Maximum",
                "min": "Minimum",
                "missing": "Missing",
            }[p["op"]]
            choices = [title + " " + norm(k) for k in nums]
            if not choices:
                raise ValueError("This table has no numeric measures.")
        if p.get("column") in nums:
            choices = [x for x in choices if x.partition(" ")[2] == norm(p["column"])]
        return {
            "status": "needs_clarification",
            "question": "Which measure should I use for " + norm(p["table"]) + "?",
            "choices": choices,
            "partial": {
                key: value
                for key, value in p.items()
                if key not in ("op", "column", "denominator")
            },
        }
    return p


def run(
    engine, tables, p, settings, today, lease=None, *, preview_only=False, minimum=1
):
    if "status" in p:
        return p
    started = time.monotonic()
    t, fields = tables[p["table"]]

    def column(key):
        if key not in fields:
            raise ValueError("Column unavailable")
        return t.c[key]

    op = p["op"]
    if op == "count":
        value = func.count()
    else:
        c = column(p["column"])
        if op == "missing":
            value = func.count() - func.count(c)
        elif op == "percent":
            value = 100.0 * func.avg(c)
        elif op == "ratio":
            value = (
                100.0 * func.sum(c) / func.nullif(func.sum(column(p["denominator"])), 0)
            )
        elif isinstance(c.type, (Numeric, Integer)):
            value = {
                "sum": func.sum,
                "avg": func.avg,
                "min": func.min,
                "max": func.max,
            }[op](c)
        else:
            raise ValueError("Select a numeric measure.")
    source = t
    if p.get("parent"):
        name = p["parent"]
        if name == t.name or name not in tables:
            raise ValueError("Invalid relationship")
        other, allowed = tables[name]
        pk = list(other.primary_key)
        if len(pk) != 1 or pk[0].name not in allowed or p["group"] not in allowed:
            raise ValueError("Relationship requires an approved unique key")
        links = [
            fk
            for fk in t.foreign_keys
            if fk.parent.name in fields
            and len(fk.constraint.elements) == 1
            and fk.target_fullname
            in {other.fullname + "." + pk[0].name, name + "." + pk[0].name}
        ]
        if len(links) != 1:
            raise ValueError("No unambiguous many-to-one relationship")
        source = t.outerjoin(other, links[0].parent == pk[0])
        group = other.c[p["group"]]
    else:
        group = column(p["group"]) if p.get("group") else None
    stmt = select(
        *([group] if group is not None else []), value.label("metric_value")
    ).select_from(source)
    if group is not None:
        stmt = stmt.group_by(group)
        if p.get("limit"):
            stmt = stmt.order_by(
                (value.desc() if p["direction"] == "top" else value.asc()).nulls_last(),
                group,
            )
        else:
            stmt = stmt.order_by(group)
    if p.get("filter"):
        field = column(p["filter"])
        v = p["value"]
        if isinstance(v, (int, float)):
            op_name = p.get("comparison_op", "=")
            condition = {
                ">": field > v,
                "above": field > v,
                "over": field > v,
                "greater than": field > v,
                "<": field < v,
                "below": field < v,
                "under": field < v,
                "less than": field < v,
                ">=": field >= v,
                "<=": field <= v,
                "=": field == v,
            }[op_name]
        else:
            condition = func.lower(field) == v
        stmt = stmt.where(condition)
    dates = [column(k) for k in fields if isinstance(column(k).type, Date)]
    start, end = dates_for(
        Intent(
            period=p.get("period", "all_time"), start=p.get("start"), end=p.get("end")
        ),
        today,
    )
    if (start or p.get("compare")) and len(dates) != 1:
        raise ValueError("Exactly one date field required.")
    if p.get("compare") and not start:
        raise ValueError("Specify a bounded comparison period.")
    if not start and len(dates) == 1 and getattr(engine, "historical_demo", False):
        stmt = stmt.where(dates[0] < today + timedelta(days=1))
    if minimum > 1:
        stmt = stmt.having(func.count() >= minimum)

    def compile_query(a, b):
        sql = stmt.where(dates[0] >= a, dates[0] < b) if a else stmt
        return sql.limit(
            min(p.get("limit", settings.max_rows + 1), settings.max_rows + 1)
        )

    if preview_only:
        sql, params = sql_preview(compile_query(start, end), engine.dialect)
        return dict(sql=sql, parameters=params, start=start, end_exclusive=end)
    with engine.begin() as db:
        if engine.dialect.name == "postgresql":
            db.exec_driver_sql(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
            )
            db.exec_driver_sql(
                f"SET LOCAL statement_timeout = {settings.query_timeout_ms}"
            )
        else:
            db.exec_driver_sql("PRAGMA query_only=ON")
            db.exec_driver_sql("BEGIN")
            db.connection.driver_connection.set_progress_handler(
                lambda: int(
                    (time.monotonic() - started) * 1000 > settings.query_timeout_ms
                ),
                1000,
            )

        def query(a, b):
            sql = compile_query(a, b)
            preview, params = sql_preview(sql, engine.dialect)
            result = db.execute(sql)
            rows = []
            size = 0
            truncated = False
            for row in result.mappings():
                obj = json.loads(json.dumps(dict(row), default=str))
                size += len(json.dumps(obj).encode())
                if size > settings.max_bytes or len(rows) >= settings.max_rows:
                    truncated = True
                    break
                rows.append(obj)
            return dict(
                rows=rows,
                columns=list(result.keys()),
                sql=preview,
                parameters=params,
                truncated=truncated,
                start=a,
                end_exclusive=b,
            )

        try:
            if lease:
                lease.bind(db)
            res = query(start, end)
            if p.get("compare"):
                res["previous"] = query(start - (end - start), start)
        finally:
            if lease:
                lease.bind(None)
            if engine.dialect.name == "sqlite":
                db.connection.driver_connection.set_progress_handler(None, 0)
    label = op.title() + " " + norm(p.get("column") or p["table"])
    answer = (
        str(len(res["rows"])) + " groups"
        if group is not None
        else str(res["rows"][0]["metric_value"])
        if res["rows"] and res["rows"][0]["metric_value"] is not None
        else "No value available"
    )
    return dict(
        **res,
        status="completed",
        intent=p,
        answer=label + " · " + answer,
        duration_ms=round(1000 * (time.monotonic() - started), 2),
    )
