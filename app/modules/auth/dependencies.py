from typing import Any, Callable, Dict, Optional
from fastapi import Depends, Header, HTTPException, status

from app.modules.auth.models import UserRole
from app.modules.auth.security import decode_access_token


def get_current_user(
    authorization: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token Bearer requerido",
        )
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token Bearer requerido",
        )
    try:
        claims = decode_access_token(token)
        return {
            "user_id": int(claims["sub"]),
            "email": claims["email"],
            "role": claims["role"],
        }
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc) if isinstance(exc, ValueError) else "Token JWT inválido",
        ) from exc


def require_roles(*allowed_roles: UserRole) -> Callable[[Dict[str, Any]], Dict[str, Any]]:
    allowed_values = {
        role.value if isinstance(role, UserRole) else str(role)
        for role in allowed_roles
    }

    def _role_guard(
        current_user: Dict[str, Any] = Depends(get_current_user),
    ) -> Dict[str, Any]:
        if current_user.get("role") not in allowed_values:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No cuentas con permisos suficientes para esta operación",
            )
        return current_user

    return _role_guard
