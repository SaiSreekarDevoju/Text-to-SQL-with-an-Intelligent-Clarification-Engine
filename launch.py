"""Run one Render web instance. Require an isolated, dedicated PostgreSQL project."""

import os
import signal
import subprocess
import sys
import time


def main():
    if os.environ.get("PORT", "10000") != "10000":
        raise RuntimeError("Configure PORT=10000")
    import hashlib, base64

    db = os.environ.pop("NEON_DATABASE_URL")
    if (
        not db.startswith(("postgresql://", "postgresql+psycopg://"))
        or "sslmode=require" not in db
    ):
        raise RuntimeError("Use a dedicated Neon connection with TLS required")
    db = db.replace("postgresql://", "postgresql+psycopg://", 1)
    os.environ.update(APP_DATABASE_URL=db, BUSINESS_DATABASE_URL=db)
    secret = os.environ.pop("ENCRYPTION_SECRET")
    if len(secret) < 32:
        raise RuntimeError("Missing encryption secret")
    os.environ["DATA_KEY"] = base64.urlsafe_b64encode(
        hashlib.sha256(secret.encode()).digest()
    ).decode()
    os.environ.setdefault("ENABLE_MODEL", "true")
    os.environ.setdefault("LOCAL_MODEL", "metric-tfidf")
    from app.settings import Settings
    from app.database import make_engine
    from app.seed import seed
    from sqlalchemy import inspect

    cfg = Settings()
    if cfg.app_env != "production":
        raise RuntimeError("Production configuration required")
    if os.environ.get("INITIALIZE_SYNTHETIC_ANALYTICS") == "true":
        engine = make_engine(cfg.business_database_url)
        if not inspect(engine).has_schema("analytics"):
            seed(cfg.business_database_url)
        engine.dispose()
    subprocess.run([sys.executable, "-m", "app.init_app"], check=True)
    children = []

    def stop(*_):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    try:
        children.append(subprocess.Popen([sys.executable, "-m", "app.worker"]))
        children.append(
            subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "8000",
                    "--no-access-log",
                ]
            )
        )
        children.append(
            subprocess.Popen(
                ["node", "--max-old-space-size=128", "server.js"],
                cwd="/web",
                env=dict(
                    PATH=os.environ["PATH"],
                    HOSTNAME="127.0.0.1",
                    PORT="3000",
                    NODE_ENV="production",
                    NEXT_TELEMETRY_DISABLED="1",
                ),
            )
        )
        children.append(subprocess.Popen(["nginx", "-g", "daemon off;"]))
        while all(child.poll() is None for child in children):
            time.sleep(1)
        raise SystemExit(1)
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()


if __name__ == "__main__":
    main()
