"""
Human-readable record numbers, sequential per company: PR-2026-00984,
RFQ-2026-00482, QT-2026-00001, SUP-0001.

The next number is one past the highest existing one with the same prefix.
Two requests can pick the same number at the same moment; the per-company
unique constraint then rejects one, and `insert_with_number` retries it
with the next number.
"""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

ATTEMPTS = 5


def year_prefix(kind: str) -> str:
    return f"{kind}-{datetime.now(UTC).year}-"


async def next_number(db: AsyncSession, column: InstrumentedAttribute, prefix: str, width: int) -> str:
    """`prefix` followed by a zero-padded sequence number. Only numbers of
    exactly this width count, so seeded numbers in other formats are
    ignored."""
    highest = (
        await db.execute(
            select(func.max(column)).where(column.like(f"{prefix}%"), func.length(column) == len(prefix) + width)
        )
    ).scalar_one_or_none()
    sequence = 1
    if highest is not None and highest[len(prefix) :].isdigit():
        sequence = int(highest[len(prefix) :]) + 1
    return f"{prefix}{sequence:0{width}d}"


async def insert_with_number[T](
    db: AsyncSession,
    build: Callable[[str], Awaitable[T]],
    column: InstrumentedAttribute,
    prefix: str,
    width: int = 5,
) -> T:
    """Call `build(number)` (which adds a row using `number`) inside a
    savepoint and flush, retrying with the next number if another request
    took it first."""
    for attempt in range(ATTEMPTS):
        number = await next_number(db, column, prefix, width)
        try:
            async with db.begin_nested():
                row = await build(number)
                await db.flush()
            return row
        except IntegrityError:
            if attempt == ATTEMPTS - 1:
                raise
    raise AssertionError("unreachable")
