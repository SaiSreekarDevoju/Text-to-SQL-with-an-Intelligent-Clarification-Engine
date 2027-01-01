import time
from typing import Literal
from fastapi import Depends, HTTPException
from sqlalchemy import Boolean, Table, Column, String, Float, Text, select, func
from pydantic import Field
from .domain import Strict, local_today
from .store import m, uid, users
from .explore import catalog, demo, run, plan
from .industries import industries, metrics

docs = Table(
    "documents",
    m,
    Column("id", String, primary_key=True),
    Column("workspace", String),
    Column("owner", String),
    Column("kind", String),
    Column("title", String),
    Column("shared", Boolean),
    Column("body", Text),
    Column("created", Float),
)


class Visibility(Strict):
    shared: bool


class Record(Strict):
    job: str
    kind: Literal["report", "dashboard", "daily", "weekly"]
    title: str = Field(min_length=1, max_length=120)


class PublicQuery(Strict):
    source: str
    question: str = Field(min_length=1, max_length=250)
    request_id: str
    choice: str | None = Field(None, max_length=120)
    table_choice: str | None = Field(None, max_length=100)


def tick(s, jobs):
    now = time.time()
    candidates = s.many(select(docs).where(docs.c.kind.in_(["daily", "weekly"])))
    for d in candidates:
        interval = 86400 if d["kind"] == "daily" else 604800
        if now - d["created"] < interval:
            continue
        source = s.unseal(d["body"])
        parent = s.one(
            jobs,
            jobs.c.id == source["job"],
            jobs.c.workspace == d["workspace"],
            jobs.c.owner == d["owner"],
        )
        if not parent:
            continue
        with s.engine.begin() as db:
            if not db.execute(
                docs.update()
                .where(docs.c.id == d["id"], docs.c.created == d["created"])
                .values(created=now)
            ).rowcount:
                continue
            db.execute(
                jobs.insert().values(
                    id=uid(),
                    workspace=d["workspace"],
                    owner=d["owner"],
                    question=parent["question"],
                    source=parent["source"],
                    state="queued",
                    request_id=uid(),
                    created=now,
                    updated=now,
                )
            )


def routes(app, cfg, store, auth):
    from .workspace import jobs, connection

    @app.post("/api/demo")
    def public(b: PublicQuery):
        if b.source not in industries:
            raise HTTPException(403, "Demo sources only")
        engine = demo(b.source)
        tables = catalog(engine)
        try:
            from .intelligence import interpret

            q = b.question
            approved = metrics(b.source)

            def analyze(text):
                return interpret(
                    text,
                    tables,
                    None,
                    approved,
                    cfg.model_copy(
                        update={
                            "enable_model": cfg.enable_model
                            and cfg.local_model == "metric-tfidf"
                        }
                    ),
                )[0]

            p = analyze(q)
            for answer in (b.table_choice, b.choice):
                if not answer:
                    continue
                if answer not in p.get("choices", []):
                    raise ValueError("Choose one of the listed options.")
                if p.get("partial"):
                    p = plan("Now " + answer, tables, p["partial"])
                elif p.get("append_table"):
                    p = analyze(q.strip(" ?. ") + " " + answer)
                elif p.get("alternatives"):
                    p = plan(p["alternatives"][answer], tables)
                elif p.get("replace"):
                    p = analyze(answer + p.get("suffix", ""))
                else:
                    raise ValueError("Please rephrase the question.")
            return run(
                engine,
                tables,
                p,
                cfg,
                local_today(cfg.business_timezone),
            )
        except ValueError as e:
            raise HTTPException(422, str(e))

    @app.get("/api/quality/{key}")
    def quality(key: str, u=Depends(auth)):
        if key not in industries and not key.startswith("csv_"):
            raise HTTPException(403, "Full scans are disabled for live databases.")
        engine, _ = connection(key, u["workspace"], app.state.business, cfg, store())
        tables = catalog(engine)
        with engine.connect() as db:
            data = []
            for name, (t, cols) in tables.items():
                counts = db.execute(
                    select(
                        func.count(), *[func.count(t.c[k]) for k in cols]
                    ).select_from(t)
                ).one()
                data.append(
                    dict(
                        table=name,
                        rows=counts[0],
                        nulls={
                            k: counts[0] - n
                            for k, n in zip(cols, counts[1:])
                            if n < counts[0]
                        },
                    )
                )
            return dict(
                tables=data,
                broken_links=len(db.exec_driver_sql("PRAGMA foreign_key_check").all()),
                checked=time.time(),
            )

    def owned(u):
        return (docs.c.workspace == u["workspace"]) & (docs.c.owner == u["id"])

    @app.get("/api/library")
    def list_docs(u=Depends(auth)):
        s = store()
        return [
            dict(
                id=d["id"],
                title=d["title"],
                shared=d["shared"],
                kind=d["kind"],
                created=d["created"],
                **s.unseal(d["body"]),
            )
            for d in s.many(
                select(docs).where(owned(u)).order_by(docs.c.created.desc())
            )
        ]

    @app.patch("/api/library/{id}")
    def visibility(id: str, body: Visibility, u=Depends(auth)):
        s = store()
        record = s.one(docs, owned(u), docs.c.id == id, docs.c.kind == "dashboard")
        if not record or (
            body.shared and s.unseal(record["body"])["source"] not in industries
        ):
            raise HTTPException(404, "Dashboard unavailable")
        if u["role"] == "viewer" or not s.patch(
            docs,
            [owned(u), docs.c.id == id, docs.c.kind == "dashboard"],
            shared=body.shared,
        ):
            raise HTTPException(404, "Dashboard unavailable")
        s.event(
            u["id"], "SHARED_DASHBOARD" if body.shared else "UNSHARED_DASHBOARD", id
        )
        return {"ok": True}

    @app.get("/api/team-dashboards")
    def shared_dashboards(u=Depends(auth)):
        s = store()
        result = []
        items = s.many(
            select(docs)
            .where(
                docs.c.workspace == u["workspace"],
                docs.c.kind == "dashboard",
                docs.c.shared.is_(True),
                docs.c.owner != u["id"],
            )
            .order_by(docs.c.created.desc())
        )
        for item in items:
            payload = s.unseal(item["body"])
            job = s.one(
                jobs,
                jobs.c.workspace == u["workspace"],
                jobs.c.owner == item["owner"],
                jobs.c.id == payload["job"],
                jobs.c.state == "completed",
            )
            if not job or job["source"] not in industries:
                continue
            data = s.unseal(job["result"])
            result.append(
                dict(
                    id=item["id"],
                    title=item["title"],
                    source=job["source"],
                    created=item["created"],
                    result={
                        k: data[k]
                        for k in ("columns", "rows", "answer", "truncated")
                        if k in data
                    },
                    operation=data.get("intent", {}).get("op"),
                )
            )
        return result

    @app.post("/api/library")
    def create(b: Record, u=Depends(auth)):
        s = store()
        j = s.one(
            jobs,
            jobs.c.id == b.job,
            jobs.c.owner == u["id"],
            jobs.c.workspace == u["workspace"],
            jobs.c.state == "completed",
        )
        if not j or u["role"] == "viewer":
            raise HTTPException(403, "Completed analysis required")
        r = s.unseal(j["result"])
        if b.kind in ("daily", "weekly") and (
            j["parent_job"]
            or r.get("trace", {}).get("provider") != "controlled grammar"
        ):
            raise HTTPException(422, "Schedule a standalone catalog query")
        s.insert(
            docs,
            id=uid(),
            workspace=u["workspace"],
            owner=u["id"],
            kind=b.kind,
            title=b.title,
            body=s.seal(
                dict(
                    job=j["id"],
                    question=j["question"],
                    source=j["source"],
                    answer=r["answer"],
                )
            ),
            created=time.time(),
        )
        s.event(u["id"], "CREATED_" + b.kind, j["id"])
        return {"ok": True}

    @app.delete("/api/library/{id}")
    def remove(id: str, u=Depends(auth)):
        if not store().remove(docs, owned(u), docs.c.id == id):
            raise HTTPException(404, "Unknown document")
        return {"ok": True}
