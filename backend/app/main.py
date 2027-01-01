import csv, io, time, secrets, logging, hashlib
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request, Response, Depends
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool
from .settings import Settings
from .domain import Strict, Intent, Clarification, local_today, dates_for
from .intent import interpret, decide, resolve
from .catalog import snapshot, available, public_metrics, GLOSSARY
from .database import (
    make_engine,
    compile_plan,
    validate_statement,
    sql_preview,
    execute,
    earlier_window,
)
from .store import (
    Store,
    users,
    sessions,
    conversations,
    turns,
    feedback,
    saved,
    audit,
    uid,
    hash_password,
    token_hash,
    dump,
    load,
)

log = logging.getLogger("intentsql")
ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "backend" / "tests" / "compat"


from .accounts import identity, verify_code, account_routes


class Login(Strict):
    code: str = Field(default="", max_length=6, pattern="^[0-9]*$")
    username: str = Field(max_length=100)
    password: str = Field(max_length=256)


class Chat(Strict):
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None
    request_id: str = Field(min_length=8, max_length=80)


class Clarify(Strict):
    value: str = Field(min_length=1, max_length=500)
    version: int = Field(ge=1)


class Rename(Strict):
    title: str = Field(min_length=1, max_length=200)


class Feedback(Strict):
    turn_id: str
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=1000)


class Save(Strict):
    turn_id: str
    title: str = Field(min_length=1, max_length=200)


class UserAdd(Strict):
    username: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=12, max_length=128)
    role: str = "analyst"


def create_app(settings=None):
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app):
        app.state.store = Store(settings.app_database_url)
        app.state.store.init(settings)
        app.state.business = make_engine(settings.business_database_url)
        app.state.catalog = None
        app.state.catalog_time = 0
        async with manager.run():
            yield
        app.state.store.engine.dispose()
        app.state.business.dispose()

    app = FastAPI(
        title="IntentSQL",
        version="1.1.0-rc.2",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )

    if settings.app_env != "production":

        @app.get("/docs", include_in_schema=False)
        def reference():
            from html import escape
            import json
            from fastapi.responses import HTMLResponse

            spec = app.openapi()
            sections = []
            for path, methods in spec["paths"].items():
                for method, doc in methods.items():
                    label = escape(
                        method.upper() + " " + path + " | " + doc.get("summary", "")
                    )
                    sections.append(
                        "<details><summary>"
                        + label
                        + "</summary><pre>"
                        + escape(json.dumps(doc, indent=2))
                        + "</pre></details>"
                    )
            return HTMLResponse(
                '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>IntentSQL API</title><main><h1>IntentSQL API 1.1.0-rc.2</h1><p>Sign in with POST /api/v1/auth/login. Retain the session cookie and send the csrf field as X-CSRF-Token with changes.</p><a href="/openapi.json">OpenAPI contract</a><h2>Routes</h2>'
                + "".join(sections)
                + "<h2>Data models</h2><pre>"
                + escape(json.dumps(spec["components"], indent=2))
                + "</pre></main></html>"
            )

    def store():
        return app.state.store

    @app.middleware("http")
    async def security(request, call_next):
        if (
            request.url.path != "/mcp"
            and request.method not in ("GET", "HEAD", "OPTIONS")
            and not settings.allowed_origin(request.url.hostname, request.headers.get("origin"), settings.public_origin)
        ):
            return Response("Origin rejected", status_code=403)
        resp = await call_next(request)
        for k, v in {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'",
        }.items():
            resp.headers[k] = v
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    def auth(request: Request):
        token = request.cookies.get("intent_session", "")
        s = (
            store().one(sessions, sessions.c.token_hash == token_hash(token))
            if token
            else None
        )
        if not s or s["expires"] < time.time():
            raise HTTPException(401, "Sign in required")
        u = store().one(users, users.c.id == s["user_id"])
        if not u:
            raise HTTPException(401, "Sign in required")
        profile = identity(store(), u["id"])
        if profile.get("suspended") or profile.get("verified") is False:
            raise HTTPException(403, "Account unavailable")
        u["operator"] = bool(
            settings.operator_username
            and u["username"] == settings.operator_username
            and u["workspace"] == "default"
            and profile.get("enabled")
        )
        u["mfa"] = bool(profile.get("enabled"))
        if request.method not in (
            "GET",
            "HEAD",
            "OPTIONS",
        ) and not secrets.compare_digest(
            request.headers.get("x-csrf-token", ""), s["csrf"]
        ):
            raise HTTPException(403, "Invalid CSRF token")
        if (
            (
                u["workspace"] != "default"
                or settings.approved_columns
                or settings.app_env == "production"
            )
            and request.url.path.startswith("/api/v1/")
            and not request.url.path.startswith(
                ("/api/v1/auth/", "/api/v1/admin/", "/api/v1/audit-logs")
            )
        ):
            raise HTTPException(403, "Use workspace sources")
        return {k: v for k, v in u.items() if k != "password_hash"} | {
            "csrf": s["csrf"]
        }

    def admin(u=Depends(auth)):
        if u["role"] != "admin":
            raise HTTPException(403, "Administrator required")
        return u

    def owned_turn(id, u):
        t = store().one(turns, turns.c.id == id, turns.c.user_id == u["id"])
        if not t:
            raise HTTPException(404, "Query not found")
        return t

    def owned_conv(id, u):
        c = store().one(
            conversations, conversations.c.id == id, conversations.c.user_id == u["id"]
        )
        if not c:
            raise HTTPException(404, "Conversation not found")
        return c

    def catalog(force=False):
        if (
            force
            or app.state.catalog is None
            or time.time() - app.state.catalog_time > 60
        ):
            schema = (
                "analytics" if app.state.business.dialect.name == "postgresql" else None
            )
            cat = snapshot(app.state.business, schema)
            app.state.catalog = cat
            app.state.catalog_time = time.time()
        return app.state.catalog

    def serialize(t):
        return {
            "id": t["id"],
            "question": t["question"],
            "conversation_id": t["conversation_id"],
            "state": t["state"],
            "version": t["version"],
            "response": store().unseal(t["response"]),
            "created": t["created"],
        }

    def finish(t, i, response, state):
        store().patch(
            turns,
            [turns.c.id == t["id"]],
            intent=dump(i.model_dump(mode="json")) if i else None,
            response=store().seal(response),
            state=state,
            updated=time.time(),
        )
        store().patch(
            conversations,
            [conversations.c.id == t["conversation_id"]],
            updated=time.time(),
        )
        store().event(t["user_id"], state, t["id"])
        return serialize(store().one(turns, turns.c.id == t["id"]))

    async def process(t, i=None, question=None, prior=None):
        clock = time.monotonic()
        try:
            cat = await run_in_threadpool(catalog)
            metrics = available(cat)
            if i is None:
                i = await interpret(question, prior, metrics, cat, settings)
            today = local_today(settings.business_timezone)
            decision = decide(i, metrics, today, settings.default_ranking_limit)
            if decision.status == "needs_clarification":
                if t["rounds"] >= 5:
                    return finish(
                        t,
                        i,
                        {
                            "status": "unanswerable",
                            "answer": "Too many unresolved fields. Please restate your question.",
                        },
                        "UNANSWERABLE",
                    )
                return finish(
                    t,
                    i,
                    {
                        "status": "needs_clarification",
                        "clarification": decision.clarification.model_dump(),
                    },
                    "AWAITING_CLARIFICATION",
                )
            if decision.status != "clear":
                return finish(
                    t,
                    i,
                    {"status": decision.status, "answer": decision.reason},
                    "RESTRICTED" if decision.status == "restricted" else "UNANSWERABLE",
                )
            # Bound compiler only; no user-provided or model-generated raw SQL.
            store().patch(turns, [turns.c.id == t["id"]], state="PLANNING_QUERY")
            stmt = validate_statement(
                compile_plan(i, metrics, today, settings.max_rows + 1)
            )
            sql, params = sql_preview(stmt, app.state.business.dialect)
            store().patch(turns, [turns.c.id == t["id"]], state="EXECUTING_SQL")

            start, end = dates_for(i, today)
            metric = metrics.get(i.metric)
            label = metric.label if metric else i.metric.replace("_", " ").title()
            previous = None
            if i.kind == "comparison":
                win = earlier_window(i, start, end)
                prev = compile_plan(i, metrics, today, settings.max_rows + 1, win)
                (cols, rows, trunc), (_, pr, pt) = await run_in_threadpool(
                    execute, app.state.business, stmt, settings, prev
                )
                previous = {
                    "start": str(win[0]),
                    "end_exclusive": str(win[1]),
                    "rows": pr,
                    "truncated": pt,
                    "sql": sql_preview(prev, app.state.business.dialect)[0],
                }
            else:
                cols, rows, trunc = await run_in_threadpool(
                    execute, app.state.business, stmt, settings
                )
            if not rows:
                answer = "No matching records found."
            elif len(rows) == 1 and "metric_value" in rows[0] and len(cols) == 1:
                answer = (
                    f"{label}: {rows[0]['metric_value'] if rows[0]['metric_value'] is not None else 'not available'}"
                    + (f" {metric.unit}" if metric and metric.unit != "count" else "")
                    + "."
                )
            else:
                answer = (
                    f"{label}: {len(rows)} returned row(s)"
                    + (" (results truncated)" if trunc else "")
                    + "."
                )
            if previous and previous["rows"] and not i.dimension:
                answer += (
                    f" Previous period: {previous['rows'][0].get('metric_value')}."
                )
            if i.kind == "ranking" and rows:
                answer += f" First ranked: {rows[0].get(i.dimension, '—')} ({rows[0].get('metric_value')})."
            res = {
                "status": "completed",
                "answer": answer,
                "intent": i.model_dump(mode="json"),
                "columns": cols,
                "rows": rows,
                "truncated": trunc,
                "metric": label,
                "definition": metric.description if metric else "Curated lookup",
                "unit": metric.unit if metric else None,
                "start": str(start) if start else None,
                "end_exclusive": str(end) if end else None,
                "defaults": decision.defaults,
                "sql": sql,
                "parameters": params,
                "previous": previous,
                "duration_ms": round((time.monotonic() - clock) * 1000),
                "chart": "bar"
                if i.kind == "ranking"
                else "line"
                if i.dimension == "month"
                else "table",
            }
            return finish(t, i, res, "COMPLETED")
        except ValueError as ex:
            return finish(
                t, i, {"status": "unanswerable", "answer": str(ex)}, "UNANSWERABLE"
            )
        except Exception as ex:
            log.warning("query_failed id=%s category=%s", t["id"], type(ex).__name__)
            return finish(
                t,
                i,
                {
                    "status": "failed",
                    "answer": "Unable to complete the request. Check the database, provider configuration and server logs.",
                },
                "FAILED",
            )

    @app.get("/healthz")
    def health():
        return {"status": "ok", "version": "1.1.0-rc.2"}

    @app.get("/readyz")
    def ready():
        try:
            with store().engine.connect() as db:
                db.exec_driver_sql("SELECT 1")
            catalog()
            if settings.require_worker:
                from .workspace import heartbeat

                if not store().one(heartbeat, heartbeat.c.updated > time.time() - 40):
                    raise HTTPException(503, "Worker unavailable")
            return {
                "status": "ready",
                "intent_model": settings.local_model if settings.enable_model else None,
                "provider_configured": (
                    settings.provider == "local" and settings.enable_model
                )
                or bool(settings.api_key and settings.model),
            }
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(503, "Database not ready")

    @app.post("/api/v1/auth/login")
    def login(body: Login, request: Request, response: Response):
        from .workspace import throttle

        throttle(store(), "user:" + body.username, "ip:" + request.client.host)
        now = time.time()
        u = store().one(users, users.c.username == body.username)
        salt = u["password_hash"].split(":")[0] if u else "0" * 32
        actual = hash_password(body.password, salt)
        if not u or not secrets.compare_digest(actual, u["password_hash"]):
            raise HTTPException(401, "Invalid credentials")
        profile = identity(store(), u["id"])
        if profile.get("suspended"):
            raise HTTPException(401, "Invalid credentials")
        if profile.get("verified") is False:
            raise HTTPException(403, "Verify your email first")
        if profile.get("enabled"):
            verify_code(store(), u["id"], profile, body.code)
        old = request.cookies.get("intent_session")
        if old:
            store().remove(sessions, sessions.c.token_hash == token_hash(old))
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_hex(32)
        store().insert(
            sessions,
            token_hash=token_hash(token),
            user_id=u["id"],
            csrf=csrf,
            expires=now + 28800,
        )
        response.set_cookie(
            "intent_session",
            token,
            httponly=True,
            secure=settings.secure_cookies,
            samesite="strict",
            max_age=28800,
            path="/",
        )
        return {"username": u["username"], "role": u["role"], "csrf": csrf}

    @app.post("/api/v1/auth/logout")
    def logout(request: Request, response: Response, u=Depends(auth)):
        store().remove(
            sessions,
            sessions.c.token_hash == token_hash(request.cookies["intent_session"]),
        )
        response.delete_cookie("intent_session")
        return {"status": "ok"}

    @app.get("/api/v1/auth/me")
    def me(u=Depends(auth)):
        return u

    @app.get("/api/v1/conversations")
    def list_conv(u=Depends(auth)):
        return store().many(
            select(conversations)
            .where(conversations.c.user_id == u["id"])
            .order_by(conversations.c.updated.desc())
            .limit(200)
        )

    @app.post("/api/v1/conversations")
    def new_conv(u=Depends(auth)):
        id = uid()
        now = time.time()
        store().insert(
            conversations,
            id=id,
            user_id=u["id"],
            workspace=u["workspace"],
            title="New conversation",
            created=now,
            updated=now,
        )
        return {"id": id}

    @app.get("/api/v1/conversations/{id}")
    def get_conv(id: str, u=Depends(auth)):
        c = owned_conv(id, u)
        return {
            "conversation": c,
            "turns": [
                serialize(t)
                for t in store().many(
                    select(turns)
                    .where(turns.c.conversation_id == id, turns.c.user_id == u["id"])
                    .order_by(turns.c.created)
                    .limit(300)
                )
            ],
        }

    @app.patch("/api/v1/conversations/{id}")
    def rename(id: str, body: Rename, u=Depends(auth)):
        owned_conv(id, u)
        store().patch(
            conversations,
            [conversations.c.id == id, conversations.c.user_id == u["id"]],
            title=body.title,
        )
        return {"status": "ok"}

    @app.delete("/api/v1/conversations/{id}")
    def delete_conv(id: str, u=Depends(auth)):
        owned_conv(id, u)
        with store().engine.begin() as db:
            condition = (turns.c.conversation_id == id) & (turns.c.user_id == u["id"])
            for table in (feedback, saved):
                db.execute(
                    table.delete().where(
                        table.c.turn_id.in_(select(turns.c.id).where(condition))
                    )
                )
            db.execute(turns.delete().where(condition))
            db.execute(conversations.delete().where(conversations.c.id == id))
        return {"status": "ok"}

    @app.post("/api/v1/chat")
    async def chat(body: Chat, u=Depends(auth)):
        if u["role"] == "viewer":
            raise HTTPException(403, "Execution denied")
        existing = store().one(
            turns, turns.c.request_id == body.request_id, turns.c.user_id == u["id"]
        )
        if existing:
            return serialize(existing)
        id = body.conversation_id or new_conv(u)["id"]
        c = owned_conv(id, u)
        prev = store().many(
            select(turns)
            .where(turns.c.conversation_id == id, turns.c.user_id == u["id"])
            .order_by(turns.c.created.desc())
            .limit(1)
        )
        prior = None
        if prev and prev[0]["state"] == "AWAITING_CLARIFICATION":
            raise HTTPException(
                409, "Resolve or cancel the pending clarification first"
            )
        if prev and prev[0]["state"] in (
            "ANALYZING_INTENT",
            "PLANNING_QUERY",
            "EXECUTING_SQL",
        ):
            raise HTTPException(409, "A request is already processing")
        if prev and prev[0]["state"] == "COMPLETED" and prev[0]["intent"]:
            prior = Intent.model_validate(load(prev[0]["intent"]))
        if not prev:
            store().patch(
                conversations, [conversations.c.id == id], title=body.question[:100]
            )
        t = dict(
            id=uid(),
            conversation_id=id,
            user_id=u["id"],
            question=body.question,
            intent=None,
            response=None,
            state="ANALYZING_INTENT",
            version=1,
            rounds=0,
            created=time.time(),
            updated=time.time(),
            request_id=body.request_id,
        )
        try:
            with store().engine.begin() as db:
                if not db.execute(
                    conversations.update()
                    .where(conversations.c.id == id, conversations.c.user_id == u["id"])
                    .values(updated=time.time())
                ).rowcount:
                    raise HTTPException(404, "Conversation deleted")
                latest = db.execute(
                    select(turns.c.id, turns.c.state)
                    .where(turns.c.conversation_id == id)
                    .order_by(turns.c.created.desc())
                    .limit(1)
                ).first()
                if latest and (
                    not prev
                    or latest.id != prev[0]["id"]
                    or latest.state != prev[0]["state"]
                ):
                    raise HTTPException(
                        409, "Conversation changed. Refresh before retrying."
                    )
                db.execute(turns.insert().values(**t))
        except IntegrityError:
            duplicate = store().one(
                turns, turns.c.request_id == body.request_id, turns.c.user_id == u["id"]
            )
            if duplicate:
                return serialize(duplicate)
            raise HTTPException(409, "Request conflict")
        return await process(t, question=body.question, prior=prior)

    @app.post("/api/v1/clarifications/{id}/respond")
    async def clarify(id: str, body: Clarify, u=Depends(auth)):
        if u["role"] == "viewer":
            raise HTTPException(403, "Execution denied")
        t = owned_turn(id, u)
        if t["state"] != "AWAITING_CLARIFICATION" or t["version"] != body.version:
            raise HTTPException(409, "Clarification is no longer current")
        try:
            i = resolve(
                Intent.model_validate(load(t["intent"])),
                Clarification.model_validate(
                    store().unseal(t["response"])["clarification"]
                ),
                body.value,
            )
        except (ValueError, TypeError):
            raise HTTPException(422, "Invalid clarification value")
        changed = store().patch(
            turns,
            [
                turns.c.id == id,
                turns.c.version == body.version,
                turns.c.state == "AWAITING_CLARIFICATION",
            ],
            state="ANALYZING_INTENT",
            version=t["version"] + 1,
            rounds=t["rounds"] + 1,
            intent=dump(i.model_dump(mode="json")),
            updated=time.time(),
        )
        if changed != 1:
            raise HTTPException(409, "Clarification already submitted")
        return await process(store().one(turns, turns.c.id == id), i=i)

    @app.post("/api/v1/clarifications/{id}/cancel")
    def cancel(id: str, u=Depends(auth)):
        t = owned_turn(id, u)
        n = store().patch(
            turns,
            [turns.c.id == id, turns.c.state == "AWAITING_CLARIFICATION"],
            state="CANCELLED",
            response=store().seal(
                {"status": "cancelled", "answer": "Clarification cancelled."}
            ),
        )
        if not n:
            raise HTTPException(409, "No pending clarification")
        return serialize(store().one(turns, turns.c.id == id))

    @app.get("/api/v1/queries")
    def queries(u=Depends(auth)):
        return [
            serialize(t)
            for t in store().many(
                select(turns)
                .where(turns.c.user_id == u["id"])
                .order_by(turns.c.created.desc())
                .limit(200)
            )
        ]

    @app.get("/api/v1/queries/{id}")
    def query(id: str, u=Depends(auth)):
        return serialize(owned_turn(id, u))

    @app.get("/api/v1/queries/{id}/export")
    def export(id: str, u=Depends(auth)):
        t = owned_turn(id, u)
        r = store().unseal(t["response"]) or {}
        cols = r.get("columns")
        if t["state"] != "COMPLETED" or not cols:
            raise HTTPException(409, "No completed result")
        if u["role"] == "viewer":
            raise HTTPException(403, "Export not permitted")
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(cols)
        for row in r["rows"]:
            w.writerow(
                [
                    (
                        "'" + v
                        if isinstance(v, str)
                        and v.startswith(("=", "+", "-", "@", "\t", "\r"))
                        else v
                    )
                    for v in [row.get(k) for k in cols]
                ]
            )
        store().event(u["id"], "EXPORT", id)
        return Response(
            buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="query-{id}.csv"'},
        )

    @app.get("/api/v1/data-sources")
    def sources(u=Depends(auth)):
        return [
            {
                "id": "configured",
                "name": "Configured analytics database",
                "engine": app.state.business.dialect.name,
                "read_only": True,
                "provider": settings.provider,
            }
        ]

    @app.get("/api/v1/data-sources/configured/schema")
    def schema(u=Depends(auth)):
        return catalog()

    @app.post("/api/v1/data-sources/configured/refresh")
    def refresh(u=Depends(admin)):
        return {"tables": len(catalog(True))}

    @app.get("/api/v1/metrics")
    def metrics(u=Depends(auth)):
        return public_metrics(available(catalog()))

    @app.get("/api/v1/glossary")
    def glossary(u=Depends(auth)):
        return {
            k: [m for m in ids if m in available(catalog())]
            for k, ids in GLOSSARY.items()
        }

    @app.post("/api/v1/feedback")
    def add_feedback(body: Feedback, u=Depends(auth)):
        owned_turn(body.turn_id, u)
        store().insert(
            feedback,
            id=uid(),
            user_id=u["id"],
            turn_id=body.turn_id,
            rating=body.rating,
            comment=body.comment,
            created=time.time(),
        )
        return {"status": "ok"}

    @app.get("/api/v1/saved-queries")
    def list_saved(u=Depends(auth)):
        return store().many(
            select(saved)
            .where(saved.c.user_id == u["id"])
            .order_by(saved.c.created.desc())
        )

    @app.post("/api/v1/saved-queries")
    def add_saved(body: Save, u=Depends(auth)):
        t = owned_turn(body.turn_id, u)
        if t["state"] != "COMPLETED":
            raise HTTPException(409, "Query not completed")
        id = uid()
        store().insert(
            saved,
            id=id,
            user_id=u["id"],
            turn_id=body.turn_id,
            title=body.title,
            created=time.time(),
        )
        return {"id": id}

    @app.delete("/api/v1/saved-queries/{id}")
    def del_saved(id: str, u=Depends(auth)):
        if not store().remove(saved, saved.c.id == id, saved.c.user_id == u["id"]):
            raise HTTPException(404, "Saved query not found")
        return {"status": "ok"}

    @app.get("/api/v1/audit-logs")
    def audits(u=Depends(admin)):
        return store().many(
            select(audit)
            .where(
                audit.c.user_id.in_(
                    select(users.c.id).where(users.c.workspace == u["workspace"])
                )
            )
            .order_by(audit.c.created.desc())
            .limit(200)
        )

    @app.get("/api/v1/admin/users")
    def list_users(u=Depends(admin)):
        return store().many(
            select(users.c.id, users.c.username, users.c.role, users.c.workspace).where(
                users.c.workspace == u["workspace"]
            )
        )

    @app.post("/api/v1/admin/users")
    def add_user(body: UserAdd, u=Depends(admin)):
        if body.role not in ("admin", "analyst", "viewer"):
            raise HTTPException(422, "Invalid role")
        try:
            store().insert(
                users,
                id=uid(),
                username=body.username,
                password_hash=hash_password(body.password),
                role=body.role,
                workspace=u["workspace"],
            )
        except IntegrityError:
            raise HTTPException(409, "Username already exists")
        store().event(u["id"], "USER_CREATED", body.username)
        return {"status": "ok"}

    from .workspace import routes

    routes(app, settings, store, auth, admin)
    from intentsql_mcp.server import install

    manager = install(app, settings, store, auth, admin)
    account_routes(app, settings, store, auth, admin)
    from .library import routes as library_routes

    library_routes(app, settings, store, auth)
    if WEB.exists() and settings.app_env == "test":
        app.mount("/assets", StaticFiles(directory=WEB), name="assets")

        @app.get("/", include_in_schema=False)
        def index():
            return FileResponse(WEB / "index.html")

    else:

        @app.get("/", include_in_schema=False)
        def api_index():
            return {
                "service": "IntentSQL",
                "application": settings.public_origin,
                "health": "/healthz",
            }

    return app


app = create_app()
