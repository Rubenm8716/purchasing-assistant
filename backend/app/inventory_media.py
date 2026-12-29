"""Inventory photo management (development database only)."""

import hashlib
import logging
import os
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError
from psycopg.rows import dict_row

from app.database import get_connection
from app.inventory_audit import record_inventory_audit
from app.inventory_management import (
    require_development_database,
    retrieve_inventory_state,
)
from app.permissions import require_inventory_editor
from app.photo_storage import resolve_inventory_photo_path


router = APIRouter(prefix="/inventory", tags=["Inventory Media Management"])
logger = logging.getLogger(__name__)

MAX_PHOTO_BYTES = 10 * 1024 * 1024
MAX_PHOTO_PIXELS = 25_000_000
PHOTO_FORMATS = {
    "JPEG": ("image/jpeg", ".jpg", {".jpg", ".jpeg"}),
    "PNG": ("image/png", ".png", {".png"}),
    "WEBP": ("image/webp", ".webp", {".webp"}),
}


def validate_photo(file: UploadFile):
    # Do not trust the supplied filename or Content-Type header.
    contents = file.file.read(MAX_PHOTO_BYTES + 1)
    if not contents:
        raise HTTPException(status_code=400, detail="Photo is empty")
    if len(contents) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail="Photo exceeds 10 MB")

    filename = (file.filename or "").replace("\\", "/").split("/")[-1]
    filename = "".join(c for c in filename if c.isprintable()).strip()

    try:
        with Image.open(BytesIO(contents)) as image:
            photo_format = image.format
            if photo_format not in PHOTO_FORMATS:
                raise HTTPException(
                    status_code=415,
                    detail="Only JPEG, PNG and WebP photos are supported",
                )
            mime_type, extension, allowed_extensions = PHOTO_FORMATS[photo_format]
            if image.width * image.height > MAX_PHOTO_PIXELS:
                raise HTTPException(status_code=413, detail="Photo exceeds 25 megapixels")
            if getattr(image, "is_animated", False):
                raise HTTPException(status_code=415, detail="Animated images are not supported")
            image.verify()

        # verify() alone does not decode every format completely.
        with Image.open(BytesIO(contents)) as image:
            image.load()
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError,
            Image.DecompressionBombError) as exc:
        raise HTTPException(status_code=400, detail="Invalid or damaged photo") from exc

    if Path(filename).suffix.lower() not in allowed_extensions:
        raise HTTPException(status_code=415, detail="File extension does not match image contents")
    if len(filename) > 255:
        filename = filename[: 255 - len(extension)] + extension

    return contents, filename, mime_type, extension, allowed_extensions


def remove_uncommitted_file(path: Path):
    # Only used for a file newly created by this request before commit.
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.exception("Could not remove uncommitted inventory media: %s", path)


def store_new_photo(storage_key: str, contents: bytes) -> Path:
    storage_dir = os.getenv("INVENTORY_PHOTO_DIR")
    if not storage_dir:
        raise HTTPException(status_code=503, detail="Inventory media storage is not configured")

    try:
        base_dir = Path(storage_dir).expanduser().resolve(strict=True)
        if not base_dir.is_dir():
            raise OSError("Storage root is not a directory")
        path = (base_dir / storage_key).resolve()
        if not path.is_relative_to(base_dir):
            raise PermissionError("Invalid inventory media storage path")
        path.parent.mkdir(parents=True, exist_ok=True)
    except (OSError, RuntimeError, ValueError) as exc:
        logger.exception("Inventory storage is unavailable")
        raise HTTPException(status_code=503, detail="Inventory media storage is unavailable") from exc

    created = False
    try:
        # Exclusive creation: never overwrite an existing photo or snapshot.
        with path.open("xb") as output:
            created = True
            output.write(contents)
            output.flush()
            os.fsync(output.fileno())
    except BaseException as exc:
        if created:
            remove_uncommitted_file(path)
        if isinstance(exc, OSError):
            logger.exception("Unable to save inventory photo")
            raise HTTPException(status_code=503, detail="Unable to save inventory photo") from exc
        raise

    return path


def validate_existing_asset(asset, contents, mime_type, allowed_extensions):
    # Existing shared assets must be intact before another item can use them.
    if asset["size_bytes"] != len(contents) or asset["mime_type"] != mime_type:
        raise HTTPException(status_code=409, detail="Existing media metadata requires review")
    try:
        path = resolve_inventory_photo_path(asset["storage_key"])
        if path.suffix.lower() not in allowed_extensions:
            raise ValueError("Existing image extension does not match the verified format")
        if path.stat().st_size != len(contents):
            raise ValueError("Existing image size mismatch")
        with path.open("rb") as source:
            if source.read(MAX_PHOTO_BYTES + 1) != contents:
                raise ValueError("Existing image contents do not match")
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(
            status_code=409,
            detail="Existing media file is unavailable or inconsistent; review is required",
        ) from exc


def write_inventory_photo(
    item_id: UUID,
    file: UploadFile,
    reason: str,
    current_user: dict,
    replace_photo_id: UUID | None = None,
):
    reason = reason.strip()
    if not reason:
        raise HTTPException(status_code=400, detail="A reason for the photo upload is required")

    contents, filename, mime_type, extension, allowed_extensions = validate_photo(file)
    digest = hashlib.sha256(contents).hexdigest()
    created_path = None

    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:
            try:
                lock_media_owner(cursor, item_id)
                # All gallery writers take the same item lock before inspecting
                # or changing gallery membership/order.
                gallery_before = get_gallery(cursor, item_id)
                replaced_photo = None
                if replace_photo_id is not None:
                    replaced_photo = next(
                        (row for row in gallery_before if row["photo_id"] == replace_photo_id),
                        None,
                    )
                    if replaced_photo is None:
                        raise HTTPException(status_code=404, detail="Photo not found in this item's gallery")

                # Reserve the hash in the transaction. The unique constraint
                # serializes concurrent uploads of the same physical file.
                asset_id = uuid4()
                storage_key = f"manual_uploads/{asset_id}{extension}"
                cursor.execute("""
                    INSERT INTO inventory.media_assets (
                        id, storage_key, sha256, size_bytes, mime_type,
                        asset_type, bytes_verified_at
                    ) VALUES (%s, %s, %s, %s, %s, 'image', now())
                    ON CONFLICT (sha256) DO NOTHING
                    RETURNING id, storage_key, size_bytes, mime_type;
                """, (asset_id, storage_key, digest, len(contents), mime_type))
                asset = cursor.fetchone()
                reused_asset = asset is None

                if reused_asset:
                    cursor.execute("""
                        SELECT id, storage_key, size_bytes, mime_type
                        FROM inventory.media_assets
                        WHERE sha256 = %s
                        FOR UPDATE;
                    """, (digest,))
                    asset = cursor.fetchone()
                    if asset is None:
                        raise HTTPException(status_code=409, detail="Media changed; retry the upload")
                    validate_existing_asset(asset, contents, mime_type, allowed_extensions)
                else:
                    created_path = store_new_photo(asset["storage_key"], contents)

                # The same file may be shared by different items, but do not
                # create duplicate visible photographs for the same item.
                cursor.execute("""
                    SELECT ml.id
                    FROM inventory.media_asset_links ml
                    JOIN inventory.media_associations ma ON ma.id = ml.association_id
                    WHERE ma.inventory_item_id = %s AND ml.asset_id = %s
                        AND ml.role = 'product_photo'
                        AND ml.status IN ('display_provisional', 'display_confirmed');
                """, (item_id, asset["id"]))
                if cursor.fetchone() is not None:
                    raise HTTPException(status_code=409, detail="This photo is already displayed for this item")

                # Append the new photo to the gallery. Consider both the
                # new architecture and legacy photo ordering.
                cursor.execute("""
                    SELECT GREATEST(
                        COALESCE((
                            SELECT MAX(display_order)
                            FROM inventory.inventory_photos
                            WHERE inventory_item_id = %s
                        ), -1),
                        COALESCE((
                            SELECT MAX(ml.display_order)
                            FROM inventory.media_asset_links ml
                            JOIN inventory.media_associations ma ON ma.id = ml.association_id
                            WHERE ma.inventory_item_id = %s
                                AND ml.role = 'product_photo'
                                AND ml.status IN ('display_provisional', 'display_confirmed')
                        ), -1)
                    ) AS last_order;
                """, (item_id, item_id))
                display_order = cursor.fetchone()["last_order"] + 1
                if replaced_photo is not None:
                    display_order = replaced_photo["display_order"]
                    hide_display_link(cursor, item_id, replaced_photo)
                if display_order > 2147483647:
                    raise HTTPException(status_code=409, detail="Photo order requires reconciliation")

                # A manual association has no fabricated Google Drive origin.
                cursor.execute("""
                    INSERT INTO inventory.media_associations (
                        inventory_item_id, mapped_field, status
                    ) VALUES (%s, 'photo', 'manual')
                    RETURNING id;
                """, (item_id,))
                association_id = cursor.fetchone()["id"]

                cursor.execute("""
                    INSERT INTO inventory.media_asset_links (
                        association_id, asset_id, original_filename, role,
                        status, association_verified, display_order
                    ) VALUES (%s, %s, %s, 'product_photo',
                        'display_confirmed', TRUE, %s)
                    RETURNING id;
                """, (association_id, asset["id"], filename, display_order))
                link_id = cursor.fetchone()["id"]

                # Compatibility projection for the existing inventory, cart,
                # event and pull-sheet readers. These older columns are NOT
                # nullable, so use an explicitly manual ID and internal URL.
                cursor.execute("""
                    INSERT INTO inventory.inventory_photos (
                        inventory_item_id, drive_file_id, source_url,
                        storage_path, download_status, display_order, asset_link_id
                    ) VALUES (%s, %s, %s, %s, 'downloaded', %s, %s)
                    RETURNING id;
                """, (
                    item_id, f"manual:{link_id}", f"/inventory/media/{link_id}/file",
                    asset["storage_key"], display_order, link_id,
                ))
                photo_id = cursor.fetchone()["id"]

                photo = {
                    "id": photo_id,
                    "item_id": item_id,
                    "association_id": association_id,
                    "link_id": link_id,
                    "asset_id": asset["id"],
                    "original_filename": filename,
                    "mime_type": mime_type,
                    "size_bytes": len(contents),
                    "display_order": display_order,
                    "download_status": "downloaded",
                    "status": "display_confirmed",
                    "association_verified": True,
                    "file_url": f"/inventory/photos/{photo_id}/file",
                    "media_file_url": f"/inventory/media/{link_id}/file",
                    "reused_asset": reused_asset,
                }

                cursor.execute("""
                    UPDATE inventory.inventory_items SET updated_at = now()
                    WHERE id = %s;
                """, (item_id,))
                if replaced_photo is None:
                    previous_values = {"photo_added": None}
                    new_values = {"photo_added": photo}
                else:
                    # The replacement takes the old gallery position. Normalize
                    # all positions to preserve ordering even if older rows tied.
                    desired = [
                        photo_id if row["photo_id"] == replace_photo_id else row["photo_id"]
                        for row in gallery_before
                    ]
                    apply_gallery_order(cursor, item_id, get_gallery(cursor, item_id), desired)
                    gallery_after = get_gallery(cursor, item_id)
                    photo["display_order"] = next(
                        row["display_order"] for row in gallery_after if row["photo_id"] == photo_id
                    )
                    previous_values = {"photo_replaced": replaced_photo, "gallery": gallery_before}
                    new_values = {"photo_added": photo, "gallery": gallery_after,
                                  "hidden_link_id": replaced_photo["link_id"]}
                record_inventory_audit(
                    cursor,
                    actor_user_id=current_user["id"],
                    entity_type="inventory_item",
                    entity_id=item_id,
                    action="update",
                    previous_values=previous_values,
                    new_values=new_values,
                    reason=reason,
                )
            except BaseException:
                # No commit has been attempted. The connection context rolls
                # back the DB transaction; remove only this request's new file.
                if created_path is not None:
                    remove_uncommitted_file(created_path)
                raise

    # The connection context commits here. If commit itself fails ambiguously,
    # retain the immutable file for reconciliation instead of risking deletion
    # of a committed asset. Never delete imported or previously shared files.
    return {
        "message": ("Inventory photo replaced successfully" if replace_photo_id is not None
                    else "Inventory photo uploaded successfully"),
        "photo": photo,
    }


# All gallery changes operate on the media link and its legacy projection in
# the same transaction. Original assets remain immutable for historical PDFs.
DISPLAY_STATUSES = ("display_provisional", "display_confirmed")
DISPLAY_IMAGE_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG",
                         "image/webp": "WEBP", "image/gif": "GIF"}
PhotoReason = Annotated[str, StringConstraints(strip_whitespace=True,
                                                min_length=1, max_length=1000)]


class PhotoOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    photo_ids: list[UUID] = Field(min_length=1, max_length=1000)
    reason: PhotoReason


class PhotoActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: PhotoReason


class PhotoLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["confirm", "hide"]
    reason: PhotoReason


def lock_media_owner(cursor, item_id):
    require_development_database(cursor)
    item = retrieve_inventory_state(cursor, item_id, lock=True)
    if not item["is_active"]:
        raise HTTPException(status_code=409, detail="Inactive inventory cannot be modified")
    return item


def get_gallery(cursor, item_id):
    # Reject inconsistent legacy projections rather than silently dropping or
    # rewriting imported records that may require a separate repair.
    cursor.execute("""
        SELECT p.id AS photo_id, p.asset_link_id AS link_id,
            p.inventory_item_id, p.display_order, p.storage_path,
            p.download_status, p.drive_file_id, p.source_url,
            ml.asset_id, ml.association_id, ml.status, ml.role,
            ml.association_verified, ml.display_order AS link_order,
            ml.original_filename, ma.inventory_item_id AS owner_id,
            a.storage_key, a.mime_type
        FROM inventory.inventory_photos p
        LEFT JOIN inventory.media_asset_links ml ON ml.id = p.asset_link_id
        LEFT JOIN inventory.media_associations ma ON ma.id = ml.association_id
        LEFT JOIN inventory.media_assets a ON a.id = ml.asset_id
        WHERE p.inventory_item_id = %s
        ORDER BY p.display_order, p.id;
    """, (item_id,))
    rows = cursor.fetchall()
    cursor.execute("""
        SELECT ml.id FROM inventory.media_asset_links ml
        JOIN inventory.media_associations ma ON ma.id = ml.association_id
        WHERE ma.inventory_item_id = %s AND ml.role = 'product_photo'
            AND ml.status IN ('display_provisional', 'display_confirmed');
    """, (item_id,))
    visible_links = {row["id"] for row in cursor.fetchall()}
    if ({row["link_id"] for row in rows} != visible_links
            or len(rows) != len(visible_links)
            or len({row["asset_id"] for row in rows}) != len(rows)
            or any(row["owner_id"] != item_id
                   or row["role"] != "product_photo"
                   or row["status"] not in DISPLAY_STATUSES
                   or row["download_status"] != "downloaded"
                   or not row["storage_path"]
                   or row["storage_path"] != row["storage_key"]
                   or row["display_order"] != row["link_order"]
                   for row in rows)):
        raise HTTPException(status_code=409, detail="Gallery records are inconsistent; review required")
    return rows



def public_gallery(rows):
    return [{"id": row["photo_id"], "link_id": row["link_id"],
             "asset_id": row["asset_id"], "original_filename": row["original_filename"],
             "mime_type": row["mime_type"], "display_order": row["display_order"],
             "status": row["status"], "association_verified": row["association_verified"],
             "file_url": f"/inventory/photos/{row['photo_id']}/file"}
            for row in rows]


def apply_gallery_order(cursor, item_id, gallery, photo_ids):
    by_id = {row["photo_id"]: row for row in gallery}
    if len(photo_ids) != len(by_id) or set(photo_ids) != set(by_id):
        raise HTTPException(status_code=409, detail="Submit every current gallery photo exactly once; refresh the gallery")
    for order, photo_id in enumerate(photo_ids):
        row = by_id[photo_id]
        if row["display_order"] == order:
            continue
        cursor.execute("""
            UPDATE inventory.media_asset_links SET display_order = %s, updated_at = now()
            WHERE id = %s;
        """, (order, row["link_id"]))
        cursor.execute("""
            UPDATE inventory.inventory_photos SET display_order = %s, updated_at = now()
            WHERE id = %s AND inventory_item_id = %s;
        """, (order, photo_id, item_id))


def hide_display_link(cursor, item_id, row):
    # Removing only the compatibility row keeps all source and file metadata
    # in media_asset_links / associations / assets. No bytes are deleted.
    cursor.execute("""
        UPDATE inventory.media_asset_links SET status = 'hidden', updated_at = now()
        WHERE id = %s;
    """, (row["link_id"],))
    cursor.execute("""
        DELETE FROM inventory.inventory_photos
        WHERE id = %s AND inventory_item_id = %s AND asset_link_id = %s;
    """, (row["photo_id"], item_id, row["link_id"]))
    if cursor.rowcount != 1:
        raise HTTPException(status_code=409, detail="Gallery changed; refresh the item")


def audit_media_change(cursor, item_id, current_user, reason, before, after):
    cursor.execute("UPDATE inventory.inventory_items SET updated_at = now() WHERE id = %s;", (item_id,))
    record_inventory_audit(cursor, actor_user_id=current_user["id"],
                           entity_type="inventory_item", entity_id=item_id,
                           action="update", previous_values=before,
                           new_values=after, reason=reason)


@router.post("/{item_id}/photos", status_code=201)
def upload_inventory_photo(
    item_id: UUID,
    file: UploadFile = File(...),
    reason: str = Form(..., min_length=1, max_length=1000),
    current_user: dict = Depends(require_inventory_editor),
):
    return write_inventory_photo(item_id, file, reason, current_user)


@router.post("/{item_id}/photos/{photo_id}/replace", status_code=201)
def replace_inventory_photo(
    item_id: UUID, photo_id: UUID,
    file: UploadFile = File(...),
    reason: str = Form(..., min_length=1, max_length=1000),
    current_user: dict = Depends(require_inventory_editor),
):
    return write_inventory_photo(item_id, file, reason, current_user, replace_photo_id=photo_id)


@router.patch("/{item_id}/photos/order")
def reorder_inventory_photos(
    item_id: UUID, payload: PhotoOrderRequest,
    current_user: dict = Depends(require_inventory_editor),
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:
            lock_media_owner(cursor, item_id)
            before = get_gallery(cursor, item_id)
            apply_gallery_order(cursor, item_id, before, payload.photo_ids)
            after = get_gallery(cursor, item_id)
            if before != after:
                audit_media_change(cursor, item_id, current_user, payload.reason,
                                   {"gallery": before}, {"gallery": after})
    return {"message": "Photo order saved", "photos": public_gallery(after)}


@router.patch("/{item_id}/photos/{photo_id}/primary")
def set_primary_inventory_photo(
    item_id: UUID, photo_id: UUID, payload: PhotoActionRequest,
    current_user: dict = Depends(require_inventory_editor),
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:
            lock_media_owner(cursor, item_id)
            before = get_gallery(cursor, item_id)
            ids = [row["photo_id"] for row in before]
            if photo_id not in ids:
                raise HTTPException(status_code=404, detail="Photo not found in this item's gallery")
            apply_gallery_order(cursor, item_id, before,
                                [photo_id] + [pid for pid in ids if pid != photo_id])
            after = get_gallery(cursor, item_id)
            if before != after:
                audit_media_change(cursor, item_id, current_user, payload.reason,
                                   {"gallery": before}, {"gallery": after})
    return {"message": "Primary photo saved", "photos": public_gallery(after)}


@router.patch("/{item_id}/photos/{photo_id}/hide")
def hide_inventory_photo(
    item_id: UUID, photo_id: UUID, payload: PhotoActionRequest,
    current_user: dict = Depends(require_inventory_editor),
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:
            lock_media_owner(cursor, item_id)
            before = get_gallery(cursor, item_id)
            target = next((row for row in before if row["photo_id"] == photo_id), None)
            if target is None:
                raise HTTPException(status_code=404, detail="Photo not found in this item's gallery")
            hide_display_link(cursor, item_id, target)
            remaining = get_gallery(cursor, item_id)
            apply_gallery_order(cursor, item_id, remaining, [row["photo_id"] for row in remaining])
            after = get_gallery(cursor, item_id)
            audit_media_change(cursor, item_id, current_user, payload.reason,
                               {"gallery": before}, {"gallery": after, "hidden_link_id": target["link_id"]})
    return {"message": "Photo removed from gallery; original file retained", "photos": public_gallery(after)}


def get_item_media_link(cursor, item_id, link_id):
    cursor.execute("""
        SELECT ml.id AS link_id, ml.association_id, ml.asset_id,
            ml.role, ml.status, ml.association_verified, ml.display_order,
            ml.original_filename, ml.source_drive_id,
            a.storage_key, a.mime_type, a.size_bytes, a.sha256, a.asset_type
        FROM inventory.media_asset_links ml
        JOIN inventory.media_associations ma ON ma.id = ml.association_id
        JOIN inventory.media_assets a ON a.id = ml.asset_id
        WHERE ma.inventory_item_id = %s AND ml.id = %s
        FOR UPDATE OF ml;
    """, (item_id, link_id))
    row = cursor.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Media link not found for this item")
    return row


def verify_display_asset(link):
    # The employee explicitly confirms an imported image as a product photo.
    # Check the physical bytes and format before allowing it into the gallery.
    expected_format = DISPLAY_IMAGE_FORMATS.get(link["mime_type"])
    if expected_format is None:
        raise HTTPException(status_code=415, detail="Only browser-compatible images can be product photos")
    try:
        path = resolve_inventory_photo_path(link["storage_key"])
        if path.stat().st_size != link["size_bytes"]:
            raise ValueError("Media size mismatch")
        with path.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != link["sha256"]:
                raise ValueError("Media checksum mismatch")
        with Image.open(path) as image:
            if image.format != expected_format or image.width * image.height > MAX_PHOTO_PIXELS:
                raise ValueError("Unsupported image format or dimensions")
            image.verify()
        with Image.open(path) as image:
            image.load()
    except (OSError, RuntimeError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise HTTPException(status_code=409, detail="Media file is unavailable, invalid or inconsistent") from exc


@router.patch("/{item_id}/media/{link_id}/photo-status")
def update_inventory_photo_status(
    item_id: UUID, link_id: UUID, payload: PhotoLinkRequest,
    current_user: dict = Depends(require_inventory_editor),
):
    with get_connection() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:
            lock_media_owner(cursor, item_id)
            before = get_gallery(cursor, item_id)
            link_before = get_item_media_link(cursor, item_id, link_id)
            visible = next((row for row in before if row["link_id"] == link_id), None)
            if payload.action == "hide":
                if link_before["role"] != "product_photo":
                    raise HTTPException(status_code=409, detail="This operation only hides product photos")
                if visible is not None:
                    hide_display_link(cursor, item_id, visible)
                    remaining = get_gallery(cursor, item_id)
                    apply_gallery_order(cursor, item_id, remaining, [row["photo_id"] for row in remaining])
                elif link_before["status"] != "hidden":
                    cursor.execute("""
                        UPDATE inventory.media_asset_links SET status = 'hidden', updated_at = now()
                        WHERE id = %s;
                    """, (link_id,))
            else:
                verify_display_asset(link_before)
                if any(row["asset_id"] == link_before["asset_id"] and row["link_id"] != link_id for row in before):
                    raise HTTPException(status_code=409, detail="This photo is already displayed for this item")
                if visible is None:
                    order = max((row["display_order"] for row in before), default=-1) + 1
                    if order > 2147483647:
                        raise HTTPException(status_code=409, detail="Photo order requires reconciliation")
                    cursor.execute("""
                        UPDATE inventory.media_asset_links SET role = 'product_photo',
                            status = 'display_confirmed', association_verified = TRUE,
                            display_order = %s, updated_at = now() WHERE id = %s;
                    """, (order, link_id))
                    cursor.execute("""
                        INSERT INTO inventory.inventory_photos (
                            inventory_item_id, drive_file_id, source_url, storage_path,
                            download_status, display_order, asset_link_id
                        ) VALUES (%s, %s, %s, %s, 'downloaded', %s, %s);
                    """, (item_id, f"manual:{link_id}", f"/inventory/media/{link_id}/file",
                          link_before["storage_key"], order, link_id))
                elif link_before["status"] != "display_confirmed" or not link_before["association_verified"]:
                    cursor.execute("""
                        UPDATE inventory.media_asset_links SET status = 'display_confirmed',
                            association_verified = TRUE, updated_at = now() WHERE id = %s;
                    """, (link_id,))
            after = get_gallery(cursor, item_id)
            link_after = get_item_media_link(cursor, item_id, link_id)
            if before != after or link_before != link_after:
                audit_media_change(cursor, item_id, current_user, payload.reason,
                                   {"gallery": before, "media_link": link_before},
                                   {"gallery": after, "media_link": link_after})
    return {"message": "Photo status saved", "media_link": {key: link_after[key] for key in ("link_id", "asset_id", "role", "status", "association_verified", "display_order")}, "photos": public_gallery(after)}
