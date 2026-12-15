from datetime import date, time
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.app.database import get_connection

router = APIRouter(prefix="/api/shows", tags=["Shows"])


class ShowCreate(BaseModel):
    theatre_id: UUID
    movie_id: UUID
    show_date: date
    show_time: time
    ticket_tier: str = Field(default="STANDARD", max_length=100)
    format: str = Field(default="UNKNOWN", max_length=100)


@router.post("/")
def create_show(data: ShowCreate):
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO shows (
                        theatre_id, movie_id, show_date, show_time,
                        ticket_tier, format
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING id, theatre_id, movie_id, show_date,
                              show_time, ticket_tier, format,
                              ever_opened, current_status
                    """,
                    (
                        data.theatre_id, data.movie_id, data.show_date,
                        data.show_time, data.ticket_tier,
                        data.format.strip() or "UNKNOWN"
                    )
                )
                row = cursor.fetchone()

        return {
            "success": True,
            "show": {
                "id": str(row[0]),
                "theatre_id": str(row[1]),
                "movie_id": str(row[2]),
                "show_date": str(row[3]),
                "show_time": str(row[4]),
                "ticket_tier": row[5],
                "format": row[6],
                "ever_opened": row[7],
                "current_status": row[8]
            }
        }

    except Exception as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.get("/")
def get_shows(
    theatre_id: UUID | None = None,
    movie_id: UUID | None = None,
    show_date: date | None = None,
    status: str | None = Query(default=None)
):
    query = """
        SELECT
            s.id,
            s.theatre_id,
            t.name,
            s.movie_id,
            m.title,
            m.language,
            s.show_date,
            s.show_time,
            s.ticket_tier,
            s.format,
            s.ever_opened,
            s.current_status,
            s.first_opened_at,
            s.last_checked_at
        FROM shows s
        JOIN theatres t ON t.id = s.theatre_id
        JOIN movies m ON m.id = s.movie_id
        WHERE t.is_active = TRUE
          AND s.is_active = TRUE
    """

    params = []

    if theatre_id:
        query += " AND s.theatre_id = %s"
        params.append(theatre_id)

    if movie_id:
        query += " AND s.movie_id = %s"
        params.append(movie_id)

    if show_date:
        query += " AND s.show_date = %s"
        params.append(show_date)

    if status:
        query += " AND s.current_status = %s"
        params.append(status.upper())

    query += " ORDER BY s.show_date, s.show_time"

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(query, params)
            rows = cursor.fetchall()

    return {
        "success": True,
        "count": len(rows),
        "shows": [
            {
                "id": str(row[0]),
                "theatre_id": str(row[1]),
                "theatre_name": row[2],
                "movie_id": str(row[3]),
                "movie_title": row[4],
                "language": row[5],
                "show_date": str(row[6]),
                "show_time": str(row[7]),
                "ticket_tier": row[8],
                "format": row[9],
                "ever_opened": row[10],
                "current_status": row[11],
                "first_opened_at": (
                    row[12].isoformat() if row[12] else None
                ),
                "last_checked_at": (
                    row[13].isoformat() if row[13] else None
                )
            }
            for row in rows
        ]
    }


@router.get("/{show_id}")
def get_show(show_id: UUID):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    s.id, t.name, m.title, m.language,
                    s.show_date, s.show_time, s.ticket_tier,
                    s.format, s.ever_opened, s.current_status,
                    s.first_opened_at, s.last_checked_at
                FROM shows s
                JOIN theatres t ON t.id = s.theatre_id
                JOIN movies m ON m.id = s.movie_id
                WHERE s.id = %s
                """,
                (show_id,)
            )
            row = cursor.fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="Show not found")

    return {
        "success": True,
        "show": {
            "id": str(row[0]),
            "theatre_name": row[1],
            "movie_title": row[2],
            "language": row[3],
            "show_date": str(row[4]),
            "show_time": str(row[5]),
            "ticket_tier": row[6],
            "format": row[7],
            "ever_opened": row[8],
            "current_status": row[9],
            "first_opened_at": (
                row[10].isoformat() if row[10] else None
            ),
            "last_checked_at": (
                row[11].isoformat() if row[11] else None
            )
        }
    }
