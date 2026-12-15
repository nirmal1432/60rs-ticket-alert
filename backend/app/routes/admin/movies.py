from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.app.database import get_connection
from backend.app.auth import require_admin

router = APIRouter(
    prefix="/api/admin/movies",
    tags=["Admin Movie Management"]
)


class MovieCreate(BaseModel):
    title: str = Field(min_length=1, max_length=250)
    language: str | None = Field(default=None, max_length=100)


class MovieUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=250)
    language: str | None = Field(default=None, max_length=100)


@router.get("/")
def list_movies(
    search: str | None = None,
    language: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    admin=Depends(require_admin)
):
    conditions = []
    params = []

    if search:
        conditions.append("title ILIKE %s")
        params.append(f"%{search}%")

    if language:
        conditions.append("LOWER(language) = LOWER(%s)")
        params.append(language)

    where_clause = (
        "WHERE " + " AND ".join(conditions)
        if conditions else ""
    )

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT id, title, language, created_at
                FROM movies
                {where_clause}
                ORDER BY title
                LIMIT %s OFFSET %s
                """,
                (*params, limit, offset)
            )
            rows = cursor.fetchall()

            cursor.execute(
                f"SELECT COUNT(*) FROM movies {where_clause}",
                tuple(params)
            )
            total = cursor.fetchone()[0]

    return {
        "success": True,
        "total": total,
        "limit": limit,
        "offset": offset,
        "movies": [
            {
                "id": str(row[0]),
                "title": row[1],
                "language": row[2],
                "created_at": row[3].isoformat()
            }
            for row in rows
        ]
    }


@router.post("/")
def create_movie(
    data: MovieCreate,
    admin=Depends(require_admin)
):
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO movies (title, language)
                    VALUES (%s, %s)
                    RETURNING id, title, language, created_at
                    """,
                    (data.title.strip(), data.language)
                )
                row = cursor.fetchone()

        return {
            "success": True,
            "movie": {
                "id": str(row[0]),
                "title": row[1],
                "language": row[2],
                "created_at": row[3].isoformat()
            }
        }

    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.put("/{movie_id}")
def update_movie(
    movie_id: UUID,
    data: MovieUpdate,
    admin=Depends(require_admin)
):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE movies
                SET title = %s, language = %s
                WHERE id = %s
                RETURNING id, title, language, created_at
                """,
                (data.title.strip(), data.language, movie_id)
            )
            row = cursor.fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="Movie not found")

    return {
        "success": True,
        "movie": {
            "id": str(row[0]),
            "title": row[1],
            "language": row[2],
            "created_at": row[3].isoformat()
        }
    }


@router.get("/{movie_id}/shows")
def movie_shows(
    movie_id: UUID,
    admin=Depends(require_admin)
):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    s.id,
                    t.name,
                    t.city,
                    s.show_date,
                    s.show_time,
                    s.ticket_tier,
                    s.format,
                    s.current_status,
                    s.ever_opened
                FROM shows s
                JOIN theatres t ON t.id = s.theatre_id
                WHERE s.movie_id = %s
                ORDER BY s.show_date, s.show_time
                """,
                (movie_id,)
            )
            rows = cursor.fetchall()

    return {
        "success": True,
        "count": len(rows),
        "shows": [
            {
                "show_id": str(row[0]),
                "theatre": row[1],
                "city": row[2],
                "show_date": row[3].isoformat(),
                "show_time": row[4].isoformat(),
                "ticket_tier": row[5],
                "format": row[6],
                "current_status": row[7],
                "ever_opened": row[8]
            }
            for row in rows
        ]
    }
