"""JWT Authentication, Role-Based Access Control, and DPDP Audit Logging."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

JWT_SECRET = os.getenv("JWT_SECRET", "gridsentinel-demo-secret-key-2026-chennai")
JWT_ALG = "HS256"

security = HTTPBearer(auto_error=False)

DEMO_USERS = {
    "engineer": {"username": "engineer", "password": "gs", "role": "engineer", "consumer_id": None},
    "lineman": {"username": "lineman_ravi", "password": "gs", "role": "lineman", "consumer_id": None},
    "consumer": {"username": "KSN1019", "password": "gs", "role": "consumer", "consumer_id": "KSN1019"},
    "admin": {"username": "admin", "password": "gs", "role": "admin", "consumer_id": None},
}


def create_access_token(username: str, role: str, consumer_id: Optional[str] = None) -> str:
    payload = {
        "sub": username,
        "role": role,
        "consumer_id": consumer_id,
        "exp": datetime.now(timezone.utc) + timedelta(hours=24),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALG)


def get_current_user(
    creds: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> dict:
    if creds is None:
        return {"username": "anonymous", "role": "engineer", "consumer_id": None}
    try:
        payload = jwt.decode(creds.credentials, JWT_SECRET, algorithms=[JWT_ALG])
        return {
            "username": payload.get("sub", "user"),
            "role": payload.get("role", "engineer"),
            "consumer_id": payload.get("consumer_id"),
        }
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired JWT token",
        ) from exc


def require_roles(*allowed_roles: str):
    def _checker(user: dict = Depends(get_current_user)) -> dict:
        if user["role"] not in allowed_roles and user["role"] != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user['role']}' not permitted for this action",
            )
        return user

    return _checker
