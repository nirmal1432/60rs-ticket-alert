from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.app.database import get_connection
from backend.app.auth import get_current_user

router = APIRouter(
    prefix="/api/notifications",
    tags=["Notifications"]
)


@router.get("/")
def get_notifications(
    limit: int = Query(default=50, ge=1, le=100),
    user=Depends(get_current_user)
):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    n.id,
                    n.title,
                    n.message,
                    n.is_read,
                    n.sent_at,
                    n.created_at,
                    m.title,
                    t.name,
                    s.show_date,
                    s.show_time,
                    s.current_status,
                    s.format
                FROM notifications n
                JOIN shows s ON s.id = n.show_id
                JOIN movies m ON m.id = s.movie_id
                JOIN theatres t ON t.id = s.theatre_id
                WHERE n.user_id = %s
                ORDER BY n.created_at DESC
                LIMIT %s
                """,
                (user["id"], limit)
            )
            rows = cursor.fetchall()

    return {
        "success": True,
        "count": len(rows),
        "notifications": [
            {
                "id": str(r[0]),
                "title": r[1],
                "message": r[2],
                "is_read": r[3],
                "sent_at": r[4].isoformat() if r[4] else None,
                "created_at": r[5].isoformat(),
                "movie": r[6],
                "theatre": r[7],
                "show_date": str(r[8]),
                "show_time": str(r[9]),
                "current_status": r[10],
                "format": r[11]
            }
            for r in rows
        ]
    }


@router.patch("/{notification_id}/read")
def mark_notification_read(
    notification_id: UUID,
    user=Depends(get_current_user)
):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE notifications
                SET is_read = TRUE
                WHERE id = %s AND user_id = %s
                RETURNING id
                """,
                (notification_id, user["id"])
            )
            row = cursor.fetchone()

    if not row:
        raise HTTPException(
            status_code=404,
            detail="Notification not found"
        )

    return {
        "success": True,
        "message": "Notification marked as read"
    }


@router.get("/unread-count")
def get_unread_count(user=Depends(get_current_user)):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT COUNT(*)
                FROM notifications
                WHERE user_id = %s AND is_read = FALSE
                """,
                (user["id"],)
            )
            count = cursor.fetchone()[0]

    return {
        "success": True,
        "unread_count": count
    }
