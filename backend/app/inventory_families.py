
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.database import get_connection
from app.permissions import require_inventory_editor
from app.inventory_audit import record_inventory_audit
from app.inventory_management import (
    require_development_database,
    retrieve_inventory_state
)


router = APIRouter(
    prefix="/inventory",
    tags=["Inventory Family Management"]
)


# Request validation

FamilyName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=250
    )
]

Reason = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=1000
    )
]

VariantLabel = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=250
    )
]

Description = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        max_length=5000
    )
]


class FamilyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: FamilyName
    description: Description | None = None
    reason: Reason


class FamilyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: FamilyName
    description: Description | None
    review_status: Literal["proposed", "confirmed"]
    reason: Reason


class FamilyAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    family_id: UUID | None
    variant_label: VariantLabel | None
    reason: Reason


# Retrieve the current family state.

def retrieve_family(cursor, family_id: UUID):

    cursor.execute("""
        SELECT
            id,
            name,
            description,
            review_status,
            is_active,
            created_at,
            updated_at
        FROM inventory.product_families
        WHERE id = %s
        FOR UPDATE;
    """, (family_id,))

    family = cursor.fetchone()

    if family is None:
        raise HTTPException(
            status_code=404,
            detail="Product family not found"
        )

    if not family["is_active"]:
        raise HTTPException(
            status_code=409,
            detail="Product family is inactive"
        )

    return family


# Prevent duplicate family names.

def validate_family_name(
    cursor,
    name: str,
    exclude_id: UUID | None = None
):
    cursor.execute("""
        SELECT id
        FROM inventory.product_families
        WHERE lower(btrim(name)) = lower(btrim(%s))
          AND id IS DISTINCT FROM %s::uuid
        LIMIT 1;
    """, (name, exclude_id))

    if cursor.fetchone() is not None:
        raise HTTPException(
            status_code=409,
            detail="A product family with this name already exists"
        )


# Create a product family.

@router.post("/families", status_code=201)
def create_product_family(
    payload: FamilyCreate,
    current_user: dict = Depends(require_inventory_editor)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            require_development_database(cursor)

            cursor.execute("""
                LOCK TABLE inventory.product_families
                IN SHARE ROW EXCLUSIVE MODE;
            """)

            validate_family_name(cursor, payload.name)

            cursor.execute("""
                INSERT INTO inventory.product_families (
                    name,
                    description,
                    review_status
                )
                VALUES (%s, %s, 'confirmed')
                RETURNING id;
            """, (
                payload.name,
                payload.description
            ))

            family_id = cursor.fetchone()["id"]
            family = retrieve_family(cursor, family_id)

            record_inventory_audit(
                cursor,
                actor_user_id=current_user["id"],
                entity_type="product_family",
                entity_id=family_id,
                action="create",
                new_values=family,
                reason=payload.reason
            )

    return {
        "message": "Product family created successfully",
        "family": family
    }


# Update an existing product family.

@router.put("/families/{family_id}")
def update_product_family(
    family_id: UUID,
    payload: FamilyUpdate,
    current_user: dict = Depends(require_inventory_editor)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            require_development_database(cursor)

            cursor.execute("""
                LOCK TABLE inventory.product_families
                IN SHARE ROW EXCLUSIVE MODE;
            """)

            previous = retrieve_family(cursor, family_id)

            validate_family_name(
                cursor,
                payload.name,
                exclude_id=family_id
            )

            updates = payload.model_dump(exclude={"reason"})

            changed_fields = [
                field for field, value in updates.items()
                if previous[field] != value
            ]

            if not changed_fields:
                return {
                    "message": "No family changes were necessary",
                    "changed_fields": [],
                    "family": previous
                }

            cursor.execute("""
                UPDATE inventory.product_families
                SET
                    name = %s,
                    description = %s,
                    review_status = %s,
                    updated_at = now()
                WHERE id = %s;
            """, (
                payload.name,
                payload.description,
                payload.review_status,
                family_id
            ))

            updated = retrieve_family(cursor, family_id)

            record_inventory_audit(
                cursor,
                actor_user_id=current_user["id"],
                entity_type="product_family",
                entity_id=family_id,
                action="update",
                previous_values=previous,
                new_values=updated,
                reason=payload.reason
            )

    return {
        "message": "Product family updated successfully",
        "changed_fields": changed_fields,
        "family": updated
    }


# Assign, move or detach an inventory variant.

@router.patch("/{item_id}/family")
def assign_inventory_family(
    item_id: UUID,
    payload: FamilyAssignment,
    current_user: dict = Depends(require_inventory_editor)
):
    if payload.family_id is None and payload.variant_label is not None:
        raise HTTPException(
            status_code=400,
            detail="A variant label requires a product family"
        )

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            require_development_database(cursor)

            if payload.family_id is not None:
                retrieve_family(cursor, payload.family_id)

            previous = retrieve_inventory_state(
                cursor,
                item_id,
                lock=True
            )

            if not previous["is_active"]:
                raise HTTPException(
                    status_code=409,
                    detail="Inactive inventory cannot be modified"
                )

            updates = {
                "family_id": payload.family_id,
                "variant_label": payload.variant_label
            }

            changed_fields = [
                field for field, value in updates.items()
                if previous[field] != value
            ]

            if not changed_fields:
                return {
                    "message": "No family changes were necessary",
                    "changed_fields": [],
                    "item": previous
                }

            cursor.execute("""
                UPDATE inventory.inventory_items
                SET
                    family_id = %s,
                    variant_label = %s,
                    updated_at = now()
                WHERE id = %s;
            """, (
                payload.family_id,
                payload.variant_label,
                item_id
            ))

            updated = retrieve_inventory_state(
                cursor,
                item_id
            )

            record_inventory_audit(
                cursor,
                actor_user_id=current_user["id"],
                entity_type="inventory_item",
                entity_id=item_id,
                action="update",
                previous_values=previous,
                new_values=updated,
                reason=payload.reason
            )

    return {
        "message": "Inventory family assignment saved",
        "changed_fields": changed_fields,
        "item": updated
    }
