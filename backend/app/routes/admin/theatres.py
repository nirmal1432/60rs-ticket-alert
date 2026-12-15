from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.app.database import get_connection
from backend.app.auth import require_admin

router = APIRouter(
    prefix="/api/admin/theatres",
    tags=["Admin Theatre Management"]
)


class TheatreCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    city: str = Field(min_length=2, max_length=100)
    source_url: str = Field(min_length=5)


class TheatreUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    city: str = Field(min_length=2, max_length=100)
    source_url: str = Field(min_length=5)


class TheatreStatusUpdate(BaseModel):
    is_active: bool


@router.get("/")
def list_theatres(
    city: str = None,
    is_active: bool = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    admin=Depends(require_admin)
):
    conditions = []
    params = []

    if city:
        conditions.append("LOWER(city) = LOWER(%s)")
        params.append(city)

    if is_active is not None:
        conditions.append("is_active = %s")
        params.append(is_active)

    where_clause = (
        "WHERE " + " AND ".join(conditions)
        if conditions else ""
    )

    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT id, name, city, source_url, is_active, created_at
                FROM theatres
                {where_clause}
                ORDER BY name
                LIMIT %s OFFSET %s
                """,
                (*params, limit, offset)
            )
            rows = cursor.fetchall()

            cursor.execute(
                f"SELECT COUNT(*) FROM theatres {where_clause}",
                tuple(params)
            )
            total = cursor.fetchone()[0]

    return {
        "success": True,
        "total": total,
        "limit": limit,
        "offset": offset,
        "theatres": [
            {
                "id": str(row[0]),
                "name": row[1],
                "city": row[2],
                "source_url": row[3],
                "is_active": row[4],
                "created_at": row[5].isoformat()
            }
            for row in rows
        ]
    }


@router.post("/")
def create_theatre(
    data: TheatreCreate,
    admin=Depends(require_admin)
):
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
        raise HTTPException(status_code=400, detail=str(error))


@router.put("/{theatre_id}")
def update_theatre(
    theatre_id: UUID,
    data: TheatreUpdate,
    admin=Depends(require_admin)
):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE theatres
                SET name = %s, city = %s, source_url = %s
                WHERE id = %s
                RETURNING id, name, city, source_url, is_active
                """,
                (data.name, data.city, data.source_url, theatre_id)
            )
            row = cursor.fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="Theatre not found")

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


@router.patch("/{theatre_id}/status")
def update_theatre_status(
    theatre_id: UUID,
    data: TheatreStatusUpdate,
    admin=Depends(require_admin)
):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE theatres
                SET is_active = %s
                WHERE id = %s
                RETURNING id, name, city, is_active
                """,
                (data.is_active, theatre_id)
            )
            row = cursor.fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="Theatre not found")

    return {
        "success": True,
        "theatre": {
            "id": str(row[0]),
            "name": row[1],
            "city": row[2],
            "is_active": row[3]
        }
    }


@router.get("/{theatre_id}/shows")
def theatre_shows(
    theatre_id: UUID,
    admin=Depends(require_admin)
):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    s.id,
                    m.title,
                    m.language,
                    s.show_date,
                    s.show_time,
                    s.ticket_tier,
                    s.format,
                    s.current_status,
                    s.ever_opened
                FROM shows s
                JOIN movies m ON m.id = s.movie_id
                WHERE s.theatre_id = %s
                ORDER BY s.show_date, s.show_time
                """,
                (theatre_id,)
            )
            rows = cursor.fetchall()

    return {
        "success": True,
        "count": len(rows),
        "shows": [
            {
                "show_id": str(row[0]),
                "movie": row[1],
                "language": row[2],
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
