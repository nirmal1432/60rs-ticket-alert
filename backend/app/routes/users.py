import os
import re
import hmac
import jwt
import secrets
import hashlib

from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field

from backend.app.database import get_connection
from backend.app.auth import get_current_user

router = APIRouter(prefix="/api/users", tags=["Users"])


class OTPRequest(BaseModel):
    mobile_number: str = Field(min_length=10, max_length=20)


class OTPVerify(BaseModel):
    mobile_number: str = Field(min_length=10, max_length=20)
    otp: str = Field(min_length=6, max_length=6)


def normalize_mobile(value):
    mobile = value.strip().replace(" ", "").replace("-", "")
    if not re.fullmatch(r"\+?[0-9]{10,15}", mobile):
        raise HTTPException(status_code=422, detail="Invalid mobile number")
    return mobile


def otp_digest(mobile, otp):
    secret = os.getenv("JWT_SECRET")
    if not secret:
        raise HTTPException(status_code=500, detail="JWT configuration missing")

    message = f"{mobile}:{otp}".encode()
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


@router.post("/otp/request")
def request_otp(data: OTPRequest):
    mobile = normalize_mobile(data.mobile_number)
    otp = f"{secrets.randbelow(1000000):06d}"

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT COUNT(*)
                FROM login_otps
                WHERE mobile_number = %s
                  AND created_at > NOW() - INTERVAL '10 minutes'
                """,
                (mobile,)
            )
            request_count = cursor.fetchone()[0]

            if request_count >= 3:
                raise HTTPException(
                    status_code=429,
                    detail="Too many OTP requests. Try again later."
                )

            cursor.execute(
                """
                INSERT INTO login_otps
                    (mobile_number, otp_hash, expires_at)
                VALUES (%s, %s, NOW() + INTERVAL '5 minutes')
                """,
                (mobile, otp_digest(mobile, otp))
            )

    response = {
        "success": True,
        "message": "OTP generated. It expires in 5 minutes."
    }

    if os.getenv("APP_ENV", "development") == "development":
        response["development_otp"] = otp

    return response


@router.post("/otp/verify")
def verify_otp(data: OTPVerify):
    mobile = normalize_mobile(data.mobile_number)

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, otp_hash, expires_at, attempts
                FROM login_otps
                WHERE mobile_number = %s
                  AND verified_at IS NULL
                ORDER BY created_at DESC
                LIMIT 1
                FOR UPDATE
                """,
                (mobile,)
            )
            otp_row = cursor.fetchone()

            if not otp_row:
                raise HTTPException(
                    status_code=400,
                    detail="OTP not found. Request a new OTP."
                )

            otp_id, stored_hash, expires_at, attempts = otp_row

            if attempts >= 5:
                raise HTTPException(
                    status_code=429,
                    detail="Maximum OTP attempts exceeded. Request a new OTP."
                )

            if expires_at <= datetime.now(timezone.utc):
                raise HTTPException(
                    status_code=400,
                    detail="OTP expired. Request a new OTP."
                )

            submitted_hash = otp_digest(mobile, data.otp)

            if not hmac.compare_digest(stored_hash, submitted_hash):
                cursor.execute(
                    "UPDATE login_otps SET attempts = attempts + 1 WHERE id = %s",
                    (otp_id,)
                )
                raise HTTPException(status_code=400, detail="Incorrect OTP")

            cursor.execute(
                "UPDATE login_otps SET verified_at = NOW() WHERE id = %s",
                (otp_id,)
            )

            cursor.execute(
                """
                INSERT INTO users (mobile_number)
                VALUES (%s)
                ON CONFLICT (mobile_number)
                DO UPDATE SET mobile_number = EXCLUDED.mobile_number
                RETURNING id, mobile_number, is_active
                """,
                (mobile,)
            )
            user = cursor.fetchone()

    if not user[2]:
        raise HTTPException(status_code=403, detail="User account is inactive")

    secret = os.getenv("JWT_SECRET")
    now = datetime.now(timezone.utc)

    access_token = jwt.encode(
        {
            "sub": str(user[0]),
            "mobile_number": user[1],
            "iat": now,
            "exp": now + timedelta(days=7)
        },
        secret,
        algorithm="HS256"
    )

    return {
        "success": True,
        "message": "Login successful",
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "id": str(user[0]),
            "mobile_number": user[1]
        }
    }


@router.get("/me")
def get_me(user=Depends(get_current_user)):
    return {
        "success": True,
        "user": user
    }
