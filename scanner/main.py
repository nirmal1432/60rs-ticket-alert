import logging
import time

from backend.app.database import get_connection
from scanner.config import SCANNER_INTERVAL, LOG_LEVEL
from scanner.show_repository import get_active_shows
from scanner.status_checker import check_show_status
from scanner.status_manager import update_show_status
from backend.app.notification_dispatcher import dispatch_pending_notifications


logging.basicConfig(
    level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger("ticket_scanner")


def run_scan_cycle():
    shows = get_active_shows()

    logger.info("Found %s subscribed shows", len(shows))

    for show in shows:
        try:
            new_status = check_show_status(show)

            if new_status is None:
                continue

            with get_connection() as connection:
                result = update_show_status(
                    connection,
                    show["id"],
                    new_status
                )

            logger.info(
                "Show %s: %s -> %s | notifications queued: %s",
                show["id"],
                result.get("old_status"),
                result.get("new_status"),
                result.get("notification_count", 0)
            )

        except Exception:
            logger.exception("Failed to process show %s", show["id"])


def main():
    logger.info("60rs Ticket Alert scanner starting")
    logger.info("Scan interval: %s seconds", SCANNER_INTERVAL)

    while True:
        started_at = time.monotonic()

        try:
            run_scan_cycle()
        except Exception:
            logger.exception("Scanner cycle failed")

        elapsed = time.monotonic() - started_at
        sleep_time = max(1, SCANNER_INTERVAL - elapsed)

        try:
            dispatch_result = dispatch_pending_notifications(batch_size=50)
            logger.info("Notification dispatcher: %s", dispatch_result)
        except Exception:
            logger.exception("Notification dispatcher failed")

        logger.info("Next scan in %.1f seconds", sleep_time)
        time.sleep(sleep_time)


if __name__ == "__main__":
    main()
