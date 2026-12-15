from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.database import get_connection

router = APIRouter(prefix="/api/subscriptions", tags=["Subscriptions"])


class SubscriptionCreate(BaseModel):
    mobile_number: str = Field(min_length=10, max_length=20)
    show_id: UUID


@router.post("/")
def create_subscription(data: SubscriptionCreate):
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:

                cursor.execute(
                    """
                    INSERT INTO users (mobile_number)
                    VALUES (%s)
                    ON CONFLICT (mobile_number) DO NOTHING
                    """,
                    (data.mobile_number,)
                )

                cursor.execute(
                    "SELECT id FROM users WHERE mobile_number = %s",
                    (data.mobile_number,)
                )
                user = cursor.fetchone()

                cursor.execute(
                    "SELECT id FROM shows WHERE id = %s",
                    (data.show_id,)
                )

                if not cursor.fetchone():
                    raise HTTPException(
                        status_code=404,
                        detail="Show not found"
                    )

                cursor.execute(
                    """
                    INSERT INTO user_subscriptions
                        (user_id, show_id, subscribed_at, is_active)
                    VALUES (%s, %s, NOW(), TRUE)
                    ON CONFLICT (user_id, show_id)
                    DO UPDATE SET
                        subscribed_at = NOW(),
                        is_active = TRUE
                    RETURNING id, user_id, show_id, subscribed_at, is_active
                    """,
                    (user[0], data.show_id)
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

    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error))


@router.get("/")
def get_subscriptions(mobile_number: str):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    sub.id,
                    s.id,
                    t.name,
                    m.title,
                    s.show_date,
                    s.show_time,
                    s.ticket_tier,
                    s.format,
                    s.current_status,
                    s.ever_opened,
                    sub.subscribed_at
                FROM user_subscriptions sub
                JOIN users u ON u.id = sub.user_id
                JOIN shows s ON s.id = sub.show_id
                JOIN theatres t ON t.id = s.theatre_id
                JOIN movies m ON m.id = s.movie_id
                WHERE u.mobile_number = %s
                  AND sub.is_active = TRUE
                ORDER BY sub.subscribed_at DESC
                """,
                (mobile_number,)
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
    mobile_number: str
):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE user_subscriptions sub
                SET is_active = FALSE
                FROM users u
                WHERE sub.user_id = u.id
                  AND sub.id = %s
                  AND u.mobile_number = %s
                  AND sub.is_active = TRUE
                RETURNING sub.id
                """,
                (subscription_id, mobile_number)
            )

            row = cursor.fetchone()

    if not row:
        raise HTTPException(
            status_code=404,
            detail="Active subscription not found"
        )

    return {
        "success": True,
        "message": "Unsubscribed successfully"
    }
