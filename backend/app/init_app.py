from .settings import Settings
from .store import Store

if __name__ == "__main__":
    s = Settings()
    store = Store(s.app_database_url)
    store.init(s)
    store.engine.dispose()
    # Publish immutable demo databases once before API and worker startup.
    from .explore import demo, industries
    for source in industries:
        demo(source).dispose()
    print("Application schema and sample databases initialized.")
