import hashlib, secrets, time, json
from sqlalchemy import (
    MetaData,
    Table,
    Column,
    String,
    Integer,
    Text,
    Float,
    UniqueConstraint,
    select,
    update,
    delete,
)
from sqlalchemy.exc import IntegrityError
from .database import make_engine

m = MetaData()
users = Table(
    "users",
    m,
    Column("id", String(64), primary_key=True),
    Column("username", String(100), unique=True),
    Column("password_hash", Text),
    Column("role", String(30)),
    Column("workspace", String(64)),
)
sessions = Table(
    "sessions",
    m,
    Column("token_hash", String(64), primary_key=True),
    Column("user_id", String(64)),
    Column("csrf", String(64)),
    Column("expires", Float),
)
conversations = Table(
    "conversations",
    m,
    Column("id", String(64), primary_key=True),
    Column("user_id", String(64), index=True),
    Column("workspace", String(64)),
    Column("title", String(200)),
    Column("created", Float),
    Column("updated", Float),
)
turns = Table(
    "query_intents",
    m,
    Column("id", String(64), primary_key=True),
    Column("conversation_id", String(64), index=True),
    Column("user_id", String(64), index=True),
    Column("question", Text),
    Column("intent", Text),
    Column("response", Text),
    Column("state", String(40)),
    Column("version", Integer),
    Column("rounds", Integer),
    Column("created", Float),
    Column("updated", Float),
    Column("request_id", String(80)),
    UniqueConstraint("user_id", "request_id"),
)
feedback = Table(
    "query_feedback",
    m,
    Column("id", String(64), primary_key=True),
    Column("user_id", String(64)),
    Column("turn_id", String(64)),
    Column("rating", Integer),
    Column("comment", Text),
    Column("created", Float),
)
saved = Table(
    "saved_queries",
    m,
    Column("id", String(64), primary_key=True),
    Column("user_id", String(64)),
    Column("turn_id", String(64)),
    Column("title", String(200)),
    Column("created", Float),
)
audit = Table(
    "audit_logs",
    m,
    Column("id", String(64), primary_key=True),
    Column("user_id", String(64)),
    Column("action", String(80)),
    Column("object_id", String(64)),
    Column("created", Float),
)


def uid():
    return secrets.token_hex(16)


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    return (
        salt
        + ":"
        + hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1
        ).hex()
    )


def token_hash(s):
    return hashlib.sha256(s.encode()).hexdigest()


def dump(x):
    return json.dumps(x, ensure_ascii=False, default=str)


def load(s):
    return json.loads(s) if s else None


class Store:
    def __init__(self, url):
        self.engine = make_engine(url)

    def init(self, settings):
        from . import workspace

        from .migrate import upgrade, key_for

        self.cipher = key_for(self.engine, settings)
        upgrade(self.engine)
        with self.engine.begin() as db:
            for table, col in [
                (workspace.jobs, workspace.jobs.c.result),
                (turns, turns.c.response),
            ]:
                sample = db.scalar(select(col).where(col.like("sealed:%")).limit(1))
                if sample:
                    self.unseal(sample)
                rows = db.execute(
                    select(table.c.id, col).where(col != None, ~col.like("sealed:%"))
                ).all()
                for key, value in rows:
                    db.execute(
                        table.update()
                        .where(table.c.id == key)
                        .values({col: self.seal(load(value))})
                    )
        self.remove(sessions, sessions.c.expires < time.time())
        if settings.admin_password:
            with self.engine.begin() as db:
                if not db.execute(
                    select(users.c.id).where(
                        users.c.username == settings.admin_username
                    )
                ).first():
                    db.execute(
                        users.insert().values(
                            id=uid(),
                            username=settings.admin_username,
                            password_hash=hash_password(settings.admin_password),
                            role="admin",
                            workspace="default",
                        )
                    )

    def seal(self, value):
        return "sealed:" + self.cipher.encrypt(dump(value).encode()).decode()

    def unseal(self, value):
        if not value:
            return None
        if not value.startswith("sealed:"):
            raise ValueError("Unencrypted result")
        return load(self.cipher.decrypt(value[7:].encode()))

    def one(self, table, *where):
        with self.engine.connect() as db:
            r = db.execute(select(table).where(*where)).mappings().first()
            return dict(r) if r else None

    def many(self, stmt):
        with self.engine.connect() as db:
            return [dict(r) for r in db.execute(stmt).mappings()]

    def insert(self, table, **values):
        with self.engine.begin() as db:
            db.execute(table.insert().values(**values))

    def patch(self, table, where, **values):
        with self.engine.begin() as db:
            return db.execute(update(table).where(*where).values(**values)).rowcount

    def remove(self, table, *where):
        with self.engine.begin() as db:
            return db.execute(delete(table).where(*where)).rowcount

    def event(self, user, action, obj):
        self.insert(
            audit,
            id=uid(),
            user_id=user,
            action=action,
            object_id=obj,
            created=time.time(),
        )
