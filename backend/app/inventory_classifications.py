from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from psycopg import sql
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row

from app.database import get_connection
from app.permissions import require_inventory_editor
from app.inventory_audit import record_inventory_audit

from app.inventory_management import (
    require_development_database,
    retrieve_inventory_state
)

from app.inventory import CATEGORY_TREE

from app.inventory_schemas import (
    InventoryCategoryCreate,
    InventoryCategoryUpdate,
    InventorySeasonWrite,
    InventoryClassificationUpdate
)


router = APIRouter(
    prefix="/inventory",
    tags=["Inventory Classifications"]
)


# --------------------------------------------------
# CATEGORY VALIDATION
# --------------------------------------------------

def validate_category_parent(
    cursor,
    parent_id: UUID | None,
    category_id: UUID | None = None
):
    if parent_id is None:
        return

    if parent_id == category_id:
        raise HTTPException(
            status_code=409,
            detail="A category cannot be its own parent"
        )

    cursor.execute(f"""
        {CATEGORY_TREE}

        SELECT id, id_path

        FROM category_tree

        WHERE id = %s;
    """, (parent_id,))

    parent = cursor.fetchone()

    if parent is None:
        raise HTTPException(
            status_code=409,
            detail="Parent category is unavailable"
        )

    if category_id in parent["id_path"]:
        raise HTTPException(
            status_code=409,
            detail="This change would create a circular category hierarchy"
        )


# --------------------------------------------------
# CREATE OR UPDATE CATEGORY
# --------------------------------------------------

def save_category(
    payload,
    current_user,
    category_id=None
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            require_development_database(cursor)

            # Serialize hierarchy modifications to prevent
            # concurrent requests from creating circular relationships.

            cursor.execute("""
                LOCK TABLE inventory.categories
                IN SHARE ROW EXCLUSIVE MODE;
            """)

            previous = None

            if category_id is not None:

                cursor.execute("""
                    SELECT
                        id, name, parent_id, is_active,
                        created_at, updated_at

                    FROM inventory.categories

                    WHERE id = %s;
                """, (category_id,))

                previous = cursor.fetchone()

                if previous is None:
                    raise HTTPException(
                        status_code=404,
                        detail="Category not found"
                    )

                if not previous["is_active"]:
                    raise HTTPException(
                        status_code=409,
                        detail="Inactive categories cannot be edited"
                    )

            validate_category_parent(
                cursor,
                payload.parent_id,
                category_id
            )

            if previous is not None:
                if (
                    previous["name"] == payload.name
                    and previous["parent_id"] == payload.parent_id
                ):
                    return {
                        "message": "No category changes were necessary",
                        "category": previous
                    }

            try:

                if category_id is None:

                    cursor.execute("""
                        INSERT INTO inventory.categories (
                            name,
                            parent_id
                        )
                        VALUES (%s, %s)

                        RETURNING
                            id, name, parent_id, is_active,
                            created_at, updated_at;
                    """, (
                        payload.name,
                        payload.parent_id
                    ))

                else:

                    cursor.execute("""
                        UPDATE inventory.categories

                        SET
                            name = %s,
                            parent_id = %s,
                            updated_at = now()

                        WHERE id = %s

                        RETURNING
                            id, name, parent_id, is_active,
                            created_at, updated_at;
                    """, (
                        payload.name,
                        payload.parent_id,
                        category_id
                    ))

                category = cursor.fetchone()

            except UniqueViolation as exc:
                raise HTTPException(
                    status_code=409,
                    detail="A category with this name already exists under the selected parent"
                ) from exc

            record_inventory_audit(
                cursor,
                actor_user_id=current_user["id"],
                entity_type="category",
                entity_id=category["id"],
                action="create" if previous is None else "update",
                previous_values=previous,
                new_values=category,
                reason=payload.reason
            )

    return {
        "message": "Category saved successfully",
        "category": category
    }


@router.post("/categories", status_code=201)
def create_inventory_category(
    payload: InventoryCategoryCreate,
    current_user: dict = Depends(require_inventory_editor)
):
    return save_category(payload, current_user)


@router.put("/categories/{category_id}")
def update_inventory_category(
    category_id: UUID,
    payload: InventoryCategoryUpdate,
    current_user: dict = Depends(require_inventory_editor)
):
    return save_category(
        payload,
        current_user,
        category_id
    )


# --------------------------------------------------
# CREATE OR UPDATE SEASON
# --------------------------------------------------

def save_season(
    payload,
    current_user,
    season_id=None
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            require_development_database(cursor)

            cursor.execute("""
                LOCK TABLE inventory.seasons
                IN SHARE ROW EXCLUSIVE MODE;
            """)

            previous = None

            if season_id is not None:

                cursor.execute("""
                    SELECT
                        id, name, is_active,
                        created_at, updated_at

                    FROM inventory.seasons

                    WHERE id = %s;
                """, (season_id,))

                previous = cursor.fetchone()

                if previous is None:
                    raise HTTPException(
                        status_code=404,
                        detail="Season not found"
                    )

                if not previous["is_active"]:
                    raise HTTPException(
                        status_code=409,
                        detail="Inactive seasons cannot be edited"
                    )

                if previous["name"] == payload.name:
                    return {
                        "message": "No season changes were necessary",
                        "season": previous
                    }

            try:

                if season_id is None:

                    cursor.execute("""
                        INSERT INTO inventory.seasons (name)

                        VALUES (%s)

                        RETURNING
                            id, name, is_active,
                            created_at, updated_at;
                    """, (payload.name,))

                else:

                    cursor.execute("""
                        UPDATE inventory.seasons

                        SET
                            name = %s,
                            updated_at = now()

                        WHERE id = %s

                        RETURNING
                            id, name, is_active,
                            created_at, updated_at;
                    """, (
                        payload.name,
                        season_id
                    ))

                season = cursor.fetchone()

            except UniqueViolation as exc:
                raise HTTPException(
                    status_code=409,
                    detail="A season with this name already exists"
                ) from exc

            record_inventory_audit(
                cursor,
                actor_user_id=current_user["id"],
                entity_type="season",
                entity_id=season["id"],
                action="create" if previous is None else "update",
                previous_values=previous,
                new_values=season,
                reason=payload.reason
            )

    return {
        "message": "Season saved successfully",
        "season": season
    }


@router.post("/seasons", status_code=201)
def create_inventory_season(
    payload: InventorySeasonWrite,
    current_user: dict = Depends(require_inventory_editor)
):
    return save_season(payload, current_user)


@router.put("/seasons/{season_id}")
def update_inventory_season(
    season_id: UUID,
    payload: InventorySeasonWrite,
    current_user: dict = Depends(require_inventory_editor)
):
    return save_season(
        payload,
        current_user,
        season_id
    )


# --------------------------------------------------
# ITEM CLASSIFICATION HELPERS
# --------------------------------------------------

def retrieve_classifications(cursor, item_id):

    cursor.execute("""
        SELECT category_id

        FROM inventory.inventory_item_categories

        WHERE inventory_item_id = %s

        ORDER BY category_id;
    """, (item_id,))

    category_ids = [
        row["category_id"]
        for row in cursor.fetchall()
    ]

    cursor.execute("""
        SELECT season_id

        FROM inventory.inventory_item_seasons

        WHERE inventory_item_id = %s

        ORDER BY season_id;
    """, (item_id,))

    season_ids = [
        row["season_id"]
        for row in cursor.fetchall()
    ]

    return {
        "category_ids": category_ids,
        "season_ids": season_ids
    }


def replace_assignments(
    cursor,
    item_id,
    table_name,
    column_name,
    previous_ids,
    new_ids
):
    # Preserve unchanged associations and their timestamps.

    removed = sorted(
        set(previous_ids) - set(new_ids)
    )

    added = sorted(
        set(new_ids) - set(previous_ids)
    )

    table = sql.Identifier(
        "inventory",
        table_name
    )

    column = sql.Identifier(column_name)

    if removed:

        cursor.execute(
            sql.SQL("""
                DELETE FROM {}

                WHERE inventory_item_id = %s
                    AND {} = ANY(%s::uuid[]);
            """).format(table, column),
            (item_id, removed)
        )

    if added:

        cursor.executemany(
            sql.SQL("""
                INSERT INTO {} (
                    inventory_item_id,
                    {}
                )

                VALUES (%s, %s);
            """).format(table, column),
            [
                (item_id, assignment_id)
                for assignment_id in added
            ]
        )


# --------------------------------------------------
# ASSIGN CATEGORIES AND SEASONS TO AN ITEM
# --------------------------------------------------

@router.patch("/{item_id}/classifications")
def update_inventory_classifications(
    item_id: UUID,
    payload: InventoryClassificationUpdate,
    current_user: dict = Depends(require_inventory_editor)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            require_development_database(cursor)

            # Keep classifications stable during validation.

            cursor.execute("""
                LOCK TABLE inventory.categories,
                           inventory.seasons
                IN SHARE MODE;
            """)

            item = retrieve_inventory_state(
                cursor,
                item_id,
                lock=True
            )

            if not item["is_active"]:
                raise HTTPException(
                    status_code=409,
                    detail="Archived inventory cannot be modified"
                )

            previous = retrieve_classifications(
                cursor,
                item_id
            )

            desired = {
                "category_ids": previous["category_ids"],
                "season_ids": previous["season_ids"]
            }

            # Validate submitted categories.

            if payload.category_ids is not None:

                cursor.execute(f"""
                    {CATEGORY_TREE}

                    SELECT id

                    FROM category_tree

                    WHERE id = ANY(%s::uuid[]);
                """, (payload.category_ids,))

                valid_ids = {
                    row["id"]
                    for row in cursor.fetchall()
                }

                if valid_ids != set(payload.category_ids):
                    raise HTTPException(
                        status_code=422,
                        detail="One or more categories are invalid or inactive"
                    )

                desired["category_ids"] = sorted(
                    payload.category_ids
                )

            # Validate submitted seasons.

            if payload.season_ids is not None:

                cursor.execute("""
                    SELECT id

                    FROM inventory.seasons

                    WHERE is_active
                        AND id = ANY(%s::uuid[]);
                """, (payload.season_ids,))

                valid_ids = {
                    row["id"]
                    for row in cursor.fetchall()
                }

                if valid_ids != set(payload.season_ids):
                    raise HTTPException(
                        status_code=422,
                        detail="One or more seasons are invalid or inactive"
                    )

                desired["season_ids"] = sorted(
                    payload.season_ids
                )

            changed_fields = [
                field
                for field in desired
                if previous[field] != desired[field]
            ]

            if not changed_fields:
                return {
                    "message": "No classification changes were necessary",
                    "item_id": item_id,
                    "changed_fields": [],
                    **previous
                }

            if "category_ids" in changed_fields:

                replace_assignments(
                    cursor,
                    item_id,
                    "inventory_item_categories",
                    "category_id",
                    previous["category_ids"],
                    desired["category_ids"]
                )

            if "season_ids" in changed_fields:

                replace_assignments(
                    cursor,
                    item_id,
                    "inventory_item_seasons",
                    "season_id",
                    previous["season_ids"],
                    desired["season_ids"]
                )

            cursor.execute("""
                UPDATE inventory.inventory_items

                SET updated_at = now()

                WHERE id = %s;
            """, (item_id,))

            updated = retrieve_classifications(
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
        "message": "Inventory classifications updated successfully",
        "item_id": item_id,
        "changed_fields": changed_fields,
        **updated
    }