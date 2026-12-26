"""Reusable FastAPI dependencies for authentication and role-based access control."""

from typing import Callable

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .database import get_db
from .security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")

    with get_db() as conn:
        user = conn.execute(
            """
            SELECT u.id, u.email, u.full_name, u.role, u.is_active,
                   e.id AS employee_id, e.department_id, e.employee_code,
                   e.designation, e.current_availability,
                   vis.id AS visitor_id, vis.phone AS visitor_phone,
                   vis.organization AS visitor_organization
            FROM users u
            LEFT JOIN employees e ON e.user_id = u.id
            LEFT JOIN visitors vis ON vis.user_id = u.id
            WHERE u.id = %s
            """,
            (user_id,),
        ).fetchone()

    if not user or not user["is_active"]:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account not found or inactive")
    return dict(user)


def require_roles(*allowed_roles: str) -> Callable:
    def checker(user: dict = Depends(get_current_user)) -> dict:
        if user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires role: {', '.join(allowed_roles)}",
            )
        return user

    return checker
