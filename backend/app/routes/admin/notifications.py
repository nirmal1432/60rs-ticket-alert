from fastapi import APIRouter, Depends, Query

from backend.app.database import get_connection
from backend.app.auth import require_admin

router = APIRouter(
    prefix="/api/admin/notifications",
    tags=["Admin Notifications"]
)


@router.get("/stats")
def notification_stats(admin=Depends(require_admin)):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    COUNT(*) FILTER (WHERE delivery_status = 'sent') AS sent,
                    COUNT(*) FILTER (WHERE delivery_status = 'failed') AS failed,
                    COUNT(*) FILTER (WHERE delivery_status = 'queued') AS queued,
                    COUNT(*) FILTER (WHERE delivery_status = 'sending') AS sending,
                    COUNT(*) FILTER (
                        WHERE delivery_status = 'failed'
                          AND next_attempt_at IS NOT NULL
                          AND next_attempt_at > NOW()
                    ) AS retry_pending,
                    COUNT(*) FILTER (WHERE is_read = FALSE) AS unread
                FROM notifications
                """
            )
            row = cursor.fetchone()

    return {
        "success": True,
        "stats": {
            "total": row[0],
            "sent": row[1],
            "failed": row[2],
            "queued": row[3],
            "sending": row[4],
            "retry_pending": row[5],
            "unread": row[6]
        }
    }


@router.get("/failed")
def failed_notifications(
    limit: int = Query(default=50, ge=1, le=100),
    admin=Depends(require_admin)
):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    n.id,
                    u.mobile_number,
                    n.title,
                    n.delivery_status,
                    n.attempts,
                    n.last_error,
                    n.created_at,
                    n.next_attempt_at
                FROM notifications n
                JOIN users u ON u.id = n.user_id
                WHERE n.delivery_status = 'failed'
                ORDER BY n.created_at DESC
                LIMIT %s
                """,
                (limit,)
            )
            rows = cursor.fetchall()

    return {
        "success": True,
        "count": len(rows),
        "notifications": [
            {
                "id": str(row[0]),
                "mobile_number": row[1],
                "title": row[2],
                "delivery_status": row[3],
                "attempts": row[4],
                "last_error": row[5],
                "created_at": row[6].isoformat() if row[6] else None,
                "next_attempt_at": (
                    row[7].isoformat() if row[7] else None
                )
            }
            for row in rows
        ]
    }
