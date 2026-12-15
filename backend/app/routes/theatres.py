from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from backend.app.database import get_connection

router = APIRouter(prefix="/api/theatres", tags=["Theatres"])


class TheatreCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    city: str = Field(min_length=2, max_length=100)
    source_url: str = Field(min_length=5)


@router.post("/")
def create_theatre(data: TheatreCreate):
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO theatres (name, city, source_url)
                    VALUES (%s, %s, %s)
                    RETURNING id, name, city, source_url, is_active
                    """,
                    (data.name, data.city, data.source_url)
                )
                row = cursor.fetchone()

        return {
            "success": True,
            "theatre": {
                "id": str(row[0]),
                "name": row[1],
                "city": row[2],
                "source_url": row[3],
                "is_active": row[4]
            }
        }

    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error))


@router.get("/")
def get_theatres():
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, name, city, source_url
                FROM theatres
                WHERE is_active = TRUE
                ORDER BY name
                """
            )
            rows = cursor.fetchall()

    return {
        "success": True,
        "count": len(rows),
        "theatres": [
            {
                "id": str(row[0]),
                "name": row[1],
                "city": row[2],
                "source_url": row[3]
            }
            for row in rows
        ]
    }
