from datetime import datetime, timezone
from uuid import UUID

BOOKABLE_STATUSES = {
    "AVAILABLE",
    "FAST_FILLING",
    "ALMOST_FULL",
}

VALID_STATUSES = BOOKABLE_STATUSES | {
    "NOT_OPENED",
    "SOLD_OUT",
    "UNKNOWN",
}


def update_show_status(connection, show_id: UUID, new_status: str):
    """
    Update a show's current status.

    Records a history event only when the status changes.
    Sets ever_opened permanently when a bookable status is detected.
    Creates notification queue entries only when a show changes
    from a non-bookable status to a bookable status.
    """

    new_status = new_status.upper().strip()

    if new_status not in VALID_STATUSES:
        raise ValueError(f"Invalid show status: {new_status}")

    with connection.transaction():

        with connection.cursor() as cursor:

            # Lock the show row to prevent simultaneous scanner updates.
            cursor.execute(
                """
                SELECT id, current_status, ever_opened
                FROM shows
                WHERE id = %s
                FOR UPDATE
                """,
                (show_id,)
            )

            show = cursor.fetchone()

            if not show:
                raise ValueError(f"Show not found: {show_id}")

            _, old_status, ever_opened = show

            now = datetime.now(timezone.utc)

            # Same status: update check time, but do not create
            # duplicate history or notification events.
            if old_status == new_status:

                cursor.execute(
                    """
                    UPDATE shows
                    SET last_checked_at = %s,
                        updated_at = %s
                    WHERE id = %s
                    """,
                    (now, now, show_id)
                )

                return {
                    "changed": False,
                    "old_status": old_status,
                    "new_status": new_status,
                    "notification_count": 0
                }

            # Save the new status in history.
            cursor.execute(
                """
                INSERT INTO status_history (
                    show_id,
                    old_status,
                    new_status,
                    changed_at
                )
                VALUES (%s, %s, %s, %s)
                RETURNING id
                """,
                (show_id, old_status, new_status, now)
            )

            history_id = cursor.fetchone()[0]

            # Once a show becomes bookable, ever_opened stays TRUE.
            has_opened = (
                ever_opened or new_status in BOOKABLE_STATUSES
            )

            cursor.execute(
                """
                UPDATE shows
                SET current_status = %s,
                    ever_opened = %s,
                    first_opened_at = CASE
                        WHEN %s AND first_opened_at IS NULL
                        THEN %s
                        ELSE first_opened_at
                    END,
                    last_checked_at = %s,
                    updated_at = %s
                WHERE id = %s
                """,
                (
                    new_status,
                    has_opened,
                    has_opened,
                    now,
                    now,
                    now,
                    show_id
                )
            )

            notification_count = 0

            # Notify on first opening and reopening.
            should_notify = (
                old_status in {"NOT_OPENED", "SOLD_OUT"}
                and new_status == "AVAILABLE"
            )

            if should_notify:

                cursor.execute(
                    """
                    INSERT INTO notifications (
                        user_id,
                        show_id,
                        status_history_id,
                        title,
                        message
                    )
                    SELECT
                        subscription.user_id,
                        show_row.id,
                        %s,
                        'Ticket availability alert',
                        movie.title || ' at ' ||
                        theatre.name || ' is now ' ||
                        %s || '.'
                    FROM user_subscriptions AS subscription
                    JOIN shows AS show_row
                        ON show_row.id = subscription.show_id
                    JOIN movies AS movie
                        ON movie.id = show_row.movie_id
                    JOIN theatres AS theatre
                        ON theatre.id = show_row.theatre_id
                    WHERE subscription.show_id = %s
                      AND subscription.is_active = TRUE
                      AND subscription.subscribed_at <= %s
                    ON CONFLICT (user_id, status_history_id)
                    DO NOTHING
                    RETURNING id
                    """,
                    (history_id, new_status, show_id, now)
                )

                notification_count = len(cursor.fetchall())

            return {
                "changed": True,
                "old_status": old_status,
                "new_status": new_status,
                "ever_opened": has_opened,
                "history_id": str(history_id),
                "notification_count": notification_count
            }
