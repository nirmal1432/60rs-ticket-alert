from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from backend.app.database import get_connection

router = APIRouter(prefix="/api/movies", tags=["Movies"])


class MovieCreate(BaseModel):
    title: str = Field(min_length=1, max_length=250)
    language: str | None = None


@router.post("/")
def create_movie(data: MovieCreate):
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO movies (title, language)
                    VALUES (%s, %s)
                    RETURNING id, title, language
                    """,
                    (data.title, data.language)
                )
                row = cursor.fetchone()

        return {
            "success": True,
            "movie": {
                "id": str(row[0]),
                "title": row[1],
                "language": row[2]
            }
        }

    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error))


@router.get("/")
def get_movies():
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, title, language
                FROM movies
                ORDER BY title
                """
            )
            rows = cursor.fetchall()

    return {
        "success": True,
        "count": len(rows),
        "movies": [
            {
                "id": str(row[0]),
                "title": row[1],
                "language": row[2]
            }
            for row in rows
        ]
    }
