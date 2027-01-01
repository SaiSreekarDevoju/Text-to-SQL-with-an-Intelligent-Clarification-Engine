import time, re, secrets, csv, io, httpx
from sqlalchemy import (
    Table,
    Column,
    String,
    Text,
    Float,
    Integer,
    Numeric,
    ForeignKey,
    UniqueConstraint,
    select,
    func,
)
from sqlalchemy.exc import IntegrityError
from fastapi import Depends, HTTPException, Response, Request
from pydantic import Field, EmailStr
from .accounts import issue, identities, identity
from .store import m, users, sessions, uid, dump, load, hash_password, token_hash
from .domain import Strict, local_today
from .explore import industries, catalog, demo, plan, run, norm

orgs = Table(
    "organizations",
    m,
    Column("id", String(64), primary_key=True),
    Column("name", String(100)),
)
spaces = Table(
    "workspaces",
    m,
    Column("id", String(64), primary_key=True),
    Column("organization", ForeignKey("organizations.id")),
    Column("name", String(100)),
)
jobs = Table(
    "analysis_jobs",
    m,
    Column("id", String(64), primary_key=True),
    Column("workspace", String(64), index=True),
    Column("owner", ForeignKey("users.id"), index=True),
    Column("source", String(60)),
    Column("question", Text),
    Column("prior", Text),
    Column("lease", String(64)),
    Column("expires", Float),
    Column("attempts", Integer),
    Column("stage", String(60)),
    Column("read_at", Float),
    Column("parent_job", String(64)),
    Column("state", String(30), index=True),
    Column("result", Text),
    Column("saved", String(120)),
    Column("created", Float),
    Column("updated", Float),
    Column("mcp_client", String(64)),
    Column("mcp_expires", Float),
    Column("mcp_plan", Text),
    Column("mcp_version", Integer),
    Column("request_id", String(80)),
    UniqueConstraint("owner", "request_id"),
)
definitions = Table(
    "measures",
    m,
    Column("id", String(64), primary_key=True),
    Column("workspace", String(64)),
    Column("source", String(60)),
    Column("label", String(60)),
    Column("definition", Text),
    UniqueConstraint("workspace", "source", "label"),
)
heartbeat = Table(
    "workers", m, Column("id", String(64), primary_key=True), Column("updated", Float)
)
attempts = Table(
    "auth_attempts",
    m,
    Column("id", String(64), primary_key=True),
    Column("bucket", String(64), index=True),
    Column("created", Float, index=True),
)


def throttle(store, *keys):
    now = time.time()
    with store.engine.begin() as db:
        db.execute(attempts.delete().where(attempts.c.created < now - 60))
        for key in sorted(keys):
            bucket = token_hash(key)
            if db.dialect.name == "postgresql":
                db.exec_driver_sql(
                    "SELECT pg_advisory_xact_lock(%s)", (int(bucket[:15], 16),)
                )
            if (
                db.scalar(
                    select(func.count())
                    .select_from(attempts)
                    .where(attempts.c.bucket == bucket)
                )
                >= 8
            ):
                raise HTTPException(429, "Try again later")
            db.execute(attempts.insert().values(id=uid(), bucket=bucket, created=now))


class Signup(Strict):
    email: EmailStr | None = None
    username: str = Field(min_length=3, max_length=80, pattern=r"^[A-Za-z0-9_.@-]+$")
    password: str = Field(min_length=12, max_length=128)
    organization: str = Field(min_length=2, max_length=100)


class Ask(Strict):
    choice: str | None = Field(None, max_length=120)
    source: str
    question: str = Field(min_length=1, max_length=800)
    prior: str | None = None
    request_id: str = Field(min_length=8, max_length=80)


class Title(Strict):
    title: str = Field(max_length=120)


class Measure(Strict):
    source: str
    label: str = Field(pattern="^[a-z][a-z ]{2,59}$")
    question: str = Field(max_length=300)


class Password(Strict):
    old: str
    new: str = Field(min_length=12, max_length=128)


from . import sources


def connection(source, workspace, business, cfg, store=None):
    if (
        source == "configured"
        and workspace in cfg.approved_workspaces
        and cfg.approved_columns
    ):
        return business, cfg.approved_columns
    if source not in industries:
        return sources.source_connection(source, workspace, cfg, store)
    return demo(source), None


def measures(s, w, key):
    return {
        r["label"]: load(r["definition"])
        for r in s.many(
            select(definitions).where(
                definitions.c.workspace == w, definitions.c.source == key
            )
        )
    }


from .industries import metrics as business_metrics
from .lease import Lease
from .intelligence import interpret


def worker_step(s, business, cfg):
    lease = Lease(s, jobs)
    j = lease.claim()
    if not j:
        return False
    with lease:
        try:
            u = s.one(
                users, users.c.id == j["owner"], users.c.workspace == j["workspace"]
            )
            if not u or identity(s, u["id"]).get("suspended") or u["role"] == "viewer":
                raise ValueError("Unauthorized")
            engine, scope = connection(j["source"], j["workspace"], business, cfg, s)
            tables = catalog(engine, scope)
            approved = measures(s, j["workspace"], j["source"]) | business_metrics(
                j["source"]
            )
            lease.stage("Interpreting question")
            context = load(j["prior"]) or {}
            execution_cfg, minimum = cfg, 1
            if j["mcp_client"]:
                from intentsql_mcp.engine import worker_plan

                p, execution_cfg, minimum = worker_plan(
                    s, cfg, j, engine, tables, approved
                )
                trace = {"provider": "MCP validated plan"}
            elif (
                context.get("_confirmed") or j["question"] == "Confirm analysis"
            ) and j["parent_job"]:
                parent = s.one(
                    jobs,
                    jobs.c.id == j["parent_job"],
                    jobs.c.owner == j["owner"],
                    jobs.c.source == j["source"],
                    jobs.c.workspace == j["workspace"],
                )
                prior = s.unseal(parent["result"])
                p, trace = (
                    prior["proposal"],
                    prior["trace"] | {"provider": "confirmed local AI"},
                )
            else:
                if "_rank" in context:
                    p = plan(context["_rank"], tables)
                    trace = {"provider": "clarification", "choice": context["answer"]}
                elif "_choice" in context:
                    p = plan("Now " + context["_choice"], tables, context["partial"])
                    trace = {"provider": "clarification", "choice": context["_choice"]}
                else:
                    p, trace = interpret(
                        j["question"],
                        tables,
                        context or None,
                        approved,
                        cfg
                        if j["source"] in industries
                        else cfg.model_copy(update={"enable_model": False}),
                    )
            if trace["provider"] == "ollama" and not p.get("status"):
                result = dict(
                    status="needs_clarification",
                    question="Review this interpretation before execution",
                    choices=["Confirm analysis"],
                    proposal=p,
                    trace=trace,
                )
            else:
                lease.stage("Running read-only analysis")
                result = run(
                    engine,
                    tables,
                    p,
                    execution_cfg,
                    local_today(cfg.business_timezone),
                    lease,
                    minimum=minimum,
                ) | dict(trace=trace)
        except ValueError as e:
            result = dict(status="unsupported", answer=str(e)[:180])
        except Exception as e:
            print("Job failure", j["id"], type(e).__name__, flush=True)
            result = dict(
                status="failed",
                answer="Source or execution failure. Retry after checking configuration.",
            )
        lease.patch(
            state=result["status"],
            lease=None,
            expires=None,
            stage=None,
            result=s.seal(result),
        )
    return True


def routes(app, cfg, store, auth, admin):
    sources.routes(app, store, admin)

    def owned(u):
        return (jobs.c.owner == u["id"]) & (jobs.c.workspace == u["workspace"])

    def get(id, u):
        j = store().one(jobs, owned(u), jobs.c.id == id)
        if not j:
            raise HTTPException(404, "Unknown analysis")
        return j

    def present(j):
        return {
            k: j[k]
            for k in (
                "id",
                "source",
                "state",
                "created",
                "saved",
                "question",
                "stage",
                "mcp_client",
                "parent_job",
                "attempts",
            )
        } | {"result": store().unseal(j["result"])}

    @app.get("/api/registration-options")
    def registration_options():
        return {
            "email": not cfg.mail_disabled,
            "required": cfg.app_env == "production" and not cfg.mail_disabled,
            "enabled": not cfg.mail_disabled or cfg.render_host(cfg.render_external_hostname),
        }

    @app.post("/api/register")
    def register(body: Signup, request: Request):
        options = registration_options()
        if not options["enabled"]:
            raise HTTPException(403, "Registration is disabled on this server.")
        if options["required"] and not body.email:
            raise HTTPException(422, "Enter an email address for verification.")
        if cfg.mail_disabled and body.email:
            raise HTTPException(422, "Refresh the page and register with a username only.")
        if body.username.casefold() in {
            cfg.admin_username.casefold(), cfg.operator_username.casefold()
        }:
            raise HTTPException(409, "Choose another username.")
        throttle(store(), "register:" + request.client.host)
        w = uid()
        user_id = uid()
        try:
            with store().engine.begin() as db:
                db.execute(orgs.insert().values(id=w, name=body.organization))
                db.execute(
                    spaces.insert().values(id=w, organization=w, name="Analytics")
                )
                db.execute(
                    users.insert().values(
                        id=user_id,
                        username=body.username,
                        password_hash=hash_password(body.password),
                        workspace=w,
                        role="admin",
                    )
                )
                if body.email:
                    db.execute(
                        identities.insert().values(
                            user_id=user_id,
                            email=body.email.lower(),
                            verified=False,
                            last_step=0,
                        )
                    )
        except IntegrityError:
            raise HTTPException(409, "Registration unavailable")
        if body.email:
            issue(store(), cfg, user_id, "verify-email", body.email)
        return {"ok": True, "verification_required": bool(body.email)}

    @app.get("/api/workspace")
    def info(u=Depends(auth)):
        private = sources.sources(store(), u["workspace"], cfg)
        org = store().one(orgs, orgs.c.id == u["workspace"])
        return dict(
            name=org["name"] if org else "Configured workspace",
            private=private,
            sources=[x["id"] for x in private]
            + list(industries)
            + (
                ["configured"]
                if u["workspace"] in cfg.approved_workspaces and cfg.approved_columns
                else []
            ),
            unread=len(
                store().many(
                    select(jobs.c.id)
                    .where(inbox(u), jobs.c.read_at.is_(None))
                    .limit(100)
                )
            ),
            model=cfg.enable_model,
            classic=u["workspace"] == "default"
            and not cfg.approved_columns
            and cfg.app_env != "production",
            worker=bool(store().one(heartbeat, heartbeat.c.updated > time.time() - 40)),
            counts={
                r["state"]: r["n"]
                for r in store().many(
                    select(jobs.c.state, func.count().label("n"))
                    .where(owned(u))
                    .group_by(jobs.c.state)
                )
            },
        )

    @app.get("/api/catalog/{key}")
    def schema(key: str, u=Depends(auth)):
        try:
            tables = catalog(
                *connection(key, u["workspace"], app.state.business, cfg, store())
            )
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(
                503,
                "Could not read the approved schema. Check the database connection.",
            )
        return dict(
            tables={
                k: dict(
                    columns=f,
                    keys=[c.name for c in t.primary_key if c.name in f],
                    links=[
                        fk.target_fullname
                        for fk in t.foreign_keys
                        if fk.parent.name in f
                        and fk.target_fullname.split(".")[0] in tables
                    ]
                    if key in industries
                    else [],
                )
                for k, (t, f) in tables.items()
            },
            metrics=measures(store(), u["workspace"], key),
            builtins=business_metrics(key),
        )

    @app.post("/api/measures")
    def add(body: Measure, u=Depends(admin)):
        tables = catalog(
            *connection(body.source, u["workspace"], app.state.business, cfg, store())
        )
        try:
            if body.label in business_metrics(body.source):
                raise ValueError("A built-in measure already has that name")
            p = plan(body.question, tables)
            if "status" in p or set(p) - {"table", "op", "column"}:
                raise ValueError("Define a single ungrouped measure")
            if (
                p.get("column")
                and p["op"] != "missing"
                and not isinstance(
                    tables[p["table"]][0].c[p["column"]].type, (Integer, Numeric)
                )
            ):
                raise ValueError("Numeric field required")
            store().insert(
                definitions,
                id=uid(),
                workspace=u["workspace"],
                source=body.source,
                label=body.label,
                definition=dump(p),
            )
        except ValueError as e:
            raise HTTPException(422, str(e))
        except IntegrityError:
            raise HTTPException(409, "Name in use")
        store().event(u["id"], "MEASURE_CREATED", body.label)
        return {"ok": True}

    def inbox(u):
        return owned(u) & jobs.c.state.in_(
            [
                "failed",
                "completed",
                "needs_clarification",
                "unsupported",
                "restricted",
                "cancelled",
            ]
        )

    @app.get("/api/inbox")
    def notifications(offset: int = 0, u=Depends(auth)):
        stmt = select(
            jobs.c.id,
            jobs.c.question,
            jobs.c.source,
            jobs.c.state,
            jobs.c.updated,
            jobs.c.read_at,
        ).where(inbox(u))
        return store().many(
            stmt.order_by(jobs.c.updated.desc(), jobs.c.id)
            .offset(max(0, offset))
            .limit(20)
        )

    @app.post("/api/inbox/{id}/read")
    def read_notification(id: str, u=Depends(auth)):
        if not store().patch(jobs, [inbox(u), jobs.c.id == id], read_at=time.time()):
            raise HTTPException(404, "Unknown notification")
        return {"ok": True}

    @app.get("/api/jobs")
    def history(
        offset: int = 0,
        saved: bool = False,
        state: str = "",
        summary: bool = False,
        u=Depends(auth),
    ):
        stmt = select(jobs).where(owned(u))
        if state:
            stmt = stmt.where(jobs.c.state == state)
        if saved:
            stmt = stmt.where(jobs.c.saved != "")
        return [
            (
                {
                    k: j[k]
                    for k in (
                        "id",
                        "source",
                        "state",
                        "question",
                        "saved",
                        "created",
                        "mcp_client",
                    )
                }
                if summary
                else present(j)
            )
            for j in store().many(
                (
                    stmt.with_only_columns(
                        jobs.c.mcp_client,
                        jobs.c.id,
                        jobs.c.source,
                        jobs.c.state,
                        jobs.c.question,
                        jobs.c.saved,
                        jobs.c.created,
                    )
                    if summary
                    else stmt
                )
                .order_by(jobs.c.created.desc())
                .offset(max(offset, 0))
                .limit(20)
            )
        ]

    @app.get("/api/jobs/{id}")
    def status(id: str, u=Depends(auth)):
        return present(get(id, u))

    @app.post("/api/jobs")
    def submit(body: Ask, u=Depends(auth)):
        if u["role"] == "viewer":
            raise HTTPException(403, "Execution denied")
        connection(body.source, u["workspace"], app.state.business, cfg, store())
        duplicate = store().one(jobs, owned(u), jobs.c.request_id == body.request_id)
        if duplicate:
            return present(duplicate)
        prior = None
        question = body.question
        resolving = False
        if body.choice and not body.prior:
            raise HTTPException(422, "Missing clarification")
        if body.prior:
            j = get(body.prior, u)
            if j["mcp_client"]:
                raise HTTPException(409, "Continue with the originating MCP client")
            if j["source"] != body.source:
                raise HTTPException(409, "Source changed")
            r = store().unseal(j["result"]) or {}
            if body.choice:
                if j["state"] != "needs_clarification" or body.choice not in r.get(
                    "choices", []
                ):
                    raise HTTPException(409, "Clarification no longer available")
                resolving = True
                if r.get("proposal"):
                    question = j["question"]
                    prior = dump({"_confirmed": True})
                elif r.get("append_table"):
                    question = j["question"].strip(" ?. ") + " " + body.choice
                elif r.get("alternatives"):
                    prior = dump(
                        {"_rank": r["alternatives"][body.choice], "answer": body.choice}
                    )
                    question = j["question"] + " · " + body.choice
                elif r.get("replace"):
                    question = body.choice + r.get("suffix", "")
                elif r.get("partial"):
                    prior = dump({"partial": r["partial"], "_choice": body.choice})
                    question = j["question"] + " · " + body.choice
                else:
                    question = (
                        body.choice
                        + " "
                        + re.sub(
                            r"^(show|find|get|sum|average|total) +",
                            "",
                            j["question"],
                            flags=re.I,
                        )
                    )
            elif j["state"] == "completed":
                if body.question == "Confirm analysis":
                    raise HTTPException(409, "Missing proposal")
                prior = dump(r["intent"])
            else:
                raise HTTPException(409, "Invalid context")
        id = uid()
        try:
            with store().engine.begin() as db:
                if (
                    resolving
                    and not db.execute(
                        jobs.update()
                        .where(
                            owned(u),
                            jobs.c.id == body.prior,
                            jobs.c.state == "needs_clarification",
                        )
                        .values(state="resolved", updated=time.time())
                    ).rowcount
                ):
                    raise HTTPException(409, "Already resolved")
                db.execute(
                    jobs.insert().values(
                        id=id,
                        owner=u["id"],
                        workspace=u["workspace"],
                        source=body.source,
                        question=question,
                        prior=prior,
                        parent_job=body.prior,
                        state="queued",
                        created=time.time(),
                        updated=time.time(),
                        request_id=body.request_id,
                    )
                )
        except IntegrityError:
            return present(
                store().one(jobs, owned(u), jobs.c.request_id == body.request_id)
            )
        if cfg.redis_url:
            try:
                from redis import Redis

                Redis.from_url(cfg.redis_url, socket_connect_timeout=1).rpush(
                    "intentsql:wake", id
                )
            except Exception:
                print("Queue wakeup unavailable, using durable polling", flush=True)
        return present(get(id, u))

    @app.patch("/api/jobs/{id}")
    def save(id: str, b: Title, u=Depends(auth)):
        if not store().patch(
            jobs,
            [owned(u), jobs.c.id == id, jobs.c.state == "completed"],
            saved=b.title,
        ):
            raise HTTPException(409, "Unavailable")
        return present(get(id, u))

    @app.delete("/api/jobs/{id}")
    def cancel(id: str, u=Depends(auth)):
        if not store().patch(
            jobs,
            [
                owned(u),
                jobs.c.id == id,
                jobs.c.state.in_(["running", "queued", "needs_clarification"]),
            ],
            state="cancelled",
        ):
            raise HTTPException(409, "Already finished")
        return present(get(id, u))

    @app.get("/api/jobs/{id}/csv")
    def export(id: str, u=Depends(auth)):
        j = get(id, u)
        if u["role"] == "viewer" or j["state"] != "completed":
            raise HTTPException(403, "Export unavailable")
        r = store().unseal(j["result"])
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(r["columns"])
        for row in r["rows"]:
            writer.writerow(
                [
                    "'" + v
                    if isinstance(v, str)
                    and v.lstrip().startswith(("=", "+", "-", "@"))
                    else v
                    for v in (row[c] for c in r["columns"])
                ]
            )
        store().event(u["id"], "EXPORT", id)
        return Response(
            buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{id}.csv"'},
        )

    @app.post("/api/password")
    def password(b: Password, u=Depends(auth)):
        old = store().one(users, users.c.id == u["id"])["password_hash"]
        if not secrets.compare_digest(old, hash_password(b.old, old.split(":")[0])):
            raise HTTPException(403, "Incorrect password")
        with store().engine.begin() as db:
            db.execute(
                users.update()
                .where(users.c.id == u["id"])
                .values(password_hash=hash_password(b.new))
            )
            db.execute(sessions.delete().where(sessions.c.user_id == u["id"]))
        return {"ok": True}

    @app.get("/api/sessions")
    def active(request: Request, u=Depends(auth)):
        return [
            dict(
                id=token_hash(r["token_hash"]),
                current=r["token_hash"]
                == token_hash(request.cookies["intent_session"]),
                expires=r["expires"],
            )
            for r in store().many(
                select(sessions).where(
                    sessions.c.user_id == u["id"], sessions.c.expires > time.time()
                )
            )
        ]

    @app.delete("/api/sessions/{id}")
    def revoke(id: str, u=Depends(auth)):
        for r in store().many(select(sessions).where(sessions.c.user_id == u["id"])):
            if id == "all" or token_hash(r["token_hash"]) == id:
                store().remove(sessions, sessions.c.token_hash == r["token_hash"])
        return {"ok": True}

    @app.post("/api/suggest")
    def suggest(b: Ask, u=Depends(auth)):
        if not cfg.enable_model or b.source not in industries:
            raise HTTPException(403, "Local AI requires a demo")
        throttle(store(), "model:" + u["id"])
        if cfg.local_model == "metric-tfidf":
            from .metric_model import predict

            start = time.monotonic()
            matches = predict(b.question, business_metrics(b.source))
            if not matches:
                raise HTTPException(
                    422, "No confident suggestion. Try a more specific measure."
                )
            from .synthetic import suggest_question

            metric = matches[0]
            suggestion = "What is the " + metric + "?"
            provider = "metric-tfidf"
            if cfg.render_host(cfg.render_external_hostname):
                text = suggest_question(metric)
                if text and predict(text, business_metrics(b.source))[:1] == [metric]:
                    suggestion, provider = text, "Qwen3.5-2B"
            return dict(
                provider=provider,
                question=suggestion,
                milliseconds=round(1000 * (time.monotonic() - start), 2),
            )
        tables = industries[b.source].split()
        named = {
            name
            for names in industries.values()
            for name in names.split()
            if re.search(r"\b" + name + r"\b", b.question.lower())
        }
        if named and not named.issubset(tables):
            raise HTTPException(422, "Switch to a source containing that table")
        if named:
            tables = sorted(named)
        schema = {
            "type": "object",
            "properties": {
                "table": {"enum": tables},
                "measure": {
                    "enum": ["Count", "Sum amount", "Average amount", "Missing amount"]
                },
                "group": {"enum": ["region", "status", "none"]},
            },
            "required": ["table", "measure", "group"],
        }
        try:
            r = httpx.post(
                "http://127.0.0.1:11434/api/generate",
                trust_env=False,
                json=dict(
                    model=cfg.local_model,
                    think=False,
                    stream=False,
                    format=schema,
                    prompt="Suggest the closest aggregate for this request. "
                    + b.question,
                    options={"temperature": 0, "num_ctx": 2048, "num_predict": 100},
                ),
                timeout=90,
            )
            r.raise_for_status()
            v = r.json()
            p = load(v["response"])
            if any(
                p[k] not in prop["enum"] for k, prop in schema["properties"].items()
            ):
                raise ValueError()
            schema_tables = catalog(demo(b.source))
            table = norm(p["table"])
            fields = schema_tables[p["table"]][1]
            if p["measure"] != "Count" and "amount" not in fields:
                raise ValueError("No amount field")
            if p["group"] != "none" and p["group"] not in fields:
                raise ValueError("Unknown grouping")
            sentence = {
                "Count": f"How many {table} are there",
                "Sum amount": f"What is the total amount for {table}",
                "Average amount": f"What is the average amount for {table}",
                "Missing amount": f"Show missing amount for {table}",
            }[p["measure"]]
            sentence += (" by " + p["group"] if p["group"] != "none" else "") + "?"
            parsed = plan(sentence, schema_tables)
            if parsed.get("status"):
                raise ValueError("Incomplete suggestion")
            return dict(
                question=sentence,
                milliseconds=v["total_duration"] / 1e6,
            )
        except Exception:
            raise HTTPException(503, "Local model unavailable. Ask directly instead.")
