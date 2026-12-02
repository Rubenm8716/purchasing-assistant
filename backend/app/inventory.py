from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg.rows import dict_row
from uuid import UUID

from app.database import get_connection
from app.permissions import require_password_changed

import os
from pathlib import Path
from fastapi.responses import FileResponse


router = APIRouter(
    prefix="/inventory",
    tags=["Inventory"]
)

@router.get("")
def list_inventory(
    limit: int = Query(default=24, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, max_length=200),
    category_id: UUID | None = Query(default=None),
    current_user: dict = Depends(require_password_changed)
):
    conditions = []
    params = []

    # Apply search conditions
    if search and search.strip():
        search_term = f"%{search.strip()}%"

        conditions.append(
            """
            (
                i.name ILIKE %s
                OR i.category ILIKE %s
                OR i.colors ILIKE %s
                OR i.description ILIKE %s
                OR i.size ILIKE %s
            )
            """
        )

        params.extend([search_term] * 5)

    # Apply category filter
    if category_id is not None:
        conditions.append(
            """
            EXISTS (
                SELECT 1
                FROM inventory.inventory_item_categories ic
                JOIN inventory.categories c
                    ON c.id = ic.category_id
                WHERE ic.inventory_item_id = i.id
                    AND ic.category_id = %s
                    AND c.is_active = TRUE
            )
            """
        )

        params.append(category_id)

    # Build the WHERE clause
    where_clause = (
        "WHERE " + " AND ".join(conditions)
        if conditions else ""
    )

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            # Count matching inventory items
            cursor.execute(
                f"""
                SELECT COUNT(*) AS total
                FROM inventory.inventory_items i
                {where_clause}
                """,
                params
            )

            total = cursor.fetchone()["total"]

            # Retrieve matching inventory items
            cursor.execute(
                f"""
                SELECT
                    i.id,
                    i.name,
                    i.colors,
                    i.size,
                    i.quantity,

                    (
                        SELECT p.id
                        FROM inventory.inventory_photos p
                        WHERE p.inventory_item_id = i.id
                            AND p.download_status = 'downloaded'
                            AND p.storage_path IS NOT NULL
                        ORDER BY p.display_order ASC, p.id ASC
                        LIMIT 1
                    ) AS preview_photo_id,

                    COALESCE(
                        (
                            SELECT jsonb_agg(
                                jsonb_build_object(
                                    'id', c.id,
                                    'name', c.name
                                )
                                ORDER BY c.name
                            )
                            FROM inventory.inventory_item_categories ic
                            JOIN inventory.categories c
                                ON c.id = ic.category_id
                            WHERE ic.inventory_item_id = i.id
                                AND c.is_active = TRUE
                        ),
                        '[]'::jsonb
                    ) AS categories

                FROM inventory.inventory_items i
                {where_clause}
                ORDER BY i.name ASC, i.id ASC
                LIMIT %s OFFSET %s
                """,
                [*params, limit, offset]
            )

            items = cursor.fetchall()

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": items
    }

@router.get("/categories")
def list_categories(
    current_user: dict = Depends(require_password_changed)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute("""
                SELECT
                    c.id,
                    c.name,
                    COUNT(ic.inventory_item_id) AS item_count
                FROM inventory.categories c
                LEFT JOIN inventory.inventory_item_categories ic
                    ON c.id = ic.category_id
                WHERE c.is_active = TRUE
                GROUP BY c.id, c.name
                ORDER BY c.name ASC;
            """)

            categories = cursor.fetchall()

    return {
        "total": len(categories),
        "categories": categories
    }
@router.get("/{item_id}")
def get_inventory_item(
    item_id: UUID,
    current_user: dict = Depends(require_password_changed)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute("""
                SELECT
                    i.id,
                    i.name,
                    i.description,
                    i.occasion,
                    i.colors,
                    i.size,
                    i.quantity,
                    i.price,

                    COALESCE(
                        (
                            SELECT jsonb_agg(
                                jsonb_build_object(
                                    'id', c.id,
                                    'name', c.name
                                )
                                ORDER BY c.name
                            )
                            FROM inventory.inventory_item_categories ic
                            JOIN inventory.categories c
                                ON c.id = ic.category_id
                            WHERE ic.inventory_item_id = i.id
                                AND c.is_active = TRUE
                        ),
                        '[]'::jsonb
                    ) AS categories

                FROM inventory.inventory_items i
                WHERE i.id = %s;
            """, (item_id,))

            item = cursor.fetchone()

            if item is None:
                raise HTTPException(
                    status_code=404,
                    detail="Inventory item not found"
                )

    return item

@router.get("/{item_id}/photos")
def list_inventory_photos(
    item_id: UUID,
    current_user: dict = Depends(require_password_changed)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            # Verify that the inventory item exists
            cursor.execute("""
                SELECT id
                FROM inventory.inventory_items
                WHERE id = %s;
            """, (item_id,))

            if cursor.fetchone() is None:
                raise HTTPException(
                    status_code=404,
                    detail="Inventory item not found"
                )

            # Retrieve photograph metadata
            cursor.execute("""
                SELECT
                    id,
                    download_status,
                    display_order
                FROM inventory.inventory_photos
                WHERE inventory_item_id = %s
                ORDER BY display_order ASC, id ASC;
            """, (item_id,))

            photos = cursor.fetchall()

    return {
        "item_id": item_id,
        "total": len(photos),
        "photos": photos
    }

@router.get("/photos/{photo_id}/file")
def get_inventory_photo_file(
    photo_id: UUID,
    current_user: dict = Depends(require_password_changed)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute("""
                SELECT
                    id,
                    storage_path,
                    download_status
                FROM inventory.inventory_photos
                WHERE id = %s
            """, (photo_id,))

            photo = cursor.fetchone()

    if photo is None:
        raise HTTPException(
            status_code=404,
            detail="Inventory photo not found"
        )

    if photo["download_status"] != "downloaded" or not photo["storage_path"]:
        raise HTTPException(
            status_code=404,
            detail="Inventory photo is unavailable"
        )

    # Retrieve the configured storage directory
    storage_dir = os.getenv("INVENTORY_PHOTO_DIR")

    if not storage_dir:
        raise HTTPException(
            status_code=500,
            detail="Inventory photo storage is not configured"
        )

    base_dir = Path(storage_dir).resolve()
    file_path = (base_dir / photo["storage_path"]).resolve()

    # Prevent access outside the inventory storage directory
    if not file_path.is_relative_to(base_dir):
        raise HTTPException(
            status_code=403,
            detail="Invalid photo storage path"
        )

    # Verify that the actual file exists
    if not file_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Inventory photo file not found"
        )

    return FileResponse(file_path)