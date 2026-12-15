from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from backend.app.database import get_connection
from backend.app.auth import require_admin

router = APIRouter(
    prefix="/api/admin/users",
    tags=["Admin User Management"]
)


class UserStatusUpdate(BaseModel):
    is_active: bool


@router.get("/")
def list_users(
    role: str = Query(default=None, pattern="^(customer|admin)$"),
    is_active: bool = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    admin=Depends(require_admin)
):
    conditions = []
    params = []

    if role:
        conditions.append("role = %s")
        params.append(role)

    if is_active is not None:
        conditions.append("is_active = %s")
        params.append(is_active)

    where_clause = (
        "WHERE " + " AND ".join(conditions)
        if conditions else ""
    )

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT
                    id,
                    mobile_number,
                    role,
                    is_active,
                    created_at
                FROM users
                {where_clause}
                ORDER BY created_at DESC
                LIMIT %s OFFSET %s
                """,
                (*params, limit, offset)
            )
            rows = cursor.fetchall()

            cursor.execute(
                f"SELECT COUNT(*) FROM users {where_clause}",
                tuple(params)
            )
            total = cursor.fetchone()[0]

    return {
        "success": True,
        "total": total,
        "limit": limit,
        "offset": offset,
        "users": [
            {
                "id": str(row[0]),
                "mobile_number": row[1],
                "role": row[2],
                "is_active": row[3],
                "created_at": row[4].isoformat()
            }
            for row in rows
        ]
    }


@router.get("/{user_id}")
def get_user(
    user_id: UUID,
    admin=Depends(require_admin)
):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, mobile_number, role, is_active, created_at
                FROM users
                WHERE id = %s
                """,
                (user_id,)
            )
            user = cursor.fetchone()

            if not user:
                raise HTTPException(status_code=404, detail="User not found")

            cursor.execute(
                """
                SELECT
                    us.id,
                    us.is_active,
                    us.subscribed_at,
                    s.id,
                    m.title,
                    t.name,
                    s.show_date,
                    s.show_time,
                    s.ticket_tier,
                    s.format,
                    s.current_status
                FROM user_subscriptions us
                JOIN shows s ON s.id = us.show_id
                JOIN movies m ON m.id = s.movie_id
                JOIN theatres t ON t.id = s.theatre_id
                WHERE us.user_id = %s
                ORDER BY us.subscribed_at DESC
                """,
                (user_id,)
            )
            subscriptions = cursor.fetchall()

    return {
        "success": True,
        "user": {
            "id": str(user[0]),
            "mobile_number": user[1],
            "role": user[2],
            "is_active": user[3],
            "created_at": user[4].isoformat()
        },
        "subscriptions": [
            {
                "subscription_id": str(row[0]),
                "is_active": row[1],
                "subscribed_at": row[2].isoformat(),
                "show_id": str(row[3]),
                "movie": row[4],
                "theatre": row[5],
                "show_date": row[6].isoformat(),
                "show_time": row[7].isoformat(),
                "ticket_tier": row[8],
                "format": row[9],
                "current_status": row[10]
            }
            for row in subscriptions
        ]
    }


@router.patch("/{user_id}/status")
def update_user_status(
    user_id: UUID,
    payload: UserStatusUpdate,
    admin=Depends(require_admin)
):
    if str(user_id) == admin["id"] and not payload.is_active:
        raise HTTPException(
            status_code=400,
            detail="You cannot deactivate your own admin account"
        )

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE users
                SET is_active = %s
                WHERE id = %s
                RETURNING id, mobile_number, role, is_active
                """,
                (payload.is_active, user_id)
            )
            row = cursor.fetchone()

            if not row:
                raise HTTPException(status_code=404, detail="User not found")

    return {
        "success": True,
        "message": "User status updated",
        "user": {
            "id": str(row[0]),
            "mobile_number": row[1],
            "role": row[2],
            "is_active": row[3]
        }
    }
