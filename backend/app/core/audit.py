"""Audit writer (ARCHITECTURE §4.4; DATABASE §5.15; FR-AUD-01, FR-AUD-03).

Services call `record` inside the same transaction as the change it
describes, so the change and its audit entry commit or roll back together.
The organisation is taken from the transaction's tenant context, never from
the caller. Sensitive fields are recorded as "changed", never as values.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

import structlog
from pydantic_core import to_jsonable_python
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

CHANGED = "changed"


class AuditSource(StrEnum):
    HUMAN = "human"
    AGENT_PROPOSAL = "agent_proposal"
    SYSTEM = "system"
    AUTOMATION = "automation"


class AuditOutcome(StrEnum):
    SUCCESS = "success"
    DENIED = "denied"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class AuditActor:
    """Who acted: a user with their roles at the time, or the system (user_id None)."""

    user_id: UUID | None
    roles: tuple[str, ...] = ()
    source: AuditSource = AuditSource.HUMAN


SYSTEM_ACTOR = AuditActor(user_id=None, source=AuditSource.SYSTEM)


def summarise_changes(
    before: Mapping[str, object],
    after: Mapping[str, object],
    *,
    sensitive: Collection[str] = (),
) -> dict[str, object]:
    """Describe what changed between two views of a record.

    Returns `{field: {"old": ..., "new": ...}}` for ordinary fields and
    `{field: "changed"}` for fields named in `sensitive`. Unchanged fields are
    left out. Values are converted to JSON-safe forms (Decimal and dates as
    strings).
    """
    summary: dict[str, object] = {}
    for field in sorted(set(before) | set(after)):
        old, new = before.get(field), after.get(field)
        if old == new:
            continue
        if field in sensitive:
            summary[field] = CHANGED
        else:
            summary[field] = {"old": to_jsonable_python(old), "new": to_jsonable_python(new)}
    return summary


_INSERT = text("""
    INSERT INTO audit_logs (
        organisation_id, actor_user_id, actor_roles, source, action, entity_type, entity_id,
        outcome, changes, proposed_action_id, request_id, ip_address, user_agent
    ) VALUES (
        app_current_org(), :actor_user_id, :actor_roles, :source, :action, :entity_type,
        :entity_id, :outcome, :changes, :proposed_action_id, :request_id,
        CAST(:ip_address AS inet), :user_agent
    )
""").bindparams(bindparam("changes", type_=JSONB))


async def record(
    session: AsyncSession,
    *,
    actor: AuditActor,
    action: str,
    entity_type: str,
    entity_id: UUID | str | None,
    outcome: AuditOutcome = AuditOutcome.SUCCESS,
    changes: Mapping[str, object] | None = None,
    proposed_action_id: UUID | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> None:
    """Append one audit entry in the caller's transaction.

    `session` must come from `Database.transaction`, whose tenant context sets
    the organisation; without one the insert is rejected by RLS. `changes`
    should come from `summarise_changes`. The request ID is read from the
    logging context when the call happens during a request.
    """
    request_id = structlog.contextvars.get_contextvars().get("request_id")
    await session.execute(
        _INSERT,
        {
            "actor_user_id": actor.user_id,
            "actor_roles": list(actor.roles),
            "source": actor.source.value,
            "action": action,
            "entity_type": entity_type,
            "entity_id": str(entity_id) if entity_id is not None else None,
            "outcome": outcome.value,
            "changes": dict(changes) if changes is not None else None,
            "proposed_action_id": proposed_action_id,
            "request_id": request_id,
            "ip_address": ip_address,
            "user_agent": user_agent,
        },
    )
