import secrets, time, os, smtplib, ssl, pyotp
from email.message import EmailMessage
from pathlib import Path
from typing import Literal
from fastapi import HTTPException, Depends, Request, BackgroundTasks
from pydantic import EmailStr, Field
from sqlalchemy import (
    Table,
    Column,
    String,
    Boolean,
    Float,
    BigInteger,
    Text,
    select,
    func,
)
from sqlalchemy.exc import IntegrityError
from .domain import Strict
from .store import m, uid, users, token_hash, hash_password, sessions

identities = Table(
    "identities",
    m,
    Column("user_id", String, primary_key=True),
    Column("email", String),
    Column("verified", Boolean),
    Column("suspended", Boolean),
    Column("secret", Text),
    Column("enabled", Boolean),
    Column("last_step", BigInteger),
)
tokens = Table(
    "capabilities",
    m,
    Column("digest", String, primary_key=True),
    Column("user_id", String),
    Column("purpose", String),
    Column("expires", Float),
    Column("payload", Text),
)


class Email(Strict):
    email: EmailStr


class Invite(Email):
    role: Literal["analyst", "viewer"] = "analyst"


class Redeem(Strict):
    token: str = Field(min_length=20, max_length=150)
    password: str | None = Field(None, min_length=12, max_length=128)
    username: str | None = Field(
        None, min_length=3, max_length=80, pattern="^[A-Za-z0-9_.@-]+$"
    )


class Code(Strict):
    code: str = Field(pattern="^[0-9]{6}$")


class CloseAccount(Strict):
    password: str = Field(max_length=128)
    confirm: Literal["DELETE"]


class Toggle(Strict):
    suspended: bool


def identity(s, user):
    return s.one(identities, identities.c.user_id == user) or {}


def verify_code(s, user, profile, code):
    step = int(time.time()) // 30
    if (
        not profile.get("secret")
        or not pyotp.TOTP(s.unseal(profile["secret"])).verify(code)
        or not s.patch(
            identities,
            [identities.c.user_id == user, identities.c.last_step < step],
            last_step=step,
        )
    ):
        raise HTTPException(401, "Invalid or reused authenticator code")


def issue(s, cfg, user, action, address, extra=None):
    token = secrets.token_urlsafe(36)
    s.insert(
        tokens,
        digest=token_hash(token),
        user_id=user,
        purpose=action,
        expires=time.time() + 1800,
        payload=s.seal(extra or {}),
    )
    msg = EmailMessage()
    msg["To"] = address
    msg["From"] = cfg.mail_from
    msg["Subject"] = "IntentSQL · " + action.replace("-", " ")
    msg.set_content(
        f"Use this link within 30 minutes. Ignore it if you did not request it.\n{cfg.public_origin}/{action}#token={token}"
    )
    if cfg.smtp_host:
        with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=10) as mail:
            mail.starttls(context=ssl.create_default_context())
            if cfg.smtp_user:
                mail.login(cfg.smtp_user, cfg.smtp_password)
            mail.send_message(msg)
    elif cfg.app_env != "production":
        folder = Path(".mailbox")
        folder.mkdir(mode=0o700, exist_ok=True)
        with open(
            os.open(
                folder / (uid() + ".eml"), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
            ),
            "wb",
        ) as f:
            f.write(msg.as_bytes())
    else:
        raise HTTPException(503, "Mail transport unavailable")


def account_routes(app, cfg, store, auth, admin):
    from .workspace import throttle, jobs, orgs, spaces, heartbeat

    @app.post("/api/recovery")
    def recovery(body: Email, request: Request, background: BackgroundTasks):
        s = store()
        throttle(s, "recover:" + request.client.host, "mail:" + body.email.lower())
        profile = s.one(identities, identities.c.email == body.email.lower())
        if profile and not profile["suspended"]:
            background.add_task(
                issue,
                s,
                cfg,
                profile["user_id"],
                "reset-password" if profile["verified"] else "verify-email",
                profile["email"],
            )
        return {"ok": True}

    @app.post("/api/invitations")
    def invite(body: Invite, u=Depends(admin)):
        issue(
            store(),
            cfg,
            u["id"],
            "accept-invitation",
            body.email,
            dict(role=body.role, email=body.email.lower(), workspace=u["workspace"]),
        )
        store().event(u["id"], "INVITED", u["workspace"])
        return {"ok": True}

    @app.post("/api/redeem/{action}")
    def redeem(action: str, body: Redeem):
        s = store()
        digest = token_hash(body.token)
        try:
            with s.engine.begin() as db:
                t = (
                    db.execute(
                        tokens.delete()
                        .where(
                            tokens.c.digest == digest,
                            tokens.c.purpose == action,
                            tokens.c.expires > time.time(),
                        )
                        .returning(tokens)
                    )
                    .mappings()
                    .first()
                )
                if not t:
                    raise HTTPException(400, "Link expired or already used")
                user = t["user_id"]
                info = s.unseal(t["payload"])
                if action == "verify-email":
                    db.execute(
                        identities.update()
                        .where(identities.c.user_id == user)
                        .values(verified=True)
                    )
                elif not body.password:
                    raise HTTPException(422, "Password required")
                elif action == "reset-password":
                    db.execute(
                        users.update()
                        .where(users.c.id == user)
                        .values(password_hash=hash_password(body.password))
                    )
                    db.execute(sessions.delete().where(sessions.c.user_id == user))
                    db.execute(
                        tokens.delete().where(
                            tokens.c.user_id == user, tokens.c.purpose == action
                        )
                    )
                elif action == "accept-invitation":
                    if not body.username or not db.scalar(
                        select(users.c.id).where(
                            users.c.id == user,
                            users.c.workspace == info["workspace"],
                            users.c.role == "admin",
                        )
                    ):
                        raise HTTPException(400, "Invalid invitation")
                    new = uid()
                    db.execute(
                        users.insert().values(
                            id=new,
                            username=body.username,
                            password_hash=hash_password(body.password),
                            role=info["role"],
                            workspace=info["workspace"],
                        )
                    )
                    db.execute(
                        identities.insert().values(
                            user_id=new, email=info["email"], verified=True, last_step=0
                        )
                    )
                else:
                    raise HTTPException(400, "Invalid action")
        except IntegrityError:
            raise HTTPException(409, "Account unavailable")
        s.event(user, action, user)
        return {"ok": True}

    @app.post("/api/mfa/start")
    def setup(u=Depends(auth)):
        s = store()
        secret = pyotp.random_base32()
        if not identity(s, u["id"]):
            s.insert(
                identities, user_id=u["id"], enabled=False, verified=True, last_step=0
            )
        if not s.patch(
            identities,
            [identities.c.user_id == u["id"], identities.c.enabled.is_not(True)],
            secret=s.seal(secret),
            last_step=0,
        ):
            raise HTTPException(409, "Already enrolled")
        return {"secret": secret}

    @app.post("/api/mfa/confirm")
    def confirm(b: Code, u=Depends(auth)):
        s = store()
        throttle(s, "mfa:" + u["id"])
        profile = identity(s, u["id"])
        verify_code(s, u["id"], profile, b.code)
        s.patch(
            identities,
            [identities.c.user_id == u["id"], identities.c.secret == profile["secret"]],
            enabled=True,
        )
        s.remove(sessions, sessions.c.user_id == u["id"])
        s.event(u["id"], "MFA_ENABLED", u["id"])
        return {"ok": True}

    @app.patch("/api/team/{id}")
    def suspend(id: str, b: Toggle, u=Depends(admin)):
        s = store()
        if not s.one(
            users,
            users.c.id == id,
            users.c.workspace == u["workspace"],
            users.c.role != "admin",
        ):
            raise HTTPException(403, "Not permitted")
        if not identity(s, id):
            s.insert(identities, user_id=id, verified=True, last_step=0)
        s.patch(identities, [identities.c.user_id == id], suspended=b.suspended)
        if b.suspended:
            s.remove(sessions, sessions.c.user_id == id)
        s.event(u["id"], "SUSPENDED" if b.suspended else "RESTORED", id)
        return {"ok": True}

    @app.post("/api/account/delete")
    def delete_account(b: CloseAccount, u=Depends(auth)):
        from .store import saved, turns, feedback, conversations
        from .library import docs

        s = store()
        throttle(s, "close:" + u["id"])
        if u["username"] in (cfg.admin_username, cfg.operator_username):
            raise HTTPException(403, "Bootstrap accounts require operator recovery")
        current = s.one(users, users.c.id == u["id"])["password_hash"]
        if not secrets.compare_digest(
            current, hash_password(b.password, current.split(":")[0])
        ):
            raise HTTPException(403, "Incorrect password")
        with s.engine.begin() as db:
            team = (
                db.execute(
                    select(users)
                    .where(users.c.workspace == u["workspace"])
                    .with_for_update()
                )
                .mappings()
                .all()
            )
            if (
                u["role"] == "admin"
                and len(team) > 1
                and not any(r["id"] != u["id"] and r["role"] == "admin" for r in team)
            ):
                raise HTTPException(
                    409, "Add another administrator before deleting this account"
                )
            for table in (
                docs,
                jobs,
                saved,
                feedback,
                turns,
                conversations,
                sessions,
                tokens,
                identities,
            ):
                col = table.c.owner if "owner" in table.c else table.c.user_id
                db.execute(table.delete().where(col == u["id"]))
            db.execute(users.delete().where(users.c.id == u["id"]))
        s.event(u["id"], "ACCOUNT_DELETED", u["id"])
        return {"ok": True}

    @app.get("/api/operator")
    def operator(u=Depends(auth)):
        if not u["operator"]:
            raise HTTPException(403, "Operator MFA required")
        s = store()
        with s.engine.connect() as db:
            counts = {
                t.name: db.scalar(select(func.count()).select_from(t))
                for t in [users, spaces, orgs, jobs]
            }
        return dict(
            counts=counts,
            workers=s.many(
                select(heartbeat).where(heartbeat.c.updated > time.time() - 40)
            ),
            model=cfg.local_model if cfg.enable_model else "Offline",
            states=s.many(
                select(jobs.c.state, func.count().label("count")).group_by(jobs.c.state)
            ),
        )
