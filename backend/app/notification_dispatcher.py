import logging
from datetime import datetime, timedelta, timezone

from firebase_admin import messaging

from backend.app.database import get_connection
from backend.app.firebase import initialize_firebase

logger = logging.getLogger("notification_dispatcher")

MAX_ATTEMPTS = 5
STALE_SENDING_MINUTES = 5


def dispatch_pending_notifications(batch_size=50):
    initialize_firebase()

    processed = 0
    sent = 0
    failed = 0

    while processed < batch_size:

        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, user_id, title, message
                    FROM notifications
                    WHERE attempts < %s
                      AND (
                          (
                              delivery_status IN ('queued', 'failed')
                              AND (
                                  next_attempt_at IS NULL
                                  OR next_attempt_at <= NOW()
                              )
                          )
                          OR (
                              delivery_status = 'sending'
                              AND sending_at <
                                  NOW() - INTERVAL '5 minutes'
                          )
                      )
                    ORDER BY created_at
                    LIMIT 1
                    FOR UPDATE SKIP LOCKED
                    """,
                    (MAX_ATTEMPTS,)
                )

                row = cursor.fetchone()

                if not row:
                    break

                notification_id, user_id, title, body = row

                cursor.execute(
                    """
                    UPDATE notifications
                    SET delivery_status = 'sending',
                        attempts = attempts + 1,
                        sending_at = NOW(),
                        next_attempt_at = NULL,
                        last_error = NULL
                    WHERE id = %s
                    RETURNING attempts
                    """,
                    (notification_id,)
                )

                attempts = cursor.fetchone()[0]

                cursor.execute(
                    """
                    SELECT id, fcm_token
                    FROM user_devices
                    WHERE user_id = %s
                      AND is_active = TRUE
                    """,
                    (user_id,)
                )

                devices = cursor.fetchall()

        processed += 1

        # No active device: do not waste retry attempts.
        if not devices:
            with get_connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        UPDATE notifications
                        SET delivery_status = 'failed',
                            attempts = %s,
                            last_error = 'No active devices registered',
                            sending_at = NULL,
                            next_attempt_at = NULL
                        WHERE id = %s
                        """,
                        (MAX_ATTEMPTS, notification_id)
                    )

            failed += 1
            logger.warning(
                "Notification %s failed: no active devices",
                notification_id
            )
            continue

        success_count = 0
        errors = []
        invalid_device_ids = []

        for device_id, token in devices:
            try:
                message = messaging.Message(
                    notification=messaging.Notification(
                        title=title,
                        body=body
                    ),
                    data={
                        "type": "ticket_alert",
                        "notification_id": str(notification_id)
                    },
                    token=token
                )

                messaging.send(message)
                success_count += 1

            except Exception as exc:
                error_name = type(exc).__name__

                errors.append(
                    f"{error_name}: {str(exc)[:300]}"
                )

                # Only permanently unregistered tokens are deactivated.
                if error_name == "UnregisteredError":
                    invalid_device_ids.append(device_id)

                elif error_name == "SenderIdMismatchError":
                    logger.error(
                        "FCM sender ID mismatch for device %s. "
                        "Device kept active for investigation.",
                        device_id
                    )

                logger.exception(
                    "FCM delivery failed for notification %s",
                    notification_id
                )

        with get_connection() as connection:
            with connection.cursor() as cursor:

                for device_id in invalid_device_ids:
                    cursor.execute(
                        """
                        UPDATE user_devices
                        SET is_active = FALSE
                        WHERE id = %s
                        """,
                        (device_id,)
                    )

                if success_count > 0:
                    cursor.execute(
                        """
                        UPDATE notifications
                        SET delivery_status = 'sent',
                            sent_at = NOW(),
                            sending_at = NULL,
                            next_attempt_at = NULL,
                            last_error = NULL
                        WHERE id = %s
                        """,
                        (notification_id,)
                    )

                    sent += 1

                else:
                    retry_at = None

                    if attempts < MAX_ATTEMPTS:
                        delay_minutes = 2 ** (attempts - 1)
                        retry_at = (
                            datetime.now(timezone.utc)
                            + timedelta(minutes=delay_minutes)
                        )

                    cursor.execute(
                        """
                        UPDATE notifications
                        SET delivery_status = 'failed',
                            sending_at = NULL,
                            next_attempt_at = %s,
                            last_error = %s
                        WHERE id = %s
                        """,
                        (
                            retry_at,
                            "; ".join(errors)[:2000]
                            or "FCM delivery failed",
                            notification_id
                        )
                    )

                    failed += 1

    result = {
        "processed": processed,
        "sent": sent,
        "failed": failed
    }

    if processed:
        logger.info(
            "Notification dispatch result: %s",
            result
        )

    return result
