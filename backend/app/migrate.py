from pathlib import Path
from alembic.config import Config
from alembic import command
from sqlalchemy import text
from cryptography.fernet import Fernet
import os


def upgrade(engine):
    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[1] / "migrations")
    )
    with engine.begin() as db:
        if db.dialect.name == "postgresql":
            db.execute(text("SELECT pg_advisory_xact_lock(730174982)"))
        else:
            db.exec_driver_sql("BEGIN IMMEDIATE")
        config.attributes["connection"] = db
        command.upgrade(config, "head")


def key_for(engine, cfg):
    if cfg.data_key:
        return Fernet(cfg.data_key.encode())
    if cfg.app_env == "production":
        raise RuntimeError("DATA_KEY required")
    if engine.dialect.name != "sqlite":
        return (
            Fernet(Fernet.generate_key())
            if cfg.app_env == "test"
            else local_key(Path(".intentsql.key"))
        )
    return local_key(Path(engine.url.database + ".key"))


def local_key(p):
    if not p.exists():
        with open(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(Fernet.generate_key())
    return Fernet(p.read_bytes())
