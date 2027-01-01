"""A grant narrows an existing IntentSQL principal to one workspace and one source."""

from functools import lru_cache
from urllib.parse import urlsplit
import time, secrets, jwt
from sqlalchemy import Table, Column, String, Text, Float, select, func
from sqlalchemy.exc import IntegrityError
from pydantic import Field
from fastapi import Request, Depends, HTTPException
from app.domain import Strict
from app.accounts import identity
from app.store import m, users, uid, dump, load, token_hash
from app.workspace import connection, jobs, industries
from .catalogue import GROUPS, NEEDS, tool, PROMPTS
from . import VERSION

grants = Table(
    "mcp_grants",
    m,
    Column("id", String(64), primary_key=True),
    *[
        Column(k, String)
        for k in "owner workspace name source scopes digest subject oauth_id schema_hash quality".split()
    ],
    *[Column(k, Float) for k in ("created", "expires", "revoked")],
)
events = Table(
    "mcp_events",
    m,
    Column("id", String(64), primary_key=True),
    *[
        Column(k, String)
        for k in "workspace owner client tool outcome transport analysis".split()
    ],
    Column("created", Float),
    Column("duration", Float),
)


class Denied(Exception):
    pass


def require(condition):
    if not condition:
        raise Denied("Access denied or reference unavailable")


def company_enabled(cfg, source):
    return source in industries or cfg.mcp_allow_company


def current(s, cfg, key, scopes=None):
    g = s.one(grants, grants.c.id == key)
    require(
        cfg.mcp_enabled
        and g
        and not g["revoked"]
        and g["expires"] > time.time()
        and company_enabled(cfg, g["source"])
    )
    u = s.one(users, users.c.id == g["owner"], users.c.workspace == g["workspace"])
    profile = identity(s, g["owner"])
    require(
        u
        and u["role"] == "admin"
        and not profile.get("suspended")
        and profile.get("verified") is not False
    )
    allowed = set(load(g["scopes"]))
    g["permissions"] = allowed if scopes is None else allowed.intersection(scopes)
    require(g["permissions"])
    return g


@lru_cache(maxsize=4)
def jwks(url):
    return jwt.PyJWKClient(url, timeout=5, lifespan=300)


def managed(cfg):
    return (
        cfg.app_env == "production"
        and cfg.render_host(cfg.render_external_hostname)
        and not cfg.mcp_issuer
        and not cfg.mcp_jwks_url
        and bool(cfg.data_key)
    )


def origin(cfg, r):
    host = r.url.hostname
    if cfg.render_host(host):
        return "https://" + host
    if cfg.public_origin == "https://" + str(host):
        return cfg.public_origin
    raise HTTPException(400, "Invalid resource host")


def signing_key(cfg):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    return HKDF(
        algorithm=hashes.SHA256(), length=32, salt=None, info=b"intentsql/mcp/oauth/v1"
    ).derive(cfg.data_key.encode())


def authenticate(s, cfg, token, issuer=None):
    require(token and len(token) < 8192)
    if managed(cfg):
        require(issuer)
        claims = jwt.decode(
            token,
            signing_key(cfg),
            algorithms=["HS256"],
            issuer=issuer,
            audience=issuer + "/mcp",
            options={"require": ["sub", "iss", "aud", "iat", "exp", "scope"]},
        )
        g = current(s, cfg, claims["sub"], claims["scope"].split())
        require(
            g["oauth_id"] == g["id"] and not g["subject"] and g["source"] in industries
        )
        g["expires"] = min(g["expires"], claims["exp"])
        return g
    if token.startswith("isql_"):
        require(cfg.app_env != "production")
        row = s.one(grants, grants.c.digest == token_hash(token))
        require(row and not row["subject"])
        return current(s, cfg, row["id"])
    require(
        all(
            v.startswith("https://")
            for v in [cfg.mcp_issuer, cfg.mcp_jwks_url, cfg.mcp_audience]
        )
    )
    key = jwks(cfg.mcp_jwks_url).get_signing_key_from_jwt(token)
    payload = jwt.decode(
        token,
        key.key,
        algorithms=["RS256"],
        issuer=cfg.mcp_issuer,
        audience=cfg.mcp_audience,
        options={"require": ["iss", "sub", "exp", "iat", "aud", "scope"]},
    )
    client = payload.get("client_id") or payload.get("azp")
    require(
        isinstance(client, str)
        and client
        and payload["sub"]
        and isinstance(payload["scope"], str)
    )
    require(payload.get("azp", client) == client and payload["aud"] == cfg.mcp_audience)
    row = s.one(grants, grants.c.subject == payload["sub"], grants.c.oauth_id == client)
    require(row)
    g = current(s, cfg, row["id"], payload["scope"].split())
    g["expires"] = min(g["expires"], payload["exp"])
    return g


def log(s, g, name, outcome, transport, start, analysis=None):
    s.insert(
        events,
        id=uid(),
        client=g["id"],
        workspace=g["workspace"],
        owner=g["owner"],
        tool=name,
        outcome=outcome,
        transport=transport,
        created=time.time(),
        duration=round((time.monotonic() - start) * 1000, 2),
        analysis=analysis,
    )


class Grant(Strict):
    name: str = Field(min_length=2, max_length=80)
    source: str = Field(min_length=1, max_length=60)
    scopes: list[str] = Field(min_length=1, max_length=len(GROUPS))
    hours: int = Field(default=8, ge=1, le=24)
    subject: str = Field(default="", max_length=240)
    oauth_id: str = Field(default="", max_length=240)
    consent: bool


def provision(s, cfg, u, body):
    if (
        not cfg.mcp_enabled
        or not body.consent
        or not company_enabled(cfg, body.source)
        or set(body.scopes) - GROUPS.keys()
    ):
        raise HTTPException(403, "Source, consent or scope unavailable")
    machine = managed(cfg)
    if machine and (body.source not in industries or body.subject or body.oauth_id):
        raise HTTPException(403, "Service clients require a demo source")
    if bool(body.subject) != bool(body.oauth_id) or (
        cfg.app_env == "production" and not body.subject and not machine
    ):
        raise HTTPException(
            422, "Provide the issuer subject and registered OAuth client ID"
        )
    if body.subject and not all(
        v.startswith("https://")
        for v in (cfg.mcp_issuer, cfg.mcp_jwks_url, cfg.mcp_audience)
    ):
        raise HTTPException(422, "Configure the TLS issuer, keys and audience first")
    token = None if body.subject else "isql_" + secrets.token_urlsafe(36)
    key = uid()
    if machine:
        token = secrets.token_urlsafe(40)
    expires = time.time() + body.hours * 3600
    try:
        s.insert(
            grants,
            id=key,
            owner=u["id"],
            workspace=u["workspace"],
            name=body.name,
            source=body.source,
            scopes=dump(sorted(set(body.scopes))),
            created=time.time(),
            expires=expires,
            subject=body.subject or None,
            oauth_id=key if machine else body.oauth_id or None,
            digest=token_hash(token) if token else None,
        )
    except IntegrityError:
        raise HTTPException(409, "This identity already has a grant")
    s.event(u["id"], "MCP_GRANTED", key)
    return dict(id=key, token=token, expires=expires)


def management(app, cfg, store, auth, admin):
    from mcp.shared.version import SUPPORTED_PROTOCOL_VERSIONS
    from importlib.metadata import version

    @app.get("/api/mcp/overview")
    def overview(request: Request, operator: bool = False, u=Depends(auth)):
        if operator and not u["operator"]:
            raise HTTPException(403, "Operator MFA required")
        g = select(grants)
        a = select(events)
        if not operator:
            g = g.where(grants.c.owner == u["id"], grants.c.workspace == u["workspace"])
            a = a.where(events.c.owner == u["id"], events.c.workspace == u["workspace"])
        records = store().many(g.order_by(grants.c.created.desc()).limit(100))
        clients = [
            {
                k: v
                for k, v in x.items()
                if k in ("id", "name", "source", "created", "expires", "revoked")
            }
            | dict(
                scopes=load(x["scopes"]),
                mode="Service"
                if x["oauth_id"] == x["id"]
                else "OAuth"
                if x["subject"]
                else "Local",
            )
            for x in records
        ]
        return dict(
            enabled=cfg.mcp_enabled,
            company=cfg.mcp_allow_company,
            version=VERSION,
            protocols=SUPPORTED_PROTOCOL_VERSIONS,
            sdk=version("mcp"),
            machine=managed(cfg),
            endpoint=origin(cfg, request) + "/mcp"
            if managed(cfg)
            else cfg.mcp_audience or "http://localhost:8000/mcp",
            scopes=list(GROUPS),
            clients=clients,
            oauth=bool(cfg.mcp_issuer),
            production=cfg.app_env == "production",
            activity=store().many(a.order_by(events.c.created.desc()).limit(100)),
            prompts=list(PROMPTS),
            tools=[
                dict(
                    name=n,
                    description=tool(n).description,
                    scopes=sorted(NEEDS[n]),
                    schema=tool(n).inputSchema,
                )
                for n in NEEDS
            ],
        )

    @app.post("/api/mcp/clients")
    def create(body: Grant, u=Depends(admin)):
        connection(body.source, u["workspace"], app.state.business, cfg, store())
        return provision(store(), cfg, u, body)

    @app.delete("/api/mcp/clients/{key}")
    def revoke(key: str, u=Depends(auth)):
        s = store()
        rule = grants.c.id == key
        if not u["operator"]:
            rule = (
                rule
                & (grants.c.workspace == u["workspace"])
                & (grants.c.owner == u["id"])
            )
        if not s.patch(
            grants,
            [rule, grants.c.revoked.is_(None)],
            revoked=time.time(),
            digest=None,
            subject=None,
            oauth_id=None,
        ):
            raise HTTPException(404, "Client unavailable")
        s.patch(
            jobs,
            [
                jobs.c.mcp_client == key,
                jobs.c.state.in_(
                    ["queued", "running", "needs_clarification", "planned"]
                ),
            ],
            state="cancelled",
            updated=time.time(),
        )
        s.event(u["id"], "MCP_REVOKED", key)
        return {"revoked": True}
