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

PBKDF2_ITERATIONS = 600000


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=30)
    password: str = Field(min_length=8, max_length=128)
    mobile_number: str = Field(min_length=10, max_length=20)
    email: str | None = Field(default=None, max_length=254)


class LoginRequest(BaseModel):
    username: str = Field(min_length=3, max_length=30)
    password: str = Field(min_length=8, max_length=128)


class ProfileUpdate(BaseModel):
    mobile_number: str | None = Field(default=None, min_length=10, max_length=20)
    email: str | None = Field(default=None, max_length=254)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=8, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


def normalize_mobile(value):
    mobile = value.strip().replace(" ", "").replace("-", "")
    if not re.fullmatch(r"\+?[0-9]{10,15}", mobile):
        raise HTTPException(status_code=422, detail="Invalid mobile number")
    return mobile


def normalize_username(value):
    username = value.strip().lower()
    if not re.fullmatch(r"[a-zA-Z0-9_]{3,30}", username):
        raise HTTPException(
            status_code=422,
            detail="Username must contain 3-30 letters, numbers or underscores"
        )
    return username


def normalize_email(value):
    if value is None:
        return None
    email = value.strip().lower()
    if not email:
        return None
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(status_code=422, detail="Invalid email address")
    return email


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password, stored_hash):
    try:
        algorithm, iterations, salt_hex, digest_hex = stored_hash.split("$")
        if algorithm != "pbkdf2_sha256":
            return False

        calculated = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iterations)
        )
        return hmac.compare_digest(calculated.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def create_access_token(user_id, username):
    secret = os.getenv("JWT_SECRET")
    if not secret:
        raise HTTPException(status_code=500, detail="JWT configuration missing")

    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(user_id),
            "username": username,
            "iat": now,
            "exp": now + timedelta(days=7)
        },
        secret,
        algorithm="HS256"
    )


def user_response(row):
    return {
        "id": str(row[0]),
        "username": row[1],
        "mobile_number": row[2],
        "email": row[3],
        "role": row[4]
    }


@router.post("/register")
def register(data: RegisterRequest):
    username = normalize_username(data.username)
    mobile = normalize_mobile(data.mobile_number)
    email = normalize_email(data.email)
    password_hash = hash_password(data.password)

    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO users
                        (username, password_hash, mobile_number, email, role)
                    VALUES (%s, %s, %s, %s, 'customer')
                    RETURNING id, username, mobile_number, email, role
                    """,
                    (username, password_hash, mobile, email)
                )
                row = cursor.fetchone()

    except Exception as error:
        from psycopg.errors import UniqueViolation
        if isinstance(error, UniqueViolation):
            raise HTTPException(
                status_code=409,
                detail="Username or mobile number or email already registered"
            )
        raise

    token = create_access_token(row[0], row[1])
    return {
        "success": True,
        "message": "Registration successful",
        "access_token": token,
        "token_type": "bearer",
        "user": user_response(row)
    }


@router.post("/login")
def login(data: LoginRequest):
    username = normalize_username(data.username)

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, username, mobile_number, email, role,
                       is_active, password_hash
                FROM users
                WHERE LOWER(username) = %s
                """,
                (username,)
            )
            row = cursor.fetchone()

    if (
        not row
        or not row[5]
        or not row[6]
        or not verify_password(data.password, row[6])
    ):
        raise HTTPException(
            status_code=401,
            detail="Incorrect username or password"
        )

    token = create_access_token(row[0], row[1])
    return {
        "success": True,
        "message": "Login successful",
        "access_token": token,
        "token_type": "bearer",
        "user": user_response(row[:5])
    }


@router.get("/me")
def get_me(user=Depends(get_current_user)):
    return {"success": True, "user": user}


@router.patch("/me")
def update_profile(data: ProfileUpdate, user=Depends(get_current_user)):
    updates = data.dict(exclude_unset=True)

    if not updates:
        raise HTTPException(status_code=400, detail="No profile changes provided")

    mobile = (
        normalize_mobile(updates["mobile_number"])
        if "mobile_number" in updates and updates["mobile_number"] is not None
        else None
    )
    email = normalize_email(updates["email"]) if "email" in updates else None

    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE users
                    SET mobile_number = COALESCE(%s, mobile_number),
                        email = CASE WHEN %s THEN %s ELSE email END
                    WHERE id = %s
                    RETURNING id, username, mobile_number, email, role
                    """,
                    (mobile, "email" in updates, email, user["id"])
                )
                row = cursor.fetchone()

    except Exception as error:
        from psycopg.errors import UniqueViolation
        if isinstance(error, UniqueViolation):
            raise HTTPException(
                status_code=409,
                detail="Mobile number or email already in use"
            )
        raise

    return {"success": True, "user": user_response(row)}


@router.post("/change-password")
def change_password(data: PasswordChange, user=Depends(get_current_user)):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT password_hash FROM users WHERE id = %s",
                (user["id"],)
            )
            row = cursor.fetchone()

            if not row or not row[0] or not verify_password(data.current_password, row[0]):
                raise HTTPException(status_code=400, detail="Current password is incorrect")

            if data.current_password == data.new_password:
                raise HTTPException(
                    status_code=422,
                    detail="New password must be different"
                )

            cursor.execute(
                "UPDATE users SET password_hash = %s WHERE id = %s",
                (hash_password(data.new_password), user["id"])
            )

    return {"success": True, "message": "Password changed successfully"}
