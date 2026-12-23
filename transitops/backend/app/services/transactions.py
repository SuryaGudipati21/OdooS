"""How the services save: everything together or nothing, on rows nobody else can change meanwhile."""
from contextlib import contextmanager

from sqlalchemy.orm import Session


@contextmanager
def all_or_nothing(db: Session):
    """Save every change made inside the block with one commit. If anything goes wrong, save none of them."""
    try:
        yield
        db.commit()
    except Exception:
        db.rollback()
        raise


def get_locked(db: Session, model, row_id: int):
    """Read a row and hold it until the commit or rollback (SELECT ... FOR UPDATE).

    A second person who needs the same row waits here, and then reads what the first one saved.

    Always lock in this order: trip or maintenance log, then vehicle, then driver. Two requests that
    lock in different orders could each hold what the other one is waiting for (a deadlock).
    """
    return db.get(model, row_id, with_for_update=True, populate_existing=True)
