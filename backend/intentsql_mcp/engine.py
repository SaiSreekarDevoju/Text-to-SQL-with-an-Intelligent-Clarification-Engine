"""MCP uses the workspace compiler, intent parser, durable worker and encrypted results."""

import time, hashlib, json, csv, io
from datetime import date
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from app.store import uid, dump, load, token_hash
from app.domain import local_today
from app.workspace import jobs, connection, measures, business_metrics, industries
from app.library import docs
from app.explore import catalog, plan, run, norm
from app.intelligence import interpret
from .access import grants, events, current, require, Denied, log
from .catalogue import NEEDS, validators, OUTPUT
from jsonschema import Draft202012Validator

output_validator = Draft202012Validator(OUTPUT)


def digest(x):
    return hashlib.sha256(
        json.dumps(x, sort_keys=True, default=str).encode()
    ).hexdigest()


def metadata(tables):
    return {
        name: dict(
            columns=fields,
            keys=[c.name for c in t.primary_key if c.name in fields],
            links={
                fk.parent.name: fk.target_fullname
                for fk in t.foreign_keys
                if fk.parent.name in fields
                and fk.target_fullname.split(".")[-2] in tables
                and fk.target_fullname.split(".")[-1]
                in tables[fk.target_fullname.split(".")[-2]][1]
            },
        )
        for name, (t, fields) in tables.items()
    }


def limits(cfg, g):
    return cfg.model_copy(
        update=dict(
            max_rows=min(cfg.max_rows, cfg.mcp_max_rows),
            max_bytes=min(cfg.max_bytes, 64000),
            enable_model=cfg.enable_model and g["source"] in industries,
            inference_timeout=min(cfg.inference_timeout, 30),
        )
    )


def minimum(cfg, g):
    return 1 if g["source"] in industries else cfg.mcp_min_group


def compile_plan(engine, tables, p, cfg, g, metrics):
    require(p["table"] in tables)
    if g["source"] not in industries:
        require(not p.get("parent") and not (p.get("group") or "").endswith("id"))
        require(p.get("op") not in ("min", "max"))
    preview = run(
        engine,
        tables,
        p,
        limits(cfg, g),
        local_today(cfg.business_timezone),
        preview_only=True,
        minimum=minimum(cfg, g),
    )
    signature = digest(
        [
            metadata(tables),
            metrics,
            p,
            preview,
            g["id"],
            g["source"],
            g["workspace"],
            g["owner"],
            g["scopes"],
            engine.url.render_as_string(hide_password=True)
            if g["source"] == "organization"
            else engine.dialect.name,
            minimum(cfg, g),
            cfg.mcp_max_rows,
        ]
    )
    return preview, signature


def worker_plan(s, cfg, j, engine, tables, approved):
    g = current(s, cfg, j["mcp_client"])
    packet = s.unseal(j["mcp_plan"])
    require(
        j["mcp_expires"] > time.time()
        and g["source"] == j["source"]
        and g["owner"] == j["owner"]
        and g["workspace"] == j["workspace"]
    )
    require("query:execute" in g["permissions"] and "query:execute" in packet["scopes"])
    _, fingerprint = compile_plan(engine, tables, packet["intent"], cfg, g, approved)
    require(fingerprint == packet["signature"])
    return packet["intent"], limits(cfg, g), minimum(cfg, g)


def job_view(s, g, j, results=False, offset=0, limit=50):
    state = j["state"]
    r = s.unseal(j["result"]) or {}
    info = dict(
        status=state,
        analysis_id=j["id"],
        query_id=j["id"],
        database_id=j["source"],
        version=j["mcp_version"],
        execution_permitted=False,
        expires=j["mcp_expires"],
        trace_reference=j["id"],
    )
    if state == "needs_clarification":
        info.update(
            status="clarification_required",
            clarification_id=j["id"],
            question=r["question"],
            options=[dict(id=str(i + 1), label=x) for i, x in enumerate(r["choices"])],
        )
        if r.get("proposal"):
            info["proposed_intent"] = r["proposal"]
    elif state == "planned":
        info.update(
            status="ready",
            resolved_intent=r["intent"],
            plan_id=j["id"],
            execution_permitted="query:execute" in g["permissions"],
        )
    elif state == "completed" and results:
        require("results:read" in g["permissions"])
        rows = r["rows"][offset : offset + limit]
        page = dict(
            columns=r["columns"],
            rows=rows,
            row_count=len(rows),
            offset=offset,
            truncated=r["truncated"],
            next_offset=offset + len(rows)
            if offset + len(rows) < len(r["rows"])
            else None,
            start=r.get("start"),
            end_exclusive=r.get("end_exclusive"),
        )
        if "previous" in r:
            page["previous"] = {
                k: v
                for k, v in r["previous"].items()
                if k in ("rows", "start", "end_exclusive", "truncated")
            }
        info.update(
            result=page,
            answer=r["answer"],
            resolved_intent=r["intent"],
            duration_ms=r["duration_ms"],
            verification=dict(
                intent_validated=True,
                permissions_verified=True,
                sql_validated=True,
                execution_successful=True,
            ),
        )
    elif state in ("queued", "running"):
        info.update(stage=j.get("stage"), poll_with="get_query_status")
    elif state in ("unsupported", "restricted", "failed"):
        info["message"] = (
            "Analysis could not be completed. Check source and supported measures."
        )
    return info


class Analysis:
    def __init__(self, app, cfg, g):
        self.app, self.cfg, self.g = app, cfg, g
        self.s = app.state.store
        self.source = g["source"]
        self.engine, self.scope = connection(
            self.source, g["workspace"], app.state.business, cfg, self.s
        )
        self._tables = None
        self.owned = (
            (jobs.c.owner == g["owner"])
            & (jobs.c.workspace == g["workspace"])
            & (jobs.c.source == self.source)
        )
        self.bound = self.owned & (jobs.c.mcp_client == g["id"])

    @property
    def tables(self):
        if self._tables is None:
            self._tables = catalog(self.engine, self.scope)
        return self._tables

    @property
    def metrics(self):
        return measures(self.s, self.g["workspace"], self.source) | business_metrics(
            self.source
        )

    def job(self, key):
        j = self.s.one(jobs, self.bound, jobs.c.id == key)
        require(j and j["mcp_expires"] > time.time())
        return j

    def view(self, j, results=False, **kw):
        return job_view(self.s, self.g, j, results, **kw)

    def submit(self, name, a):
        g, s = self.g, self.s
        parent = None
        prior = None
        pending = None
        q = a.get("question", "").strip()
        answer = a.get("answer", "")
        if name == "run_saved_query":
            saved = s.one(
                jobs,
                self.owned,
                jobs.c.saved != "",
                jobs.c.id == a["saved_id"],
                jobs.c.state == "completed",
            )
            require(saved and not saved["parent_job"] and not saved["mcp_client"])
            q = saved["question"]
        if "analysis_id" in a:
            parent = self.job(a["analysis_id"])
        rid = token_hash(
            dump([g["id"], name, a.get("request_id") or (a if answer else uid())])
        )
        existing = s.one(jobs, self.bound, jobs.c.request_id == rid)
        if existing:
            require(s.unseal(existing["mcp_plan"])["input"] == digest(a))
            return self.view(self.job(existing["id"]))
        if parent:
            if answer:
                require(
                    parent["state"] == "needs_clarification"
                    and a.get("clarification_id") == parent["id"]
                    and not q
                )
                pending = s.unseal(parent["result"])
                q = parent["question"]
            else:
                require(
                    q
                    and "analysis:create" in g["permissions"]
                    and parent["state"] in ("completed", "planned")
                )
                prior = s.unseal(parent["result"])["intent"]
        require(q)
        metrics = self.metrics
        tables = self.tables
        revision = digest([metadata(tables), metrics])
        if parent:
            require(s.unseal(parent["mcp_plan"])["revision"] == revision)
        p = None
        trace = {"provider": "clarification"}
        if pending:
            options = pending["choices"]
            if answer.isdigit() and 1 <= int(answer) <= len(options):
                answer = options[int(answer) - 1]
            require(answer in options)
            if pending.get("proposal"):
                p = pending["proposal"]
            elif pending.get("alternatives"):
                p = plan(pending["alternatives"][answer], tables)
            elif pending.get("partial"):
                p = plan("Now " + answer, tables, pending["partial"])
            elif pending.get("append_table"):
                q = q.strip(" ?. ") + " " + answer
            elif pending.get("replace"):
                q = answer + pending.get("suffix", "")
            else:
                raise Denied()
        if p is None:
            p, trace = interpret(q, tables, prior, metrics, limits(self.cfg, g))
        if trace["provider"] == "ollama" and not p.get("status"):
            p = dict(
                status="needs_clarification",
                question="Confirm this interpretation before running it.",
                choices=["Confirm analysis"],
                proposal=p,
            )
        now = time.time()
        packet = dict(
            input=digest(a),
            revision=revision,
            scopes=sorted(g["permissions"]),
            answer=answer,
            trace=trace,
        )
        if "status" in p:
            state = p["status"]
            result = p
        else:
            preview, fingerprint = compile_plan(
                self.engine, tables, p, self.cfg, g, metrics
            )
            packet.update(intent=p, signature=fingerprint, preview=preview)
            state = "planned"
            result = dict(intent=p)
            if (
                name in ("ask_data", "continue_analysis", "run_saved_query")
                and "query:execute" in g["permissions"]
            ):
                state = "queued"
        key = uid()
        row = dict(
            id=key,
            owner=g["owner"],
            workspace=g["workspace"],
            question=q,
            source=self.source,
            mcp_client=g["id"],
            mcp_plan=s.seal(packet),
            mcp_expires=min(g["expires"], now + 1800),
            mcp_version=parent["mcp_version"] + 1 if parent else 1,
            request_id=rid,
            created=now,
            updated=now,
            parent_job=parent["id"] if parent else None,
            state=state,
            result=s.seal(result),
        )
        require(row["mcp_expires"] > now)
        current(s, self.cfg, g["id"], g["permissions"])
        try:
            with s.engine.begin() as db:
                if pending:
                    require(
                        db.execute(
                            jobs.update()
                            .where(
                                self.bound,
                                jobs.c.id == parent["id"],
                                jobs.c.state == "needs_clarification",
                            )
                            .values(state="resolved", updated=now)
                        ).rowcount
                        == 1
                    )
                db.execute(jobs.insert().values(**row))
        except IntegrityError:
            return self.view(
                self.job(s.one(jobs, self.bound, jobs.c.request_id == rid)["id"])
            )
        return self.view(row)

    def execute(self, name, a):
        if name in (
            "ask_data",
            "analyze_question",
            "revise_intent",
            "continue_analysis",
            "clarify_intent",
            "run_saved_query",
        ):
            return self.submit(name, a)
        s, g = self.s, self.g
        key = a.get("analysis_id") or a.get("plan_id")
        j = self.job(key)
        state = j["state"]
        raw = s.unseal(j["result"]) or {}
        packet = s.unseal(j["mcp_plan"])
        if name in (
            "generate_sql",
            "validate_query",
            "estimate_query_cost",
            "execute_query",
        ):
            if name == "execute_query" and state in ("running", "completed", "queued"):
                return self.view(j)
            require(state == "planned")
            preview, fingerprint = compile_plan(
                self.engine, self.tables, packet["intent"], self.cfg, g, self.metrics
            )
            require(
                fingerprint == packet["signature"]
                and "query:execute" in packet["scopes"]
                if name == "execute_query"
                else fingerprint == packet["signature"]
            )
            if name == "execute_query":
                require(
                    s.patch(
                        jobs,
                        [self.bound, jobs.c.id == key, jobs.c.state == "planned"],
                        state="queued",
                        updated=time.time(),
                    )
                )
                return self.view(self.job(key))
            out = dict(
                status="validated",
                plan_id=key,
                fingerprint=fingerprint,
                cost=dict(
                    method="structural upper bound on returned rows, not scan cost",
                    joins=int(bool(packet["intent"].get("parent"))),
                    grouped=bool(packet["intent"].get("group")),
                    max_rows=limits(self.cfg, g).max_rows,
                ),
            )
            if name == "generate_sql":
                out.update(preview)
            return out
        if name in ("cancel_query", "cancel_clarification"):
            allowed = (
                ["needs_clarification"]
                if name == "cancel_clarification"
                else ["queued", "running", "planned", "needs_clarification"]
            )
            require(
                s.patch(
                    jobs,
                    [self.bound, jobs.c.id == key, jobs.c.state.in_(allowed)],
                    state="cancelled",
                    updated=time.time(),
                )
            )
            return self.view(self.job(key))
        if name == "get_clarification":
            require(state == "needs_clarification")
        if name in ("get_query_status", "get_clarification"):
            return self.view(j)
        if name == "get_analysis_trace":
            return dict(
                status=state,
                analysis_id=key,
                provider=packet["trace"]["provider"],
                fingerprint=packet.get("signature"),
                version=j["mcp_version"],
                parent=j["parent_job"],
                created=j["created"],
                updated=j["updated"],
            )
        if name in ("get_resolved_intent", "explain_query"):
            require(state in ("completed", "planned"))
            return dict(
                status=state,
                analysis_id=key,
                resolved_intent=packet["intent"],
                start=packet["preview"]["start"],
                end_exclusive=packet["preview"]["end_exclusive"],
            )
        if name == "get_query_result" and state in (
            "queued",
            "running",
            "cancelled",
            "failed",
            "unsupported",
            "restricted",
        ):
            return self.view(j)
        require(state == "completed")
        if name == "suggest_followups":
            fields = self.tables[raw["intent"]["table"]][1]
            return dict(
                status="ok",
                suggestions=[
                    "Break down the same result by " + norm(k) + "."
                    for k, v in fields.items()
                    if v in ("TEXT", "VARCHAR")
                ][:5],
            )
        if name == "compare_results":
            other = self.job(a["other_id"])
            require(other["state"] == "completed")
            return dict(
                status="completed",
                result=dict(
                    first=self.view(j, True)["result"],
                    second=self.view(other, True)["result"],
                ),
            )
        if name == "generate_report":
            report_id = uid()
            s.insert(
                docs,
                id=report_id,
                workspace=g["workspace"],
                owner=g["owner"],
                kind="report",
                title=a["title"],
                body=s.seal(
                    dict(
                        job=key,
                        question=j["question"],
                        source=self.source,
                        answer=raw["answer"],
                    )
                ),
                created=time.time(),
            )
            return dict(status="completed", report_id=report_id, analysis_id=key)
        if name == "export_results":
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(raw["columns"])
            for row in raw["rows"]:
                w.writerow(
                    [
                        "'" + v
                        if isinstance(v, str)
                        and v.lstrip().startswith(("=", "+", "-", "@"))
                        else v
                        for v in row.values()
                    ]
                )
            return dict(
                status="completed", csv=buf.getvalue(), truncated=raw["truncated"]
            )
        out = self.view(j, True, offset=a.get("offset", 0), limit=a.get("limit", 50))
        if name == "get_chart_data":
            out.update(chart="bar" if len(raw["columns"]) == 2 else "scalar")
        return out

    def dispatch(self, n, a):
        s, g = self.s, self.g
        if n == "list_databases":
            return dict(databases=[self.source])
        if n == "get_database_info":
            return dict(database_id=self.source, dialect=self.engine.dialect.name)
        if n == "get_database_health":
            with self.engine.connect() as db:
                db.exec_driver_sql("SELECT 1")
            return dict(available=True)
        if n in ("get_report", "get_report_status"):
            doc = s.one(
                docs,
                docs.c.owner == g["owner"],
                docs.c.workspace == g["workspace"],
                docs.c.kind == "report",
                docs.c.id == a["report_id"],
            )
            require(doc)
            body = s.unseal(doc["body"])
            j = self.job(body["job"])
            return self.view(j, n == "get_report") | dict(title=doc["title"])
        if n == "list_saved_queries":
            return dict(
                queries=s.many(
                    select(jobs.c.id, jobs.c.saved)
                    .where(
                        self.owned,
                        jobs.c.saved != "",
                        jobs.c.state == "completed",
                        jobs.c.parent_job.is_(None),
                        jobs.c.mcp_client.is_(None),
                    )
                    .limit(50)
                )
            )
        if (
            n in ("ask_data", "analyze_question", "run_saved_query")
            or "analysis_id" in a
            or "plan_id" in a
        ):
            return self.execute(n, a)
        if n == "list_metrics":
            return dict(metrics=list(self.metrics))
        if n == "search_glossary":
            return dict(
                entries={
                    k: v
                    for k, v in self.metrics.items()
                    if a["search"] == "_"
                    or norm(a["search"]).lower() in norm(k).lower()
                }
            )
        if "metric" in a:
            require(a["metric"] in self.metrics)
            return dict(metric=a["metric"], definition=self.metrics[a["metric"]])
        meta = metadata(self.tables)
        if n == "list_schemas":
            return dict(
                schemas=sorted({t.schema or "default" for t, _ in self.tables.values()})
            )
        if n == "list_tables":
            return dict(tables=list(meta))
        if n == "explore_schema":
            return dict(tables=meta)
        if n == "describe_table":
            require(a["table_id"] in meta)
            return meta[a["table_id"]]
        if n == "get_relationships":
            return dict(relationships={k: v["links"] for k, v in meta.items()})
        if n == "search_schema":
            return dict(
                tables={
                    k: v
                    for k, v in meta.items()
                    if norm(a["search"]) in norm(k + " " + " ".join(v["columns"]))
                }
            )
        if n == "get_business_context":
            return dict(tables=list(meta), metrics=self.metrics)
        if n == "suggest_questions":
            return dict(questions=["Count " + norm(k) + "." for k in list(meta)[:8]])
        if n == "detect_schema_changes":
            h = digest(meta)
            s.patch(grants, [grants.c.id == g["id"]], schema_hash=h)
            return dict(
                baseline=g["schema_hash"] is None,
                changed=bool(g["schema_hash"] and g["schema_hash"] != h),
                fingerprint=h,
            )
        if n == "get_data_quality_summary":
            return dict(summary=s.unseal(g["quality"]))
        require(
            n in ("check_data_quality", "check_data_freshness")
            and self.source in industries
        )
        out = {}
        with self.engine.connect() as db:
            for key, (t, fields) in list(self.tables.items())[:20]:
                expr = [func.count().label("records")]
                for k, v in fields.items():
                    if "DATE" in v:
                        expr.append(func.max(t.c[k]).label("latest_" + k))
                    if n == "check_data_quality":
                        expr.append(
                            (func.count() - func.count(t.c[k])).label("missing_" + k)
                        )
                out[key] = dict(
                    db.execute(select(*expr).select_from(t)).mappings().one()
                )
        summary = json.loads(
            json.dumps(dict(tables=out, checked=time.time()), default=str)
        )
        if n == "check_data_quality":
            s.patch(grants, [grants.c.id == g["id"]], quality=s.seal(summary))
        return dict(summary=summary)


def invoke(app, cfg, g, name, a, transport):
    start = time.monotonic()
    s = app.state.store
    outcome = "denied"
    ref = None
    try:
        fresh = current(s, cfg, g["id"])
        require(
            g["expires"] > time.time()
            and all(g[k] == fresh[k] for k in ("source", "workspace", "owner"))
            and g["permissions"] <= fresh["permissions"]
        )
        require(
            name in NEEDS
            and NEEDS[name] <= g["permissions"]
            and validators[name].is_valid(a)
            and a.get("database_id", g["source"]) == g["source"]
        )
        with s.engine.connect() as db:
            require(
                db.scalar(
                    select(func.count())
                    .select_from(events)
                    .where(
                        events.c.client == g["id"], events.c.created > time.time() - 60
                    )
                )
                < 120
            )
        out = {"status": "ok", **Analysis(app, cfg, g).dispatch(name, a)}
        require(
            g["expires"] > time.time()
            and g["permissions"] <= current(s, cfg, g["id"])["permissions"]
        )
        data = json.dumps(out, default=str, allow_nan=False)
        require(len(data.encode()) < 160000)
        output_validator.validate(out)
        outcome = out["status"]
        ref = out.get("analysis_id")
        return json.loads(data)
    finally:
        log(s, g, name if name in NEEDS else "unknown", outcome, transport, start, ref)
