from backend.app.database import get_connection


def get_active_shows():
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT DISTINCT
                    s.id,
                    s.theatre_id,
                    t.name,
                    t.source_url,
                    s.movie_id,
                    m.title,
                    s.show_date,
                    s.show_time,
                    s.ticket_tier,
                    s.current_status,
                    s.format
                FROM shows s
                JOIN theatres t ON t.id = s.theatre_id
                JOIN movies m ON m.id = s.movie_id
                JOIN user_subscriptions sub ON sub.show_id = s.id
                WHERE sub.is_active = TRUE
                  AND t.is_active = TRUE
                ORDER BY s.show_date, s.show_time
                """
            )

            rows = cursor.fetchall()

    return [
        {
            "id": row[0],
            "theatre_id": row[1],
            "theatre_name": row[2],
            "source_url": row[3],
            "movie_id": row[4],
            "movie_title": row[5],
            "show_date": row[6],
            "show_time": row[7],
            "ticket_tier": row[8],
            "current_status": row[9],
            "format": row[10]
        }
        for row in rows
    ]
