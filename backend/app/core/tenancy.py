"""
Keeps each company's data apart, in two independent layers.

Once a request knows its company, `set_session_organization` records it on
the database session. From then on:

1. **In code.** Every ORM query on a company table gets
   `organization_id = <company>` added (`with_loader_criteria`), and every
   new company row gets `organization_id` filled in before it is written.
   Services don't repeat the filter, so none can forget it.
2. **In Postgres.** Each transaction switches to the `procurenix_app` role
   and sets `app.organization_id`. The row-level security policies added by
   migration f3a9c1d27b80 then hide other companies' rows, even from raw
   SQL. The switch is `SET LOCAL`, so it ends with the transaction and a
   pooled connection never carries one company's setting into the next
   request.

A session with no company set (sign-in, creating a company, accepting an
invitation, the seed script) runs as the table owner, which the policies
skip. Code on those paths must filter explicitly.
"""

from __future__ import annotations

from sqlalchemy import event, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import ORMExecuteState, Session, SessionTransaction, with_loader_criteria

from app.models.organization import OrgScoped

APP_ROLE = "procurenix_app"
_ORG_KEY = "organization_id"


def current_organization_id(session: Session | AsyncSession) -> str | None:
    return session.info.get(_ORG_KEY)


def _enter_company(connection: Connection, organization_id: str) -> None:
    connection.exec_driver_sql(f"SET LOCAL ROLE {APP_ROLE}")
    connection.execute(
        text("SELECT set_config('app.organization_id', :organization_id, true)"),
        {"organization_id": organization_id},
    )


async def set_session_organization(session: AsyncSession, organization_id: str) -> None:
    """Scope `session` to one company for the rest of its life."""
    existing = current_organization_id(session)
    if existing is not None and existing != organization_id:
        raise RuntimeError("A session can't switch companies; open a new session instead.")
    session.info[_ORG_KEY] = organization_id
    if session.in_transaction():
        # The transaction began before the company was known (looking up
        # the member, for example), so `_after_begin` didn't run for it.
        connection = await session.connection()
        await connection.run_sync(_enter_company, organization_id)


@event.listens_for(Session, "after_begin")
def _after_begin(session: Session, _transaction: SessionTransaction, connection: Connection) -> None:
    organization_id = session.info.get(_ORG_KEY)
    if organization_id is not None:
        _enter_company(connection, organization_id)


@event.listens_for(Session, "do_orm_execute")
def _filter_by_company(state: ORMExecuteState) -> None:
    organization_id = state.session.info.get(_ORG_KEY)
    if organization_id is None:
        return
    if not (state.is_select or state.is_update or state.is_delete):
        return
    if state.is_column_load or state.is_relationship_load:
        return  # the parent query's criteria already apply
    state.statement = state.statement.options(
        with_loader_criteria(
            OrgScoped,
            lambda cls: cls.organization_id == organization_id,
            include_aliases=True,
        )
    )


@event.listens_for(Session, "before_flush")
def _stamp_company(session: Session, _flush_context, _instances) -> None:
    organization_id = session.info.get(_ORG_KEY)
    if organization_id is None:
        return
    for obj in session.new:
        if isinstance(obj, OrgScoped) and obj.organization_id is None:
            obj.organization_id = organization_id
