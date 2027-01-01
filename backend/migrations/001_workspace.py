"""Non-destructive additive migration. Uses the same table definitions as startup."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.settings import Settings
from app.store import Store

cfg = Settings()
db = Store(cfg.app_database_url)
db.init(cfg)
db.engine.dispose()
