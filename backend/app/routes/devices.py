from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from firebase_admin import messaging

from backend.app.database import get_connection
from backend.app.auth import get_current_user
from backend.app.firebase import initialize_firebase

router = APIRouter(prefix="/api/devices", tags=["Devices"])


class DeviceToken(BaseModel):
    fcm_token: str = Field(min_length=20, max_length=4096)


@router.post("/register")
def register_device(data: DeviceToken, user=Depends(get_current_user)):
    token = data.fcm_token.strip()

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO user_devices (user_id, fcm_token, is_active)
                VALUES (%s, %s, TRUE)
                ON CONFLICT (fcm_token)
                DO UPDATE SET
                    user_id = EXCLUDED.user_id,
                    is_active = TRUE
                RETURNING id
                """,
                (user["id"], token)
            )
            device_id = cursor.fetchone()[0]

    return {
        "success": True,
        "message": "Device registered successfully",
        "device_id": str(device_id)
    }


@router.post("/deactivate")
def deactivate_device(data: DeviceToken, user=Depends(get_current_user)):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE user_devices
                SET is_active = FALSE
                WHERE fcm_token = %s AND user_id = %s
                RETURNING id
                """,
                (data.fcm_token.strip(), user["id"])
            )
            row = cursor.fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="Device not found")

    return {"success": True, "message": "Device deactivated successfully"}


@router.post("/test-notification")
def send_test_notification(user=Depends(get_current_user)):
    initialize_firebase()

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT fcm_token
                FROM user_devices
                WHERE user_id = %s AND is_active = TRUE
                """,
                (user["id"],)
            )
            tokens = [row[0] for row in cursor.fetchall()]

    if not tokens:
        raise HTTPException(status_code=404, detail="No active devices registered")

    success_count = 0

    for token in tokens:
        try:
            messaging.send(
                messaging.Message(
                    notification=messaging.Notification(
                        title="60rs Ticket Alert",
                        body="Your phone is connected to our notification server."
                    ),
                    token=token
                )
            )
            success_count += 1
        except Exception:
            import logging
            logging.getLogger(__name__).exception("Test notification failed")

    if not success_count:
        raise HTTPException(status_code=502, detail="Firebase delivery failed")

    return {
        "success": True,
        "message": "Test notification sent",
        "successful_devices": success_count
    }
