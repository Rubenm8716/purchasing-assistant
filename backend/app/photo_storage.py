import os
from pathlib import Path


def resolve_inventory_photo_path(storage_path: str) -> Path:
    # Retrieve the configured storage directory
    storage_dir = os.getenv("INVENTORY_PHOTO_DIR")

    if not storage_dir:
        raise RuntimeError(
            "Inventory photo storage is not configured"
        )

    # Resolve the absolute file path
    base_dir = Path(storage_dir).resolve()
    file_path = (base_dir / storage_path).resolve()

    # Prevent access outside the storage directory
    if not file_path.is_relative_to(base_dir):
        raise PermissionError(
            "Invalid photo storage path"
        )

    # Verify that the file exists
    if not file_path.is_file():
        raise FileNotFoundError(
            "Inventory photo file not found"
        )

    return file_path