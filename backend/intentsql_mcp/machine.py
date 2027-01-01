"""OAuth 2.0 confidential clients for the hosted demonstration."""

import secrets, time, jwt
from urllib.parse import parse_qs
from fastapi import Request, Depends, HTTPException
from fastapi.security import HTTPBasic
from starlette.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from app.workspace import throttle, industries
from .access import (
    managed,
    origin,
    current,
    Denied,
    require,
    token_hash,
    signing_key,
    GROUPS,
)


def reply(data, status=200):
    headers = {"Cache-Control": "no-store", "Pragma": "no-cache"}
    if status == 401:
        headers["WWW-Authenticate"] = 'Basic realm="IntentSQL"'
    return JSONResponse(data, status_code=status, headers=headers)


def install_tokens(app, cfg, store):
    def issuer(r):
        if not managed(cfg) or not cfg.mcp_enabled:
            raise HTTPException(404)
        return origin(cfg, r)

    @app.get("/.well-known/oauth-authorization-server")
    def discovery(request: Request):
        base = issuer(request)
        return dict(
            issuer=base,
            token_endpoint=base + "/api/mcp/token",
            token_endpoint_auth_methods_supported=["client_secret_basic"],
            grant_types_supported=["client_credentials"],
            response_types_supported=[],
            scopes_supported=list(GROUPS),
        )

    def issue(base, auth, form):
        s = store()
        try:
            require(auth and 0 < len(auth.username) <= 64 and len(auth.password) <= 100)
            throttle(s, "mcp:" + auth.username)
            g = current(s, cfg, auth.username)
            require(
                g["id"] == g["oauth_id"]
                and not g["subject"]
                and g["source"] in industries
                and secrets.compare_digest(g["digest"], token_hash(auth.password))
            )
        except Denied:
            return reply(dict(error="invalid_client"), 401)
        if form.get("grant_type") != ["client_credentials"]:
            return reply(dict(error="unsupported_grant_type"), 400)
        if form.get("resource") != [base + "/mcp"]:
            return reply(dict(error="invalid_target"), 400)
        scopes = set(form["scope"][0].split()) if "scope" in form else g["permissions"]
        if not scopes or not scopes <= g["permissions"]:
            return reply(dict(error="invalid_scope"), 400)
        now = int(time.time())
        exp = min(int(g["expires"]), now + 300)
        if exp <= now:
            return reply(dict(error="invalid_client"), 401)
        scope = " ".join(sorted(scopes))
        token = jwt.encode(
            dict(
                iss=base,
                sub=g["id"],
                client_id=g["id"],
                scope=scope,
                aud=base + "/mcp",
                iat=now,
                exp=exp,
                jti=secrets.token_hex(16),
            ),
            signing_key(cfg),
            algorithm="HS256",
        )
        return reply(
            dict(
                access_token=token,
                token_type="Bearer",
                expires_in=exp - now,
                scope=scope,
            )
        )

    @app.post("/api/mcp/token")
    async def exchange(request: Request, auth=Depends(HTTPBasic(auto_error=False))):
        base = issuer(request)
        raw = await request.body()
        try:
            if (
                len(raw) > 4096
                or request.headers.get("content-type", "").split(";")[0]
                != "application/x-www-form-urlencoded"
            ):
                raise ValueError
            form = parse_qs(
                raw.decode(),
                keep_blank_values=True,
                max_num_fields=8,
                strict_parsing=True,
            )
            if any(len(v) != 1 for v in form.values()):
                raise ValueError
        except ValueError:
            return reply(dict(error="invalid_request"), 400)
        return await run_in_threadpool(issue, base, auth, form)
