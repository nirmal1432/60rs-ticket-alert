from datetime import datetime
from backend.app.database import get_connection


def parse_show_date(date_id):
    return datetime.strptime(str(date_id), "%Y%m%d").date()


def parse_show_time(show_time):
    value = str(show_time).strip().upper()

    for fmt in ("%I:%M %p", "%I:%M%p", "%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(value, fmt).time()
        except ValueError:
            continue

    raise ValueError(f"Unsupported show time: {show_time}")


def normalize_status(status):
    value = (status or "").strip().upper()

    mapping = {
        "SOLD OUT": "SOLD_OUT",
        "AVAILABLE": "AVAILABLE",
        "FAST FILLING": "FAST_FILLING",
        "FILLING FAST": "FAST_FILLING",
        "ALMOST FULL": "ALMOST_FULL",
    }

    return mapping.get(value, "UNKNOWN")


def sync_discovered_shows(
    shows,
    theatre_source_url,
    ticket_tier="NORMAL",
    return_records=False
):
    saved_count = 0
    saved_records = []
    seen_show_ids = set()

    # Reconciliation must be limited to dates that were actually scanned.
    # Never deactivate shows outside the successful scan window.
    scanned_dates = sorted({
        parse_show_date(show["date_id"])
        for show in shows
        if show.get("date_id")
    })
    if not scanned_dates:
        raise ValueError("Refusing database sync without verified scanned dates")

    with get_connection() as connection:
        with connection.cursor() as cursor:

            cursor.execute(
                """
                SELECT id
                FROM theatres
                WHERE regexp_replace(rtrim(source_url, '/'), '/[0-9]{8}$', '') =
                      rtrim(%s, '/')
                  AND is_active = TRUE
                  AND name IN (
                      'PVR Grand Mall Velachery',
                      'Cinepolis BSR Mall OMR Thoraipakkam'
                  )
                """,
                (theatre_source_url,)
            )

            theatre = cursor.fetchone()

            if not theatre:
                raise ValueError(
                    f"Theatre not found in database: {theatre_source_url}"
                )

            theatre_id = theatre[0]

            for show in shows:
                movie_title = str(show.get("movie_title") or "").strip()
                language = str(show.get("language") or "").strip()
                show_format = str(show.get("format") or "").strip()

                if not movie_title:
                    raise ValueError(f"Missing movie title in show record: {show!r}")

                if not language:
                    raise ValueError(f"Missing movie language: {movie_title}")

                if not show_format or show_format.upper() == "UNKNOWN":
                    raise ValueError(
                        f"Missing or UNKNOWN format: {movie_title} | "
                        f"{show.get('time')}"
                    )

                show_date = parse_show_date(show["date_id"])
                show_time = parse_show_time(show["time"])

                cursor.execute(
                    """
                    INSERT INTO movies (title, language)
                    VALUES (%s, %s)
                    ON CONFLICT (LOWER(title), LOWER(language))
                    DO NOTHING
                    """,
                    (movie_title.strip(), language.strip())
                )

                cursor.execute(
                    """
                    SELECT id
                    FROM movies
                    WHERE LOWER(title) = LOWER(%s)
                      AND LOWER(language) = LOWER(%s)
                    """,
                    (movie_title.strip(), language.strip())
                )

                movie = cursor.fetchone()

                if not movie:
                    raise RuntimeError(
                        f"Could not find movie: {movie_title}"
                    )

                movie_id = movie[0]

                # Normalize BMS format. Never store blank or NULL formats.
                # First, reuse an existing row with the exact format.
                cursor.execute(
                    """
                    SELECT id
                    FROM shows
                    WHERE theatre_id = %s
                      AND movie_id = %s
                      AND show_date = %s
                      AND show_time = %s
                      AND ticket_tier = %s
                      AND format = %s
                    """,
                    (
                        theatre_id,
                        movie_id,
                        show_date,
                        show_time,
                        ticket_tier,
                        show_format
                    )
                )
                existing = cursor.fetchone()

                if existing:
                    show_id = existing[0]

                    cursor.execute(
                        """
                        UPDATE shows
                        SET is_active = TRUE,
                            updated_at = NOW()
                        WHERE id = %s
                        """,
                        (show_id,)
                    )

                else:
                    # Claim an old UNKNOWN-format row first.
                    # This preserves its ID and existing references.
                    cursor.execute(
                        """
                        SELECT id
                        FROM shows
                        WHERE theatre_id = %s
                          AND movie_id = %s
                          AND show_date = %s
                          AND show_time = %s
                          AND ticket_tier = %s
                          AND format = 'UNKNOWN'
                        FOR UPDATE
                        """,
                        (
                            theatre_id,
                            movie_id,
                            show_date,
                            show_time,
                            ticket_tier
                        )
                    )
                    unknown_row = cursor.fetchone()

                    if unknown_row:
                        show_id = unknown_row[0]

                        cursor.execute(
                            """
                            UPDATE shows
                            SET format = %s,
                                is_active = TRUE,
                                updated_at = NOW()
                            WHERE id = %s
                            """,
                            (show_format, show_id)
                        )

                    else:
                        cursor.execute(
                            """
                            INSERT INTO shows (
                                theatre_id,
                                movie_id,
                                show_date,
                                show_time,
                                ticket_tier,
                                format,
                                is_active
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, TRUE)
                            ON CONFLICT (
                                theatre_id,
                                movie_id,
                                show_date,
                                show_time,
                                ticket_tier,
                                format
                            )
                            DO UPDATE SET
                                is_active = TRUE,
                                updated_at = NOW()
                            RETURNING id
                            """,
                            (
                                theatre_id,
                                movie_id,
                                show_date,
                                show_time,
                                ticket_tier,
                                show_format
                            )
                        )
                        show_id = cursor.fetchone()[0]
                seen_show_ids.add(show_id)
                saved_count += 1

                if return_records:
                    record = dict(show)
                    record["show_id"] = show_id
                    record["show_date"] = show_date
                    record["show_time"] = show_time
                    record["ticket_tier"] = ticket_tier
                    record["format"] = show_format
                    saved_records.append(record)

            # Reconcile only after every discovered record was saved.
            # Past shows remain active for historical references.
            cursor.execute(
                """
                UPDATE shows
                SET is_active = FALSE,
                    updated_at = NOW()
                WHERE theatre_id = %s
                  AND show_date = ANY(%s::date[])
                  AND NOT (id = ANY(%s::uuid[]))
                """,
                (theatre_id, scanned_dates, list(seen_show_ids))
            )

    if return_records:
        return saved_records

    return saved_count
