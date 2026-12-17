from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg.rows import dict_row
from pydantic import BaseModel, Field
from uuid import UUID
from datetime import date
from app.database import get_connection
from app.permissions import require_password_changed

from psycopg.types.json import Jsonb

from psycopg import sql
from fastapi.encoders import jsonable_encoder

import re

from fastapi.responses import Response
from app.pull_sheet_pdf import generate_pull_sheet_pdf


router = APIRouter(
    prefix="/events",
    tags=["Events"]
)

class CreateEventRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    location: str | None = Field(default=None, max_length=500)
    delivery_date: date | None = None
    event_date: date | None = None
    pickup_date: date | None = None
    instructions: str | None = Field(default=None, max_length=5000)


class EventUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    location: str | None = Field(default=None, max_length=500)
    delivery_date: date | None = None
    event_date: date | None = None
    pickup_date: date | None = None
    instructions: str | None = Field(default=None, max_length=5000)

class EventItemUpdate(BaseModel):
    quantity: int | None = Field(default=None, gt=0)
    notes: str | None = None

@router.post("", status_code=201)
def create_event(
    data: CreateEventRequest,
    current_user: dict = Depends(require_password_changed)
):
    name = data.name.strip()
    user_id = current_user["id"]

    # 1. Validate the event name
    if not name:
        raise HTTPException(
            status_code=400,
            detail="Event name cannot be empty"
        )

    # Validate event dates
    validate_event_dates(
        data.delivery_date,
        data.event_date,
        data.pickup_date
    )
    
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            # 2. Create the event
            cursor.execute("""
                INSERT INTO events.events (
                    name,
                    description,
                    location,
                    delivery_date,
                    event_date,
                    pickup_date,
                    instructions,
                    created_by
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *;
            """, (
                name,
                data.description,
                data.location,
                data.delivery_date,
                data.event_date,
                data.pickup_date,
                data.instructions,
                user_id
            ))

            event = cursor.fetchone()

            # 3. Record event creation in activity history
            cursor.execute("""
                INSERT INTO events.event_activity (
                    event_id,
                    user_id,
                    action,
                    new_values
                )
                VALUES (%s, %s, %s, %s);
            """, (
                event["id"],
                user_id,
                "event_created",
                Jsonb({
                    **data.model_dump(mode="json"),
                    "name": name,
                    "status": event["status"]
                })
            ))

    # 4. Return the newly created event
    return event

@router.get("")
def list_events(
    limit: int = Query(default=24, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, max_length=200),
    status: str | None = Query(default=None),
    current_user: dict = Depends(require_password_changed)
):
    conditions = []
    params = []

    # Search by event name
    if search and search.strip():
        conditions.append("e.name ILIKE %s")
        params.append(f"%{search.strip()}%")

    # Filter by event status
    if status is not None:
        conditions.append("e.status = %s")
        params.append(status)

    # Build WHERE clause
    where_clause = (
        "WHERE " + " AND ".join(conditions)
        if conditions else ""
    )

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            # Count matching events
            cursor.execute(
                f"""
                SELECT COUNT(*) AS total
                FROM events.events e
                {where_clause}
                """,
                params
            )

            total = cursor.fetchone()["total"]

            # Retrieve matching events
            cursor.execute(
                f"""
                SELECT
                    e.id,
                    e.name,
                    e.description,
                    e.location,
                    e.delivery_date,
                    e.event_date,
                    e.pickup_date,
                    e.status,
                    e.created_by,
                    u.name AS created_by_name,
                    e.created_at,
                    e.updated_at,

                    (
                        SELECT COUNT(*)
                        FROM events.event_items ei
                        WHERE ei.event_id = e.id
                    ) AS item_count

                FROM events.events e
                JOIN public.users u
                    ON u.id = e.created_by

                {where_clause}

                ORDER BY e.created_at DESC, e.id DESC
                LIMIT %s OFFSET %s
                """,
                [*params, limit, offset]
            )

            events = cursor.fetchall()

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "events": events
    }

@router.get("/{event_id}")
def get_event(
    event_id: UUID,
    current_user: dict = Depends(require_password_changed)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute(
                """
                SELECT
                    e.id,
                    e.name,
                    e.description,
                    e.location,
                    e.delivery_date,
                    e.event_date,
                    e.pickup_date,
                    e.instructions,
                    e.status,
                    e.created_by,
                    u.name AS created_by_name,
                    e.created_at,
                    e.updated_at,

                    (
                        SELECT COUNT(*)
                        FROM events.event_items ei
                        WHERE ei.event_id = e.id
                    ) AS item_count

                FROM events.events e
                JOIN public.users u
                    ON u.id = e.created_by

                WHERE e.id = %s
                """,
                (event_id,)
            )

            event = cursor.fetchone()

            if event is None:
                raise HTTPException(
                    status_code=404,
                    detail="Event not found"
                )

    return event

@router.patch("/{event_id}")
def update_event(
    event_id: UUID,
    data: EventUpdate,
    current_user: dict = Depends(require_password_changed)
):
    user_id = current_user["id"]

    # Retrieve only explicitly submitted fields
    updates = data.model_dump(exclude_unset=True)

    if not updates:
        raise HTTPException(
            status_code=400,
            detail="No changes provided"
        )

    # Validate the event name if provided
    if "name" in updates:
        if updates["name"] is None or not updates["name"].strip():
            raise HTTPException(
                status_code=400,
                detail="Event name cannot be empty"
            )

        updates["name"] = updates["name"].strip()

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            # Retrieve and lock the existing event
            cursor.execute("""
                SELECT *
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

            # Validate the resulting event dates
            validate_event_dates(
                updates.get("delivery_date", event["delivery_date"]),
                updates.get("event_date", event["event_date"]),
                updates.get("pickup_date", event["pickup_date"])
            )

            # Identify fields that actually changed
            changes = {
                field: value
                for field, value in updates.items()
                if event[field] != value
            }

            # Return the existing event if nothing changed
            if not changes:
                return event


            # Capture the previous values
            previous_values = {
                field: event[field]
                for field in changes
            }

            # Build the UPDATE statement
            assignments = [
                sql.SQL("{} = %s").format(sql.Identifier(field))
                for field in changes
            ]

            query = sql.SQL("""
                UPDATE events.events
                SET {assignments},
                    updated_at = NOW()
                WHERE id = %s
                RETURNING *;
            """).format(
                assignments=sql.SQL(", ").join(assignments)
            )

            # Execute the update
            cursor.execute(
                query,
                [*changes.values(), event_id]
            )

            updated_event = cursor.fetchone()

            # Record the event modification
            cursor.execute("""
                INSERT INTO events.event_activity (
                    event_id,
                    user_id,
                    action,
                    previous_values,
                    new_values
                )
                VALUES (%s, %s, %s, %s, %s);
            """, (
                event_id,
                user_id,
                "event_updated",
                Jsonb(jsonable_encoder(previous_values)),
                Jsonb(jsonable_encoder(changes))
            ))

    return updated_event

def validate_event_dates(
    delivery_date: date | None,
    event_date: date | None,
    pickup_date: date | None
):
    if delivery_date is not None and event_date is not None:
        if delivery_date > event_date:
            raise HTTPException(
                status_code=400,
                detail="Delivery date cannot be after the event date"
            )

    if event_date is not None and pickup_date is not None:
        if pickup_date < event_date:
            raise HTTPException(
                status_code=400,
                detail="Pickup date cannot be before the event date"
            )

    if delivery_date is not None and pickup_date is not None:
        if pickup_date < delivery_date:
            raise HTTPException(
                status_code=400,
                detail="Pickup date cannot be before the delivery date"
            )


@router.get("/{event_id}/items")
def get_event_items(
    event_id: UUID,
    current_user: dict = Depends(require_password_changed)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            # 1. Verify that the event exists
            cursor.execute("""
                SELECT id
                FROM events.events
                WHERE id = %s;
            """, (event_id,))

            if cursor.fetchone() is None:
                raise HTTPException(
                    status_code=404,
                    detail="Event not found"
                )

            # 2. Retrieve inventory assigned to the event
            cursor.execute("""
                SELECT
                    ei.id,
                    ei.inventory_item_id,
                    i.name,
                    i.colors,
                    i.size,
                    i.description,
                    ei.quantity,
                    ei.notes,

                    ei.added_by,
                    added_user.name AS added_by_name,

                    ei.updated_by,
                    updated_user.name AS updated_by_name,

                    ei.created_at,
                    ei.updated_at,

                    (
                        SELECT p.id
                        FROM inventory.inventory_photos p
                        WHERE p.inventory_item_id = i.id
                            AND p.download_status = 'downloaded'
                            AND p.storage_path IS NOT NULL
                        ORDER BY p.display_order, p.id
                        LIMIT 1
                    ) AS preview_photo_id

                FROM events.event_items ei

                JOIN inventory.inventory_items i
                    ON i.id = ei.inventory_item_id

                JOIN public.users added_user
                    ON added_user.id = ei.added_by

                JOIN public.users updated_user
                    ON updated_user.id = ei.updated_by

                WHERE ei.event_id = %s

                ORDER BY i.name ASC, ei.id ASC;
            """, (event_id,))

            items = cursor.fetchall()

    # 3. Return event items and totals
    return {
        "event_id": event_id,
        "total_items": len(items),
        "total_quantity": sum(
            item["quantity"] for item in items
        ),
        "items": items
    }

@router.patch("/{event_id}/items/{item_id}")
def update_event_item(
    event_id: UUID,
    item_id: UUID,
    data: EventItemUpdate,
    current_user: dict = Depends(require_password_changed)
):
    user_id = current_user["id"]

    updates = data.model_dump(exclude_unset=True)

    if not updates:
        raise HTTPException(
            status_code=400,
            detail="No changes provided"
        )

    if "quantity" in updates and updates["quantity"] is None:
        raise HTTPException(
            status_code=400,
            detail="Quantity cannot be null"
        )

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            # 1. Retrieve and lock the event
            cursor.execute("""
                SELECT id, status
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

            # 2. Verify that the event can be modified
            if event["status"] not in ("draft", "active"):
                raise HTTPException(
                    status_code=409,
                    detail="Cannot modify items in this event"
                )

            # 3. Retrieve and lock the event item
            cursor.execute("""
                SELECT *
                FROM events.event_items
                WHERE id = %s
                    AND event_id = %s
                FOR UPDATE;
            """, (item_id, event_id))

            item = cursor.fetchone()

            if item is None:
                raise HTTPException(
                    status_code=404,
                    detail="Event item not found"
                )

            # 4. Identify actual changes
            changes = {
                field: value
                for field, value in updates.items()
                if item[field] != value
            }

            if not changes:
                return item

            previous_values = {
                field: item[field]
                for field in changes
            }

            # 5. Build the UPDATE statement
            assignments = [
                sql.SQL("{} = %s").format(
                    sql.Identifier(field)
                )
                for field in changes
            ]

            query = sql.SQL("""
                UPDATE events.event_items
                SET {assignments},
                    updated_by = %s,
                    updated_at = NOW()
                WHERE id = %s
                    AND event_id = %s
                RETURNING *;
            """).format(
                assignments=sql.SQL(", ").join(assignments)
            )

            cursor.execute(
                query,
                [
                    *changes.values(),
                    user_id,
                    item_id,
                    event_id
                ]
            )

            updated_item = cursor.fetchone()

            # Update the parent event timestamp
            cursor.execute("""
                UPDATE events.events
                SET updated_at = NOW()
                WHERE id = %s;
            """, (event_id,))            

            # 6. Record the modification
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
                "item_updated",
                item["inventory_item_id"],
                Jsonb(jsonable_encoder(previous_values)),
                Jsonb(jsonable_encoder(changes))
            ))

    return updated_item

@router.delete("/{event_id}/items/{item_id}")
def delete_event_item(
    event_id: UUID,
    item_id: UUID,
    current_user: dict = Depends(require_password_changed)
):
    user_id = current_user["id"]

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:
            cursor.execute("""
                SELECT id, status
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

            if event["status"] not in ("draft", "active"):
                raise HTTPException(
                    status_code=409,
                    detail="Cannot modify items in this event"
                )

            cursor.execute("""
                DELETE FROM events.event_items
                WHERE id = %s
                    AND event_id = %s
                RETURNING *;
            """, (item_id, event_id))

            deleted_item = cursor.fetchone()

            if deleted_item is None:
                raise HTTPException(
                    status_code=404,
                    detail="Event item not found"
                )

            # Update the parent event timestamp
            cursor.execute("""
                UPDATE events.events
                SET updated_at = NOW()
                WHERE id = %s;
            """, (event_id,))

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
                "item_removed",
                deleted_item["inventory_item_id"],
                Jsonb(jsonable_encoder(deleted_item)),
                None
            ))

    return {
        "message": "Event item removed successfully",
        "event_id": event_id,
        "item_id": item_id
    }

@router.get("/{event_id}/activity")
def get_event_activity(
    event_id: UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user=Depends(require_password_changed),
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT id
                FROM events.events
                WHERE id = %s
                """,
                (event_id,),
            )

            if not cur.fetchone():
                raise HTTPException(
                    status_code=404,
                    detail="Event not found",
                )

            cur.execute(
                """
                SELECT COUNT(*) AS total
                FROM events.event_activity
                WHERE event_id = %s
                """,
                (event_id,),
            )

            total = cur.fetchone()["total"]

            cur.execute(
                """
                SELECT
                    ea.id,
                    ea.event_id,
                    ea.user_id,
                    u.name AS performed_by,
                    ea.action,
                    ea.inventory_item_id,
                    i.name AS item_name,
                    ea.previous_values,
                    ea.new_values,
                    ea.created_at
                FROM events.event_activity ea
                JOIN public.users u
                    ON u.id = ea.user_id
                LEFT JOIN inventory.inventory_items i
                    ON i.id = ea.inventory_item_id
                WHERE ea.event_id = %s
                ORDER BY ea.created_at DESC, ea.id DESC
                LIMIT %s OFFSET %s
                """,
                (event_id, limit, offset),
            )

            activity = cur.fetchall()

    return {
        "event_id": event_id,
        "total": total,
        "limit": limit,
        "offset": offset,
        "activity": activity,
    }

@router.post("/{event_id}/pull-sheets", status_code=201)
def finalize_pull_sheet(
    event_id: UUID,
    current_user: dict = Depends(require_password_changed)
):
    user_id = current_user["id"]
    user_name = current_user["name"]

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute("""
                SELECT *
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

            if event["status"] not in ("draft", "active"):
                raise HTTPException(
                    status_code=409,
                    detail="Cannot finalize a pull sheet for this event"
                )

            cursor.execute("""
                SELECT
                    ei.inventory_item_id,
                    i.name AS item_name,
                    i.colors AS item_colors,
                    i.size AS item_size,
                    i.description AS item_description,
                    ei.quantity,
                    ei.notes,
                    (
                        SELECT p.storage_path
                        FROM inventory.inventory_photos p
                        WHERE p.inventory_item_id = i.id
                            AND p.download_status = 'downloaded'
                            AND p.storage_path IS NOT NULL
                        ORDER BY p.display_order, p.id
                        LIMIT 1
                    ) AS photo_storage_path

                FROM events.event_items ei

                JOIN inventory.inventory_items i
                    ON i.id = ei.inventory_item_id

                WHERE ei.event_id = %s

                ORDER BY i.name ASC, ei.inventory_item_id ASC;
            """, (event_id,))

            items = cursor.fetchall()

            if not items:
                raise HTTPException(
                    status_code=400,
                    detail="Cannot finalize an empty pull sheet"
                )

            event_snapshot = {
                "event_name": event["name"],
                "event_description": event["description"],
                "event_location": event["location"],
                "delivery_date": event["delivery_date"],
                "event_date": event["event_date"],
                "pickup_date": event["pickup_date"],
                "instructions": event["instructions"]
            }

            cursor.execute("""
                SELECT *
                FROM events.pull_sheets
                WHERE event_id = %s
                ORDER BY revision_number DESC
                LIMIT 1;
            """, (event_id,))

            latest_pull_sheet = cursor.fetchone()

            revision_number = 1

            if latest_pull_sheet is not None:

                revision_number = (
                    latest_pull_sheet["revision_number"] + 1
                )

                cursor.execute("""
                    SELECT
                        inventory_item_id,
                        item_name,
                        item_colors,
                        item_size,
                        item_description,
                        quantity,
                        notes,
                        photo_storage_path
                    FROM events.pull_sheet_items
                    WHERE pull_sheet_id = %s
                    ORDER BY display_order ASC;
                """, (latest_pull_sheet["id"],))

                previous_items = cursor.fetchall()

                previous_event_snapshot = {
                    field: latest_pull_sheet[field]
                    for field in event_snapshot
                }

                if (
                    event_snapshot == previous_event_snapshot
                    and items == previous_items
                ):
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            "No changes since the latest "
                            "pull sheet revision"
                        )
                    )
                
            cursor.execute("""
                INSERT INTO events.pull_sheets (
                    event_id,
                    revision_number,
                    event_name,
                    event_description,
                    event_location,
                    delivery_date,
                    event_date,
                    pickup_date,
                    instructions,
                    finalized_by,
                    finalized_by_name
                )
                VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s
                )
                RETURNING *;
            """, (
                event_id,
                revision_number,
                event_snapshot["event_name"],
                event_snapshot["event_description"],
                event_snapshot["event_location"],
                event_snapshot["delivery_date"],
                event_snapshot["event_date"],
                event_snapshot["pickup_date"],
                event_snapshot["instructions"],
                user_id,
                user_name
            ))

            pull_sheet = cursor.fetchone()

            for display_order, item in enumerate(items):

                cursor.execute("""
                    INSERT INTO events.pull_sheet_items (
                        pull_sheet_id,
                        inventory_item_id,
                        item_name,
                        item_colors,
                        item_size,
                        item_description,
                        quantity,
                        notes,
                        photo_storage_path,
                        display_order
                    )
                    VALUES (
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s
                    );
                """, (
                    pull_sheet["id"],
                    item["inventory_item_id"],
                    item["item_name"],
                    item["item_colors"],
                    item["item_size"],
                    item["item_description"],
                    item["quantity"],
                    item["notes"],
                    item["photo_storage_path"],
                    display_order
                ))

            total_items = len(items)

            total_quantity = sum(
                item["quantity"] for item in items
            )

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
                "pull_sheet_finalized",
                Jsonb(jsonable_encoder({
                    "pull_sheet_id": pull_sheet["id"],
                    "revision_number": revision_number,
                    "total_items": total_items,
                    "total_quantity": total_quantity
                }))
            ))

    return {
        "message": "Pull sheet finalized successfully",
        "pull_sheet": pull_sheet,
        "total_items": total_items,
        "total_quantity": total_quantity
    }

@router.get("/{event_id}/pull-sheets")
def get_pull_sheets(
    event_id: UUID,
    current_user: dict = Depends(require_password_changed),
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:

            cur.execute(
                """
                SELECT id
                FROM events.events
                WHERE id = %s
                """,
                (event_id,),
            )

            if cur.fetchone() is None:
                raise HTTPException(
                    status_code=404,
                    detail="Event not found",
                )

            cur.execute(
                """
                SELECT
                    ps.id,
                    ps.event_id,
                    ps.revision_number,
                    ps.event_name,
                    ps.event_description,
                    ps.event_location,
                    ps.delivery_date,
                    ps.event_date,
                    ps.pickup_date,
                    ps.instructions,
                    ps.finalized_by,
                    ps.finalized_by_name,
                    ps.finalized_at,
                    COUNT(psi.id) AS total_items,
                    COALESCE(SUM(psi.quantity), 0) AS total_quantity
                FROM events.pull_sheets ps
                LEFT JOIN events.pull_sheet_items psi
                    ON psi.pull_sheet_id = ps.id
                WHERE ps.event_id = %s
                GROUP BY ps.id
                ORDER BY ps.revision_number DESC
                """,
                (event_id,),
            )

            pull_sheets = cur.fetchall()

    return {
        "event_id": event_id,
        "total_revisions": len(pull_sheets),
        "pull_sheets": pull_sheets,
    }

#@router.get("/{event_id}/pull-sheets/{pull_sheet_id}")
def retrieve_pull_sheet(
    event_id: UUID,
    pull_sheet_id: UUID
) -> dict:
    """Retrieve a finalized pull sheet and its inventory snapshot."""
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT *
                FROM events.pull_sheets
                WHERE id = %s
                  AND event_id = %s
                """,
                (pull_sheet_id, event_id),
            )

            pull_sheet = cur.fetchone()

            if not pull_sheet:
                raise HTTPException(
                    status_code=404,
                    detail="Pull sheet not found",
                )

            cur.execute(
                """
                SELECT
                    id,
                    inventory_item_id,
                    item_name,
                    item_colors,
                    item_size,
                    item_description,
                    quantity,
                    notes,
                    photo_storage_path,
                    display_order
                FROM events.pull_sheet_items
                WHERE pull_sheet_id = %s
                ORDER BY display_order
                """,
                (pull_sheet_id,),
            )

            items = cur.fetchall()

            return {
                "pull_sheet": pull_sheet,
                "total_items": len(items),
                "total_quantity": sum( 
                    item["quantity"] for item in items
                ),
                "items": items,
            }

@router.get("/{event_id}/pull-sheets/{pull_sheet_id}")
def get_pull_sheet_details(
    event_id: UUID,
    pull_sheet_id: UUID,
    user=Depends(require_password_changed),
):
    return retrieve_pull_sheet(
        event_id,
        pull_sheet_id
    )


@router.get(
    "/{event_id}/pull-sheets/{pull_sheet_id}/pdf",
    response_class=Response,
    responses={
        200: {
            "content": {
                "application/pdf": {}
            },
            "description": "Download finalized pull sheet PDF"
        }
    }
)
def download_pull_sheet_pdf(
    event_id: UUID,
    pull_sheet_id: UUID,
    user=Depends(require_password_changed),
):
    # Retrieve the finalized pull sheet snapshot
    data = retrieve_pull_sheet(
        event_id,
        pull_sheet_id
    )

    # Generate the PDF in memory
    pdf_bytes = generate_pull_sheet_pdf(data)

    # Retrieve filename information
    pull_sheet = data["pull_sheet"]

    event_name = pull_sheet["event_name"]
    revision = pull_sheet["revision_number"]

    # Create a safe filename
    safe_name = re.sub(
        r"[^a-zA-Z0-9_-]+",
        "-",
        event_name
    ).strip("-_")

    safe_name = safe_name[:100] or "Event"

    filename = (
        f"{safe_name}-Pull-Sheet-Rev-{revision:02d}.pdf"
    )

    # Return the downloadable PDF
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{filename}"'
            ),
            "Cache-Control": "no-store"
        }
    )