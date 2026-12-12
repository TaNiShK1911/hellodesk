"""Create tables and seed the demo clinic (idempotent).  Run from the repo root:
    python scripts/seed_db.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.db.seed import seed_db  # noqa: E402

if __name__ == "__main__":
    business_id = seed_db()
    print(f"Seeded demo clinic (business_id={business_id}).")
