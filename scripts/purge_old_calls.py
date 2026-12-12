"""Data retention: delete calls (with their transcripts, corrections and handoffs) older than N days.

    python scripts/purge_old_calls.py --days 30 --dry-run     # show what would go
    python scripts/purge_old_calls.py --days 30               # delete it

Appointments are business records and are kept; they only lose their link to the deleted call.
"""
import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from backend.db.models import Call  # noqa: E402
from backend.db.session import init_db, session_scope  # noqa: E402


def purge(days: int, dry_run: bool) -> int:
    init_db()
    cutoff = datetime.utcnow() - timedelta(days=days)
    with session_scope() as s:
        old = s.scalars(select(Call).where(Call.started_at < cutoff)).all()
        if not dry_run:
            for call in old:
                s.delete(call)  # turns, corrections and handoff rows cascade
        return len(old)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.days < 1:
        sys.exit("--days must be at least 1")
    n = purge(args.days, args.dry_run)
    print(f"{'Would delete' if args.dry_run else 'Deleted'} {n} call(s) older than {args.days} days.")
