import os
import jwt

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.app.database import get_connection

security = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    if not credentials:
        raise HTTPException(status_code=401, detail="Authentication required")

    secret = os.getenv("JWT_SECRET")
    if not secret:
        raise HTTPException(status_code=500, detail="JWT configuration missing")

    try:
        payload = jwt.decode(
            credentials.credentials,
            secret,
            algorithms=["HS256"]
        )
        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid token")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, username, mobile_number, email, is_active, role
                FROM users
                WHERE id = %s
                """,
                (user_id,)
            )
            row = cursor.fetchone()

    if not row or not row[4]:
        raise HTTPException(status_code=401, detail="User not found or inactive")

    return {
        "id": str(row[0]),
        "username": row[1],
        "mobile_number": row[2],
        "email": row[3],
        "role": row[5]
    }


def require_admin(user=Depends(get_current_user)):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user
