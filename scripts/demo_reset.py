"""Wipe all data and restore the clean demo state.  Run from the repo root:
    python scripts/demo_reset.py
Deletes calls, appointments, corrections and handoffs, then reseeds the clinic.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.db.seed import reset_db  # noqa: E402

if __name__ == "__main__":
    business_id = reset_db()
    print(f"Demo state restored (business_id={business_id}).")
