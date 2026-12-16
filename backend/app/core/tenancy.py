"""Tenant context (ARCHITECTURE §6.2, §8.2; AGENTS §7.1).

The context comes only from a verified access token or a validated job
payload, never from client input. It is applied to the database with
`SET LOCAL`, so it lasts for one transaction and never leaks to the next
user of a pooled connection.
"""

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class TenantContext:
    organisation_id: UUID
    # None for system work (scheduled jobs) that acts for no particular user.
    user_id: UUID | None = None
