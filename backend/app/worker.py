import time, os, socket
from threading import Thread, Event
from .workspace import worker_step, heartbeat
from .store import Store, sessions, token_hash
from .settings import Settings
from .database import make_engine


def main():
    cfg = Settings()
    s = Store(cfg.app_database_url)
    s.init(cfg)
    engine = make_engine(cfg.business_database_url)
    worker = token_hash(socket.gethostname() + str(os.getpid()) + str(time.time()))
    s.insert(heartbeat, id=worker, updated=time.time())
    stop = Event()

    def beat():
        while not stop.wait(8):
            s.patch(heartbeat, [heartbeat.c.id == worker], updated=time.time())
            s.remove(heartbeat, heartbeat.c.updated < time.time() - 86400)
            from .library import tick
            from .workspace import jobs

            tick(s, jobs)
            s.remove(sessions, sessions.c.expires < time.time())

    th = Thread(target=beat, daemon=True)
    th.start()
    queue = None
    if cfg.redis_url:
        from redis import Redis

        queue = Redis.from_url(cfg.redis_url, socket_timeout=4)
    try:
        while th.is_alive():
            if not worker_step(s, engine, cfg):
                if queue:
                    try:
                        queue.blpop("intentsql:wake", timeout=2)
                    except Exception:
                        time.sleep(0.5)
                else:
                    time.sleep(1.0)
        raise RuntimeError("Heartbeat stopped")
    finally:
        stop.set()
        s.remove(heartbeat, heartbeat.c.id == worker)


if __name__ == "__main__":
    main()
