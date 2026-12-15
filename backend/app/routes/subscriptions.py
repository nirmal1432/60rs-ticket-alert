from uuid import UUID

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

from backend.app.database import get_connection
from backend.app.auth import get_current_user

router = APIRouter(prefix="/api/subscriptions", tags=["Subscriptions"])


class SubscriptionCreate(BaseModel):
    show_id: UUID


@router.post("/")
def create_subscription(data: SubscriptionCreate, user=Depends(get_current_user)):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM shows WHERE id = %s",
                (data.show_id,)
            )
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail="Show not found")

            cursor.execute(
                """
                INSERT INTO user_subscriptions
                    (user_id, show_id, subscribed_at, is_active)
                VALUES (%s, %s, NOW(), TRUE)
                ON CONFLICT (user_id, show_id)
                DO UPDATE SET subscribed_at = NOW(), is_active = TRUE
                RETURNING id, user_id, show_id, subscribed_at, is_active
                """,
                (user["id"], data.show_id)
            )
            row = cursor.fetchone()

    return {
        "success": True,
        "message": "Subscription created successfully",
        "subscription": {
            "id": str(row[0]),
            "user_id": str(row[1]),
            "show_id": str(row[2]),
            "subscribed_at": row[3].isoformat(),
            "is_active": row[4]
        }
    }


@router.get("/")
def get_subscriptions(user=Depends(get_current_user)):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    sub.id, s.id, t.name, m.title,
                    s.show_date, s.show_time, s.ticket_tier,
                    s.format, s.current_status, s.ever_opened,
                    sub.subscribed_at
                FROM user_subscriptions sub
                JOIN shows s ON s.id = sub.show_id
                JOIN theatres t ON t.id = s.theatre_id
                JOIN movies m ON m.id = s.movie_id
                WHERE sub.user_id = %s AND sub.is_active = TRUE
                ORDER BY sub.subscribed_at DESC
                """,
                (user["id"],)
            )
            rows = cursor.fetchall()

    return {
        "success": True,
        "count": len(rows),
        "subscriptions": [
            {
                "subscription_id": str(r[0]),
                "show_id": str(r[1]),
                "theatre": r[2],
                "movie": r[3],
                "show_date": str(r[4]),
                "show_time": str(r[5]),
                "ticket_tier": r[6],
                "format": r[7],
                "current_status": r[8],
                "ever_opened": r[9],
                "subscribed_at": r[10].isoformat()
            }
            for r in rows
        ]
    }


@router.delete("/{subscription_id}")
def cancel_subscription(
    subscription_id: UUID,
    user=Depends(get_current_user)
):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE user_subscriptions
                SET is_active = FALSE
                WHERE id = %s
                  AND user_id = %s
                  AND is_active = TRUE
                RETURNING id
                """,
                (subscription_id, user["id"])
            )
            row = cursor.fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="Active subscription not found")

    return {"success": True, "message": "Unsubscribed successfully"}
