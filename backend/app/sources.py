"""Workspace-owned encrypted CSV snapshots and operator-registered live databases."""

import csv, io, re, time
from datetime import date
from functools import lru_cache
from fastapi import HTTPException, Depends
from sqlalchemy import (
    Table,
    Column,
    String,
    Float,
    Integer,
    Text,
    Date,
    MetaData,
    select,
    create_engine,
)
from sqlalchemy.engine import make_url
from sqlalchemy.pool import QueuePool
from pydantic import Field
from .domain import Strict
from .store import m, uid


imports = Table(
    "source_snapshots",
    m,
    Column("id", String(60), primary_key=True),
    Column("workspace", String(64)),
    Column("name", String(60)),
    Column("created", Float),
    Column("records", Integer),
    Column("payload", Text),
)


class Upload(Strict):
    table: str = Field(min_length=2, max_length=48)
    csv_text: str = Field(min_length=3, max_length=1500000)


def identifier(text):
    name = re.sub("[^a-z0-9]+", "_", text.lower()).strip("_")
    if not re.fullmatch("[a-z][a-z0-9_]{0,47}", name) or name.startswith("sqlite_"):
        raise ValueError("Use short column names starting with letters.")
    if re.search("password|token|secret|phone|email|ssn|address|credential", name):
        raise ValueError("Remove sensitive columns before uploading.")
    return name


def kind(values):
    data = [x for x in values if x is not None]
    if not data:
        return "text"
    if all(re.fullmatch(r"-?(0|[1-9][0-9]{0,17})", x) for x in data):
        return "integer"
    if all(re.fullmatch(r"-?(0|[1-9][0-9]{0,13})([.][0-9]{1,8})?", x) for x in data):
        return "number"
    if all(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", x) for x in data):
        for x in data:
            date.fromisoformat(x)
        return "date"
    return "text"


def parse(body):
    table = identifier(body.table)
    reader = csv.reader(io.StringIO(body.csv_text.lstrip("\ufeff")), strict=True)
    cols = [identifier(x) for x in next(reader, [])]
    if len(set(cols)) != len(cols) or not 1 <= len(cols) <= 60:
        raise ValueError("Use 1 to 60 unique column headings.")
    rows = []
    for line, row in enumerate(reader, 2):
        if not row:
            continue
        if len(row) != len(cols) or any(len(v) > 2048 or "\x00" in v for v in row):
            raise ValueError(f"Check the columns and cell lengths in row {line}.")
        rows.append([x.strip() or None for x in row])
        if len(rows) > 20000:
            raise ValueError("Limit each upload to 20,000 rows.")
    if not rows:
        raise ValueError("No records found.")
    types = {name: kind(values) for name, values in zip(cols, zip(*rows))}
    return table, dict(types=types, rows=rows)


@lru_cache(maxsize=24)
def materialize(store, workspace, key):
    row = store.one(imports, imports.c.workspace == workspace, imports.c.id == key)
    if not row:
        raise HTTPException(403, "Source unavailable")
    data = store.unseal(row["payload"])
    engine = create_engine(
        "sqlite:///file:" + uid() + "?mode=memory&cache=shared&uri=true",
        poolclass=QueuePool,
        connect_args={"check_same_thread": False},
    )
    types = {"integer": Integer, "text": Text, "number": Float, "date": Date}
    t = Table(
        row["name"],
        MetaData(),
        *[Column(k, types[v]) for k, v in data["types"].items()],
    )
    t.create(engine)
    with engine.begin() as db:
        db.exec_driver_sql(
            "INSERT INTO "
            + engine.dialect.identifier_preparer.quote(t.name)
            + " VALUES ("
            + ",".join("?" for _ in t.columns)
            + ")",
            [tuple(r) for r in data["rows"]],
        )
        db.exec_driver_sql("PRAGMA query_only=ON")
    engine.demo_readonly = True
    return engine


@lru_cache(maxsize=16)
def live_engine(workspace, url):
    u = make_url(url)
    if u.get_backend_name() == "sqlite":
        from pathlib import Path

        path = Path(u.database).resolve(strict=True)
        if not path.is_file():
            raise ValueError()
        return create_engine("sqlite:///" + path.as_uri() + "?mode=ro&uri=true")
    if u.drivername != "postgresql+psycopg":
        raise ValueError()
    return create_engine(
        u,
        pool_pre_ping=True,
        connect_args={
            "connect_timeout": 5,
            "options": "-c default_transaction_read_only=on -c statement_timeout=5000",
        },
    )


def source_connection(source, workspace, cfg, store):
    if source == "organization":
        binding = cfg.organization_sources.get(workspace)
        if binding and binding.columns:
            try:
                return live_engine(
                    workspace, binding.url.get_secret_value()
                ), binding.columns
            except Exception:
                raise HTTPException(503, "The organization database is unavailable.")
    if source.startswith("csv_") and store:
        if not store.many(
            select(imports.c.id).where(
                imports.c.workspace == workspace, imports.c.id == source
            )
        ):
            raise HTTPException(403, "Source unavailable")
        return materialize(store, workspace, source), None
    raise HTTPException(403, "Source unavailable")


def sources(s, workspace, cfg):
    rows = s.many(
        select(imports.c.id, imports.c.name, imports.c.created, imports.c.records)
        .where(imports.c.workspace == workspace)
        .order_by(imports.c.created.desc())
    )
    if workspace in cfg.organization_sources:
        rows.insert(
            0,
            dict(
                id="organization",
                name="Organization database",
                records=None,
                created=None,
            ),
        )
    return rows


def routes(app, store, admin):
    @app.post("/api/sources")
    def upload(body: Upload, u=Depends(admin)):
        try:
            name, data = parse(body)
        except (ValueError, csv.Error) as e:
            raise HTTPException(422, str(e)[:150])
        s = store()
        key = "csv_" + uid()
        s.insert(
            imports,
            id=key,
            workspace=u["workspace"],
            name=name,
            created=time.time(),
            records=len(data["rows"]),
            payload=s.seal(data),
        )
        s.event(u["id"], "SOURCE_IMPORTED", key)
        return dict(id=key, name=name, records=len(data["rows"]), columns=data["types"])

    @app.delete("/api/sources/{key}")
    def remove(key: str, u=Depends(admin)):
        s = store()
        if not s.remove(
            imports, imports.c.workspace == u["workspace"], imports.c.id == key
        ):
            raise HTTPException(404, "Unknown import")
        materialize.cache_clear()
        s.event(u["id"], "SOURCE_REMOVED", key)
        return {"ok": True}
