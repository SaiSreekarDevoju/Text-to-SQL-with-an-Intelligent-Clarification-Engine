"""Claim and renew bounded leases. A stale process cannot publish a result."""

from threading import Event, Thread, Lock
import time
from sqlalchemy import or_, and_, select, func
from .store import uid


class Lease:
    def __init__(self, s, jobs):
        self.s, self.jobs = s, jobs
        self.token = uid()
        self.stop = Event()
        self.lost = Event()
        self.lock = Lock()
        self.connection = None

    def claim(self):
        t = self.jobs
        now = time.time()
        eligible = or_(
            t.c.state == "queued",
            and_(t.c.state == "running", or_(t.c.expires == None, t.c.expires < now)),
        )
        with self.s.engine.begin() as db:
            stmt = select(t).where(eligible).order_by(t.c.created).limit(1)
            if db.dialect.name == "postgresql":
                stmt = stmt.with_for_update(skip_locked=True)
            j = db.execute(stmt).mappings().first()
            if not j:
                return None
            self.id = j["id"]
            update = t.update().where(t.c.id == self.id, eligible)
            if (j["attempts"] or 0) >= 3:
                db.execute(
                    update.values(
                        state="failed", stage="Recovery limit reached", lease=None
                    )
                )
                return None
            if not db.execute(
                update.values(
                    state="running",
                    lease=self.token,
                    expires=now + 30,
                    updated=now,
                    stage="Discovering schema",
                    attempts=func.coalesce(t.c.attempts, 0) + 1,
                )
            ).rowcount:
                return None
            return dict(j)

    def patch(self, **values):
        c = self.jobs.c
        return self.s.patch(
            self.jobs,
            [
                c.id == self.id,
                c.state == "running",
                c.lease == self.token,
                c.expires > time.time(),
            ],
            updated=time.time(),
            **values,
        )

    def stage(self, label):
        if not self.patch(stage=label):
            raise RuntimeError("Lease lost")

    def bind(self, db):
        with self.lock:
            self.connection = db
            if db is not None and self.lost.is_set():
                raise RuntimeError("Cancelled")

    def pulse(self):
        while not self.stop.wait(0.75):
            try:
                if self.patch(expires=time.time() + 30):
                    continue
            except Exception:
                pass
            self.lost.set()
            with self.lock:
                if self.connection is not None:
                    raw = self.connection.connection.driver_connection
                    if self.connection.dialect.name == "sqlite":
                        raw.interrupt()
                    else:
                        raw.cancel()
            return

    def __enter__(self):
        self.thread = Thread(target=self.pulse, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join(3)
