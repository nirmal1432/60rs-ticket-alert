from fastapi import APIRouter, Depends

from backend.app.database import get_connection
from backend.app.auth import require_admin

router = APIRouter(
    prefix="/api/admin/dashboard",
    tags=["Admin Dashboard"]
)


@router.get("/overview")
def dashboard_overview(admin=Depends(require_admin)):

    with get_connection() as connection:
        with connection.cursor() as cursor:

            cursor.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM users),
                    (SELECT COUNT(*) FROM users WHERE is_active = TRUE),
                    (SELECT COUNT(*) FROM users WHERE role = 'customer'),
                    (SELECT COUNT(*) FROM users WHERE role = 'admin'),

                    (SELECT COUNT(*) FROM theatres),
                    (SELECT COUNT(*) FROM theatres WHERE is_active = TRUE),

                    (SELECT COUNT(*) FROM movies),

                    (SELECT COUNT(*) FROM shows),
                    (SELECT COUNT(*) FROM shows
                        WHERE show_date >= CURRENT_DATE),
                    (SELECT COUNT(*) FROM shows
                        WHERE current_status IN (
                            'AVAILABLE',
                            'FAST_FILLING',
                            'ALMOST_FULL'
                        )),

                    (SELECT COUNT(*) FROM user_subscriptions
                        WHERE is_active = TRUE),

                    (SELECT COUNT(*) FROM notifications),
                    (SELECT COUNT(*) FROM notifications
                        WHERE delivery_status = 'sent'),
                    (SELECT COUNT(*) FROM notifications
                        WHERE delivery_status = 'failed'),
                    (SELECT COUNT(*) FROM notifications
                        WHERE delivery_status = 'queued'),
                    (SELECT COUNT(*) FROM notifications
                        WHERE delivery_status = 'sending'),
                    (SELECT COUNT(*) FROM notifications
                        WHERE is_read = FALSE)
                """
            )

            row = cursor.fetchone()

    return {
        "success": True,
        "dashboard": {
            "users": {
                "total": row[0],
                "active": row[1],
                "customers": row[2],
                "admins": row[3]
            },
            "theatres": {
                "total": row[4],
                "active": row[5]
            },
            "movies": {
                "total": row[6]
            },
            "shows": {
                "total": row[7],
                "upcoming": row[8],
                "currently_bookable": row[9]
            },
            "subscriptions": {
                "active": row[10]
            },
            "notifications": {
                "total": row[11],
                "sent": row[12],
                "failed": row[13],
                "queued": row[14],
                "sending": row[15],
                "unread": row[16]
            }
        }
    }
