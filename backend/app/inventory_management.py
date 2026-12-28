from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg.rows import dict_row
from psycopg import sql

from app.database import get_connection

from app.permissions import (
    require_inventory_editor,
    require_inventory_audit_access
)

from app.inventory_schemas import (
    InventoryItemCreate,
    InventoryItemUpdate,
    InventoryQuantityUpdate
)

from app.inventory_audit import record_inventory_audit


router = APIRouter(
    prefix="/inventory",
    tags=["Inventory Management"]
)


# Fields permitted through ordinary item updates.

EDITABLE_FIELDS = {
    "name",
    "description",
    "colors",
    "size",
    "occasion"
}


# Protect the original database while developing
# inventory management functionality.

def require_development_database(cursor):

    cursor.execute("""
        SELECT current_database() AS database_name;
    """)

    result = cursor.fetchone()

    if result["database_name"] != "purchasing_inventory_dev":
        raise HTTPException(
            status_code=503,
            detail="Inventory writes are not enabled for this database"
        )


# Retrieve the current inventory state.

def retrieve_inventory_state(
    cursor,
    item_id: UUID,
    lock: bool = False
):
    query = """
        SELECT
            id,
            name,
            record_kind,
            description,
            colors,
            size,
            occasion,
            quantity,
            quantity_status,
            physical_stock_verified,
            stock_count_eligible,
            stock_overlap_review,
            dimensions,
            family_id,
            variant_label,
            is_active,
            created_at,
            updated_at

        FROM inventory.inventory_items

        WHERE id = %s
    """

    if lock:
        query += " FOR UPDATE"

    cursor.execute(query, (item_id,))

    item = cursor.fetchone()

    if item is None:
        raise HTTPException(
            status_code=404,
            detail="Inventory item not found"
        )

    return item


# Create a new inventory item.

@router.post("", status_code=201)
def create_inventory_item(
    payload: InventoryItemCreate,
    current_user: dict = Depends(require_inventory_editor)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            require_development_database(cursor)

            # New inventory records begin with unknown
            # quantities until independently verified.

            cursor.execute("""
                INSERT INTO inventory.inventory_items (
                    name,
                    record_kind,
                    description,
                    colors,
                    size,
                    occasion,
                    quantity,
                    quantity_status,
                    physical_stock_verified,
                    stock_count_eligible,
                    is_active
                )

                VALUES (
                    %s, %s, %s, %s, %s, %s,
                    NULL,
                    'unknown',
                    FALSE,
                    FALSE,
                    TRUE
                )

                RETURNING id;
            """, (
                payload.name,
                payload.record_kind,
                payload.description,
                payload.colors,
                payload.size,
                payload.occasion
            ))

            item_id = cursor.fetchone()["id"]

            # Retrieve the newly created record.

            item = retrieve_inventory_state(
                cursor,
                item_id
            )

            # Record creation in the same transaction.

            record_inventory_audit(
                cursor,
                actor_user_id=current_user["id"],
                entity_type="inventory_item",
                entity_id=item_id,
                action="create",
                previous_values=None,
                new_values=item,
                reason=payload.reason
            )

    return {
        "message": "Inventory item created successfully",
        "item": item
    }


# Update an existing inventory item.

@router.patch("/{item_id}")
def update_inventory_item(
    item_id: UUID,
    payload: InventoryItemUpdate,
    current_user: dict = Depends(require_inventory_editor)
):
    # Only include fields explicitly submitted by the user.
    # Omitted fields will remain unchanged.

    submitted_values = payload.model_dump(
        exclude_unset=True
    )

    reason = submitted_values.pop("reason", None)

    updates = {
        field: value

        for field, value in submitted_values.items()

        if field in EDITABLE_FIELDS
    }

    if not updates:
        raise HTTPException(
            status_code=400,
            detail="No editable fields were submitted"
        )

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            require_development_database(cursor)

            # Lock the record to prevent concurrent writes
            # from producing inconsistent audit information.

            previous_item = retrieve_inventory_state(
                cursor,
                item_id,
                lock=True
            )

            if not previous_item["is_active"]:
                raise HTTPException(
                    status_code=409,
                    detail="Archived inventory cannot be edited"
                )

            # Remove submitted values that have not changed.

            updates = {
                field: value

                for field, value in updates.items()

                if previous_item[field] != value
            }

            # Avoid unnecessary database writes and audit records.

            if not updates:
                return {
                    "message": "No inventory changes were necessary",
                    "item": previous_item,
                    "changed_fields": []
                }

            # Build the SQL update using safe identifiers.

            assignments = [
                sql.SQL("{} = %s").format(
                    sql.Identifier(field)
                )

                for field in updates
            ]

            assignments.append(
                sql.SQL("updated_at = now()")
            )

            # Changing the original size text may invalidate
            # dimensions previously extracted from Excel.

            if "size" in updates:
                assignments.append(
                    sql.SQL("dimensions = NULL")
                )

            query = sql.SQL("""
                UPDATE inventory.inventory_items

                SET {}

                WHERE id = %s;
            """).format(
                sql.SQL(", ").join(assignments)
            )

            cursor.execute(
                query,
                [*updates.values(), item_id]
            )

            # Retrieve the updated inventory state.

            updated_item = retrieve_inventory_state(
                cursor,
                item_id
            )

            changed_fields = [
                field

                for field in updated_item

                if field != "updated_at"
                and previous_item[field] != updated_item[field]
            ]

            # Save the audit record in the same transaction.

            record_inventory_audit(
                cursor,
                actor_user_id=current_user["id"],
                entity_type="inventory_item",
                entity_id=item_id,
                action="update",
                previous_values=previous_item,
                new_values=updated_item,
                reason=reason
            )

    return {
        "message": "Inventory item updated successfully",
        "changed_fields": changed_fields,
        "item": updated_item
    }


# Retrieve inventory audit history.

@router.get("/{item_id}/audit")
def get_inventory_item_audit(
    item_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: dict = Depends(
        require_inventory_audit_access
    )
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute("""
                SET TRANSACTION
                ISOLATION LEVEL REPEATABLE READ,
                READ ONLY
            """)

            item = retrieve_inventory_state(
                cursor,
                item_id
            )

            # Count matching audit records.

            cursor.execute("""
                SELECT COUNT(*) AS total

                FROM inventory.inventory_audit_history

                WHERE entity_type = 'inventory_item'
                    AND entity_id = %s;
            """, (item_id,))

            total = cursor.fetchone()["total"]

            # Retrieve the audit records and responsible users.

            cursor.execute("""
                SELECT
                    h.id,
                    h.actor_user_id,
                    u.name AS actor_name,
                    u.role AS actor_current_role,
                    h.entity_type,
                    h.entity_id,
                    h.action,
                    h.previous_values,
                    h.new_values,
                    h.reason,
                    h.created_at

                FROM inventory.inventory_audit_history h

                JOIN public.users u
                    ON u.id = h.actor_user_id

                WHERE h.entity_type = 'inventory_item'
                    AND h.entity_id = %s

                ORDER BY
                    h.created_at DESC,
                    h.id DESC

                LIMIT %s OFFSET %s;
            """, (
                item_id,
                limit,
                offset
            ))

            history = cursor.fetchall()

    return {
        "item_id": item["id"],
        "item_name": item["name"],
        "total": total,
        "limit": limit,
        "offset": offset,
        "history": history
    }

# Update and verify physical inventory quantities.

@router.patch("/{item_id}/quantity")
def update_inventory_quantity(
    item_id: UUID,
    payload: InventoryQuantityUpdate,
    current_user: dict = Depends(
        require_inventory_editor
    )
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            # Prevent writes to the original database.

            require_development_database(cursor)

            # Retrieve and lock the current inventory record.

            previous_item = retrieve_inventory_state(
                cursor,
                item_id,
                lock=True
            )

            # Archived inventory cannot be modified.

            if not previous_item["is_active"]:
                raise HTTPException(
                    status_code=409,
                    detail="Archived inventory cannot be modified"
                )

            # Rental configurations do not represent
            # independently countable physical stock.

            if previous_item["record_kind"] != "item":
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Rental configurations cannot have "
                        "physical inventory quantities"
                    )
                )

            # Prevent potentially shared inventory from
            # being counted independently before reconciliation.

            if (
                previous_item["stock_overlap_review"]
                or previous_item["quantity_status"]
                == "possible_shared_stock"
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Potentially shared stock must be "
                        "reconciled before changing its quantity"
                    )
                )

            # Determine the new verification state.

            verified = (
                payload.quantity_status
                == "employee_verified"
            )

            stock_count_eligible = (
                verified
                and not previous_item["stock_overlap_review"]
            )

            # Build the intended quantity state.

            new_quantity_state = {
                "quantity": payload.quantity,
                "quantity_status": payload.quantity_status,
                "physical_stock_verified": verified,
                "stock_count_eligible": stock_count_eligible
            }

            # Avoid unnecessary writes when nothing changed.

            if all(
                previous_item[field] == value

                for field, value
                in new_quantity_state.items()
            ):
                return {
                    "message": "No quantity changes were necessary",
                    "changed_fields": [],
                    "item": previous_item
                }

            # Update quantity and verification together.

            cursor.execute("""
                UPDATE inventory.inventory_items

                SET
                    quantity = %s,
                    quantity_status = %s,
                    physical_stock_verified = %s,
                    stock_count_eligible = %s,
                    updated_at = now()

                WHERE id = %s;
            """, (
                payload.quantity,
                payload.quantity_status,
                verified,
                stock_count_eligible,
                item_id
            ))

            # Retrieve the resulting inventory state.

            updated_item = retrieve_inventory_state(
                cursor,
                item_id
            )

            changed_fields = [
                field

                for field in updated_item

                if field != "updated_at"
                and previous_item[field] != updated_item[field]
            ]

            # Record the quantity modification in the
            # same database transaction.

            record_inventory_audit(
                cursor,

                actor_user_id=current_user["id"],
                entity_type="inventory_item",
                entity_id=item_id,
                action="update",

                previous_values=previous_item,
                new_values=updated_item,

                reason=payload.reason
            )

    return {
        "message": "Inventory quantity updated successfully",
        "changed_fields": changed_fields,
        "item": updated_item
    }