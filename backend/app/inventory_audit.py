from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb


AuditAction = Literal[
    "create",
    "update",
    "archive",
    "restore",
    "delete"
]


def record_inventory_audit(
    cursor,
    *,
    actor_user_id: UUID,
    entity_type: str,
    entity_id: UUID,
    action: AuditAction,
    previous_values: dict | None = None,
    new_values: dict | None = None,
    reason: str | None = None
):
    # Every audit record must contain information
    # about the previous or resulting state.

    if previous_values is None and new_values is None:
        raise ValueError(
            "Audit history requires previous or new values"
        )

    # Prepare previous values for JSONB storage.

    previous_data = (
        Jsonb(
            jsonable_encoder(
                previous_values,
                custom_encoder={Decimal: str}
            )
        )
        if previous_values is not None
        else None
    )

    # Prepare new values for JSONB storage.

    new_data = (
        Jsonb(
            jsonable_encoder(
                new_values,
                custom_encoder={Decimal: str}
            )
        )
        if new_values is not None
        else None
    )

    # Use the caller's existing database transaction.
    # Do not commit separately from the inventory change.

    cursor.execute("""
        INSERT INTO inventory.inventory_audit_history (
            actor_user_id,
            entity_type,
            entity_id,
            action,
            previous_values,
            new_values,
            reason
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s)

        RETURNING id;
    """, (
        actor_user_id,
        entity_type,
        entity_id,
        action,
        previous_data,
        new_data,
        reason
    ))

    return cursor.fetchone()