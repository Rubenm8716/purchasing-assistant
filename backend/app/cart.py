from fastapi import APIRouter, Depends, HTTPException
from psycopg.rows import dict_row
from pydantic import BaseModel, Field
from uuid import UUID

from app.database import get_connection
from app.permissions import require_password_changed

from psycopg.types.json import Jsonb
from fastapi.encoders import jsonable_encoder


router = APIRouter(
    prefix="/cart",
    tags=["Cart"]
)

class CartItemCreate(BaseModel):
    inventory_item_id: UUID
    quantity: int = Field(default=1, gt=0)
    notes: str | None = None

class UpdateCartItemRequest(BaseModel):
    quantity: int | None = Field(default=None, gt=0)
    notes: str | None = None

class FinalizeCartRequest(BaseModel):
    event_id: UUID    

@router.get("")
def get_cart(
    current_user: dict = Depends(require_password_changed)
):
    user_id = current_user["id"]

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute("""
                SELECT
                    c.id,
                    c.inventory_item_id,
                    i.name,
                    i.colors,
                    i.size,
                    c.quantity,
                    c.notes,
                    c.created_at,
                    c.updated_at,

                    (
                        SELECT p.id
                        FROM inventory.inventory_photos p
                        WHERE p.inventory_item_id = i.id
                            AND p.download_status = 'downloaded'
                            AND p.storage_path IS NOT NULL
                        ORDER BY p.display_order, p.id
                        LIMIT 1
                    ) AS preview_photo_id

                FROM events.cart_items c
                JOIN inventory.inventory_items i
                    ON i.id = c.inventory_item_id

                WHERE c.user_id = %s

                ORDER BY c.created_at ASC, c.id ASC;
            """, (user_id,))

            items = cursor.fetchall()

    return {
        "total_items": len(items),
        "total_quantity": sum(
            item["quantity"] for item in items
        ),
        "items": items
    }

@router.post("", status_code=201)
def add_cart_item(
    data: CartItemCreate,
    current_user: dict = Depends(require_password_changed)
):
    user_id = current_user["id"]

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute("""
                SELECT id
                FROM inventory.inventory_items
                WHERE id = %s;
            """, (data.inventory_item_id,))

            if cursor.fetchone() is None:
                raise HTTPException(
                    status_code=404,
                    detail="Inventory item not found"
                )

            cursor.execute("""
                INSERT INTO events.cart_items AS c (
                    user_id,
                    inventory_item_id,
                    quantity,
                    notes
                )
                VALUES (%s, %s, %s, %s)

                ON CONFLICT (user_id, inventory_item_id)
                DO UPDATE SET
                    quantity = c.quantity + EXCLUDED.quantity,
                    notes = COALESCE(EXCLUDED.notes, c.notes),
                    updated_at = NOW()

                RETURNING
                    id,
                    inventory_item_id,
                    quantity,
                    notes,
                    created_at,
                    updated_at;
            """, (
                user_id,
                data.inventory_item_id,
                data.quantity,
                data.notes
            ))

            item = cursor.fetchone()

    return item

@router.patch("/{cart_item_id}")
def update_cart_item(
    cart_item_id: UUID,
    payload: UpdateCartItemRequest,
    current_user: dict = Depends(require_password_changed)
):
    user_id = current_user["id"]

    updates = payload.model_dump(exclude_unset=True)

    if not updates:
        raise HTTPException(
            status_code=400,
            detail="No fields provided for update"
        )

    if "quantity" in updates and updates["quantity"] is None:
        raise HTTPException(
            status_code=400,
            detail="Quantity cannot be null"
        )

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute("""
                SELECT
                    id,
                    inventory_item_id,
                    quantity,
                    notes,
                    created_at,
                    updated_at
                FROM events.cart_items
                WHERE id = %s
                    AND user_id = %s
                FOR UPDATE;
            """, (cart_item_id, user_id))

            existing_item = cursor.fetchone()

            if not existing_item:
                raise HTTPException(
                    status_code=404,
                    detail="Cart item not found"
                )

            quantity = updates.get(
                "quantity",
                existing_item["quantity"]
            )

            notes = updates.get(
                "notes",
                existing_item["notes"]
            )

            if (
                quantity == existing_item["quantity"]
                and notes == existing_item["notes"]
            ):
                return existing_item

            cursor.execute("""
                UPDATE events.cart_items
                SET
                    quantity = %s,
                    notes = %s,
                    updated_at = NOW()
                WHERE id = %s
                    AND user_id = %s
                RETURNING
                    id,
                    inventory_item_id,
                    quantity,
                    notes,
                    created_at,
                    updated_at;
            """, (
                quantity,
                notes,
                cart_item_id,
                user_id
            ))

            updated_item = cursor.fetchone()

    return updated_item

@router.delete("/{cart_item_id}")
def delete_cart_item(
    cart_item_id: UUID,
    current_user: dict = Depends(require_password_changed)
):
    user_id = current_user["id"]

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute("""
                DELETE FROM events.cart_items
                WHERE id = %s
                    AND user_id = %s
                RETURNING id;
            """, (cart_item_id, user_id))

            deleted_item = cursor.fetchone()

            if not deleted_item:
                raise HTTPException(
                    status_code=404,
                    detail="Cart item not found"
                )

    return {
        "message": "Cart item removed successfully",
        "id": deleted_item["id"]
    }

@router.post("/finalize")
def finalize_cart(
    data: FinalizeCartRequest,
    current_user: dict = Depends(require_password_changed)
):
    user_id = current_user["id"]
    event_id = data.event_id

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            # 1. Retrieve and lock the destination event
            cursor.execute("""
                SELECT id, name, status
                FROM events.events
                WHERE id = %s
                FOR UPDATE;
            """, (event_id,))

            event = cursor.fetchone()

            if event is None:
                raise HTTPException(
                    status_code=404,
                    detail="Event not found"
                )

            # 2. Validate the event status
            if event["status"] not in ("draft", "active"):
                raise HTTPException(
                    status_code=409,
                    detail="Cannot finalize cart into this event"
                )

            # 3. Retrieve and lock the user's cart
            cursor.execute("""
                SELECT
                    id,
                    inventory_item_id,
                    quantity,
                    notes
                FROM events.cart_items
                WHERE user_id = %s
                ORDER BY inventory_item_id
                FOR UPDATE;
            """, (user_id,))

            cart_items = cursor.fetchall()

            if not cart_items:
                raise HTTPException(
                    status_code=400,
                    detail="Cart is empty"
                )

            items_added = 0
            items_updated = 0
            total_quantity = 0

            # 4. Transfer each cart item
            for item in cart_items:

                inventory_item_id = item["inventory_item_id"]

                cursor.execute("""
                    SELECT id, quantity, notes
                    FROM events.event_items
                    WHERE event_id = %s
                        AND inventory_item_id = %s
                    FOR UPDATE;
                """, (event_id, inventory_item_id))

                existing_item = cursor.fetchone()

                if existing_item is None:

                    # Insert a new event item
                    cursor.execute("""
                        INSERT INTO events.event_items (
                            event_id,
                            inventory_item_id,
                            quantity,
                            notes,
                            added_by,
                            updated_by
                        )
                        VALUES (%s, %s, %s, %s, %s, %s)
                        RETURNING id, quantity, notes;
                    """, (
                        event_id,
                        inventory_item_id,
                        item["quantity"],
                        item["notes"],
                        user_id,
                        user_id
                    ))

                    updated_item = cursor.fetchone()

                    action = "item_added"
                    previous_values = None
                    items_added += 1

                else:

                    # Combine quantities
                    quantity = (
                        existing_item["quantity"]
                        + item["quantity"]
                    )

                    # Preserve existing and incoming notes
                    notes = existing_item["notes"]
                    incoming_notes = item["notes"]

                    if incoming_notes and incoming_notes.strip():
                        if notes and notes.strip():
                            if notes != incoming_notes:
                                notes = (
                                    f"{notes}\n{incoming_notes}"
                                )
                        else:
                            notes = incoming_notes

                    previous_values = {
                        "quantity": existing_item["quantity"],
                        "notes": existing_item["notes"]
                    }

                    # Update the existing event item
                    cursor.execute("""
                        UPDATE events.event_items
                        SET
                            quantity = %s,
                            notes = %s,
                            updated_by = %s,
                            updated_at = NOW()
                        WHERE id = %s
                        RETURNING id, quantity, notes;
                    """, (
                        quantity,
                        notes,
                        user_id,
                        existing_item["id"]
                    ))

                    updated_item = cursor.fetchone()

                    action = "item_updated"
                    items_updated += 1

                # 5. Record individual item activity
                cursor.execute("""
                    INSERT INTO events.event_activity (
                        event_id,
                        user_id,
                        action,
                        inventory_item_id,
                        previous_values,
                        new_values
                    )
                    VALUES (%s, %s, %s, %s, %s, %s);
                """, (
                    event_id,
                    user_id,
                    action,
                    inventory_item_id,
                    Jsonb(jsonable_encoder(previous_values))
                    if previous_values is not None else None,
                    Jsonb({
                        "quantity": updated_item["quantity"],
                        "notes": updated_item["notes"]
                    })
                ))

                total_quantity += item["quantity"]

            # 6. Record overall cart finalization
            cursor.execute("""
                INSERT INTO events.event_activity (
                    event_id,
                    user_id,
                    action,
                    new_values
                )
                VALUES (%s, %s, %s, %s);
            """, (
                event_id,
                user_id,
                "cart_finalized",
                Jsonb({
                    "items_transferred": len(cart_items),
                    "items_added": items_added,
                    "items_updated": items_updated,
                    "total_quantity": total_quantity
                })
            ))

            # 7. Remove only the transferred cart items
            cart_item_ids = [
                item["id"] for item in cart_items
            ]

            cursor.execute("""
                DELETE FROM events.cart_items
                WHERE user_id = %s
                    AND id = ANY(%s::uuid[]);
            """, (user_id, cart_item_ids))

            # 8. Update the event timestamp
            cursor.execute("""
                UPDATE events.events
                SET updated_at = NOW()
                WHERE id = %s;
            """, (event_id,))

    # 9. Return the finalization summary
    return {
        "message": "Cart finalized successfully",
        "event_id": event_id,
        "event_name": event["name"],
        "items_transferred": len(cart_items),
        "items_added": items_added,
        "items_updated": items_updated,
        "total_quantity": total_quantity
    }