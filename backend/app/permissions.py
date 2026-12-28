from fastapi import Depends, HTTPException

from app.auth import get_current_user


def require_role(*allowed_roles: str):

    def check_role(
        user: dict = Depends(get_current_user)
    ):
        if user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail="You do not have permission to access this resource"
            )

        return user

    return check_role

def require_password_changed(
    user: dict = Depends(get_current_user)
):
    if user["must_change_password"]:
        raise HTTPException(
            status_code=403,
            detail="You must change your password before continuing"
        )

    return user

def require_inventory_editor(
    user: dict = Depends(require_password_changed)
):
    if user["role"] not in ("admin", "manager", "employee"):
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to modify inventory"
        )

    return user


def require_inventory_admin(
    user: dict = Depends(require_password_changed)
):
    if user["role"] != "admin":
        raise HTTPException(
            status_code=403,
            detail="Administrator access is required"
        )

    return user


def require_inventory_audit_access(
    user: dict = Depends(require_password_changed)
):
    if user["role"] not in ("admin", "manager"):
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to view inventory audit history"
        )

    return user