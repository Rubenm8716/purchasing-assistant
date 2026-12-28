from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from psycopg.rows import dict_row

from app.database import get_connection
from app.permissions import require_password_changed
from app.photo_storage import resolve_inventory_photo_path


router = APIRouter(
    prefix="/inventory",
    tags=["Inventory"]
)


RecordKind = Literal[
    "item",
    "rental_configuration"
]

QuantityStatus = Literal[
    "unknown",
    "source_reported",
    "conflict",
    "possible_shared_stock",
    "employee_verified",
]

InventorySort = Literal[
    "name_asc",
    "name_desc",
    "updated_desc"
]


# Build the hierarchical category tree.
# Only categories with active ancestors are browsable.
# The UUID path prevents revisiting a category.

CATEGORY_TREE = """
WITH RECURSIVE category_tree AS (
    SELECT
        c.id,
        c.name,
        c.parent_id,
        ARRAY[c.id] AS id_path,
        ARRAY[c.name] AS path
    FROM inventory.categories c
    WHERE c.parent_id IS NULL
        AND c.is_active

    UNION ALL

    SELECT
        c.id,
        c.name,
        c.parent_id,
        array_append(t.id_path, c.id),
        array_append(t.path, c.name)
    FROM inventory.categories c
    JOIN category_tree t
        ON c.parent_id = t.id
    WHERE c.is_active
        AND NOT (c.id = ANY(t.id_path))
)
"""


# Preserve compatibility with the existing photo table.

PHOTO_EXISTS = """
EXISTS (
    SELECT 1
    FROM inventory.inventory_photos p
    WHERE p.inventory_item_id = i.id
        AND p.download_status = 'downloaded'
        AND p.storage_path IS NOT NULL
)
"""


# Supported inventory sorting options.

SORT_SQL = {
    "name_asc": "i.name ASC, i.id ASC",
    "name_desc": "i.name DESC, i.id ASC",
    "updated_desc": "i.updated_at DESC, i.id ASC",
}

# Supported browser-safe image formats.

DISPLAY_IMAGE_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/gif",
}


def retrieve_media_associations(
    cursor,
    item_id: UUID | None = None,
    family_id: UUID | None = None
):
    # Require exactly one media owner.

    if (item_id is None) == (family_id is None):
        raise ValueError("Exactly one media owner is required")

    if item_id is not None:
        condition = "ma.inventory_item_id = %s"
        owner_id = item_id
    else:
        condition = "ma.family_id = %s"
        owner_id = family_id

    cursor.execute(f"""
        SELECT
            ma.id AS association_id,
            ma.inventory_item_id,
            ma.family_id,
            ma.reference_id,
            ma.mapped_field,
            ma.status AS association_status,
            ma.review_flags,

            ml.id AS link_id,
            ml.role,
            ml.status AS link_status,
            ml.association_verified,
            ml.display_order,
            ml.original_filename,

            a.id AS asset_id,
            a.mime_type,
            a.asset_type,
            a.size_bytes,
            a.storage_key,

            p.id AS compatibility_photo_id

        FROM inventory.media_associations ma

        LEFT JOIN inventory.media_asset_links ml
            ON ml.association_id = ma.id

        LEFT JOIN inventory.media_assets a
            ON a.id = ml.asset_id

        LEFT JOIN inventory.inventory_photos p
            ON p.asset_link_id = ml.id

        WHERE {condition}

        ORDER BY
            ma.created_at,
            ma.id,
            ml.display_order,
            ml.id;
    """, (owner_id,))

    rows = cursor.fetchall()

    associations = {}

    for row in rows:

        association_id = row["association_id"]

        if association_id not in associations:

            associations[association_id] = {
                "id": association_id,
                "inventory_item_id": row["inventory_item_id"],
                "family_id": row["family_id"],
                "reference_id": row["reference_id"],
                "mapped_field": row["mapped_field"],
                "status": row["association_status"],
                "review_flags": row["review_flags"],
                "files": []
            }

        # Preserve associations even when no local asset exists.

        if row["link_id"] is None:
            continue

        file_available = False

        if (
            row["storage_key"]
            and row["link_status"] != "hidden"
        ):
            try:
                resolve_inventory_photo_path(
                    row["storage_key"]
                )

                file_available = True

            except (RuntimeError, OSError, ValueError):
                file_available = False

        # Only eligible product photographs may appear
        # in the normal inventory photo gallery.

        can_display = (
            file_available
            and row["role"] == "product_photo"
            and row["link_status"] in (
                "display_provisional",
                "display_confirmed"
            )
            and row["mime_type"] in DISPLAY_IMAGE_TYPES
        )

        associations[association_id]["files"].append({
            "link_id": row["link_id"],
            "asset_id": row["asset_id"],
            "original_filename": row["original_filename"],
            "mime_type": row["mime_type"],
            "asset_type": row["asset_type"],
            "size_bytes": row["size_bytes"],
            "role": row["role"],
            "status": row["link_status"],
            "association_verified": row["association_verified"],
            "display_order": row["display_order"],
            "compatibility_photo_id": row["compatibility_photo_id"],

            "file_available": file_available,
            "can_display": can_display,

            "requires_review": (
                row["link_status"] in (
                    "review_only",
                    "display_provisional"
                )
                or not row["association_verified"]
            ),

            "file_url": (
                f"/inventory/media/{row['link_id']}/file"
                if file_available
                else None
            )
        })

    return list(associations.values())


@router.get("")
def list_inventory(
    limit: int = Query(default=24, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, max_length=200),
    category_id: UUID | None = Query(default=None),
    record_kind: RecordKind | None = Query(default=None),
    family_id: UUID | None = Query(default=None),
    season_id: UUID | None = Query(default=None),
    quantity_status: QuantityStatus | None = Query(default=None),
    has_photo: bool | None = Query(default=None),
    sort: InventorySort = Query(default="name_asc"),
    current_user: dict = Depends(require_password_changed),
):
    # Exclude archived inventory from normal browsing.

    conditions = ["i.is_active = TRUE"]
    params = []

    # Search inventory attributes, families and categories.
    # Treat percent signs and underscores as literal characters.

    if search and search.strip():
        term = search.strip()

        conditions.append("""
            (
                strpos(
                    lower(
                        concat_ws(
                            ' ',
                            i.name,
                            i.colors,
                            i.description,
                            i.size,
                            i.variant_label,
                            f.name
                        )
                    ),
                    lower(%s)
                ) > 0

                OR EXISTS (
                    SELECT 1
                    FROM inventory.inventory_item_categories ic
                    JOIN category_tree t
                        ON t.id = ic.category_id
                    WHERE ic.inventory_item_id = i.id
                        AND strpos(
                            lower(array_to_string(t.path, ' / ')),
                            lower(%s)
                        ) > 0
                )
            )
        """)

        params.extend([term, term])

    # Filter by category, including descendant categories.

    if category_id is not None:
        conditions.append("""
            EXISTS (
                SELECT 1
                FROM inventory.inventory_item_categories ic
                JOIN category_tree t
                    ON t.id = ic.category_id
                WHERE ic.inventory_item_id = i.id
                    AND %s = ANY(t.id_path)
            )
        """)

        params.append(category_id)

    # Filter by physical item or rental configuration.

    if record_kind is not None:
        conditions.append("i.record_kind = %s")
        params.append(record_kind)

    # Filter by product family.

    if family_id is not None:
        conditions.append("f.id = %s")
        params.append(family_id)

    # Filter by season.

    if season_id is not None:
        conditions.append("""
            EXISTS (
                SELECT 1
                FROM inventory.inventory_item_seasons ins
                JOIN inventory.seasons s
                    ON s.id = ins.season_id
                    AND s.is_active
                WHERE ins.inventory_item_id = i.id
                    AND s.id = %s
            )
        """)

        params.append(season_id)

    # Filter by quantity status.

    if quantity_status is not None:
        conditions.append("i.quantity_status = %s")
        params.append(quantity_status)

    # Filter by photograph availability.

    if has_photo is not None:
        conditions.append(
            PHOTO_EXISTS if has_photo
            else "NOT " + PHOTO_EXISTS
        )

    # Build query components.

    where_clause = "WHERE " + " AND ".join(conditions)

    order_by = SORT_SQL[sort]

    from_clause = """
        FROM inventory.inventory_items i

        LEFT JOIN inventory.product_families f
            ON f.id = i.family_id
            AND f.is_active
    """

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            # Keep the total and page within the same
            # consistent, read-only database snapshot.

            cursor.execute("""
                SET TRANSACTION
                ISOLATION LEVEL REPEATABLE READ,
                READ ONLY
            """)

            # Count matching inventory records.

            cursor.execute(
                f"""
                {CATEGORY_TREE}

                SELECT COUNT(*) AS total

                {from_clause}
                {where_clause}
                """,
                params
            )

            total = cursor.fetchone()["total"]

            # Retrieve matching inventory records.

            cursor.execute(
                f"""
                {CATEGORY_TREE}

                SELECT
                    i.id,
                    i.name,
                    i.colors,
                    i.size,
                    i.quantity,

                    i.record_kind,
                    i.quantity_status,
                    i.physical_stock_verified,
                    i.stock_count_eligible,
                    i.stock_overlap_review,

                    i.family_id,
                    f.name AS family_name,
                    i.variant_label,

                    i.is_active,
                    i.updated_at,

                    (
                        i.record_kind = 'item'
                        AND i.is_active
                    ) AS can_add_to_cart,

                    (
                        SELECT p.id
                        FROM inventory.inventory_photos p

                        WHERE p.inventory_item_id = i.id
                            AND p.download_status = 'downloaded'
                            AND p.storage_path IS NOT NULL

                        ORDER BY
                            p.display_order ASC,
                            p.id ASC

                        LIMIT 1

                    ) AS preview_photo_id,

                    COALESCE(
                        (
                            SELECT jsonb_agg(
                                jsonb_build_object(
                                    'id', t.id,
                                    'name', t.name,
                                    'parent_id', t.parent_id,
                                    'path', t.path
                                )

                                ORDER BY t.path, t.id
                            )

                            FROM inventory.inventory_item_categories ic

                            JOIN category_tree t
                                ON t.id = ic.category_id

                            WHERE ic.inventory_item_id = i.id
                        ),

                        '[]'::jsonb

                    ) AS categories

                {from_clause}
                {where_clause}

                ORDER BY {order_by}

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
    # Parent category counts include distinct inventory records
    # from all descendant categories.
    #
    # Preserve the existing flat response structure for
    # compatibility with the current frontend.

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute(f"""
                {CATEGORY_TREE},

                active_memberships AS (
                    SELECT
                        ic.inventory_item_id,
                        t.id AS category_id,
                        t.id_path

                    FROM inventory.inventory_item_categories ic

                    JOIN category_tree t
                        ON t.id = ic.category_id

                    JOIN inventory.inventory_items i
                        ON i.id = ic.inventory_item_id

                    WHERE i.is_active
                ),

                counts AS (
                    SELECT
                        ancestor.id AS category_id,

                        COUNT(
                            DISTINCT m.inventory_item_id
                        ) AS item_count,

                        COUNT(
                            DISTINCT m.inventory_item_id
                        ) FILTER (
                            WHERE m.category_id = ancestor.id
                        ) AS direct_item_count

                    FROM active_memberships m

                    CROSS JOIN LATERAL
                        unnest(m.id_path) AS ancestor(id)

                    GROUP BY ancestor.id
                )

                SELECT
                    t.id,
                    t.name,
                    t.parent_id,
                    t.path,

                    cardinality(t.id_path) - 1 AS depth,

                    COALESCE(
                        c.item_count, 0
                    ) AS item_count,

                    COALESCE(
                        c.direct_item_count, 0
                    ) AS direct_item_count

                FROM category_tree t

                LEFT JOIN counts c
                    ON c.category_id = t.id

                ORDER BY t.path, t.id;
            """)

            categories = cursor.fetchall()

    return {
        "total": len(categories),
        "categories": categories
    }

@router.get("/families")
def list_product_families(
    current_user: dict = Depends(require_password_changed)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute("""
                SELECT
                    f.id,
                    f.name,
                    f.description,
                    f.review_status,

                    COUNT(i.id) AS member_count,

                    COUNT(i.id) FILTER (
                        WHERE i.record_kind = 'item'
                    ) AS physical_item_count,

                    COUNT(i.id) FILTER (
                        WHERE i.record_kind = 'rental_configuration'
                    ) AS configuration_count

                FROM inventory.product_families f

                LEFT JOIN inventory.inventory_items i
                    ON i.family_id = f.id
                    AND i.is_active

                WHERE f.is_active

                GROUP BY f.id

                ORDER BY f.name ASC, f.id ASC;
            """)

            families = cursor.fetchall()

    return {
        "total": len(families),
        "families": families
    }


@router.get("/families/{family_id}")
def get_product_family(
    family_id: UUID,
    current_user: dict = Depends(require_password_changed)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            # Use a consistent snapshot for family and member data.

            cursor.execute("""
                SET TRANSACTION
                ISOLATION LEVEL REPEATABLE READ,
                READ ONLY
            """)

            # Retrieve the requested product family.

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
                    AND is_active;
            """, (family_id,))

            family = cursor.fetchone()

            if family is None:
                raise HTTPException(
                    status_code=404,
                    detail="Product family not found"
                )

            # Retrieve active members of the family.

            cursor.execute("""
                SELECT
                    i.id,
                    i.name,
                    i.record_kind,
                    i.family_id,
                    i.variant_label,
                    i.colors,
                    i.size,
                    i.dimensions,
                    i.quantity,
                    i.quantity_status,
                    i.physical_stock_verified,
                    i.stock_count_eligible,
                    i.stock_overlap_review,

                    (
                        i.record_kind = 'item'
                        AND i.is_active
                    ) AS can_add_to_cart,

                    (
                        SELECT p.id

                        FROM inventory.inventory_photos p

                        WHERE p.inventory_item_id = i.id
                            AND p.download_status = 'downloaded'
                            AND p.storage_path IS NOT NULL

                        ORDER BY p.display_order ASC, p.id ASC

                        LIMIT 1

                    ) AS preview_photo_id

                FROM inventory.inventory_items i

                WHERE i.family_id = %s
                    AND i.is_active

                ORDER BY i.name ASC, i.id ASC;
            """, (family_id,))

            members = cursor.fetchall()

    return {
        **family,

        "member_count": len(members),

        "physical_item_count": sum(
            member["record_kind"] == "item"
            for member in members
        ),

        "configuration_count": sum(
            member["record_kind"] == "rental_configuration"
            for member in members
        ),

        "members": members
    }


@router.get("/seasons")
def list_inventory_seasons(
    current_user: dict = Depends(require_password_changed)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute("""
                SELECT
                    s.id,
                    s.name,

                    COUNT(i.id) AS item_count

                FROM inventory.seasons s

                LEFT JOIN inventory.inventory_item_seasons ins
                    ON ins.season_id = s.id

                LEFT JOIN inventory.inventory_items i
                    ON i.id = ins.inventory_item_id
                    AND i.is_active

                WHERE s.is_active

                GROUP BY s.id, s.name

                ORDER BY s.name ASC, s.id ASC;
            """)

            seasons = cursor.fetchall()

    return {
        "total": len(seasons),
        "seasons": seasons
    }


@router.get("/{item_id}")
def get_inventory_item(
    item_id: UUID,
    current_user: dict = Depends(require_password_changed)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute(f"""
                {CATEGORY_TREE}

                SELECT
                    i.id,
                    i.name,
                    i.description,
                    i.occasion,
                    i.colors,
                    i.size,
                    i.quantity,
                    i.price,

                    -- Catalog classification

                    i.record_kind,
                    i.family_id,
                    f.name AS family_name,
                    f.review_status AS family_review_status,
                    i.variant_label,

                    -- Structured item information

                    i.dimensions,
                    i.attributes,

                    -- Quantity and stock verification

                    i.quantity_status,
                    i.physical_stock_verified,
                    i.stock_count_eligible,

                    -- Identity and data quality

                    i.identity_status,
                    i.identity_group_id,
                    i.stock_overlap_review,
                    i.review_issues,

                    -- Record lifecycle

                    i.is_active,
                    i.created_at,
                    i.updated_at,

                    (
                        i.record_kind = 'item'
                        AND i.is_active
                    ) AS can_add_to_cart,

                    -- Preview photograph

                    (
                        SELECT p.id

                        FROM inventory.inventory_photos p

                        WHERE p.inventory_item_id = i.id
                            AND p.download_status = 'downloaded'
                            AND p.storage_path IS NOT NULL

                        ORDER BY p.display_order ASC, p.id ASC

                        LIMIT 1

                    ) AS preview_photo_id,

                    -- Hierarchical categories

                    COALESCE(
                        (
                            SELECT jsonb_agg(
                                jsonb_build_object(
                                    'id', t.id,
                                    'name', t.name,
                                    'parent_id', t.parent_id,
                                    'path', t.path
                                )

                                ORDER BY t.path, t.id
                            )

                            FROM inventory.inventory_item_categories ic

                            JOIN category_tree t
                                ON t.id = ic.category_id

                            WHERE ic.inventory_item_id = i.id
                        ),

                        '[]'::jsonb

                    ) AS categories,

                    -- Seasonal classifications

                    COALESCE(
                        (
                            SELECT jsonb_agg(
                                jsonb_build_object(
                                    'id', s.id,
                                    'name', s.name
                                )

                                ORDER BY s.name, s.id
                            )

                            FROM inventory.inventory_item_seasons ins

                            JOIN inventory.seasons s
                                ON s.id = ins.season_id

                            WHERE ins.inventory_item_id = i.id
                                AND s.is_active
                        ),

                        '[]'::jsonb

                    ) AS seasons

                FROM inventory.inventory_items i

                LEFT JOIN inventory.product_families f
                    ON f.id = i.family_id
                    AND f.is_active

                WHERE i.id = %s;

            """, (item_id,))

            item = cursor.fetchone()

            if item is None:
                raise HTTPException(
                    status_code=404,
                    detail="Inventory item not found"
                )

    return item

@router.get("/{item_id}/pricing")
def get_inventory_item_pricing(
    item_id: UUID,
    current_user: dict = Depends(require_password_changed)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            # Use a consistent, read-only database snapshot.

            cursor.execute("""
                SET TRANSACTION
                ISOLATION LEVEL REPEATABLE READ,
                READ ONLY
            """)

            # Verify the inventory item exists and retrieve
            # its associated product family.

            cursor.execute("""
                SELECT
                    i.id,
                    i.name,
                    i.record_kind,
                    i.is_active,
                    f.id AS family_id,
                    f.name AS family_name

                FROM inventory.inventory_items i

                LEFT JOIN inventory.product_families f
                    ON f.id = i.family_id
                    AND f.is_active

                WHERE i.id = %s;
            """, (item_id,))

            item = cursor.fetchone()

            if item is None:
                raise HTTPException(
                    status_code=404,
                    detail="Inventory item not found"
                )

            # Retrieve pricing assigned directly to the item.

            cursor.execute("""
                SELECT
                    id,
                    inventory_item_id,
                    family_id,
                    amount::text AS amount,
                    price_type,
                    event_type,
                    pricing_kind,
                    pricing_unit,
                    pricing_notes,
                    delivery_travel_hours_min,
                    status,
                    review_flags,
                    quote_enabled,
                    created_at,
                    updated_at

                FROM inventory.inventory_pricing

                WHERE inventory_item_id = %s
                    AND is_active

                ORDER BY
                    price_type,
                    event_type NULLS LAST,
                    amount NULLS LAST,
                    id;
            """, (item_id,))

            item_pricing = cursor.fetchall()

            # Retrieve related family-level pricing separately.
            # Family pricing does not automatically override
            # individual item pricing.

            family_pricing = []

            if item["family_id"] is not None:

                cursor.execute("""
                    SELECT
                        id,
                        inventory_item_id,
                        family_id,
                        amount::text AS amount,
                        price_type,
                        event_type,
                        pricing_kind,
                        pricing_unit,
                        pricing_notes,
                        delivery_travel_hours_min,
                        status,
                        review_flags,
                        quote_enabled,
                        created_at,
                        updated_at

                    FROM inventory.inventory_pricing

                    WHERE family_id = %s
                        AND is_active

                    ORDER BY
                        price_type,
                        event_type NULLS LAST,
                        amount NULLS LAST,
                        id;
                """, (item["family_id"],))

                family_pricing = cursor.fetchall()

    return {
        "item_id": item["id"],
        "item_name": item["name"],
        "record_kind": item["record_kind"],
        "is_active": item["is_active"],

        "family_id": item["family_id"],
        "family_name": item["family_name"],

        "item_pricing_count": len(item_pricing),
        "family_pricing_count": len(family_pricing),

        "total": len(item_pricing) + len(family_pricing),

        "item_pricing": item_pricing,
        "family_pricing": family_pricing,

        "automatic_quoting_enabled": False
    }


@router.get("/families/{family_id}/pricing")
def get_product_family_pricing(
    family_id: UUID,
    current_user: dict = Depends(require_password_changed)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute("""
                SET TRANSACTION
                ISOLATION LEVEL REPEATABLE READ,
                READ ONLY
            """)

            # Verify the product family exists.

            cursor.execute("""
                SELECT
                    id,
                    name,
                    review_status

                FROM inventory.product_families

                WHERE id = %s
                    AND is_active;
            """, (family_id,))

            family = cursor.fetchone()

            if family is None:
                raise HTTPException(
                    status_code=404,
                    detail="Product family not found"
                )

            # Retrieve pricing assigned directly to the family.

            cursor.execute("""
                SELECT
                    id,
                    inventory_item_id,
                    family_id,
                    amount::text AS amount,
                    price_type,
                    event_type,
                    pricing_kind,
                    pricing_unit,
                    pricing_notes,
                    delivery_travel_hours_min,
                    status,
                    review_flags,
                    quote_enabled,
                    created_at,
                    updated_at

                FROM inventory.inventory_pricing

                WHERE family_id = %s
                    AND is_active

                ORDER BY
                    price_type,
                    event_type NULLS LAST,
                    amount NULLS LAST,
                    id;
            """, (family_id,))

            pricing = cursor.fetchall()

    return {
        "family_id": family["id"],
        "family_name": family["name"],
        "family_review_status": family["review_status"],

        "total": len(pricing),
        "pricing": pricing,

        "automatic_quoting_enabled": False
    }

@router.get("/{item_id}/media")
def get_inventory_item_media(
    item_id: UUID,
    current_user: dict = Depends(require_password_changed)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute("""
                SET TRANSACTION
                ISOLATION LEVEL REPEATABLE READ,
                READ ONLY
            """)

            # Retrieve the item and its active product family.

            cursor.execute("""
                SELECT
                    i.id,
                    i.name,
                    i.record_kind,
                    i.is_active,
                    f.id AS family_id,
                    f.name AS family_name

                FROM inventory.inventory_items i

                LEFT JOIN inventory.product_families f
                    ON f.id = i.family_id
                    AND f.is_active

                WHERE i.id = %s;
            """, (item_id,))

            item = cursor.fetchone()

            if item is None:
                raise HTTPException(
                    status_code=404,
                    detail="Inventory item not found"
                )

            # Media directly associated with the item.

            item_media = retrieve_media_associations(
                cursor,
                item_id=item_id
            )

            # Related family media remains separate.

            family_media = []

            if item["family_id"] is not None:

                family_media = retrieve_media_associations(
                    cursor,
                    family_id=item["family_id"]
                )

    return {
        "item_id": item["id"],
        "item_name": item["name"],
        "record_kind": item["record_kind"],
        "is_active": item["is_active"],

        "family_id": item["family_id"],
        "family_name": item["family_name"],

        "item_association_count": len(item_media),
        "family_association_count": len(family_media),

        "item_media": item_media,
        "family_media": family_media
    }


@router.get("/families/{family_id}/media")
def get_product_family_media(
    family_id: UUID,
    current_user: dict = Depends(require_password_changed)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute("""
                SET TRANSACTION
                ISOLATION LEVEL REPEATABLE READ,
                READ ONLY
            """)

            cursor.execute("""
                SELECT
                    id,
                    name,
                    review_status

                FROM inventory.product_families

                WHERE id = %s
                    AND is_active;
            """, (family_id,))

            family = cursor.fetchone()

            if family is None:
                raise HTTPException(
                    status_code=404,
                    detail="Product family not found"
                )

            media = retrieve_media_associations(
                cursor,
                family_id=family_id
            )

    return {
        "family_id": family["id"],
        "family_name": family["name"],
        "family_review_status": family["review_status"],
        "total": len(media),
        "media": media
    }


@router.get("/media/{link_id}/file")
def get_inventory_media_file(
    link_id: UUID,
    current_user: dict = Depends(require_password_changed)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            cursor.execute("""
                SELECT
                    ml.id,
                    ml.role,
                    ml.status,
                    ml.original_filename,
                    a.storage_key,
                    a.mime_type

                FROM inventory.media_asset_links ml

                JOIN inventory.media_assets a
                    ON a.id = ml.asset_id

                WHERE ml.id = %s
                    AND ml.status <> 'hidden';
            """, (link_id,))

            media = cursor.fetchone()

    if media is None:
        raise HTTPException(
            status_code=404,
            detail="Media file not found"
        )

    # Reuse existing storage path validation.

    try:
        file_path = resolve_inventory_photo_path(
            media["storage_key"]
        )

    except RuntimeError as exc:
        raise HTTPException(
            status_code=500,
            detail="Inventory media storage is unavailable"
        ) from exc

    except PermissionError as exc:
        raise HTTPException(
            status_code=403,
            detail="Invalid media storage path"
        ) from exc

    except (OSError, ValueError) as exc:
        raise HTTPException(
            status_code=404,
            detail="Media file is unavailable"
        ) from exc

    # Only eligible product photographs may render inline.
    # Other files are downloaded as attachments.

    display_inline = (
        media["role"] == "product_photo"
        and media["status"] in (
            "display_provisional",
            "display_confirmed"
        )
        and media["mime_type"] in DISPLAY_IMAGE_TYPES
    )

    filename = (
        media["original_filename"]
        or file_path.name
    )

    # Remove path components from imported filenames.

    filename = filename.replace("\\", "/").split("/")[-1]
    filename = "".join(
        character
        for character in filename
        if character.isprintable()
    ) or "inventory-media"

    return FileResponse(
        path=file_path,

        media_type=(
            media["mime_type"]
            if display_inline
            else "application/octet-stream"
        ),

        filename=filename,

        content_disposition_type=(
            "inline"
            if display_inline
            else "attachment"
        ),

        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store"
        }
    )

@router.get("/{item_id}/photos")
def list_inventory_photos(
    item_id: UUID,
    current_user: dict = Depends(require_password_changed)
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:

            # Verify that the inventory item exists.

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

            # Retrieve photograph metadata.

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

                WHERE id = %s;
            """, (photo_id,))

            photo = cursor.fetchone()

    if photo is None:
        raise HTTPException(
            status_code=404,
            detail="Inventory photo not found"
        )

    if (
        photo["download_status"] != "downloaded"
        or not photo["storage_path"]
    ):
        raise HTTPException(
            status_code=404,
            detail="Inventory photo is unavailable"
        )

    # Resolve and validate the photograph's storage path.

    try:
        file_path = resolve_inventory_photo_path(
            photo["storage_path"]
        )

    except RuntimeError as exc:
        raise HTTPException(
            status_code=500,
            detail=str(exc)
        ) from exc

    except PermissionError as exc:
        raise HTTPException(
            status_code=403,
            detail=str(exc)
        ) from exc

    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc)
        ) from exc

    return FileResponse(file_path)